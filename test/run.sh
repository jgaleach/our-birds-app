#!/usr/bin/env bash
# Run the tests against a throwaway copy of the station in .sim, on port 8195.
#   test/run.sh          the main checks      test/run.sh --all   adds the stress tests
#   test/run.sh --keep   leave the test copy running, to look at in a browser (password: crayons1)
set -euo pipefail; cd "$(dirname "$0")/.."
source test/env.sh; stop() { [ -n "${KEEP:-}" ] || bash test/sim.sh --stop; }; trap stop EXIT
[ "${1:-}" != --keep ] || KEEP=1
mkdir -p out; rm -f out/*.txt; bash test/sim.sh
"$PY" test/basics.py | tee out/basics.txt | { grep -v '^PASS' || true; }
if [ "${1:-}" = --all ]; then bash test/sim.sh >/dev/null; "$PY" test/stress.py | tee out/stress.txt | { grep -v '^PASS' || true; }; fi
P=$(cat out/basics.txt out/stress.txt 2>/dev/null | grep -c '^PASS' || true); F=$(cat out/basics.txt out/stress.txt 2>/dev/null | grep -c '^FAIL' || true)
grep -q '^DONE' out/basics.txt && { [ "${1:-}" != --all ] || grep -q '^DONE' out/stress.txt; } || { echo "The tests stopped early."; exit 1; }
echo "$P passed, $F failed"; [ "$F" = 0 ]
[ -z "${KEEP:-}" ] || { KEEP=1 bash test/sim.sh >/dev/null; echo "Test copy running at http://$(hostname).local:8195 (password: crayons1). Stop it with: bash test/sim.sh --stop"; }
