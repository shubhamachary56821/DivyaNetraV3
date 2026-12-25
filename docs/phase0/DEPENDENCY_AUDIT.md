# Dependency Audit (2026-12-25)

## Present
g++ 13.3.0, make 4.3, CMake 4.3.2 (PATH) and 3.28.3 (APT), ninja 1.11.1,
git 2.43.0, gdb 15.1, build-essential, pkg-config, libsqlite3-dev,
v4l-utils, python3-venv

## Proposed APT installs (Phase 1, needs approval)
libopencv-dev (4.6.0), nlohmann-json3-dev, libgtest-dev,
libgstreamer1.0-dev, libgstreamer-plugins-base1.0-dev, sqlite3
Size: to be measured with an APT simulation before installing.
libgstreamer-plugins-base1.0-dev was not checked in the audit.

## Python
- pyenv 3.10.11: cv2 5.0.0, numpy 1.26.4, pytest 9.0.3
- System 3.12.3: no cv2, numpy or pytest
- Plan: project virtual environment for Python tools. No global pip installs.
- Do not rely on OpenCV 5 features; the Jetson version is unknown.
