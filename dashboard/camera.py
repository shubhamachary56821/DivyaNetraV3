"""Camera previews held in memory only, plus helpers for the second camera."""
from __future__ import annotations

import base64
import threading
import time

NETWORK_WIDTH = 1280  # larger phone frames are shrunk to save CPU


class TaggedRegistry:
    """The registry as seen by one camera: its events carry the camera name."""

    def __init__(self, registry, tag: str) -> None:
        self._registry, self.tag = registry, tag

    def __getattr__(self, name):
        return getattr(self._registry, name)

    def event(self, kind, detail, person_id=None):
        return self._registry.event(kind, f"{detail} @ {self.tag}", person_id)


class CameraFeed:
    """source() returns a device index (local) or a stream address (network).
    A stream address can hold a password, so it is never put into a message."""

    def __init__(self, engine, source) -> None:
        self._engine, self._source = engine, source
        self._thread = None
        self._stop = threading.Event()
        self.frame = None
        self.message = "Camera off"

    def start(self) -> None:
        if self._thread and self._thread.is_alive() and not self._stop.is_set():
            return
        self._stop = threading.Event()
        self.message = "Starting camera..."
        self._thread = threading.Thread(target=self._run, args=(self._stop,), daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        if self._thread:
            self._thread.join(timeout=7)
        self._engine.reset()
        self.frame = None
        self.message = "Camera off"

    @staticmethod
    def _open(cv2, source):
        if isinstance(source, int):
            capture = cv2.VideoCapture(source, cv2.CAP_V4L2)
            # Ask for HD; a camera that cannot do it keeps its own size.
            capture.set(cv2.CAP_PROP_FOURCC, cv2.VideoWriter_fourcc(*"MJPG"))
            capture.set(cv2.CAP_PROP_FRAME_WIDTH, 1280)
            capture.set(cv2.CAP_PROP_FRAME_HEIGHT, 720)
            return capture
        return cv2.VideoCapture(source, cv2.CAP_FFMPEG,
                                [cv2.CAP_PROP_OPEN_TIMEOUT_MSEC, 5000,
                                 cv2.CAP_PROP_READ_TIMEOUT_MSEC, 5000])

    def _run(self, stop) -> None:
        try:
            import cv2
        except ImportError:
            self.message = "OpenCV is missing from dashboard/.venv"
            return
        source = self._source()
        if source is None:
            self.message = "Starting failed: CAMERA_B_URL is missing in .env"
            return
        network = not isinstance(source, int)
        capture = self._open(cv2, source)
        shown = 0.0
        try:
            while not stop.is_set():
                ok, image = capture.read()
                if not ok:
                    self.frame = None
                    if not network:
                        self.message = "No frame: camera busy or unavailable"
                        break
                    self.message = "Starting again: no picture from the phone"
                    capture.release()
                    if stop.wait(2):
                        break
                    capture = self._open(cv2, source)
                    continue
                # A stream is read at full speed so it does not lag, but shown less often.
                if network and time.time() - shown < 0.08:
                    continue
                shown = time.time()
                if network and image.shape[1] > NETWORK_WIDTH:
                    scale = NETWORK_WIDTH / image.shape[1]
                    image = cv2.resize(image, None, fx=scale, fy=scale)
                self._engine.submit(image.copy())
                self._engine.draw(image)
                ok, jpeg = cv2.imencode(".jpg", image, [cv2.IMWRITE_JPEG_QUALITY, 82])
                if ok and not stop.is_set():
                    self.frame = "data:image/jpeg;base64," + base64.b64encode(jpeg.tobytes()).decode()
                    self.message = f"LIVE {image.shape[1]}x{image.shape[0]}"
                if not network:
                    stop.wait(0.05)
        finally:
            capture.release()
            self.frame = None
