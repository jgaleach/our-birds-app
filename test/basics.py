import json,re,subprocess,time,urllib.request,hashlib,io,os,sys
from pathlib import Path
from PIL import Image
B='http://localhost:'+os.environ['SIM_PORT']; S=Path(os.environ['SIM']); R=S/'home/BirdNET-Pi'; A=R/'avian/assets/illustrations'
ck=''; n=0
def call(p,body=None,hdr=None,raw=False,cookie=True):
    h={'X-Our-Birds':'1'} if body is not None else {}
    if cookie and ck: h['Cookie']=ck
    h.update(hdr or {}); d=body if raw else (json.dumps(body).encode() if body is not None else None)
    q=urllib.request.Request(B+p,d,h)
    try: r=urllib.request.urlopen(q,timeout=200)
    except urllib.error.HTTPError as e: r=e
    b=r.read(); 
    try: j=json.loads(b)
    except Exception: j=b
    return r.status if hasattr(r,'status') else r.code,j,r.headers
def js_ok():
    import shutil
    return not shutil.which('node') or subprocess.run(['node','--check',R/'avian/frontend/apt.js']).returncode==0
def ok(c,m):
    global n; n+=1; print(('PASS ' if c else 'FAIL ')+m)
sha=lambda p:hashlib.sha256(Path(p).read_bytes()).hexdigest()
px=lambda p:Image.open(p).convert('RGBA').tobytes()
# access
for p in ('/api/birds','/stream','/api/mic','/clip/1','/art/turdus-merula.png','/api/frame'): ok(call(p)[0]==401,'needs sign-in: '+p)
ok(call('/api/login',{'password':'nope'})[0]==401,'wrong password refused')
c,_,h=call('/api/login',{'password':'crayons1'}); ck=h['Set-Cookie'].split(';')[0]; ok(c==200 and 'HttpOnly' in h['Set-Cookie'] and 'Max-Age=31536000' in h['Set-Cookie'],'sign-in kept for a year')
ok(call('/api/birds')[0]==200,'signed in')
ok(call('/api/power',{'pi':'mic','action':'reboot'},{'X-Our-Birds':'0'})[0]==403,'other web pages cannot press buttons')
ok(call('/api/birds',hdr={'Host':'evil.example.com'})[0]==403,'foreign host name refused')
ok(call('/api/birds',hdr={'X-Forwarded-For':'8.8.8.8'})[0]==403,'proxied request refused')
for p in ('/../app.py','/%2e%2e/data/auth.json','/drawing/..%2f/20260101-000000.png','/art/..%2f..%2fx.png'): ok(call(p)[0] in(404,400),'path trick refused '+p)
# mic
c,j,_=call('/api/mic'); ok(j['gain']==20 and j['auto_gain'] and j['confidence']==.7,'reads mic settings'); ok('secret' not in json.dumps(j),'no secrets returned')
c,j,_=call('/api/mic',{'confidence':.65,'overlap':1.5,'range':.05,'gain':32}); t=(S/'etc/birdnet.conf').read_text()
ok(c==200 and 'CONFIDENCE=0.65\n' in t and 'OVERLAP=1.5\n' in t and 'SF_THRESH=0.05\n' in t and 'CADDY_PWD="secret-not-for-app"' in t and t.startswith('# station'),'mic settings written, rest untouched')
ok(j['gain']==32 and json.loads((S/'data/mic.json').read_text())=={'gain':32,'auto_gain':True},'gain saved for restarts')
ok('restart birdnet_analysis.service' in (S/'systemctl.log').read_text(),'naming restarted')
ok(call('/api/mic',{'confidence':5})[0]==400,'silly value refused'); ok(call('/api/mic',{'confidence':'0.5; rm'})[0]==400,'text refused')
p=subprocess.run([sys.executable,S/'bin/birdapp-root','conf','CADDY_PWD=1'],capture_output=True); ok(p.returncode==2,'root helper refuses other settings')
c,j,_=call('/api/level'); ok(-22<j['level']['peak']<-10,f"level {j['level']}")
# frame
c,j,_=call('/api/frame',{'hours':3,'interval':30,'quiet_start':22,'quiet_end':6}); t=(S/'home/.birdframe/config.toml').read_text()
ok(c==200 and j['hours']==3 and j['interval']==30 and j['quiet_start']==22,'frame settings round trip')
ok('hours = 3\n' in t and 'shoot_subtitle = "Heard In 3 Hours"' in t and 'rotate = 90          # flip' in t and t.startswith('# birdframe-mode: local\nbase_url'),'frame file edited cleanly')
d=(S/'dropin/zz-bird-app.conf').read_text(); ok(all(x in d for x in('OnBootSec=2min','OnActiveSec=2min','OnUnitActiveSec=30min')),'timer keeps its start-up triggers')
ok(call('/api/frame',{'hours':5})[0]==502 and call('/api/frame',{'interval':1})[0]==502,'frame refuses odd values')
for x in ('set hours=1;reboot','bash','status; id','set subtitle="x"'): 
    o=json.loads(subprocess.run([sys.executable,S/'bin/birdframe-control',x],capture_output=True,text=True).stdout); ok(not o['ok'],'frame key refuses: '+x)
c,j,_=call('/api/frame/refresh',{}); ok(j['refreshing'],'redraw starts'); ok('--force --wait-lock' in (S/'systemd-run.log').read_text(),'uses force')
time.sleep(8); c,j,_=call('/api/frame?fresh=1'); ok(not j['refreshing'] and j['last_refresh']>time.time()-20,'redraw completes')
(S/'frame-off').touch(); c,j,_=call('/api/frame?fresh=1'); ok(c==503 and 'plugged in' in j['error'],'frame off: '+str(j)); (S/'frame-off').unlink()
# sound
r=urllib.request.urlopen(urllib.request.Request(B+'/stream',headers={'Cookie':ck}),timeout=10); ok(len(r.read(20000))==20000 and r.headers['Content-Type']=='audio/mpeg','live sound flows'); r.close()
c,j,_=call('/api/birds'); b=j['birds'][0]; ok(j['total']==39 and b['clips'],f"{j['total']} detections"); cid=b['clips'][0]['id']
c,d,h=call(f'/clip/{cid}',hdr={'Range':'bytes=0-1'}); ok(c==206 and h['Content-Range'].startswith('bytes 0-1/') and len(d)==2,'clip ranges (iPhone)')
# drawing
slug='parus-major'; before=[px(A/f'{slug}.png'),px(A/f'{slug}-2.png')]; masks0=json.loads((R/'avian/frontend/masks.json').read_text()); dims0=(R/'avian/frontend/dims.json').read_text()
photo=open('test/photo.jpg','rb').read()
def up(crop=(.17,.50,.60,.95)):
    c,j,_=call('/api/photo',photo,raw=True); k=j['photo']; c,v,_=call('/api/preview',{'photo':k,'crop':list(crop),'strength':50}); return k,c,v
k,c,v=up(); ok(c==200 and v['image'].startswith('data:image/png'),'preview'); ok(px(A/f'{slug}.png')==before[0],'preview changes nothing live')
c,j,_=call('/api/use',{'photo':k,'slug':slug,'date':'2026-12-26'}); ok(c==200 and j['current'] and j['original'],'drawing installed '+str(j)[:120])
live=px(A/f'{slug}.png'); ok(live!=before[0] and live==px(A/f'{slug}-2.png')==px(S/f"data/drawings/{slug}/{j['current']}.png"),'both poses use it')
ok([px(S/f'data/originals/{s}.png') for s in(slug,slug+'-2')]==before,'library originals kept')
js=(R/'avian/frontend/apt.js').read_text(); ok("TABLE_VERSION = 'r16'" in js and f"'{slug}': 'drawing-" in js and "'turdus-merula': 'crayon-1'" in js,'page versions bumped'); ok(js_ok(),'apt.js still valid')
masks=json.loads((R/'avian/frontend/masks.json').read_text()); ok(masks[slug]!=masks0[slug] and {k:v for k,v in masks.items() if not k.startswith(slug)}=={k:v for k,v in masks0.items() if not k.startswith(slug)},'only this bird’s shape changed')
time.sleep(1.1); k,c,v=up((.17,.10,.44,.41)); c,j2,_=call('/api/use',{'photo':k,'slug':slug}); ok(len(j2['items'])==2,'second drawing'); ok([px(S/f'data/originals/{s}.png') for s in(slug,slug+'-2')]==before,'originals not overwritten by second')
c,j,_=call('/api/switch',{'slug':slug,'to':'original'}); ok([px(A/f'{s}.png') for s in(slug,slug+'-2')]==before and j['current'] is None,'REVERT is pixel-identical'); ok((R/'avian/frontend/dims.json').read_text()==dims0 and json.loads((R/'avian/frontend/masks.json').read_text())==masks0,'shapes back to original')
c,j,_=call('/api/switch',{'slug':slug,'to':j2['items'][1]['id']}); ok(c==200 and px(A/f'{slug}.png')==live,'first drawing chosen again')
c,j,_=call('/api/switch',{'slug':'cyanistes-caeruleus','to':'original'}); ok(c==200 and sha(S/'data/originals/cyanistes-caeruleus.png')==sha(S/'home/first-backup/cyanistes-caeruleus.png'),'adopted drawing can revert')
ok(call('/api/switch',{'slug':'erithacus-rubecula','to':'original'})[0]==404,'robin without backup says so')
# clearer on the frame
did=j2['items'][1]['id']; kept=S/f'data/drawings/{slug}/{did}.png'; k0=sha(kept); lk={'slug':slug,'id':did,'contrast':60,'lines':30,'colour':30}
c,v,_=call('/api/look/preview',lk); ok(c==200 and all(v[x].startswith('data:image/png') for x in('frame','screen')) and px(A/f'{slug}.png')==live,'look preview changes nothing live')
import base64; ok(len(Image.open(io.BytesIO(base64.b64decode(v['frame'].split(',')[1]))).convert('RGB').getcolors())<=6,'frame preview uses only the six inks')
c,j,_=call('/api/look',lk); new=px(A/f'{slug}.png'); it=[i for i in j['items'] if i['id']==did][0]
dark=lambda p:-sum(x*n for x,n in enumerate(Image.alpha_composite(Image.new('RGBA',Image.open(p).size,'white'),Image.open(p).convert('RGBA')).convert('L').histogram()))
ok(c==200 and it['look']=={'contrast':60,'lines':30,'colour':30} and new!=live and new==px(A/f'{slug}-2.png') and dark(A/f'{slug}.png')>dark(kept),'look makes both poses darker'); ok(sha(kept)==k0 and not (S/'data/adjusted.png').exists(),'kept drawing untouched by look')
ok(js_ok() and px(A/'cyanistes-caeruleus.png')==px(S/'data/originals/cyanistes-caeruleus.png'),'look leaves other birds alone')
c,d,h=call(f'/drawing/{slug}/{did}.png?look=60-30-30'); ok(c==200 and d[:4]==b'\x89PNG' and d!=kept.read_bytes(),'gallery shows the look'); ok(call(f'/drawing/{slug}/{did}.png?look=999-0-0')[0]==400,'silly look in address refused')
for bad in ({'contrast':101},{'lines':-1},{'colour':'50'},{'contrast':None},{'contrast':True},{'contrast':float('nan')}): ok(call('/api/look',{**lk,**bad})[0]==400,f'bad look refused {bad}')
ok(call('/api/look',{**lk,'id':'../../auth'})[0]==404 and call('/api/look/preview',{**lk,'id':['x']})[0]==404 and call('/api/look',{**lk,'slug':'pica-pica'})[0]==404,'look needs a real drawing')
ok(call('/api/look',{**lk,'id':j2['items'][0]['id']})[0]==409,'look refused for a drawing not in use'); ok(px(A/f'{slug}.png')==new,'refused looks change nothing')
call('/api/switch',{'slug':slug,'to':'original'}); ok([px(A/f'{s}.png') for s in(slug,slug+'-2')]==before,'library picture still exact after a look'); call('/api/switch',{'slug':slug,'to':did}); ok(px(A/f'{slug}.png')==new,'look comes back with its drawing')
c,j,_=call('/api/look',{**lk,'contrast':0,'lines':0,'colour':0}); ok(c==200 and px(A/f'{slug}.png')==live and 'look' not in [i for i in j['items'] if i['id']==did][0],'all sliders off is pixel-identical')
# failure
bm=R/'avian/scripts/build_masks.py'; src=bm.read_text(); a0=[px(A/f'fringilla-coelebs{x}.png') for x in('','-2')]; js0=(R/'avian/frontend/apt.js').read_text()
bm.write_text(re.sub(r'(def main\(.*\n)', r'\1    raise SystemExit("disk full")\n', src, count=1)); k,c,v=up(); c,j,_=call('/api/use',{'photo':k,'slug':'fringilla-coelebs'}); bm.write_text(src)
ok(c==500 and 'old one was kept' in j['error'] and [px(A/f'fringilla-coelebs{x}.png') for x in('','-2')]==a0 and (R/'avian/frontend/apt.js').read_text()==js0,'failed install rolls back')
c,j,_=call('/api/library'); f=[b for b in j['birds'] if b['slug']=='fringilla-coelebs'][0]; ok(not f['current'],'gallery unaffected by failure')
ok(call('/api/photo',b'not a photo',raw=True)[0]==422,'junk file refused')
k,c,v=up((.5,.6,.9,.9)); print('blank paper ->',c,str(v)[:90])
call('/api/logout',{'everyone':True}); ok(call('/api/birds')[0]==401,'sign out everywhere')
codes=[call('/api/login',{'password':'x'})[0] for _ in range(9)]; ok(codes[-1]==429,'guessing is slowed')
print('DONE')
