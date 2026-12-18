#!/bin/bash
# Optional screenshot retake.
# Not part of the site build and not byte-reproducible (browser build, fonts
# and rendering differ by machine). Requires a headless Chrome/Chromium and
# Python Pillow. Usage:
#   CHROME=/path/to/chrome-headless-shell bash source/shots.sh [output-dir]
# Output defaults to docs/images/ and overwrites the screenshots there.
set -e
cd "$(dirname "$0")/.."
C="${CHROME:?set CHROME to a headless Chrome/Chromium binary}"
OUT="${1:-docs/images}"
mkdir -p "$OUT"
PAGE="file://$PWD/site/index.html"
shot(){ "$C" --headless=new --no-sandbox --disable-gpu --hide-scrollbars --force-prefers-reduced-motion --force-device-scale-factor=1 --window-size=$2 --virtual-time-budget=4000 --screenshot="$OUT/$1" "$PAGE$3" 2>/dev/null; echo "$1 $(stat -c%s "$OUT/$1")"; }
shot home-desktop.png 1400,950 "#home"
shot home-mobile.png 390,844 "#home"
shot see-95.png 1400,1050 "#see/rankings"
shot builder-step.png 1400,1050 "#build/2"
shot draft-score.png 1400,1150 "#build/draft"
# Headless screenshot paints blank after the in-page proof scroll (DOM scroll verified), so crop the proof section from a full-height render.
"$C" --headless=new --no-sandbox --disable-gpu --hide-scrollbars --force-prefers-reduced-motion --force-device-scale-factor=1 --window-size=1400,7000 --virtual-time-budget=4000 --screenshot=/tmp/fp-full.png "$PAGE#home" 2>/dev/null
OUT="$OUT" python3 - << 'PYEOF'
import os
from PIL import Image
im=Image.open('/tmp/fp-full.png'); w,h=im.size; px=im.convert('RGB')
rows=[y for y in range(h) if px.getpixel((30,y))[0]<30 and px.getpixel((30,y))[2]<70]
groups=[]
for y in rows:
    groups[-1].append(y) if groups and y-groups[-1][-1]<=3 else groups.append([y])
g=[g for g in groups if len(g)>200][-1]
im.crop((0,g[0],w,g[-1]+1)).save(os.path.join(os.environ['OUT'],'proof-panel.png'))
PYEOF
echo "proof-panel.png $(stat -c%s "$OUT/proof-panel.png")"
