#!/usr/bin/env bash
# DivyaNetra V2 - environment detection (read-only)
# Exit codes: 0 supported, 2 bad usage, 3 unsupported
set -u -o pipefail
export LC_ALL=C

usage() { echo "Usage: detect_environment.sh [--report|--env|--help]"; }

MODE=report
case "${1:-}" in
  ""|--report) ;;
  --env)       MODE=env ;;
  -h|--help)   usage; exit 0 ;;
  *)           usage >&2; exit 2 ;;
esac

HERE=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
KEYS=()
VALS=()
add()  { KEYS+=("$1"); VALS+=("${2:-unknown}"); }
have() { command -v "$1" >/dev/null 2>&1; }

os_field() {
  local line
  line=$(grep -m1 "^$1=" /etc/os-release 2>/dev/null) || return 0
  line=${line#*=}
  line=${line%\"}
  printf '%s' "${line#\"}"
}

version_of() {
  have "$1" || { printf 'none'; return; }
  "$1" --version 2>/dev/null | head -n1 | grep -oE '[0-9]+(\.[0-9]+)+' | head -n1
}

has_lib() {
  { ldconfig -p 2>/dev/null || /sbin/ldconfig -p 2>/dev/null; } | grep -q "$1"
}

# --- operating system and hardware ---
OS_ID=$(os_field ID)
OS_LIKE=$(os_field ID_LIKE)
ARCH=$(uname -m)

add OS_NAME "$(os_field PRETTY_NAME)"
add OS_ID "$OS_ID"
add OS_VERSION "$(os_field VERSION_ID)"
add KERNEL "$(uname -r)"
add ARCH "$ARCH"
add CPU_MODEL "$(lscpu | sed -n 's/^Model name:[[:space:]]*//p' | head -n1)"
add CPU_CORES "$(nproc)"
add RAM_MB "$(awk '/^MemTotal:/ {print int($2/1024)}' /proc/meminfo)"
add DISK_FREE_GB "$(df -Pk "$HERE" | awk 'NR==2 {print int($4/1048576)}')"
add FILESYSTEM "$(df -PT "$HERE" | awk 'NR==2 {print $2}')"

# --- Jetson ---
JETSON=no
if [ -f /etc/nv_tegra_release ] ||
   { [ -r /proc/device-tree/model ] && tr -d '\0' < /proc/device-tree/model | grep -qi jetson; }; then
  JETSON=yes
fi

# --- GPU ---
GPU=""
have lspci && GPU=$(lspci | grep -Ei 'vga|3d controller|display' | sed 's/^[^ ]* //' | paste -sd ';')
DRIVERS=$(for d in /sys/class/drm/card*/device/driver; do
  [ -e "$d" ] && basename "$(readlink -f "$d")"
done | sort -u | paste -sd ',')

NVIDIA=no
{ [ "$JETSON" = yes ] || printf '%s' "$GPU" | grep -qi nvidia; } && NVIDIA=yes
CUDA=no
{ have nvcc || has_lib libcudart; } && CUDA=yes
TENSORRT=no
has_lib libnvinfer && TENSORRT=yes

add GPU "${GPU:-none listed}"
add GPU_DRIVERS "${DRIVERS:-none}"
add NVIDIA_GPU "$NVIDIA"
add CUDA "$CUDA"
add TENSORRT "$TENSORRT"
add JETSON "$JETSON"

# --- tools ---
OPENCV=none
have pkg-config && OPENCV=$(pkg-config --modversion opencv4 2>/dev/null || echo none)

add OPENCV_CPP "$OPENCV"
add PYTHON_SYSTEM "$(version_of /usr/bin/python3)"
add PYTHON_PATH "$(version_of python3)"
add GXX "$(version_of g++)"
add CMAKE "$(version_of cmake)"
add GIT "$(version_of git)"

PKG=none
for p in apt-get dnf pacman zypper; do
  if have "$p"; then PKG=$p; break; fi
done
add PACKAGE_MANAGER "$PKG"

# --- camera ---
DEVICES=""
ACCESS=no
for v in /dev/video*; do
  [ -e "$v" ] || continue
  DEVICES="$DEVICES${DEVICES:+,}$v"
  [ -r "$v" ] && [ -w "$v" ] && ACCESS=yes
done
add VIDEO_DEVICES "${DEVICES:-none}"
add CAMERA_ACCESS "$ACCESS"

# --- classification ---
FAMILY=other
case " $OS_ID $OS_LIKE " in
  *" ubuntu "*|*" debian "*) FAMILY=debian ;;
esac

CLASS=UNSUPPORTED
REASON="Needs a Debian or Ubuntu based system with apt-get"
STATUS=3
if [ "$PKG" = apt-get ] && [ "$FAMILY" = debian ]; then
  STATUS=0
  if [ "$JETSON" = yes ] && [ "$ARCH" = aarch64 ]; then
    CLASS=JETSON_TARGET
    REASON="ARM64 NVIDIA Jetson"
  elif [ "$ARCH" = x86_64 ]; then
    CLASS=DEVELOPMENT_HOST
    REASON="x86_64 Debian-family machine"
  else
    CLASS=OTHER_LINUX
    REASON="Dependencies must be verified before install"
  fi
fi
add CLASSIFICATION "$CLASS"
add REASON "$REASON"

# --- output ---
[ "$MODE" = report ] && echo "===== DivyaNetra V2 environment report ====="
for i in "${!KEYS[@]}"; do
  if [ "$MODE" = env ]; then
    printf '%s=%s\n' "${KEYS[$i]}" "${VALS[$i]}"
  else
    printf '%-16s : %s\n' "${KEYS[$i]}" "${VALS[$i]}"
  fi
done

exit "$STATUS"
