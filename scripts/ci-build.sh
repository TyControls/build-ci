#!/usr/bin/env bash
# One target on a runner: links and builds the packages (with their dependencies: the Lazarus
# tree belongs to the job), then builds the examples.
#
#   ci-build.sh <lazarus dir> <bgrabitmappack.lpk> <tycontrols tree> <cpu> <os> <widgetset>
# $ONLY: examples to build, comma-separated (empty = all). $JOBS: projects built at once.
set -euo pipefail

LAZ=$1; BGRA=$2; TREE=$(cd "$3" && pwd); CPU=$4; TOS=$5; WS=$6
HERE=$(cd "$(dirname "$0")" && pwd)
PCP="$RUNNER_TEMP/pcp"
LOGS="$RUNNER_TEMP/build-logs"
mkdir -p "$LOGS"

lb() { "$LAZ/lazbuild" --lazarusdir="$LAZ" --pcp="$PCP" --ws="$WS" "$@"; }

for p in "$BGRA" "$TREE/tycontrols.lpk" "$TREE/tycontrols_db.lpk" "$TREE/tycontrols_dt.lpk"; do
  lb --add-package-link "$p" > /dev/null
done

# SynEdit and IDEIntf: a few examples use the design-time package
for p in "$LAZ/components/synedit/synedit.lpk" "$LAZ/components/printers/printer4lazarus.lpk" \
         "$TREE/tycontrols.lpk" "$TREE/tycontrols_db.lpk" "$TREE/tycontrols_dt.lpk"; do
  name=$(basename "$p")
  start=$SECONDS
  if lb "$p" > "$LOGS/pkg-$name.log" 2>&1; then
    echo "ok   package $name  $((SECONDS - start)) s"
  else
    echo "FAIL package $name"
    grep -nE 'Error|Fatal' "$LOGS/pkg-$name.log" | head -30 || true
    tail -30 "$LOGS/pkg-$name.log"
    exit 1
  fi
done

python3 "$HERE/build-examples.py" --tree "$TREE" --pcp "$PCP" \
  --lazbuild "$LAZ/lazbuild" --lazarusdir "$LAZ" --bgra "$BGRA" \
  --cpu "$CPU" --os "$TOS" --ws "$WS" --no-packages --jobs "${JOBS:-2}" \
  --log-dir "$LOGS" ${ONLY:+--only "$ONLY"}
