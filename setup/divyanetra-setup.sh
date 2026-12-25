#!/usr/bin/env bash
# DivyaNetra V2 - interactive setup
# Exit codes: 0 ok, 1 cancelled, 2 bad usage, 3 unsupported, 4 APT problem
set -u -o pipefail

HERE=$(cd "$(dirname "$(readlink -f "${BASH_SOURCE[0]}")")" && pwd)

usage() {
  cat <<'HELP'
Usage: divyanetra-setup.sh [OPTION]
  (no option)  Show the plan, ask, then install missing packages
  --check      Inspect the system and package status
  --dry-run    Simulate the installation
  --help       Show this help
--check and --dry-run change nothing and write no log.
HELP
}

banner() {
  echo "=================================================="
  echo "               DIVYANETRA V2"
  echo "         Adaptive Linux Setup System"
  echo "=================================================="
}

MODE=install
[ "$#" -le 1 ] || { usage >&2; exit 2; }
case "${1:-}" in
  "")        ;;
  --check)   MODE=check ;;
  --dry-run) MODE=dry ;;
  -h|--help) usage; exit 0 ;;
  *)         usage >&2; exit 2 ;;
esac

if [ "$EUID" -eq 0 ]; then
  echo "Do not run this as root. It asks for sudo only when needed." >&2
  exit 2
fi

# shellcheck source=package_manager.sh
source "$HERE/package_manager.sh" || exit 3

inspect() {
  banner
  "$HERE/detect_environment.sh" || {
    echo "Setup stopped: this system is not supported." >&2
    return 3
  }
}

run_install() {
  local rc
  echo "Started: $(date '+%F %T')"
  inspect || return $?

  echo
  echo "Installation plan:"
  echo "  C++ build tools, CMake, Git, SQLite, JSON,"
  echo "  GoogleTest, GStreamer, camera tools, Python venv support"
  echo "  OpenCV only if it is missing (never on a Jetson)"
  echo "  No CUDA, TensorRT or pip packages"
  echo

  pm_install
  rc=$?
  if [ "$rc" -ne 0 ]; then
    echo "Setup did not complete (exit code $rc)."
    [ "$rc" -eq 4 ] && echo "If APT could not fetch files, run: sudo apt update"
    return "$rc"
  fi

  pm_plan || return $?
  echo
  echo "===== Installation summary ====="
  echo "$PM_NOTE"
  echo "Required packages present: ${#PM_PRESENT[@]}"
  echo "Still missing: ${#PM_MISSING[@]}"
  echo "Finished: $(date '+%F %T')"
  [ "${#PM_MISSING[@]}" -eq 0 ] || return 4
}

case "$MODE" in
  check) inspect && { echo; pm_status; } ;;
  dry)   inspect && { echo; pm_dry_run; } ;;
  install)
    mkdir -p "$HERE/logs" || exit 4
    LOG="$HERE/logs/setup-$(date '+%Y%m%d-%H%M%S').log"
    run_install 2>&1 | tee -a "$LOG"
    rc=${PIPESTATUS[0]}
    echo "Log saved: $LOG"
    exit "$rc"
    ;;
esac
