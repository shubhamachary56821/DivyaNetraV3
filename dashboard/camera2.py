from __future__ import annotations

import base64
import os
import threading
import time
from pathlib import Path
import cv2

ROOT = Path(__file__).resolve().parent.parent
ENV_FILE = ROOT / ".env"
STATE_FILE = ROOT / "data" / "dashboard" / "camera2.json"


def _load_env_url() -> str:
    if os.environ.get("DN_PHONE_CAM_URL"):
        return os.environ["DN_PHONE_CAM_URL"].strip()
    if ENV_FILE.exists():
        for line in ENV_FILE.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if line.startswith("DN_PHONE_CAM_URL="):
                return line.split("=", 1)[1].strip().strip('"').strip("'")
    return ""


class SecondaryCamera:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._cap: cv2.VideoCapture | None = None
        self._running = False
        self._role = "door"
        self._url = _load_env_url()
        self._last_error = ""
        self._last_jpeg_b64 = ""
        self._last_frame_ms = 0
        self._dims = "0x0"

    def status(self) -> dict:
        with self._lock:
            return {
                "running": self._running,
                "role": self._role,
                "has_url": bool(self._url),
                "dims": self._dims,
                "error": self._last_error,
                "frame_b64": self._last_jpeg_b64,
                "age_ms": max(0, int(time.time() * 1000) - self._last_frame_ms)
                if self._last_frame_ms
                else -1,
            }

    def start(self, url: str = "", role: str = "door") -> dict:
        clean_url = (url or _load_env_url()).strip()
        clean_role = role if role in ("door", "room") else "door"
        if not clean_url:
            with self._lock:
                self._last_error = "Set DN_PHONE_CAM_URL in .env or enter the stream URL."
            return self.status()

        self.stop()
        with self._lock:
            self._url = clean_url
            self._role = clean_role
            self._last_error = ""
            self._stop.clear()
            self._running = True
            self._thread = threading.Thread(target=self._loop, daemon=True)
            self._thread.start()
        return self.status()

    def stop(self) -> dict:
        self._stop.set()
        t = None
        with self._lock:
            t = self._thread
            self._thread = None
            self._running = False
        if t and t.is_alive():
            t.join(timeout=2.0)
        with self._lock:
            if self._cap is not None:
                self._cap.release()
                self._cap = None
        return self.status()

    def _loop(self) -> None:
        cap = cv2.VideoCapture(self._url)
        if not cap.isOpened():
            with self._lock:
                self._last_error = "OpenCV could not open Wi-Fi camera stream."
                self._running = False
            cap.release()
            return

        with self._lock:
            self._cap = cap

        fail_count = 0
        while not self._stop.is_set():
            ok, frame = cap.read()
            if not ok or frame is None:
                fail_count += 1
                if fail_count >= 15:
                    with self._lock:
                        self._last_error = "Lost frames from Wi-Fi camera."
                        self._running = False
                    break
                time.sleep(0.15)
                continue

            fail_count = 0
            h, w = frame.shape[:2]
            if w > 960:
                scale = 960.0 / w
                frame = cv2.resize(frame, (960, max(1, int(h * scale))))

            ok_jpg, buf = cv2.imencode(".jpg", frame, [int(cv2.IMWRITE_JPEG_QUALITY), 70])
            if ok_jpg:
                b64 = base64.b64encode(buf.tobytes()).decode("ascii")
                with self._lock:
                    self._dims = f"{w}x{h}"
                    self._last_jpeg_b64 = b64
                    self._last_frame_ms = int(time.time() * 1000)
                    self._last_error = ""

            time.sleep(0.08)

        cap.release()
        with self._lock:
            self._cap = None
            self._running = False
