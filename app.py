from contextlib import asynccontextmanager
import logging
import re
import secrets
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import BoundedSemaphore
from typing import Literal
from urllib.parse import parse_qs, urlsplit

import imageio_ffmpeg
from fastapi import Depends, FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel, ConfigDict, Field
from starlette.background import BackgroundTask

from jobs import Jobs, MESSAGES


BASE = Path(__file__).resolve().parent
TOKEN = (BASE / "api-token").read_text().strip().encode()
if len(TOKEN) < 32:
    raise RuntimeError("Configure the API token before starting.")
NODE = BASE / "runtime" / "node"
FFMPEG = imageio_ffmpeg.get_ffmpeg_exe()
VIDEO_ID = re.compile(r"[A-Za-z0-9_-]{11}")
YOUTUBE_HOSTS = {"youtube.com", "www.youtube.com", "m.youtube.com", "music.youtube.com"}
JOBS = BoundedSemaphore(2)
LOG = logging.getLogger("uvicorn.error")

bearer = HTTPBearer(auto_error=False)


class ConvertRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    url: str = Field(min_length=1, max_length=2048)
    format: Literal["mp3"] = "mp3"
    bitrate: Literal[128, 192, 256, 320] = 320


def authorize(credentials: HTTPAuthorizationCredentials | None = Depends(bearer)):
    if not credentials or not secrets.compare_digest(credentials.credentials.encode(), TOKEN):
        raise HTTPException(401, "A valid API token is required.", {"WWW-Authenticate": "Bearer"})


def youtube_id(raw_url: str) -> str:
    try:
        url = urlsplit(raw_url)
        host = url.netloc.lower()
        path = url.path.rstrip("/")
        if url.scheme == "https":
            if host == "youtu.be":
                candidate = path.removeprefix("/")
            elif host in YOUTUBE_HOSTS and path == "/watch":
                videos = parse_qs(url.query, max_num_fields=64).get("v", [])
                candidate = videos[0] if len(videos) == 1 else ""
            elif host in YOUTUBE_HOSTS and path.startswith(("/shorts/", "/live/", "/embed/")):
                candidate = path.rsplit("/", 1)[-1] if path.count("/") == 2 else ""
            else:
                candidate = ""
            if VIDEO_ID.fullmatch(candidate):
                return candidate
    except ValueError:
        pass
    raise HTTPException(422, "Send an HTTPS link to a single YouTube video.")


def download_audio(video: str, directory: Path) -> Path:
    result = subprocess.run(
        [
            sys.executable, "-m", "yt_dlp", "--ignore-config", "--no-playlist",
            "--no-progress", "--no-part", "--write-info-json", "--socket-timeout", "15", "--retries", "1",
            "--js-runtimes", f"node:{NODE}",
            "--match-filter", "!is_live & duration <= 1200",
            "--max-filesize", "100M", "-f", "bestaudio[ext=m4a]/bestaudio[ext=webm]",
            "-o", str(directory / "source.%(ext)s"),
            f"https://www.youtube.com/watch?v={video}",
        ],
        capture_output=True, text=True, timeout=150,
    )
    files = [path for path in directory.glob("source.*") if path.suffix in {".m4a", ".webm"}]
    if result.returncode:
        diagnostic = result.stderr.strip().splitlines()
        LOG.warning("YouTube download failed for %s: %s", video, diagnostic[-1][:600] if diagnostic else result.returncode)
        raise HTTPException(502, "YouTube did not provide downloadable audio for this video.")
    if len(files) != 1:
        raise HTTPException(422, "Use a non-live video up to 20 minutes with an available audio track.")
    return files[0]


def encode_mp3(source: Path, target: Path, bitrate: int):
    result = subprocess.run(
        [
            FFMPEG, "-nostdin", "-hide_banner", "-loglevel", "error",
            "-protocol_whitelist", "file,pipe", "-i", str(source),
            "-map", "0:a:0", "-map_metadata", "-1", "-c:a", "libmp3lame",
            "-b:a", f"{bitrate}k", str(target),
        ],
        capture_output=True, text=True, timeout=90,
    )
    if result.returncode or not target.is_file() or not target.stat().st_size:
        LOG.warning("FFmpeg failed: %s", result.stderr.strip()[:600])
        raise HTTPException(502, "Audio conversion failed.")


jobs = Jobs(BASE, download_audio, encode_mp3, LOG)


@asynccontextmanager
async def lifespan(_app):
    jobs.start()
    try:
        yield
    finally:
        jobs.close()


app = FastAPI(openapi_url=None, docs_url=None, redoc_url=None, lifespan=lifespan)


def public_status(job):
    return {key: job[key] for key in (
        "id", "stage", "title", "failed_step", "error", "created", "updated"
    )} | {"message": MESSAGES[job["stage"]]}


@app.get("/shortcut/", include_in_schema=False)
def shortcut_status_page():
    return FileResponse(BASE / "shortcut.html", media_type="text/html", headers={
        "Cache-Control": "no-store", "Referrer-Policy": "no-referrer",
        "X-Frame-Options": "DENY", "X-Content-Type-Options": "nosniff",
        "Content-Security-Policy": (
            "default-src 'none'; connect-src 'self'; style-src 'unsafe-inline'; "
            "script-src 'unsafe-inline'; base-uri 'none'; frame-ancestors 'none'"
        ),
    })


@app.post("/jobs", status_code=202, dependencies=[Depends(authorize)])
def submit_job(request: ConvertRequest):
    job = jobs.enqueue(youtube_id(request.url), request.bitrate)
    if job is None:
        raise HTTPException(429, "The conversion queue is full. Try again shortly.")
    return public_status(job)


@app.get("/jobs/{job_id}", dependencies=[Depends(authorize)])
def job_status(job_id: str):
    job = jobs.get(job_id)
    if job is None:
        raise HTTPException(404, "Job not found.")
    return public_status(job)


@app.get("/health")
def health():
    return {"status": "ok"}


@app.post("/convert", dependencies=[Depends(authorize)])
def convert(request: ConvertRequest):
    video = youtube_id(request.url)
    if not JOBS.acquire(blocking=False):
        raise HTTPException(429, "Both conversion slots are busy. Try again shortly.", {"Retry-After": "15"})
    scratch = None
    try:
        scratch = TemporaryDirectory(prefix="youtube-mp3-")
        directory = Path(scratch.name)
        source = download_audio(video, directory)
        target = directory / f"{video}.mp3"
        encode_mp3(source, target, request.bitrate)
        response = FileResponse(
            target, filename=target.name, media_type="audio/mpeg",
            headers={"Cache-Control": "no-store"}, background=BackgroundTask(scratch.cleanup),
        )
        scratch = None  # Response now owns the cleanup.
        return response
    except subprocess.TimeoutExpired:
        raise HTTPException(504, "The conversion timed out.") from None
    finally:
        if scratch is not None:
            scratch.cleanup()
        JOBS.release()
