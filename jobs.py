import json
import os
import signal
import sqlite3
import subprocess
import sys
import unicodedata
from contextlib import contextmanager
from pathlib import Path
from queue import Empty, Queue
from tempfile import TemporaryDirectory
from threading import Event, Thread
from time import monotonic, time
from uuid import uuid4

ACTIVE = ("queued", "downloading", "converting", "uploading", "separating")
MESSAGES = {
    "queued": "Waiting for the server",
    "downloading": "Retrieving YouTube audio",
    "converting": "Converting audio to MP3",
    "uploading": "Uploading the MP3 to Moises",
    "separating": "Waiting for Moises stem separation",
    "done": "Stems are ready in Moises",
    "failed": "The job stopped",
}


class Jobs:
    def __init__(self, base, download, encode, log):
        self.base = base
        self.download = download
        self.encode = encode
        self.log = log
        self.halt = Event()
        self.wake = Event()

    @contextmanager
    def database(self):
        connection = sqlite3.connect(self.base / "jobs.sqlite3", timeout=10)
        connection.row_factory = sqlite3.Row
        try:
            with connection:
                yield connection
        finally:
            connection.close()

    def start(self):
        with self.database() as connection:
            connection.execute("""CREATE TABLE IF NOT EXISTS jobs (
                id TEXT PRIMARY KEY, video TEXT NOT NULL, bitrate INTEGER NOT NULL,
                stage TEXT NOT NULL, title TEXT, failed_step TEXT, error TEXT,
                created INTEGER NOT NULL, updated INTEGER NOT NULL,
                UNIQUE(video, bitrate))""")
            connection.execute("""UPDATE jobs SET failed_step=stage, stage='failed',
                error='The server restarted mid-job. Check your Moises library before retrying.',
                updated=? WHERE stage IN ('downloading','converting','uploading','separating')""",
                (int(time()),))
        self.worker = Thread(target=self.run, name="moises-worker", daemon=True)
        self.worker.start()

    def close(self):
        self.halt.set()
        self.wake.set()
        self.worker.join(timeout=5)

    def enqueue(self, video, bitrate):
        with self.database() as connection:
            connection.execute("BEGIN IMMEDIATE")
            previous = connection.execute(
                "SELECT * FROM jobs WHERE video=? AND bitrate=?", (video, bitrate)
            ).fetchone()
            if previous:
                return dict(previous)
            queued = connection.execute(
                "SELECT count(*) FROM jobs WHERE stage='queued'"
            ).fetchone()[0]
            if queued >= 10:
                return None
            job_id = uuid4().hex
            now = int(time())
            connection.execute(
                """INSERT INTO jobs (id,video,bitrate,stage,created,updated)
                   VALUES (?,?,?,'queued',?,?)""", (job_id, video, bitrate, now, now)
            )
        self.wake.set()
        return self.get(job_id)

    def get(self, job_id):
        with self.database() as connection:
            row = connection.execute("SELECT * FROM jobs WHERE id=?", (job_id,)).fetchone()
        return dict(row) if row else None

    def update(self, job_id, stage, title=None, error=None):
        with self.database() as connection:
            connection.execute("""UPDATE jobs SET
                failed_step=CASE WHEN ?='failed' THEN stage ELSE NULL END,
                stage=?, title=COALESCE(?,title), error=?, updated=? WHERE id=?""",
                (stage, stage, title, error, int(time()), job_id))

    def run(self):
        while not self.halt.is_set():
            with self.database() as connection:
                job = connection.execute(
                    "SELECT * FROM jobs WHERE stage='queued' ORDER BY created,rowid LIMIT 1"
                ).fetchone()
            if job:
                self.process(job)
            else:
                self.wake.wait(1)
                self.wake.clear()

    def process(self, job):
        job_id = job["id"]
        try:
            with TemporaryDirectory(prefix="youtube-moises-") as temporary:
                directory = Path(temporary)
                self.update(job_id, "downloading")
                source = self.download(job["video"], directory)
                title = self.track_title(directory, job["video"], job_id)
                self.update(job_id, "converting", title)
                target = directory / f"{title}.mp3"
                self.encode(source, target, job["bitrate"])
                self.update(job_id, "uploading")
                self.upload(job_id, target)
                self.update(job_id, "done")
        except Exception as error:
            stage = self.get(job_id)["stage"]
            self.log.warning("Job %s stopped in %s: %s", job_id, stage, str(error)[:1000])
            message = getattr(error, "detail", None)
            if not isinstance(message, str):
                message = (
                    "Check the Moises library for this title before retrying. The browser session may need a new sign-in."
                    if stage in {"uploading", "separating"}
                    else "The server could not finish converting the audio."
                )
            self.update(job_id, "failed", error=message)

    @staticmethod
    def track_title(directory, video, job_id):
        info = directory / "source.info.json"
        name = json.loads(info.read_text()).get("title", video) if info.is_file() else video
        name = unicodedata.normalize("NFKC", name)
        name = "".join(c if c.isalnum() or c in " -_()," else " " for c in name)
        name = " ".join(name.split())[:90].strip() or "YouTube"
        return f"{name} - {video} - {job_id[:8]}"

    def upload(self, job_id, path):
        command = [
            "xvfb-run", "-a", "-s", "-screen 0 1600x1000x24 -nolisten tcp",
            sys.executable, "-u", str(self.base / "moises_upload.py"), str(path),
        ]
        output = Queue()
        with subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                              text=True, start_new_session=True) as process:
            def collect():
                for line in process.stdout:
                    output.put(line.strip())
                output.put(None)

            Thread(target=collect, daemon=True).start()
            deadline = monotonic() + 360
            try:
                while monotonic() < deadline and not self.halt.is_set():
                    try:
                        line = output.get(timeout=1)
                    except Empty:
                        continue
                    if line is None:
                        if process.wait(timeout=5):
                            raise RuntimeError("The Moises browser process exited with an error.")
                        return
                    if line == "STATUS separating":
                        self.update(job_id, "separating")
                    else:
                        self.log.info("Moises job %s: %s", job_id, line)
                raise TimeoutError("Moises browser stopped or exceeded its processing window.")
            finally:
                if process.poll() is None:
                    os.killpg(process.pid, signal.SIGKILL)
