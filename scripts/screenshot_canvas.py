import json, sys
from playwright.sync_api import sync_playwright
pw = open('/home/user/n8nlocal/.ownerpw').read().strip()
with sync_playwright() as p:
    b = p.chromium.launch(executable_path='/usr/bin/google-chrome', args=['--no-sandbox'])
    ctx = b.new_context(viewport={'width': 1440, 'height': 860}, device_scale_factor=2)
    pg = ctx.new_page()
    r = pg.request.post('http://127.0.0.1:5678/rest/login', data={'emailOrLdapLoginId': 'owner@estate-demo.test', 'password': pw})
    print('login', r.status)
    pg.goto('http://127.0.0.1:5678/workflow/9b2j5GShtEnY8cbE', wait_until='networkidle')
    pg.wait_for_timeout(4000)
    for t in ['Got it', 'Close', 'Skip', 'Dismiss']:
        try: pg.get_by_role('button', name=t).first.click(timeout=800)
        except Exception: pass
    pg.keyboard.press('Escape'); pg.keyboard.press('1'); pg.wait_for_timeout(1500)
    pg.screenshot(path=sys.argv[1])
    b.close()
