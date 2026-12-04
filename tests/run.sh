#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
chmod +x bin/*
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s tests -v
