import json,os,signal,subprocess,threading,time,io,urllib.request as u,sys
from pathlib import Path
from PIL import Image
import numpy as np
B='http://localhost:'+os.environ['SIM_PORT']; S=Path(os.environ['SIM']); R=S/'home/BirdNET-Pi'; A=R/'avian/assets/illustrations'; ck=''
def c(p,b=None,raw=False,h=None):
    h={'Cookie':ck,**(h or {})}
    if b is not None: h['X-Our-Birds']='1'
    q=u.Request(B+p,(b if raw else json.dumps(b).encode()) if b is not None else None,h)
    try: r=u.urlopen(q,timeout=200)
    except u.HTTPError as e: r=e
    d=r.read(); return r.status,(json.loads(d) if d[:1]==b'{' else d)
def js_ok():
    import shutil
    return not shutil.which('node') or subprocess.run(['node','--check',R/'avian/frontend/apt.js']).returncode==0
def ok(x,m): print(('PASS ' if x else 'FAIL ')+m,flush=True)
import re
r=u.urlopen(u.Request(B+'/api/login',b'{"password":"crayons1"}',{'X-Our-Birds':'1'})); ck=r.headers['Set-Cookie'].split(';')[0]
src=Image.open('test/photo.jpg').convert('RGB')
def enc(im,f='JPEG',**k): b=io.BytesIO(); im.save(b,f,**k); return b.getvalue()
def up(d,crop=(.17,.5,.6,.95),rot=0,s=50):
    a=c('/api/photo',d,True)
    if a[0]!=200: return a
    return (*c('/api/preview',{'photo':a[1]['photo'],'crop':list(crop),'rotate':rot,'strength':s}),a[1]['photo'])
# awkward photos
ex=Image.Exif(); ex[0x112]=6
ok(up(enc(src.rotate(90,expand=True),exif=ex))[0]==200,'sideways iPhone photo with orientation tag')
t=time.time(); x=up(enc(src.resize((4284,5712)))); ok(x[0]==200,f'24 MP photo ({time.time()-t:.1f}s here)')
ok(up(enc(src.convert('RGBA'),'PNG'))[0]==200,'PNG'); ok(up(enc(src.convert('L')))[0]==200,'black and white')
for rot,cr in ((90,(.05,.17,.5,.6)),(180,(.4,.05,.83,.5)),(270,(.5,.4,.95,.83))): ok(up(enc(src),cr,rot)[0]==200,f'turned {rot}')
ok(up(enc(Image.new('RGB',(900,900),(20,20,20))),(0,0,1,1))[0]==422,'black photo refused politely'); ok(up(enc(Image.fromarray(np.random.default_rng(0).integers(0,255,(900,900,3),'uint8'))),(0,0,1,1))[0] in(200,422),'static handled')
ok(up(enc(src),(0,0,1,1))[0]==200,'whole page selected'); ok(up(enc(src),(.5,.5,.5,.5))[0]==422,'empty box refused')
for bad in ([1,2],'x',[None]*4,[float(1e9)]*4): 
    k=c('/api/photo',enc(src),True)[1]['photo']; q=c('/api/preview',{'photo':k,'crop':bad}); ok(q[0] in(400,422),f'bad box {str(bad)[:20]} -> {q[0]}')
ok(c('/api/photo',enc(src)[:50000],True)[0] in (200,422),'cut-off upload handled')
# two people at once
ph=[up(enc(src),cr)[2] for cr in ((.17,.5,.6,.95),(.48,.09,.9,.53))]; out=[]
T=[threading.Thread(target=lambda k,s:out.append(c('/api/use',{'photo':k,'slug':s})[0]),args=a) for a in zip(ph,('parus-major','pica-pica'))]; [t.start() for t in T]
lat=[]
for _ in range(6): t=time.time(); c('/api/birds'); lat.append(time.time()-t)
[t.join() for t in T]; m=json.loads((S/'data/drawings.json').read_text()); js=(R/'avian/frontend/apt.js').read_text()
ok(out==[200,200] and {'parus-major','pica-pica'}<=set(m) and "'parus-major': 'drawing" in js and "'pica-pica': 'drawing" in js,'two drawings at the same moment'); ok(max(lat)<2,f'app stays quick meanwhile ({max(lat):.2f}s)')
k=up(enc(src))[2]; out=[]; T=[threading.Thread(target=lambda:out.append(c('/api/use',{'photo':k,'slug':'prunella-modularis'})[0])) for _ in range(2)]; [t.start() for t in T]; [t.join() for t in T]; n=len(json.loads((S/'data/drawings.json').read_text())['prunella-modularis']['items']); ok(n==1,f'double tap makes one drawing (got {n}, {out})')
# many listeners, one leaves
L=[u.urlopen(u.Request(B+'/stream',headers={'Cookie':ck}),timeout=10) for _ in range(4)]; ok(all(len(l.read(5000))==5000 for l in L),'four listeners'); [l.close() for l in L]; time.sleep(4)
n=len(os.listdir(f"/proc/{(S/'app.pid').read_text().strip()}/task")); ok(n<8,f'listeners cleaned up ({n} threads)')
# power loss at every moment of an install
slug='fringilla-coelebs'; orig=(Image.open(A/f'{slug}.png').tobytes()); bad=[]
def boot():
    q=subprocess.Popen([sys.executable,"app/app.py"],stdin=subprocess.DEVNULL,start_new_session=True,stdout=open(S/'app.log','a'),stderr=subprocess.STDOUT); (S/'app.pid').write_text(str(q.pid))
    for _ in range(150):
        try: u.urlopen(B+'/api/me'); return
        except OSError: time.sleep(.1)
for i,d in enumerate((.02,.05,.08,.12,.16,.2,.25,.3,.35,.4,.45,.5,.6,.7,.8,1.0)):
    k=up(enc(src))[2]; th=threading.Thread(target=lambda:[c('/api/use',{'photo':k,'slug':slug})]); 
    threading.excepthook=lambda a:None; th.start(); time.sleep(d)
    os.kill(int((S/'app.pid').read_text()),9); subprocess.run(['pkill','-9','-f',str(S)+'/.*build_masks']); th.join(); boot()
    lib=[b for b in c('/api/library')[1]['birds'] if b['slug']==slug][0]; live=Image.open(A/f'{slug}.png').tobytes(); o=S/f'data/originals/{slug}.png'
    jsok=js_ok(); mk=json.loads((R/'avian/frontend/masks.json').read_text()); recover=jsok and slug in mk and ((live==orig and not lib['current']) or (live!=orig and lib['current'] and lib['drawings']>0))
    if live!=orig: c('/api/switch',{'slug':slug,'to':'original'})
    if o.exists() and Image.open(o).tobytes()!=orig: recover=False
    if not recover: bad.append((d,live==orig,o.exists(),lib))
ok(not bad,f'power loss mid-install always recoverable {bad}')
ok(not list((S/'data').glob('undo*')) and not (S/'data/installing.json').exists(),'no leftovers')
c0=c('/api/library/'+slug)[1]
if c0['items']: c('/api/switch',{'slug':slug,'to':'original'})
ok(Image.open(A/f'{slug}.png').tobytes()==orig,'original back after all that'); ok(Image.open(S/f'data/originals/{slug}.png').tobytes()==orig,'kept original never overwritten')
# missing things
(S/'data/x').touch(); os.rename(S/'home/BirdSongs/StreamData/now.wav',S/'now.wav'); ok(c('/api/level')==(200,{'level':None}),'no recording file'); ok(c('/api/health')[0]==200,'health still loads'); os.rename(S/'now.wav',S/'home/BirdSongs/StreamData/now.wav')
os.rename(S/'bin/amixer',S/'amixer'); Path(S/'bin/amixer').write_text('#!/bin/sh\nexit 1\n'); os.chmod(S/'bin/amixer',0o755); q=c('/api/mic'); ok(q[0]==200 and 'plugged in' in q[1]['gain_error'],'sound adapter unplugged'); os.rename(S/'amixer',S/'bin/amixer')
os.kill(int((S/'ice.pid').read_text()),15); time.sleep(.5); ok(c('/stream')[0]==503,'live sound off')
print(''.join(l for l in open(S/'app.log') if 'Error' in l or 'Traceback' in l)[-800:])
print('DONE')
