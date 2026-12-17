#!/usr/bin/env bash
# The start check of the examples workflow, against an archive that is already built.
#   mac-smoke.sh <unpacked archive folder> <output folder>
here=$(cd "$(dirname "$0")" && pwd)
mkdir -p "$2"
swiftc -O "$here/../scripts/winlist.swift" -o "$2/winlist" || exit 1
python3 "$here/../scripts/smoke-launch.py" --winlist "$2/winlist" "$1"
rc=$?
rm -f "$2/winlist"
exit $rc
