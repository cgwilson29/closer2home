"""Visual regression check for the theme layer (manual tool, never CI).

Renders the app in a REAL browser session (websocket included - headless --dump-dom cannot
see Streamlit's client-rendered DOM) and reports whether the injected theme sheet actually
paints: style-node count, my sheet's primary token, and computed body/stApp backgrounds per
mode. Written after the Dec 16 dark-mode saga proved AppTest assertions cannot see CSS
cascade outcomes; run it whenever theming changes:

    /tmp/pwvenv/bin/python scripts/render_check.py     # or any venv with playwright + Chrome
"""

import os

os.environ.setdefault(
    "PLAYWRIGHT_BROWSERS_PATH", os.path.expanduser("~/Library/Caches/ms-playwright")
)

from playwright.sync_api import sync_playwright  # noqa: E402

_CHROME = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"

PROBE = """() => {
    const styles = [...document.querySelectorAll('style')];
    const mine = styles.filter(s => s.textContent.includes('--primary-color'));
    const appEl = document.querySelector('[data-testid="stApp"]');
    return {
        style_nodes: styles.length,
        my_sheets: mine.length,
        primary_in_mine: mine[0] ? (mine[0].textContent.match(/--primary-color:\\s*([^;]+);/) || [])[1] : null,
        body_bg: getComputedStyle(document.body).backgroundColor,
        stapp_bg: appEl ? getComputedStyle(appEl).backgroundColor : null,
    };
}"""


def _launch(p):
    if os.path.exists(_CHROME):
        return p.chromium.launch(headless=True, executable_path=_CHROME)
    return p.chromium.launch(headless=True)


def check_deep_links(browser) -> None:
    for mode, url in [("dark", "http://localhost:8599/?theme=dark"), ("light", "http://localhost:8599/")]:
        page = browser.new_page(viewport={"width": 1400, "height": 900})
        page.goto(url)
        page.wait_for_selector("text=Demo sign-in", timeout=20000)
        print(f"deep-link {mode}:", page.evaluate(PROBE))
        page.screenshot(path=f"/tmp/pw_{mode}.png")
        page.close()


def check_logged_in_toggle(browser) -> None:
    """Owner's exact path: sign in as PROVIDER, click the Dark mode toggle, probe.

    The deep-link scenario never exercises the on_change callback or the logged-in render
    tree; this one does (owner-reported Dec 16: page did not flip on deployed builds).
    """
    page = browser.new_page(viewport={"width": 1400, "height": 900})
    page.goto("http://localhost:8599/")
    page.wait_for_selector("text=Demo sign-in", timeout=20000)
    print("logged-out light:", page.evaluate(PROBE))

    page.fill('input[key="login_user"]', "PROVIDER") if False else None
    # Streamlit inputs carry no key attribute in DOM; locate by label proximity instead
    inputs = page.query_selector_all('[data-testid="stTextInput"] input')
    assert len(inputs) >= 2, f"expected username+password inputs, got {len(inputs)}"
    inputs[0].fill("PROVIDER")
    inputs[1].fill("Provider1")
    page.click('button:has-text("Sign in")')
    page.wait_for_selector("text=Patient profile", timeout=20000)
    print("logged-in light:", page.evaluate(PROBE))

    toggle = page.query_selector('[data-testid="stToggle"] input[type="checkbox"], [role="switch"]')
    assert toggle is not None, "theme toggle not found in DOM"
    toggle.click(force=True)
    page.wait_for_timeout(2500)   # let the rerun + css injection settle
    print("logged-in after toggle:", page.evaluate(PROBE))
    page.screenshot(path="/tmp/pw_logged_in_dark.png")

    toggle.click(force=True)      # and back again - flip must be reversible
    page.wait_for_timeout(2500)
    print("logged-in toggled back:", page.evaluate(PROBE))
    page.close()


def main() -> None:
    with sync_playwright() as p:
        browser = _launch(p)
        check_deep_links(browser)
        check_logged_in_toggle(browser)
        browser.close()


if __name__ == "__main__":
    main()
