"""Visit the Moises library with the same Chromium profile as the upload worker."""
import fcntl

from playwright.sync_api import Error, sync_playwright


from moises_upload import PROFILE


if not PROFILE.is_dir():
    raise SystemExit("Moises profile is missing. Use the temporary sign-in viewer.")

with (PROFILE / ".pilot.lock").open("a") as lock:
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        print("Moises profile is in use. Skipping this check.")
        raise SystemExit(75) from None

    try:
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch_persistent_context(
                str(PROFILE), headless=False, channel="chromium", locale="en-US",
                viewport={"width": 1440, "height": 900},
            )
            try:
                page = browser.pages[0] if browser.pages else browser.new_page()
                page.goto("https://studio.moises.ai/play", wait_until="domcontentloaded", timeout=30000)
                page.get_by_text("New Setlist", exact=True).first.wait_for(state="attached", timeout=30000)
                print("Moises library is accessible using the saved browser session.")
            finally:
                browser.close()
    except Error as error:
        print("Moises library check failed. Check connectivity or sign in again.")
        raise SystemExit(str(error).splitlines()[0]) from None
