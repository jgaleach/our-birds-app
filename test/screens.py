# Optional: screenshots of every page. Needs Playwright, which is not on the Pi by default.
import os,sys
from playwright.sync_api import sync_playwright
B='http://localhost:'+os.environ['SIM_PORT']; O=os.environ['SIM']+'/screens/'; import os; os.makedirs(O,exist_ok=True)
with sync_playwright() as p:
    b=p.chromium.launch(args=['--autoplay-policy=no-user-gesture-required']); errs=[]
    m=b.new_context(viewport={'width':390,'height':844},device_scale_factor=1.5,has_touch=True,is_mobile=True).new_page()
    m.on('console',lambda e:e.type=='error' and errs.append(e.text)); m.on('pageerror',lambda e:errs.append(str(e)))
    m.goto(B); m.wait_for_selector('form'); m.screenshot(path=O+'m0.png')
    m.fill('input','crayons1'); m.click('text=Sign in'); m.wait_for_selector('.bird'); m.wait_for_timeout(600); m.screenshot(path=O+'m1.png')
    assert not m.query_selector('#dock'),'listening strip belongs on the Mic page only'
    m.click('nav >> text=Drawings'); m.wait_for_selector('.card'); m.wait_for_timeout(500); m.screenshot(path=O+'m2.png')
    m.click('text=Still to draw'); m.wait_for_timeout(400); m.screenshot(path=O+'m3.png')
    m.click('.card:has-text("Great Tit")'); m.wait_for_selector('text=Add a drawing'); m.wait_for_timeout(400)
    m.set_input_files('dialog input[type=file]','test/photo.jpg') if m.query_selector('dialog input[type=file]') else None
    m.wait_for_selector('.crop'); m.wait_for_timeout(300)
    bb=m.query_selector('.crop').bounding_box()
    def drag(sel,fx,fy):
        q=m.query_selector(sel).bounding_box(); m.mouse.move(q['x']+q['width']/2,q['y']+q['height']/2); m.mouse.down(); m.mouse.move(bb['x']+fx*bb['width'],bb['y']+fy*bb['height'],steps=6); m.mouse.up()
    drag('.box .nw',.17,.50); drag('.box .se',.60,.95); m.screenshot(path=O+'m4.png')
    m.click('text=Next'); m.wait_for_function("document.querySelector('dialog .big img')?.naturalWidth>50&&!document.querySelector('.busy')"); m.wait_for_timeout(300); m.screenshot(path=O+'m5.png')
    m.click('text=Use this drawing'); m.wait_for_selector('text=Redraw the frame now',timeout=60000); m.wait_for_timeout(400); m.screenshot(path=O+'m6.png')
    m.click('text=Redraw the frame now'); m.wait_for_timeout(1500)
    m.click('nav >> text=Frame'); m.wait_for_selector('text=Quiet hours'); m.wait_for_timeout(300); m.screenshot(path=O+'m7.png',full_page=False)
    m.click('nav >> text=Mic'); m.wait_for_selector('text=Naming birds'); m.wait_for_timeout(1200); m.screenshot(path=O+'m8.png')
    m.click('#dock .btn'); m.wait_for_timeout(2500); print('dock:',m.inner_text('#dock')); playing="!document.getElementById('live').paused"; assert m.evaluate(playing)
    m.click('nav a[data-tab=birds]'); m.wait_for_selector('.bird'); assert not m.evaluate(playing),'sound stops on leaving the Mic page'; m.click('nav >> text=Mic'); m.wait_for_selector('#dock')
    print('overflow',m.evaluate('document.documentElement.scrollWidth'))
    d=b.new_context(viewport={'width':1280,'height':820}); d.add_cookies(m.context.cookies()); w=d.new_page(); w.on('pageerror',lambda e:errs.append(str(e)))
    w.goto(B+'/#draw'); w.wait_for_selector('.card'); w.wait_for_timeout(500); w.screenshot(path=O+'d1.png')
    w.click('.card:has-text("Great Tit")'); w.wait_for_selector('.versions'); w.wait_for_timeout(500); w.screenshot(path=O+'d2.png'); w.keyboard.press('Escape')
    w.goto(B+'/#frame'); w.wait_for_selector('text=Quiet hours'); w.wait_for_timeout(7000); w.click('.seg >> text=24'); w.click('.switch'); w.wait_for_timeout(300); w.screenshot(path=O+'d3.png'); w.click('.savebar .btn:not(.plain)'); w.wait_for_timeout(1500); print('toast',w.inner_text('#toast'))
    w.goto(B+'/#more'); w.wait_for_selector('text=Last redrawn'); w.wait_for_timeout(300); w.screenshot(path=O+'d4.png',full_page=True)
    w.emulate_media(color_scheme='dark'); w.goto(B+'/#birds'); w.wait_for_selector('.bird'); w.wait_for_timeout(300); w.screenshot(path=O+'d5.png')
    print('errors',errs)
