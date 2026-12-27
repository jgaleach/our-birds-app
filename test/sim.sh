#!/usr/bin/env bash
# Build and start a throwaway station in .sim (run through test/run.sh)
set -e; cd "$(dirname "$0")/.."; source test/env.sh; S=$SIM
quit() { for n in app ice; do [ -f $S/$n.pid ] && kill $(cat $S/$n.pid) 2>/dev/null || true; done; }
quit; [ "${1:-}" != --stop ] || exit 0
sleep .5; rm -rf "${S:?}"; mkdir -p $S/bin $S/home/{.birdframe,BirdSongs/StreamData} $S/etc $S/data
R=$S/home/BirdNET-Pi; A=$R/avian/assets/illustrations; L=$STATION/avian/assets/illustrations
mkdir -p $R/avian/assets $R/model $R/scripts $R/frame $A; cp -r $STATION/avian/{scripts,frontend} $R/avian/
cp -r $STATION/model/l18n $R/model/ 2>/dev/null || true; cp $STATION/frame/display.py $R/frame/
MINE="cyanistes-caeruleus turdus-merula erithacus-rubecula parus-major troglodytes-troglodytes prunella-modularis fringilla-coelebs pica-pica"
for f in $(ls $L | grep '\.png$' | grep -v -- '-2.png$' | awk 'NR%11==5' | head -30); do cp $L/$f $A/; [ ! -f $L/${f%.png}-2.png ] || cp $L/${f%.png}-2.png $A/; done
SRC=($(cd $A; ls *.png | grep -v -- '-2.png$')); i=0
for s in $MINE; do f=${SRC[$((i+3))]}; i=$((i+1)); cp $A/$f $A/$s.tmp; cp $A/${f%.png}-2.png $A/$s-2.tmp 2>/dev/null || cp $A/$f $A/$s-2.tmp; done
for f in $A/*.tmp; do mv $f ${f%.tmp}.png; done
mkdir -p $S/home/first-backup $S/home/second-backup
cp $A/cyanistes-caeruleus*.png $S/home/first-backup/; cp $A/turdus-merula*.png $S/home/second-backup/     # robin's backup deliberately missing
( umask 077; "$PY" -c "import secrets;print(secrets.token_hex(32))" > $AVIAN_ART_REVISION_STATE; : > $AVIAN_GENERATION_LOCK )
"$PY" - <<'X'
import os,re,sys
sys.path.insert(0,'app'); import drawing as d
A=os.environ['SIM']+'/home/BirdNET-Pi/avian/'
for s in ('cyanistes-caeruleus','turdus-merula','erithacus-rubecula'):
    c=d.png_bytes(d.cut_out(d.open_photo(open(f'test/samples/{s}.jpg','rb').read()),(0,0,1,1)))
    for x in ('','-2'): open(f'{A}assets/illustrations/{s}{x}.png','wb').write(c)
p=A+'frontend/apt.js'; t=open(p).read()
t=re.sub(r"var TABLE_VERSION = '[^']*';","var TABLE_VERSION = 'r15';",t,count=1)
t=re.sub(r"var ART_REVISIONS = \{.*?\n?\s*\};","var ART_REVISIONS = {\n    'aphelocoma-woodhouseii': 'anatomy-1',\n    'cyanistes-caeruleus': 'crayon-1',\n    'turdus-merula': 'crayon-1',\n    'erithacus-rubecula': 'crayon-1'\n  };",t,count=1,flags=re.S)
open(p,'w').write(t)
X
"$PY" $R/avian/scripts/build_masks.py >/dev/null
cat > $S/etc/birdnet.conf <<X
# station
LATITUDE=51.48
CADDY_PWD="secret-not-for-app"
RECS_DIR=$S/home/BirdSongs
EXTRACTED=$S/home/BirdSongs/Extracted
CONFIDENCE=0.7
SENSITIVITY=1.25
OVERLAP=0.0
SF_THRESH=0.03
X
cat > $S/home/.birdframe/config.toml <<'X'
# birdframe-mode: local
base_url = "http://birdnet.local"
hours = 1
shoot = true
shoot_title = "Avian Visitors"
shoot_subtitle = "Heard This Hour"
rotate = 90          # flip to 270 if the frame hangs the other way up
opening = 0.98     # picture area
X
echo '{"signature":"x","last_refresh":'$(( $(date +%s) - 1500 ))'}' > $S/home/.birdframe/state.json
"$PY" - <<'X'
import sqlite3,datetime,random,numpy as np,wave,subprocess,os,shutil
S=os.environ['SIM']+'/home'; random.seed(4)
con=sqlite3.connect(S+'/BirdNET-Pi/scripts/birds.db')
con.execute('CREATE TABLE detections (Date,Time,Sci_Name,Com_Name,Confidence,Lat,Lon,Cutoff,Week,Sens,Overlap,File_Name)')
sp=[('Erithacus rubecula','European Robin',14),('Cyanistes caeruleus','Eurasian Blue Tit',9),('Turdus merula','Eurasian Blackbird',6),('Parus major','Great Tit',4),('Troglodytes troglodytes','Eurasian Wren',2),('Pica pica','Eurasian Magpie',1),('Prunella modularis','Dunnock',3)]
subprocess.run(['ffmpeg','-loglevel','error','-y','-f','lavfi','-i','sine=3000:d=3','-b:a','96k',S+'/../c.mp3'],check=True)
t=datetime.date.today()
for d in range(6):
    day=(t-datetime.timedelta(d)).isoformat()
    for sci,com,n in sp:
        for _ in range(max(0,n-d)):
            tm=f'{random.randint(7,14):02}:{random.randint(0,59):02}:{random.randint(0,59):02}'; safe=com.replace("'",'').replace(' ','_')
            f=f'{safe}-81-{day}-birdnet-{tm}.mp3'; p=f'{S}/BirdSongs/Extracted/By_Date/{day}/{safe}'; os.makedirs(p,exist_ok=True)
            if d<3: shutil.copyfile(S+'/../c.mp3',f'{p}/{f}')
            con.execute('INSERT INTO detections VALUES(?,?,?,?,?,51.48,0,.7,1,1.25,0,?)',(day,tm,sci,com,round(random.uniform(.7,.98),4),f))
con.commit()
x=(np.random.default_rng(1).normal(0,.03,48000*8)*32767).astype('<i2')
w=wave.open(S+'/BirdSongs/StreamData/now.wav','wb');w.setparams((1,2,48000,0,'NONE',''));w.writeframes(x.tobytes());w.close()
X
echo "on 20" > $S/mixer
cat > $S/bin/amixer <<'X'
#!/usr/bin/env python3
import sys,os
a=sys.argv[1:]; f=os.environ['SIM']+'/mixer'; agc,vol=open(f).read().split()
name=[x for x in a if x.startswith('name=')][0][5:]
if 'cset' in a:
    v=a[-1]; agc,vol=(v,vol) if 'Auto' in name else (agc,v); open(f,'w').write(f'{agc} {vol}')
print("numid=9,iface=MIXER\n  ; type=BOOLEAN,values=1\n  : values="+agc if 'Auto' in name else f"numid=8\n  ; type=INTEGER,access=rw---R--,values=1,min=0,max=35,step=0\n  : values={vol}\n")
X
cat > $S/bin/systemctl <<'X'
#!/usr/bin/env python3
import sys,os,time,glob,re
S=os.environ['SIM']; a=sys.argv[1:]; open(S+'/systemctl.log','a').write(' '.join(a)+'\n')
if a[0]=='is-active':
    u=a[1]
    if 'birdframe-force' in u: print('active' if os.path.exists(S+'/drawing') else 'inactive')
    elif u=='birdframe.service': print('inactive')
    else: print('active')
elif a[0]=='show':
    m=15
    for f in glob.glob(S+'/dropin/*'): m=re.findall(r'OnUnitActiveSec=(\d+)',open(f).read())[-1]
    print("TimersMonotonic={ OnUnitActiveUSec=%s ; next_elapse=1h }\nTimersMonotonic={ OnBootUSec=2min ; next_elapse=2min }"%{'60':'1h','120':'2h'}.get(str(m),f'{m}min'))
elif a[0]=='list-timers': print('[{"next":%d,"left":1,"last":1,"unit":"birdframe.timer"}]'%((time.time()+500)*1e6))
X
cat > $S/bin/systemd-run <<'X'
#!/bin/bash
echo "$@" >> $SIM/systemd-run.log
[[ "$*" == *birdframe-force* ]] || exit 0
touch $SIM/drawing; (sleep 6; echo '{"signature":"y","last_refresh":'$(date +%s)'}' > $SIM/home/.birdframe/state.json; echo "panel updated" >> $SIM/force.log; rm $SIM/drawing) >/dev/null 2>&1 &
X
for c in alsactl vcgencmd; do printf '#!/bin/sh\necho throttled=0x0\n' > $S/bin/$c; done
sed "s#/etc/birdnet/birdnet.conf#$S/etc/birdnet.conf#" helpers/birdapp-root > $S/bin/birdapp-root
sed "s#/etc/birdframe-control.json#$S/etc/frame.json#" helpers/birdframe-control > $S/bin/birdframe-control
cat > $S/etc/frame.json <<X
{"config":"$S/home/.birdframe/config.toml","state":"$S/home/.birdframe/state.json","python":"$PY","display":"$R/frame/display.py","user":"$(id -un)","dropin":"$S/dropin","log":"$S/force.log"}
X
cat > $S/bin/ssh <<'X'
#!/bin/bash
[ -e $SIM/frame-off ] && { echo "No route to host" >&2; exit 255; }
exec /usr/bin/env python3 $SIM/bin/birdframe-control "${@: -1}"
X
chmod +x $S/bin/*
cat > $S/data/config.json <<X
{"repo":"$R","birdnet_conf":"$S/etc/birdnet.conf","card":"Device","port":$SIM_PORT,"stream_port":$SIM_STREAM,"root_helper":["$PY","$S/bin/birdapp-root"],"ssh":["$S/bin/ssh"],"frame":{"user":"birds","hosts":["birdpic.local"]}}
X
cat > $S/ice.py <<'X'
import http.server,time,os
d=open(os.environ['SIM']+'/c.mp3','rb').read()
class H(http.server.BaseHTTPRequestHandler):
    def do_GET(s):
        s.send_response(200);s.send_header('Content-Type','audio/mpeg');s.end_headers()
        try:
            while 1: s.wfile.write(d);s.wfile.flush();time.sleep(1.5)
        except OSError: pass
    def log_message(s,*a):pass
http.server.ThreadingHTTPServer(('127.0.0.1',int(os.environ['SIM_STREAM'])),H).serve_forever()
X
sed -i '1s/ -I$//' $S/bin/birdapp-root $S/bin/birdframe-control
echo 'crayons1' | "$PY" app/app.py set-password; "$PY" app/app.py adopt test/samples $S/home >/dev/null
"$PY" $S/ice.py >/dev/null 2>&1 & echo $! > $S/ice.pid
"$PY" app/app.py >$S/app.log 2>&1 & echo $! > $S/app.pid
for _ in $(seq 1 60); do curl -fsS localhost:$SIM_PORT/api/me >/dev/null 2>&1 && exit 0; sleep .5; done; echo "The app didn't start:"; tail $S/app.log; exit 1
