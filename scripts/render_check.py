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


def main() -> None:
    with sync_playwright() as p:
        if os.path.exists(_CHROME):
            browser = p.chromium.launch(headless=True, executable_path=_CHROME)
        else:
            browser = p.chromium.launch(headless=True)
        for mode, url in [("dark", "http://localhost:8599/?theme=dark"), ("light", "http://localhost:8599/")]:
            page = browser.new_page(viewport={"width": 1400, "height": 900})
            page.goto(url)
            page.wait_for_selector("text=Demo sign-in", timeout=20000)
            print(mode, page.evaluate(PROBE))
            page.screenshot(path=f"/tmp/pw_{mode}.png")
            page.close()
        browser.close()


if __name__ == "__main__":
    main()
