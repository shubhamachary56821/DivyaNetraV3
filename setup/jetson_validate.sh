#!/usr/bin/env bash
# Read-only Jetson readiness & CMake validation helper
set -u -o pipefail

HERE=$(cd "$(dirname "$(readlink -f "${BASH_SOURCE[0]}")")" && pwd)
ROOT=$(cd "$HERE/.." && pwd)

"$HERE/detect_environment.sh" || true
echo
echo "== CUDA / TensorRT / GStreamer =="
command -v nvcc >/dev/null 2>&1 && nvcc --version | head -n1 || echo "nvcc: missing"
command -v trtexec >/dev/null 2>&1 && echo "trtexec: present" || echo "trtexec: missing"
pkg-config --modversion opencv4 2>/dev/null || echo "opencv4: missing"
echo
echo "== Recommended Jetson build (-j4 to protect RAM/microSD) =="
echo "cmake -S \"$ROOT\" -B \"$ROOT/build-jetson\" -DCMAKE_BUILD_TYPE=Release"
echo "cmake --build \"$ROOT/build-jetson\" -j4"
echo "ctest --test-dir \"$ROOT/build-jetson\" --output-on-failure"
