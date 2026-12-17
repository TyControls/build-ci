#!/usr/bin/env bash
# Can the programs be closed on a Mac, and do they have an application menu? Each app is
# started the way the Finder does it (open), then closed in one way per start: the red button,
# Cmd+Q, and the quit request the Dock sends. A process that is still there is sampled.
#
#   mac-quit.sh <unpacked archive folder> <output folder>        $APPS: program names
set -u
root=$1; out=$2
here=$(cd "$(dirname "$0")" && pwd)
mkdir -p "$out"
swiftc -O "$here/../scripts/mac-drive.swift" -o "$out/drive" || exit 1
d=$out/drive
sw_vers
fail=0
for name in ${APPS:-demo admin button}; do
  app=$(find "$root" -name "$name.app" | head -1)
  [ -n "$app" ] || { echo "no $name.app"; continue; }
  for way in menu red cmdq dock; do
    open "$app"; sleep 7
    pid=$(pgrep -f "$app/Contents/MacOS/" | head -1)
    [ -n "$pid" ] || { echo "$name $way: did not start"; fail=1; continue; }
    for _ in $(seq 20); do
      read -r x y w h < <("$d" bounds "$pid" | tail -1)
      [ -n "$h" ] && break
      sleep 1
    done
    sleep 2
    echo "== $name, $way: pid $pid, window $x $y $w $h"
    case $way in
      menu)
        osascript -e "tell application \"System Events\" to tell (first process whose unix id is $pid) to get {frontmost, name of every menu bar item of menu bar 1}" 2>&1
        osascript -e "tell application \"System Events\" to tell (first process whose unix id is $pid) to get name of every menu item of menu 1 of menu bar item 2 of menu bar 1" 2>&1
        screencapture -x "$out/$name-start.png"
        # open the application menu, to see it
        "$d" click 60 12; sleep 1; screencapture -x "$out/$name-menu.png"; "$d" key 53; sleep 1
        kill "$pid"; sleep 2; continue ;;
      red)  "$d" click "$(echo "$x + 14" | bc)" "$(echo "$y + 16" | bc)" ;;
      cmdq) "$d" key 12 cmd ;;
      dock) osascript -e "tell application \"$app\" to quit" 2>&1 & ;;
    esac
    sleep 5
    if kill -0 "$pid" 2>/dev/null; then
      echo "STILL RUNNING  $name after $way; windows: $("$d" bounds "$pid" | tr '\n' ';')"
      ps -o pid,stat,%cpu,etime,command -p "$pid"
      screencapture -x "$out/$name-$way.png"
      sample "$pid" 2 -file "$out/$name-$way.sample.txt" >/dev/null 2>&1
      sed -n '/Call graph/,/Total number/p' "$out/$name-$way.sample.txt" | head -24
      fail=1
      kill "$pid"; sleep 2; kill -9 "$pid" 2>/dev/null
    else
      echo "closed  $name after $way"
    fi
  done
done
rm -f "$out/drive"
exit $fail
