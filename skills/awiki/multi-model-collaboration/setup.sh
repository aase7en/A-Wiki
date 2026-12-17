#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$(realpath "$0")")/../../.."
python3 -c 'import sys; assert sys.version_info[:2] == (3,12)'
venv=.tmp/cloud-tools
python3 -m venv "$venv"
"$venv/bin/python" -m pip install --disable-pip-version-check pytest==8.4.2 PyYAML==6.0.3
"$venv/bin/python" -B scripts/swarm/cloud_collaboration.py doctor --offline
