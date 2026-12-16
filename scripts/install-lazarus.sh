#!/usr/bin/env bash
# Lazarus from source, into the folder given: clones the tag, builds lazbuild.
# Needs fpc and make on PATH. Leaves an existing, already built tree alone (the job caches it).
#
#   install-lazarus.sh <dest> [tag]        tag defaults to $LAZARUS_TAG, then lazarus_4_4
set -euo pipefail

dest=$1
tag=${2:-${LAZARUS_TAG:-lazarus_4_4}}

if [ -x "$dest/lazbuild" ]; then
  echo "Lazarus: $dest already has lazbuild ($("$dest/lazbuild" --version | tail -1))"
  exit 0
fi

rm -rf "$dest"
for url in https://gitlab.com/freepascal.org/lazarus/lazarus.git https://github.com/fpc/Lazarus.git; do
  if git clone --quiet --depth 1 --branch "$tag" "$url" "$dest"; then
    echo "Lazarus: $tag from $url"
    break
  fi
  rm -rf "$dest"
done
[ -d "$dest" ] || { echo "Lazarus: could not clone $tag"; exit 1; }

fpc -iV
# lazbuild alone: the IDE is not needed, and every package is built later for the widgetset in use
make -C "$dest" lazbuild ${MAKE_OPTS:-} > "$dest/make-lazbuild.log" 2>&1 || {
  tail -40 "$dest/make-lazbuild.log"
  exit 1
}
"$dest/lazbuild" --version | tail -1
