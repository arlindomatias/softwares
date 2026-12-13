#!/usr/bin/env bash
# Every check of the project; agents run this before reporting. Exit code 0 = all passed.
set -u
cd "$(dirname "$0")/.."
PY="conda run --no-capture-output -n aquarium python"
fail=0

echo "== Syntax"
$PY -m compileall -q src tests > /dev/null || { echo "ERR syntax"; fail=1; }

echo "== Unit tests"
$PY -m pytest -q tests || fail=1

echo "== Headless run (strict, 8 s simulated, scripted interaction)"
out=$($PY run.py --headless --strict --seconds 8 --report --warmup 120 \
  --actions "1:feed:900,300;2:tap:700,450;3:scrub:1000,420;4:siphon:900,650;5:mist:200,150;6:lights:0;7:lights:1" \
  --screenshot screenshots/check.png 2>&1)
status=$?
echo "$out" | grep -v "^pygame-ce" | tail -12
if [ $status -ne 0 ]; then echo "ERR headless run crashed"; fail=1; fi
if echo "$out" | grep -q "OVER BUDGET"; then echo "warn: a module is over its frame budget"; fi

if [ "$fail" -eq 0 ]; then echo "ALL CHECKS PASSED"; else echo "CHECKS FAILED"; fi
exit "$fail"
