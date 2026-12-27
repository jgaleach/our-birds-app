#!/usr/bin/env bash
# Packs the source into one installer: out/install-our-birds.sh
set -euo pipefail; cd "$(dirname "$0")"; T=$(mktemp -d); trap 'rm -rf "$T"' EXIT; mkdir -p out
cp app/app.py app/drawing.py "$T/"; cp -r static helpers "$T/"; find "$T" -name __pycache__ -prune -exec rm -rf {} +
{ cat installer-head.sh; tar -C "$T" -czf - . | base64 -w 76; } > out/install-our-birds.sh
bash -n installer-head.sh; echo "Built out/install-our-birds.sh"
