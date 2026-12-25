# Hardware Audit (2026-12-25)

## Development host (measured)
- Zorin OS 18.2, x86_64, kernel 7.0.0-44-generic
- AMD Ryzen 5 5500U, 6 cores / 12 threads
- RAM: 13 GiB visible, 4.7 GiB available at audit time, 2 GiB swap
- Disk: ext4 on NVMe, 103 GB free
- GPU: AMD integrated (amdgpu). No CUDA, no TensorRT.
- Camera: built-in, /dev/video0 and /dev/video1; user is in group video

## Deployment target (stated, not yet audited)
- Jetson Orin Nano Super, ARM64, 8 GB, microSD
- README expects two Logitech C170 USB cameras; ESP32 planned

## Implications
- CPU inference on the laptop. Build with -j4.
- Limit logging and database writes on the microSD.
- JetPack, CUDA, OpenCV and CMake versions on the Jetson: unknown.
