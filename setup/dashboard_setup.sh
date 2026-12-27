#!/usr/bin/env bash
# DivyaNetra V2 dashboard setup: system packages, venv, Python libraries, models.
# Exit codes: 0 ok, 1 cancelled or not ready, 2 usage, 4 install or download failed
set -eu -o pipefail
export PYTHONDONTWRITEBYTECODE=1
ROOT=$(cd "$(dirname "$(readlink -f "${BASH_SOURCE[0]}")")/.." && pwd)
cd "$ROOT"

MODE=install
case "${1:-}" in
  "") ;;
  --check) MODE=check ;;
  *) echo "Usage: dashboard_setup.sh [--check]" >&2; exit 2 ;;
esac
[ "$EUID" -ne 0 ] || { echo "Do not run as root." >&2; exit 2; }

PACKAGES=(python3-venv python3-gi gir1.2-gtk-3.0 gir1.2-webkit2-4.1 curl)
PY=dashboard/.venv/bin/python
ZOO=https://media.githubusercontent.com/media/opencv/opencv_zoo/main/models
MODELS=(
  "face_detection_yunet face_detection_yunet_2023mar.onnx 8f2383e4dd3cfbb4553ea8718107fc0423210dc964f9f4280604804ed2552fa4"
  "face_recognition_sface face_recognition_sface_2021dec.onnx 0ba9fbfa01b5270c96627c4ef784da859931e02f04419c829e83484087c34e79"
  "object_detection_yolox object_detection_yolox_2022nov.onnx c5c2d13e59ae883e6af3b45daea64af4833a4951c92d116ec270d9ddbe998063"
  "pose_estimation_mediapipe pose_estimation_mediapipe_2023mar.onnx 9d89c599319a18fb7d2e28451a883476164543182bafca5f09eb2cf767ed2f3f"
)

missing=()
for p in "${PACKAGES[@]}"; do
  [[ $(dpkg-query -W -f='${Status}' "$p" 2>/dev/null || true) == *"ok installed" ]] || missing+=("$p")
done
has_webview() { [ -x "$PY" ] && "$PY" -c 'import webview, gi' 2>/dev/null; }
has_cv() {
  [ -x "$PY" ] && "$PY" -c 'import cv2; assert tuple(map(int, cv2.__version__.split(".")[:2])) >= (4, 10)' 2>/dev/null
}
model_ok() { echo "$2  models/$1" | sha256sum -c --status 2>/dev/null; }

need=0
echo "System packages missing: ${missing[*]:-none}"
[ "${#missing[@]}" -eq 0 ] || need=1
if has_webview; then echo "pywebview: ok"; else echo "pywebview: missing"; need=1; fi
if has_cv; then echo "OpenCV 4.10+: ok"; else echo "OpenCV 4.10+: missing"; need=1; fi
for entry in "${MODELS[@]}"; do
  read -r _ file sum <<<"$entry"
  if model_ok "$file" "$sum"; then echo "Model ok: $file"; else echo "Model missing: $file"; need=1; fi
done

if [ "$need" -eq 0 ]; then echo "Dashboard is ready."; exit 0; fi
[ "$MODE" = check ] && { echo "Run setup/dashboard_setup.sh to install."; exit 1; }

echo
echo "This installs the missing items above (models are about 77 MB)."
echo "Python libraries go into dashboard/.venv only."
read -r -p "Continue? [y/N] " answer
[[ $answer =~ ^[Yy]$ ]] || { echo "Cancelled."; exit 1; }

if [ "${#missing[@]}" -gt 0 ]; then
  sudo apt-get install --no-remove "${missing[@]}" || exit 4
fi
# The system Python is used so that the venv can see the GTK bindings.
[ -x "$PY" ] || /usr/bin/python3 -m venv --system-site-packages dashboard/.venv || exit 4
has_webview || "$PY" -m pip install "pywebview==6.2.1" || exit 4
has_cv || "$PY" -m pip install "opencv-python-headless>=4.10,<5" || exit 4
"$PY" -c "import serial" 2>/dev/null || "$PY" -m pip install "pyserial==3.5" || exit 4

mkdir -p models
for entry in "${MODELS[@]}"; do
  read -r folder file sum <<<"$entry"
  model_ok "$file" "$sum" && continue
  curl -fL --retry 3 -o "models/$file.part" "$ZOO/$folder/$file" || exit 4
  echo "$sum  models/$file.part" | sha256sum -c --status ||
    { echo "Checksum mismatch: $file" >&2; exit 4; }
  mv "models/$file.part" "models/$file"
done

"$PY" -m unittest discover -s dashboard || exit 4
echo "Dashboard setup complete."
