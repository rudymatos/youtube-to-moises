import re


def exact_control(page, selector, label):
    name = re.compile(r"^\s*" + re.escape(label) + r"\s*$")
    return page.locator(selector).filter(has_text=name).filter(visible=True)


def select_stems(page, stems):
    trigger = exact_control(page, 'button[aria-haspopup="dialog"]', "Separate Stems")
    from playwright.sync_api import TimeoutError as PlaywrightTimeout

    trigger.wait_for(timeout=60000)
    loading = page.get_by_text("Loading your song", exact=True).filter(visible=True)
    loading.first.wait_for(state="hidden", timeout=90000)
    expected = stems | {"Other"}
    if all(page.get_by_text(stem, exact=True).filter(visible=True).count() for stem in expected):
        print("Verified mixer stems: " + ", ".join(sorted(expected)))
        return

    try:
        trigger.click(trial=True, timeout=5000)
    except PlaywrightTimeout:
        overlay = page.locator(".rt-DialogOverlay[data-state=open]").filter(visible=True)
        if not overlay.count():
            raise
        page.keyboard.press("Escape")
    trigger.click()
    panel = page.get_by_role("dialog").filter(
        has=page.locator('button[aria-label="Close stem selection"]')
    )
    panel.wait_for()
    for stem in sorted(stems):
        option = exact_control(panel, "button[aria-pressed]", stem)
        if option.get_attribute("aria-pressed") != "true":
            option.click()
    selected_buttons = panel.locator('button[aria-pressed="true"]').filter(visible=True)
    for label in sorted(set(selected_buttons.all_inner_texts()) - stems):
        exact_control(panel, 'button[aria-pressed="true"]', label).click()
    if set(selected_buttons.all_inner_texts()) != stems:
        raise RuntimeError("The selected stems could not be verified.")
    exact_control(panel, "button", "Separate Stems").click()
    panel.wait_for(state="hidden")
    for stem in sorted(expected):
        page.get_by_text(stem, exact=True).filter(visible=True).first.wait_for(timeout=120_000)
    page.get_by_text("Loading your song", exact=True).filter(visible=True).first.wait_for(
        state="hidden", timeout=120_000
    )
    print("Verified mixer stems: " + ", ".join(sorted(expected)))
