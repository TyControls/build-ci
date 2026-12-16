#!/usr/bin/env bash
# TyControls #586: the theme builder's Seeds page says "Fix the errors in the problem list
# first." right after start. Does it go away once the text is edited, or once another side
# page was shown and Seeds is shown again?
#
#   seeds-586.sh <theme builder program> <folder for screenshots>
#
# Runs inside xvfb-run. Positions are relative to the window's top-left corner, read off a
# screenshot of the 1554 x 720 window the tool opens with.
set -u
prog=$1; out=$2
mkdir -p "$out"

openbox >/dev/null 2>&1 &
sleep 1

shot() { import -window root "$out/$1.png" && echo "shot $1"; }

# starts the tool with settings of its own and prints its window id
start() {
  export HOME; HOME=$(mktemp -d)
  unset XDG_CONFIG_HOME
  "$prog" >"$out/program-$1.log" 2>&1 &
  pid=$!
  wid=""
  for _ in $(seq 60); do
    wid=$(xdotool search --onlyvisible --name 'Theme Builder' 2>/dev/null | head -1)
    [ -n "$wid" ] && break
    sleep 0.5
  done
  if [ -z "$wid" ]; then echo "no window"; kill "$pid" 2>/dev/null; exit 1; fi
  sleep 3
  xdotool windowactivate "$wid" 2>/dev/null
  sleep 1
  xdotool getwindowgeometry "$wid"
}

# click at a position inside the window
click() {
  xdotool mousemove --window "$wid" "$1" "$2"
  sleep 0.3
  xdotool click 1
  sleep 1.5
}

stop() { kill "$pid" 2>/dev/null; wait "$pid" 2>/dev/null; sleep 1; }

echo "== run A: another side page, then Seeds again"
start a
shot a1-start
click 24 95       # the Problems icon in the strip
shot a2-problems-page
click 24 57       # the Seeds icon
shot a3-seeds-again
stop

echo "== run B: an edit"
start b
shot b1-start
click 500 500     # the editor, below the text: the caret goes to the end
xdotool type ' '
sleep 2           # the refresh runs 300 ms after the last keystroke
shot b2-after-typing
stop

echo "== run C: left alone for a while"
start c
sleep 10
shot c1-after-13s
stop
