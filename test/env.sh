# Shared settings. Everything points inside .sim so tests can't touch the live station.
export ROOT="$(pwd)" SIM="$(pwd)/.sim" SIM_PORT=8195 SIM_STREAM=8765
for d in "${STATION:-}" "$HOME/BirdNET-Pi" "$HOME/AvianVisitors"; do [ -n "$d" ] && [ -f "$d/avian/scripts/build_masks.py" ] && { export STATION="$d"; break; }; done
[ -n "${STATION:-}" ] || { echo "Can't find the station's code. Run this on the mic Pi, or set STATION."; exit 1; }
export PY="$STATION/birdnet/bin/python3"; [ -x "$PY" ] || export PY="$(command -v python3)"
export PATH="$SIM/bin:$PATH" BIRDAPP_DATA="$SIM/data"
# The station's art scripts lock and mark the LIVE library unless told otherwise.
export AVIAN_GENERATION_LOCK="$SIM/art.lock" AVIAN_ART_REVISION_STATE="$SIM/art.revision"
