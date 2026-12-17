#!/usr/bin/env bash
# TyControls #587: which icon does the theme builder's window have on Linux, and what does a
# task bar show? Runs the program from the unpacked archive as it is.
#
#   icon-587.sh <unpacked archive folder> <output folder>      (under xvfb-run)
set -u
root=$1; out=$2
mkdir -p "$out"
export HOME; HOME=$(mktemp -d)
unset XDG_CONFIG_HOME XDG_DATA_HOME

openbox >/dev/null 2>&1 &
sleep 1
tint2 >"$out/tint2.log" 2>&1 &
sleep 1

"$root/themebuilder" >"$out/program.log" 2>&1 &
pid=$!
wid=""
for _ in $(seq 60); do
  wid=$(xdotool search --onlyvisible --name 'Theme Builder' 2>/dev/null | head -1)
  [ -n "$wid" ] && break
  sleep 0.5
done
[ -n "$wid" ] || { echo "no window"; cat "$out/program.log"; exit 1; }
sleep 3
xprop -id "$wid" WM_CLASS WM_NAME _NET_WM_NAME _NET_WM_PID _NET_WM_WINDOW_TYPE
echo "icon sizes on the window:"
# CARDINALs: width, height, width*height pixels, and again
xprop -id "$wid" -notype 32c _NET_WM_ICON | head -c 4000000 > "$out/icon.txt"
python3 - "$out/icon.txt" <<'PY'
import re, sys
t = open(sys.argv[1], errors='replace').read()
if '=' not in t:
    print('  none:', t.strip()[:120]); raise SystemExit
v = [int(x) for x in re.findall(r'\d+', t.split('=', 1)[1])]
i = 0
while i + 2 <= len(v):
    w, h = v[i], v[i+1]
    px = v[i+2:i+2+w*h]
    solid = sum(1 for p in px if (p >> 24) & 255 > 127)
    mid = px[(h // 8) * w + w // 2] if len(px) == w * h else 0
    print('  %dx%d, %d of %d pixels opaque, near the top: #%06x' % (w, h, solid, w * h, mid & 0xffffff))
    i += 2 + w * h
PY
import -window root "$out/desktop.png"
kill "$pid" 2>/dev/null
exit 0
