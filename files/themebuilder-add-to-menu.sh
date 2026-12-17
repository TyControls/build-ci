#!/bin/sh
# Puts the theme builder into the applications menu of your desktop, with its icon.
#
#   ./add-to-menu.sh            add the entry (again, after the folder has moved)
#   ./add-to-menu.sh --remove   take it out
#
# It writes one file, for your user only:
#   ~/.local/share/applications/themebuilder.desktop    (below $XDG_DATA_HOME if that is set)
# The entry points at the program in this folder; nothing is copied. A menu entry cannot name
# a folder relative to itself, so a finished one could not be part of the archive.
set -eu

here=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd -P)
dir=${XDG_DATA_HOME:-$HOME/.local/share}/applications
# the file's name is the window's class and, under Wayland, its app id: that is how a desktop
# knows that the running window belongs to this entry
entry=$dir/themebuilder.desktop

case "${LC_ALL:-${LC_MESSAGES:-${LANG:-}}}" in
  zh*) zh=yes ;;
  *)   zh= ;;
esac
say() { if [ -n "$zh" ]; then printf '%s\n' "$2"; else printf '%s\n' "$1"; fi; }

case "${1:-}" in
  '') ;;
  --remove)
    rm -f -- "$entry"
    say "Removed $entry" "已删除 $entry"
    exit 0 ;;
  *)
    say "Usage: ./add-to-menu.sh [--remove]" "用法：./add-to-menu.sh [--remove]" >&2
    exit 2 ;;
esac

if [ ! -x "$here/themebuilder" ]; then
  say "There is no program named themebuilder next to this script." \
      "这个脚本旁边没有 themebuilder 程序。" >&2
  exit 1
fi

# The format's own quoting. A plain value doubles its backslashes. The command line is quoted
# first (a backslash before " ` $ \), then doubled like any value, and % is written %%.
value() { printf '%s' "$1" | sed 's/\\/\\\\/g'; }
cmdline() { printf '%s' "$1" | sed 's/[\\"`$]/\\&/g; s/\\/\\\\/g; s/%/%%/g'; }

mkdir -p -- "$dir"
cat > "$entry" <<END
[Desktop Entry]
Type=Application
Version=1.0
Name=Theme Builder
Name[zh]=主题编辑器
Comment=Write .tycss themes for TyControls
Comment[zh]=给 TyControls 写 .tycss 主题
Exec="$(cmdline "$here/themebuilder")"
TryExec=$(value "$here/themebuilder")
Icon=$(value "$here/themebuilder.png")
Terminal=false
Categories=Development;GUIDesigner;
Keywords=TyControls;Lazarus;tycss;theme;
StartupWMClass=themebuilder
END
say "Added to the applications menu: $entry" "已加到应用菜单：$entry"
