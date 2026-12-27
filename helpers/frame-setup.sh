#!/usr/bin/env bash
# Runs once on the frame Pi, started by the installer on the mic Pi.
set -euo pipefail
HERE=$(cd "$(dirname "$0")" && pwd)
die() { echo "    $*" >&2; exit 1; }
systemctl cat birdframe.service >/dev/null 2>&1 || die "This Pi has no birdframe service, so it doesn't look like the frame."
EXEC=$(systemctl cat birdframe.service | sed -n 's/^ExecStart=//p' | tail -1)
RUNAS=$(systemctl cat birdframe.service | sed -n 's/^User=//p' | tail -1); RUNAS=${RUNAS:-$USER}
read -r PY DISPLAY_PY _ <<<"$EXEC"
CONFIG=$(sed -n 's/.*--config \([^ ]*\).*/\1/p' <<<"$EXEC")
[ -x "$PY" ] && [ -f "$DISPLAY_PY" ] && [ -f "$CONFIG" ] || die "Couldn't work out the frame's file locations from: $EXEC"
STATE=$(sed -n 's/^ *state *= *"\(.*\)".*/\1/p' "$CONFIG" | head -1); STATE=${STATE:-$(dirname "$CONFIG")/state.json}
STATE=${STATE/#\~/$HOME}
printf '{"python":"%s","display":"%s","config":"%s","state":"%s","user":"%s"}\n' "$PY" "$DISPLAY_PY" "$CONFIG" "$STATE" "$RUNAS" > "$HERE/setup.json"
printf '%s ALL=(root) NOPASSWD: /usr/local/sbin/birdframe-control\n' "$USER" > "$HERE/sudoers"
echo "    The frame may ask for its sudo password now."
sudo install -o root -g root -m 0755 "$HERE/birdframe-control" /usr/local/sbin/birdframe-control
sudo install -o root -g root -m 0644 "$HERE/setup.json" /etc/birdframe-control.json
sudo visudo -cqf "$HERE/sudoers" || die "The permission file didn't check out; nothing more was changed."
sudo install -o root -g root -m 0440 "$HERE/sudoers" /etc/sudoers.d/030_bird-app
printf '#!/bin/sh\nexec sudo -n /usr/local/sbin/birdframe-control "$SSH_ORIGINAL_COMMAND"\n' > "$HERE/remote"
sudo install -o root -g root -m 0755 "$HERE/remote" /usr/local/bin/birdframe-remote
mkdir -p ~/.ssh; chmod 700 ~/.ssh; touch ~/.ssh/authorized_keys; chmod 600 ~/.ssh/authorized_keys
KEYS=$(grep -v 'bird-app-key$' ~/.ssh/authorized_keys || true)
{ [ -z "$KEYS" ] || printf '%s\n' "$KEYS"; printf 'command="/usr/local/bin/birdframe-remote",restrict %s\n' "$(cat "$HERE/key.pub")"; } > ~/.ssh/authorized_keys.new
chmod 600 ~/.ssh/authorized_keys.new; mv ~/.ssh/authorized_keys.new ~/.ssh/authorized_keys
echo "    Frame ready."
