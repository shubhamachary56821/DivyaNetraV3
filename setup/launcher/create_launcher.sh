#!/usr/bin/env bash
# Generates the launcher for wherever the project currently lives.
set -u -o pipefail

HERE=$(cd "$(dirname "$(readlink -f "${BASH_SOURCE[0]}")")" && pwd)
RUNNER="$HERE/run_setup.sh"
NAME=DivyaNetra-Setup.desktop
MARK="X-DivyaNetra-Generated=true"

case $RUNNER in
  *[\"\`\$\\%]*)
    echo "ERROR: project path has a character unsafe for launchers." >&2
    exit 1 ;;
esac

write_launcher() {
  if [ -e "$1" ] && ! grep -qx "$MARK" "$1"; then
    echo "Skipped, not created by this script: $1" >&2
    return 1
  fi
  cat >| "$1" <<DESKTOP
[Desktop Entry]
Type=Application
Version=1.0
Name=DivyaNetra V2 Setup
Comment=Check and set up the DivyaNetra V2 environment
Exec="$RUNNER"
Icon=utilities-terminal
Terminal=true
Categories=Development;
$MARK
DESKTOP
  chmod +x "$1"
  echo "Created: $1"
}

write_launcher "$HERE/$NAME"

APPS="${XDG_DATA_HOME:-$HOME/.local/share}/applications"
mkdir -p "$APPS" && write_launcher "$APPS/$NAME"

DESK=$(xdg-user-dir DESKTOP 2>/dev/null || echo "$HOME/Desktop")
if [ -d "$DESK" ] && [ "$DESK" != "$HOME" ]; then
  write_launcher "$DESK/$NAME"
fi
