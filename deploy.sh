#!/usr/bin/env bash
# Put this version live on the mic Pi. Run it on the mic Pi. No sudo needed.
#   ./deploy.sh          test, then go live (rolls back by itself if the app doesn't start)
#   ./deploy.sh --undo   go back to the version that was live before
set -euo pipefail; cd "$(dirname "$0")"
LIVE="${LIVE:-$HOME/our-birds}"; PORT="${PORT:-8095}"; PREV="$LIVE/data/previous-version"
[ -f "$LIVE/app.py" ] && [ -f "$LIVE/data/config.json" ] || { echo "The app isn't installed in $LIVE."; exit 1; }
PARTS="app.py drawing.py static helpers"
restart() {   # the system starts it again by itself within about 5 seconds
  pkill -u "$(id -u)" -f "$LIVE/app.py$" || true; sleep 2
  for _ in $(seq 1 40); do curl -fsS -m 3 "http://localhost:$PORT/api/me" >/dev/null 2>&1 && return 0; sleep 1; done; return 1; }
put() { for p in $PARTS; do [ -e "$1/$p" ] || continue; rm -rf "$LIVE/.new-$p"; cp -rL "$1/$p" "$LIVE/.new-$p"; rm -rf "${LIVE:?}/$p"; mv "$LIVE/.new-$p" "$LIVE/$p"; done; }
if [ "${1:-}" = --undo ]; then
  [ -d "$PREV" ] || { echo "There's no earlier version to go back to."; exit 1; }
  put "$PREV"; restart && echo "Back on the previous version." || { echo "It didn't start. See: journalctl -u our-birds -n 30"; exit 1; }; exit 0
fi
bash test/run.sh
if ! diff -rq helpers "$LIVE/helpers" >/dev/null 2>&1; then
  echo; echo "The helpers folder has changed. Those files run as root, so this script can't install them."
  echo "Run  ./build.sh  and then, in your own terminal:  bash out/install-our-birds.sh"; exit 1
fi
rm -rf "$PREV"; mkdir -p "$PREV"; for p in $PARTS; do [ -e "$LIVE/$p" ] && cp -r "$LIVE/$p" "$PREV/"; done
T=$(mktemp -d); trap 'rm -rf "$T"' EXIT; cp app/app.py app/drawing.py "$T/"; cp -r static helpers "$T/"
put "$T"
if restart; then echo "Live. Reload the app to see it. To go back: ./deploy.sh --undo"
else echo "The new version didn't start, so the old one is going back."; put "$PREV"; restart && echo "Old version running again." || echo "Please check: journalctl -u our-birds -n 30"; exit 1; fi
