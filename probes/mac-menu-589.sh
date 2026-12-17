#!/usr/bin/env bash
# TyControls #589: which forms get the application menu on a Mac. The program is menucase, a small
# example that patches/menu-589.patch added while the fix was tried (see this file's history).
#   mac-menu-589.sh <unpacked archive folder> <output folder>
set -u
root=$1; out=$2
here=$(cd "$(dirname "$0")" && pwd)
mkdir -p "$out"
swiftc -O "$here/../scripts/mac-drive.swift" -o "$out/drive" || exit 1
app=$(find "$root" -name menucase.app | head -1)
fail=0
for c in plain early later freed splash; do
  case $c in later) want="Apple, menucase, Mine" ;; *) want="Apple, menucase" ;; esac
  open -n "$app" --args "$c"; sleep 8
  pid=$(pgrep -f "menucase.app/Contents/MacOS/" | head -1)
  [ -n "$pid" ] || { echo "FAIL  $c: did not start"; fail=1; continue; }
  got=$(osascript -e "tell application \"System Events\" to tell (first process whose unix id is $pid) to get name of every menu bar item of menu bar 1" 2>&1)
  if [ "$got" = "$want" ]; then echo "ok    $c: $got"; else echo "FAIL  $c: $got (wanted: $want)"; fail=1; fi
  "$out/drive" key 12 cmd; sleep 4
  if kill -0 "$pid" 2>/dev/null; then echo "FAIL  $c: Cmd+Q does nothing"; fail=1; kill -9 "$pid"; sleep 1; else echo "ok    $c: Cmd+Q"; fi
done
rm -f "$out/drive"
exit $fail
