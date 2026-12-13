#!/usr/bin/env bash
# Standard screenshot set for visual review, written to screenshots/<name>.png.
set -eu
cd "$(dirname "$0")/.."
PY="conda run --no-capture-output -n aquarium python"
mkdir -p screenshots
shot() { name=$1; shift; $PY run.py --headless --seconds 6 "$@" --screenshot "screenshots/$name.png" 2>&1 | grep -v "^pygame-ce" || true; }

shot day        --hour 12
shot feeding    --hour 12 --actions "2:feed:880,300;2.5:feed:1000,300"
shot startle    --hour 12 --actions "5.6:tap:900,450"
shot dirty      --hour 12 --warmup 4320
shot cleaning   --hour 12 --warmup 4320 --actions "1:scrub:950,400;1.3:scrub:990,420;1.6:scrub:1030,440;3:siphon:900,655"
shot misted     --hour 12 --actions "1:mist:200,180;2:mist:300,200"
shot sunset     --hour 19.9
shot night      --hour 23
ls -1 screenshots/*.png
