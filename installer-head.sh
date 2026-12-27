#!/usr/bin/env bash
# Our Birds: installer for the mic Pi. Also sets up the frame Pi over SSH.
#
#   bash install-our-birds.sh                 install or update
#   bash install-our-birds.sh --frame         set up the frame again
#   bash install-our-birds.sh --new-password  change the app password
#   bash install-our-birds.sh --remove        take the app off (drawings are kept)
set -euo pipefail
APP="$HOME/our-birds"; DATA="$APP/data"; PORT=8095
SELF=$(cd "$(dirname "$0")" && pwd)/$(basename "$0")
say() { printf '\n==> %s\n' "$*"; }
die() { printf '\nStopped: %s\n' "$*" >&2; exit 1; }
[ "$(id -u)" -ne 0 ] || die "run this as your normal user, without sudo."
MODE=${1:-install}

ask_password() {
  local a b
  while :; do
    read -rsp "    Choose a password for the app (6 or more characters): " a; echo
    read -rsp "    Type it again: " b; echo
    [ "$a" = "$b" ] || { echo "    Those didn't match."; continue; }
    [ ${#a} -ge 6 ] || { echo "    That's too short."; continue; }
    printf '%s\n' "$a" | "$PY" "$APP/app.py" set-password; break
  done
}
find_station() {
  REPO=""
  for d in "$HOME/BirdNET-Pi" "$HOME/AvianVisitors"; do [ -f "$d/avian/scripts/build_masks.py" ] && { REPO=$d; break; }; done
  [ -n "$REPO" ] || die "couldn't find the bird station in $HOME. Is this the mic Pi?"
  PY="$REPO/birdnet/bin/python3"; [ -x "$PY" ] || PY=$(command -v python3)
  "$PY" -c 'import numpy, scipy.ndimage, PIL' 2>/dev/null || die "the station's Python is missing numpy, scipy or Pillow ($PY)."
}
setup_frame() {
  say "Connecting to the frame Pi"
  local host user=$USER ip t
  read -rp "    Frame's name or IP address [birdpic.local]: " host; host=${host:-birdpic.local}
  read -rp "    Your user name on it [$USER]: " user; user=${user:-$USER}
  [[ "$host" =~ ^[A-Za-z0-9.-]+$ && "$user" =~ ^[a-z_][a-z0-9_-]*$ ]] || die "that name isn't valid."
  [ -f "$DATA/frame_key" ] || ssh-keygen -q -t ed25519 -N '' -C bird-app-key -f "$DATA/frame_key"
  t=$(mktemp -d); mkdir "$t/our-birds-setup"
  cp "$APP/helpers/birdframe-control" "$APP/helpers/frame-setup.sh" "$t/our-birds-setup/"; cp "$DATA/frame_key.pub" "$t/our-birds-setup/key.pub"
  local port=${FRAME_SSH_PORT:-22}
  local o=(-p "$port" -o ControlMaster=auto -o ControlPersist=60 -o "ControlPath=$t/c" -o HostKeyAlias=birdframe -o StrictHostKeyChecking=accept-new -o "UserKnownHostsFile=$DATA/known_hosts" -o ConnectTimeout=10)
  echo "    If asked, type your password for the frame Pi. This is the only time it's needed."
  if ! tar -C "$t" -cf - our-birds-setup | ssh "${o[@]}" "$user@$host" 'rm -rf ~/our-birds-setup && tar -C ~ -xf -'; then
    rm -rf "$t"; echo "    Couldn't reach the frame. Everything else still works."; echo "    Try again later with: bash $SELF --frame"; return 0
  fi
  if ! ssh -t "${o[@]}" "$user@$host" 'bash ~/our-birds-setup/frame-setup.sh; r=$?; rm -rf ~/our-birds-setup; exit $r'; then
    ssh "${o[@]}" -O exit "$user@$host" 2>/dev/null || true; rm -rf "$t"; echo "    The frame wasn't set up. Try again with: bash $SELF --frame"; return 0
  fi
  ssh "${o[@]}" -O exit "$user@$host" 2>/dev/null || true; rm -rf "$t"
  ip=$(getent ahostsv4 "$host" | awk 'NR==1{print $1}' || true)
  "$PY" - "$DATA/config.json" "$user" "$host" "$ip" "$port" <<'P'
import json, sys
p, user, host, ip, port = sys.argv[1:]
c = json.load(open(p))
c["frame"] = {"user": user, "hosts": list(dict.fromkeys(h for h in (host, ip) if h))}
if port != "22":
    c["ssh"] = ["ssh", "-p", port]
json.dump(c, open(p, "w"), indent=1)
P
  BIRDAPP_DATA="$DATA" "$PY" "$APP/app.py" frame-status || echo "    Try again with: bash $SELF --frame"
}

if [ "$MODE" = --remove ]; then
  say "Removing the app"
  sudo systemctl disable --now our-birds.service 2>/dev/null || true
  sudo rm -f /etc/systemd/system/our-birds.service /etc/sudoers.d/030_bird-app /usr/local/sbin/birdapp-root; sudo systemctl daemon-reload
  echo "    Done. Drawings and library originals are still in $DATA."
  echo "    To remove the frame's part, run this on the frame Pi:"
  echo "    sudo rm -f /etc/sudoers.d/030_bird-app /usr/local/sbin/birdframe-control /usr/local/bin/birdframe-remote /etc/birdframe-control.json /etc/systemd/system/birdframe.timer.d/zz-bird-app.conf && sed -i '/bird-app-key\$/d' ~/.ssh/authorized_keys && sudo systemctl daemon-reload && sudo systemctl restart birdframe.timer"
  exit 0
fi
find_station
if [ "$MODE" = --frame ]; then [ -f "$APP/app.py" ] || die "install the app first."; setup_frame; sudo systemctl restart our-birds; exit 0; fi
if [ "$MODE" = --new-password ]; then ask_password; echo "    Password changed. Every device needs to sign in again."; exit 0; fi
[ "$MODE" = install ] || die "unknown option $MODE"

say "Installing Our Birds (station found at $REPO)"
[ -w "$REPO/avian/frontend/apt.js" ] && [ -w "$REPO/avian/assets/illustrations" ] || die "your user can't change the bird pictures in $REPO."
if ! systemctl is-active --quiet our-birds 2>/dev/null && ss -ltnH 2>/dev/null | grep -q ":$PORT "; then die "something else is already using port $PORT."; fi
T=$(mktemp -d); trap 'rm -rf "$T"' EXIT
sed '1,/^__FILES__$/d' "$SELF" | base64 -d | tar -xzf - -C "$T"
mkdir -p "$APP" "$DATA"; chmod 700 "$DATA"
rm -rf "$APP/static" "$APP/helpers"; cp -r "$T"/* "$APP"/
[ -f "$DATA/config.json" ] || printf '{"repo":"%s","card":"Device","port":%s,"frame":{"user":"%s","hosts":["birdpic.local"]}}\n' "$REPO" "$PORT" "$USER" > "$DATA/config.json"

say "Allowing the app to change its few settings (sudo may ask for this Pi's password)"
printf '%s ALL=(root) NOPASSWD: /usr/local/sbin/birdapp-root\n' "$USER" > "$T/sudoers"
sudo visudo -cqf "$T/sudoers" || die "the permission file didn't check out."
sudo install -o root -g root -m 0755 "$APP/helpers/birdapp-root" /usr/local/sbin/birdapp-root
sudo install -o root -g root -m 0440 "$T/sudoers" /etc/sudoers.d/030_bird-app

say "Password"
if [ -f "$DATA/auth.json" ]; then echo "    Keeping the existing one."; else ask_password; fi

say "Microphone volume"
if [ ! -f "$DATA/mic.json" ]; then
  CRON=$(crontab -l 2>/dev/null || true)
  LINE=$(grep '^@reboot' <<<"$CRON" | grep 'Auto Gain Control' | head -1 || true)
  G=$(sed -n "s/.*Mic Capture Volume' *\([0-9]*\).*/\1/p" <<<"$LINE")
  [ -n "$G" ] || G=$(amixer -c Device cget name='Mic Capture Volume' 2>/dev/null | sed -n 's/.*: values=\([0-9]*\).*/\1/p' || true)
  if [ -n "$LINE" ]; then A=$(grep -q "Auto Gain Control' on" <<<"$LINE" && echo true || echo false)
  else A=$(amixer -c Device cget name='Auto Gain Control' 2>/dev/null | grep -q 'values=on' && echo true || echo false); fi
  if [ -n "$G" ]; then
    printf '{"gain": %s, "auto_gain": %s}\n' "$G" "$A" > "$DATA/mic.json"; echo "    Volume $G, automatic volume $A. The app now sets these after each restart."
    if [ -n "$LINE" ]; then
      printf '%s\n' "$CRON" > "$DATA/crontab-before.txt"
      { grep -vxF -- "$LINE" <<<"$CRON" || true; } | crontab -
      echo "    Took the old start-up line out of crontab, so it can't undo changes made in the app."
    fi
  else echo "    Sound adapter not found just now, so its settings were left alone."; fi
fi

GROUPS_LINE=""
if [ -e /run/lock/avian-generation.lock ]; then GROUPS_LINE="SupplementaryGroups=$(stat -c %G /run/lock/avian-generation.lock)"; fi
cat > "$T/unit" <<U
[Unit]
Description=Our Birds home app
After=network-online.target sound.target
Wants=network-online.target

[Service]
User=$USER
$GROUPS_LINE
WorkingDirectory=$APP
ExecStart=$PY $APP/app.py
Environment=PYTHONUNBUFFERED=1
Restart=always
RestartSec=5
Nice=5
UMask=0027

[Install]
WantedBy=multi-user.target
U
sudo install -o root -g root -m 0644 "$T/unit" /etc/systemd/system/our-birds.service
sudo systemctl daemon-reload; sudo systemctl enable -q our-birds; sudo systemctl restart our-birds

setup_frame
sudo systemctl restart our-birds
say "Checking"
OK=""; for _ in $(seq 1 20); do curl -fsS -m 3 "http://localhost:$PORT/api/me" >/dev/null 2>&1 && { OK=1; break; }; sleep 1; done
[ -n "$OK" ] || die "the app didn't start. See why with: journalctl -u our-birds -n 30"
IP=$(hostname -I | awk '{print $1}')
printf '\nReady. On any device on your Wi-Fi, open:\n\n    http://%s.local:%s\n    http://%s:%s   (if the first one does not work)\n\n' "$(hostname)" "$PORT" "$IP" "$PORT"
exit 0
__FILES__
