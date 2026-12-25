#!/usr/bin/env bash
# DivyaNetra V2 - APT package planning and installation
# Exit codes: 0 ok, 1 cancelled, 2 bad usage, 3 unsupported, 4 APT problem
set -u -o pipefail

PM_HERE=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)

PM_BASE_PACKAGES=(
  build-essential cmake pkg-config git
  libsqlite3-dev sqlite3 nlohmann-json3-dev libgtest-dev
  libgstreamer1.0-dev libgstreamer-plugins-base1.0-dev
  v4l-utils python3-venv
)

PM_MISSING=()
PM_PRESENT=()
PM_NOTE=""

pm_installed() {
  [[ $(dpkg-query -W -f='${Status}' "$1" 2>/dev/null) == *"ok installed" ]]
}

pm_value() { sed -n "s/^$2=//p" <<<"$1" | head -n1; }

pm_plan() {
  local report class opencv p
  local wanted=("${PM_BASE_PACKAGES[@]}")

  report=$("$PM_HERE/detect_environment.sh" --env) || {
    echo "ERROR: unsupported system or detection failed." >&2
    return 3
  }
  class=$(pm_value "$report" CLASSIFICATION)
  opencv=$(pm_value "$report" OPENCV_CPP)

  PM_MISSING=()
  PM_PRESENT=()

  # Never replace an OpenCV that is already there (important on Jetson).
  if [ "$opencv" != none ]; then
    PM_NOTE="OpenCV $opencv found. Keeping it."
  elif [ "$class" = JETSON_TARGET ]; then
    PM_NOTE="OpenCV missing on Jetson. Check JetPack; not installing it."
  else
    PM_NOTE="OpenCV C++ not found. It will come from APT."
    wanted+=(libopencv-dev)
  fi

  for p in "${wanted[@]}"; do
    if pm_installed "$p"; then PM_PRESENT+=("$p"); else PM_MISSING+=("$p"); fi
  done
}

pm_status() {
  pm_plan || return $?
  echo "$PM_NOTE"
  echo "Already installed (${#PM_PRESENT[@]}): ${PM_PRESENT[*]:-none}"
  echo "Missing (${#PM_MISSING[@]}): ${PM_MISSING[*]:-none}"
}

pm_dry_run() {
  local sim new upgrades kib
  pm_status || return $?
  [ "${#PM_MISSING[@]}" -eq 0 ] && { echo "Nothing to install."; return 0; }

  sim=$(LC_ALL=C apt-get -s install --no-install-recommends --no-remove \
        "${PM_MISSING[@]}" 2>&1) || { echo "$sim" >&2; return 4; }

  new=$(awk '$1=="Inst" && $3 !~ /^\[/ {print $2}' <<<"$sim")
  upgrades=$(awk '$1=="Inst" && $3 ~ /^\[/ {print $2}' <<<"$sim")

  echo
  echo "New packages (with dependencies): $(wc -w <<<"$new")"
  echo "Existing packages to be upgraded: $(wc -w <<<"$upgrades")"
  [ -n "$upgrades" ] && echo "$upgrades" | sed 's/^/  - /'

  if [ -n "$new" ]; then
    # shellcheck disable=SC2086
    kib=$(LC_ALL=C apt-cache show --no-all-versions $new 2>/dev/null |
          awk '/^Installed-Size:/ {s+=$2} END {print s+0}')
    echo "Approximate disk space: $((kib / 1024)) MB"
  fi
  echo "Simulation only. Nothing was installed."
}

pm_install() {
  local answer
  pm_dry_run || return $?
  [ "${#PM_MISSING[@]}" -eq 0 ] && return 0

  echo
  read -r -p "Install these packages with sudo? [y/N] " answer
  [[ $answer =~ ^[Yy]$ ]] || { echo "Cancelled."; return 1; }

  sudo apt-get install --no-install-recommends --no-remove \
    "${PM_MISSING[@]}" || return 4
}

if [[ ${BASH_SOURCE[0]} == "$0" ]]; then
  case "${1:---status}" in
    --status)  pm_status ;;
    --dry-run) pm_dry_run ;;
    -h|--help) echo "Usage: package_manager.sh [--status|--dry-run|--help]" ;;
    *)         echo "Unknown option: $1" >&2; exit 2 ;;
  esac
fi
