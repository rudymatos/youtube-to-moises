"""Upload one MP3 using the existing Moises browser profile."""
import fcntl
import os
import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

from moises_ui import exact_control, select_stems

PROFILE = Path(__file__).resolve().parent / "moises-profile"
DEFAULT_INSTRUMENTS = "Vocals,Drums,Bass,Guitars,Piano"


def configured_instruments():
    stems = frozenset(part.strip() for part in os.environ.get(
        "MOISES_STEMS", DEFAULT_INSTRUMENTS
    ).split(",") if part.strip())
    if not stems or stems.intersection({"Other", "Others"}):
        raise RuntimeError("Set MOISES_STEMS to selectable instruments. Moises adds Other.")
    return stems


def upload(page, title, path=None):
    instruments = configured_instruments()
    page.goto("https://studio.moises.ai/", wait_until="domcontentloaded")
    play = exact_control(page, '[role="button"]', "Play")
    play.wait_for()
    cookie = page.locator('button[aria-label="Close Cookie Preferences"]').filter(visible=True)
    if cookie.count():
        cookie.click()
    play.click()

    def track():
        return page.locator("button").filter(
            has=page.get_by_text(title, exact=True)
        ).filter(visible=True)

    add = exact_control(page, "button", "Add")
    add.wait_for()
    song = track()
    if song.count() > 1:
        raise RuntimeError("Multiple tracks matched this job title.")
    if not song.count():
        if path is None:
            raise RuntimeError("The existing Moises song was not found.")
        add.click()
        page.locator('input[type="file"]').set_input_files(path)
        exact_control(page, "button", "Continue").click()
        play.click()
        song.wait_for(timeout=75000)
    print("STATUS separating", flush=True)
    song.click()
    select_stems(page, instruments)


def main():
    login = sys.argv[1:] == ["--login"]
    existing = len(sys.argv) == 3 and sys.argv[1] == "--existing-title"
    if len(sys.argv) != 2 and not existing:
        raise SystemExit("Usage: moises_upload.py --login | FILE.mp3 | --existing-title TITLE")
    if login:
        PROFILE.mkdir(mode=0o700, exist_ok=True)
    elif not PROFILE.is_dir():
        raise RuntimeError("No Moises session is saved. Run ./login.sh on the server first.")
    with (PROFILE / ".pilot.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        with sync_playwright() as playwright:
            context = playwright.chromium.launch_persistent_context(
                str(PROFILE), headless=False, locale="en-US",
                channel="chromium", viewport={"width": 1440, "height": 900},
            )
            try:
                page = context.pages[0] if context.pages else context.new_page()
                page.set_default_timeout(25000)
                if login:
                    page.goto("https://studio.moises.ai/", wait_until="domcontentloaded")
                    input("Sign in in the viewer, open Play, then press Enter here. ")
                    exact_control(page, "button", "Add").wait_for()
                    print("Moises session saved.")
                else:
                    path = None if existing else Path(sys.argv[1]).resolve(strict=True)
                    upload(page, sys.argv[2] if existing else path.stem, path)
            finally:
                context.close()


if __name__ == "__main__":
    main()
