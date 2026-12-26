#!/usr/bin/env bash
# Creates the dashboard icon for wherever the project currently lives.
set -eu -o pipefail
HERE=$(cd "$(dirname "$(readlink -f "${BASH_SOURCE[0]}")")" && pwd)
RUNNER="$HERE/run_dashboard.sh"
MARK="X-DivyaNetra-Generated=true"
case $RUNNER in
  *[\"\`\$\\%]*) echo "Project path is unsafe for a launcher." >&2; exit 1 ;;
esac
APPS="${XDG_DATA_HOME:-$HOME/.local/share}/applications"
DESK=$(xdg-user-dir DESKTOP 2>/dev/null || echo "$HOME/Desktop")
mkdir -p "$APPS"
for folder in "$APPS" "$DESK"; do
  [ -d "$folder" ] && [ "$folder" != "$HOME" ] || continue
  file="$folder/DivyaNetra-Dashboard.desktop"
  if [ -e "$file" ] && ! grep -qx "$MARK" "$file"; then
    echo "Skipped, not created by this script: $file" >&2
    continue
  fi
  cat > "$file" <<DESKTOP
[Desktop Entry]
Type=Application
Name=DivyaNetra Dashboard
Exec="$RUNNER"
Icon=camera-web
Terminal=false
Categories=Development;
$MARK
DESKTOP
  chmod +x "$file"
  echo "Created: $file"
done
