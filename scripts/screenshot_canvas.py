"""Screenshot the weekly digest workflow in a local n8n editor.

    N8N_OWNER_EMAIL=... N8N_OWNER_PASSWORD=... python scripts/screenshot_canvas.py <workflow id> docs/img/digest_canvas.png

Needs Playwright and a Chrome or Chromium install.
"""

import os
import sys

from playwright.sync_api import Error as PlaywrightError
from playwright.sync_api import sync_playwright

BASE = os.environ.get("N8N_BASE", "http://127.0.0.1:5678")
wid, out = sys.argv[1], sys.argv[2]

with sync_playwright() as p:
    b = p.chromium.launch(
        executable_path=os.environ.get("CHROME", "/usr/bin/google-chrome"),
        args=["--no-sandbox"],
    )
    pg = b.new_context(
        viewport={"width": 1440, "height": 860}, device_scale_factor=2
    ).new_page()
    login = {
        "emailOrLdapLoginId": os.environ["N8N_OWNER_EMAIL"],
        "password": os.environ["N8N_OWNER_PASSWORD"],
    }
    print("login", pg.request.post(f"{BASE}/rest/login", data=login).status)
    pg.goto(f"{BASE}/workflow/{wid}", wait_until="networkidle")
    pg.wait_for_timeout(4000)
    for label in ["Got it", "Close", "Skip", "Dismiss"]:
        try:
            pg.get_by_role("button", name=label).first.click(timeout=800)
        except PlaywrightError:
            print("no", label, "button")
    pg.keyboard.press("Escape")
    pg.keyboard.press("1")  # zoom to fit
    pg.wait_for_timeout(1500)
    pg.screenshot(path=out)
    b.close()
