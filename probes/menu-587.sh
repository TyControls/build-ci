#!/usr/bin/env bash
# TyControls #587: does add-to-menu.sh of the theme builder's archive give a desktop entry that
# is valid, starts the program and shows the icon, from any folder?
#
#   menu-587.sh <unpacked archive folder> <output folder>      (under xvfb-run, dbus-run-session)
set -u
root=$1; out=$2
mkdir -p "$out"
export HOME; HOME=$(mktemp -d)
unset XDG_CONFIG_HOME XDG_DATA_HOME
entry=$HOME/.local/share/applications/themebuilder.desktop
fail=0
check() { if "${@:2}"; then echo "ok    $1"; else echo "FAIL  $1"; fail=1; fi; }

openbox >/dev/null 2>&1 &
sleep 1

i=0
# the last one has everything the Exec line must quote (a % is written %%, as the format says,
# but GLib then does not find the program: it looks for the name before undoing the %%)
for name in plain 'My Tools (4.0)' '主题 tools' 'a"b`c$HOME\d'; do
  i=$((i + 1))
  dir="$HOME/$name"
  echo "== $dir"
  mkdir -p "$dir"; cp -a "$root/." "$dir/"
  (cd / && "$dir/add-to-menu.sh") || fail=1
  cat "$entry"
  check "valid" desktop-file-validate "$entry"
  # started the way a menu does it: GIO reads the entry
  gio launch "$entry" >"$out/launch-$i.log" 2>&1 &
  wid=""
  for _ in $(seq 40); do
    wid=$(xdotool search --onlyvisible --name 'Theme Builder' 2>/dev/null | head -1)
    [ -n "$wid" ] && break
    sleep 0.5
  done
  check "the entry starts the program" test -n "$wid"
  [ -n "$wid" ] || { cat "$out/launch-$i.log"; continue; }
  pid=$(xdotool getwindowpid "$wid")
  check "this folder's program" test "$(readlink -f "/proc/$pid/exe")" = "$(readlink -f "$dir")/themebuilder"
  check "class themebuilder" sh -c "xprop -id $wid WM_CLASS | grep -q '\"themebuilder\"'"
  kill "$pid"; sleep 2
done

echo "== what a launcher shows (rofi reads the entries; the last folder's is installed)"
cp "$entry" "$out/"
(cd "$HOME/plain" && ./add-to-menu.sh)
for l in C.UTF-8 zh_CN.UTF-8; do
  LC_ALL=$l rofi -show drun -show-icons -font 'Noto Sans CJK SC 18' -theme-str 'element-icon { size: 64px; }' >"$out/rofi-$l.log" 2>&1 &
  sleep 3
  xdotool type 'tycss'
  sleep 1
  import -window root "$out/menu-$l.png"
  xdotool key Escape; sleep 1
done

echo "== removing it"
(cd "$HOME/plain" && LC_ALL=zh_CN.UTF-8 ./add-to-menu.sh --remove)
check "gone" test ! -e "$entry"
(cd "$HOME/plain" && ./add-to-menu.sh --remove)
check "removing twice is no error" test $? = 0
(cd "$HOME/plain" && ./add-to-menu.sh --nonsense); check "an unknown option is refused" test $? = 2
mkdir "$HOME/empty"; cp "$root/add-to-menu.sh" "$HOME/empty/"
("$HOME/empty/add-to-menu.sh"); check "refused without the program" test $? = 1
check "and nothing written" test ! -e "$entry"
XDG_DATA_HOME="$HOME/data" "$HOME/plain/add-to-menu.sh"
check "XDG_DATA_HOME is respected" test -f "$HOME/data/applications/themebuilder.desktop"
ls -l "$root"
[ "$fail" = 0 ] && echo "menu-587: all ok"
exit $fail
