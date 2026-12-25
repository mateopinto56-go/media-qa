#!/usr/bin/env bash
# Runs every test, eight per process and one process per core.
set -euo pipefail
cd "$(dirname "$0")/.."
chmod +x bin/*
export PYTHONDONTWRITEBYTECODE=1
python3 - <<'PY' |
import sys
import unittest


def ids(suite):
    for t in suite:
        if isinstance(t, unittest.TestSuite):
            yield from ids(t)
        else:
            yield t.id()


loader = unittest.TestLoader()
tests = list(ids(loader.discover("tests")))
if loader.errors or not tests:
    sys.exit("".join(loader.errors) or "no tests found")
# neighbours go to different processes: the slow ones sit together
groups = len(tests) // 8 + 1
print("\n".join(t for g in range(groups) for t in tests[g::groups]))
PY
  PYTHONPATH=tests xargs -n 8 -P "$(getconf _NPROCESSORS_ONLN)" \
  bash -c 'out=$(python3 -m unittest -v "$@" 2>&1) && s=0 || s=1; printf "%s\n" "$out"; exit "$s"' _
