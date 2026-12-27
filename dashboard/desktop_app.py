from __future__ import annotations

import base64
import json
import subprocess
import threading
from pathlib import Path

import webview
try:
    from .camera2 import SecondaryCamera
except ImportError:
    from camera2 import SecondaryCamera

from esp32 import Esp32
from github import GitHub
from notify import Telegram
from registry import Registry
from tasks import Tasks
from telemetry import Telemetry
from vision import Engine

ROOT = Path(__file__).resolve().parent.parent
BIN = ROOT / "build" / "app" / "divyanetra"
BASE_CFG = ROOT / "config" / "settings.json"
LAPTOP_CFG = ROOT / "config" / "settings.laptop.json"
DATA_DIR = ROOT / "data" / "dashboard"  # ignored by Git
REPORT_PATH = DATA_DIR / "report.json"
DB_PATH = DATA_DIR / "events.db"
PEOPLE_DB = DATA_DIR / "people.db"
MODEL_DIR = ROOT / "models"


def camera_index() -> int:
    index = 0
    for path in (BASE_CFG, LAPTOP_CFG):  # laptop file overrides the base
        try:
            index = json.loads(path.read_text())["cameras"]["camera_a"]["device_index"]
        except (OSError, ValueError, KeyError, TypeError):
            pass
    return index


class CameraFeed:
    """Live preview held in memory only. Nothing is written to disk."""

    def __init__(self, engine) -> None:
        self._engine = engine
        self._thread = None
        self._stop = threading.Event()
        self.frame = None
        self.message = "Camera off"

    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._stop = threading.Event()
        self.message = "Starting camera..."
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        if self._thread:
            self._thread.join(timeout=3)
        self._engine.reset()
        self.frame = None
        self.message = "Camera off"

    def _run(self) -> None:
        try:
            import cv2
        except ImportError:
            self.message = "OpenCV is missing from dashboard/.venv"
            return
        capture = cv2.VideoCapture(camera_index(), cv2.CAP_V4L2)
        try:
            while not self._stop.is_set():
                ok, image = capture.read()
                if not ok:
                    self.message = "No frame: camera busy or unavailable"
                    break
                self._engine.submit(image.copy())
                self._engine.draw(image)
                ok, jpeg = cv2.imencode(".jpg", image, [cv2.IMWRITE_JPEG_QUALITY, 75])
                if ok and not self._stop.is_set():
                    self.frame = "data:image/jpeg;base64," + base64.b64encode(jpeg.tobytes()).decode()
                    self.message = f"LIVE {image.shape[1]}x{image.shape[0]}"
                self._stop.wait(0.05)
        finally:
            capture.release()
            self.frame = None


class Bridge:
    def __init__(self) -> None:
        self.cam2 = SecondaryCamera()
        self._busy = threading.Lock()
        self._registry = Registry(PEOPLE_DB)
        self._engine = Engine(MODEL_DIR, self._registry)
        self._telegram = Telegram(ROOT / ".env")
        self._registry.listener = self._telegram.event
        self._esp32 = Esp32(self._registry)
        self._tasks = Tasks(self._registry, GitHub(ROOT / ".env"), self._telegram)
        self._feed = CameraFeed(self._engine)
        self._telemetry = Telemetry(ROOT)
        self._telemetry_lock = threading.Lock()

    def get_static(self) -> dict:
        return self._telemetry.static()

    def get_live(self) -> dict:
        with self._telemetry_lock:
            return self._telemetry.live()

    def set_camera(self, on: bool) -> None:
        if on is True:
            self._feed.start()
        else:
            self._feed.stop()

    def get_frame(self) -> dict:
        return {"frame": self._feed.frame, "message": self._feed.message}

    def set_toggle(self, name: str, on: bool) -> None:
        if name == "telegram":
            self._telegram.set_enabled(on is True)
        elif name == "esp32":
            self._esp32.set_enabled(on is True)
        else:
            self._engine.set_toggle(str(name), on is True)

    def enroll(self, name: str, code: str, role: str, consent: bool) -> dict:
        if not self._feed.frame:
            return {"ok": False, "message": "Start the camera first."}
        return self._engine.enroll(name, code, role, consent)

    def cancel_enroll(self) -> None:
        self._engine.cancel_enroll()

    def vision_state(self) -> dict:
        state = self._engine.state()
        state["toggles"]["telegram"] = self._telegram.enabled
        state["toggles"]["esp32"] = self._esp32.enabled
        return {**state, "telegram": self._telegram.status, "sensors": self._esp32.state(),
                "events": self._registry.recent_events(),
                "people": self._registry.people(),
                "tasks": self._registry.tasks()}

    def add_fingerprint(self, person_id: int, consent: bool) -> dict:
        return self._esp32.enroll(person_id, consent)

    def assign_task(self, person_id: int, title: str, due: str, user: str) -> dict:
        return self._tasks.assign(person_id, title, due, user)

    def check_task(self, task_id: int) -> dict:
        return self._tasks.check(task_id)

    def delete_person(self, person_id: int) -> str:
        warning = self._esp32.forget(int(person_id))  # before the links are removed
        self._engine.forget(int(person_id))
        return warning

    def export_attendance(self) -> str:
        return str(self._registry.export_visits(DATA_DIR))

    def get_report(self) -> dict:
        try:
            return json.loads(REPORT_PATH.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}

    def run_smoke(self, use_camera: bool = False) -> dict:
        if not self._busy.acquire(blocking=False):
            return {"report": self.get_report(), "log": "A check is already running."}
        try:
            if not BIN.exists():
                return {"report": {}, "log": f"Missing binary: {BIN}"}
            DATA_DIR.mkdir(parents=True, exist_ok=True)
            args = [str(BIN), "--config", str(BASE_CFG)]
            if LAPTOP_CFG.exists():
                args += ["--override", str(LAPTOP_CFG)]
            args += ["--db", str(DB_PATH), "--report-json", str(REPORT_PATH)]
            if use_camera is True:
                self._feed.stop()  # only one program can hold the camera
                args.append("--smoke-camera")
            try:
                proc = subprocess.run(args, capture_output=True, text=True,
                                      timeout=60, check=False)
                result = "OK" if proc.returncode == 0 else f"FAILED (exit {proc.returncode})"
                log = f"{result}\n{(proc.stdout + proc.stderr).strip()}"
            except (OSError, subprocess.TimeoutExpired) as error:
                log = f"FAILED: {error}"
            return {"report": self.get_report(), "log": log}
        finally:
            self._busy.release()

    def _close(self) -> None:
        self._feed.stop()
        self._esp32.set_enabled(False)


def main() -> None:
    bridge = Bridge()
    html_file = Path(__file__).resolve().parent / "index.html"
    webview.create_window("DivyaNetra V2", url=html_file.as_uri(), js_api=bridge,
                          width=1280, height=800, maximized=True, min_size=(900, 600),
                          background_color="#02070d")
    try:
        webview.start(debug=False)
    finally:
        bridge._close()


if __name__ == "__main__":
    main()

    def start_camera2(self, url: str = "", role: str = "door") -> dict:
        return self.cam2.start(url=url, role=role)

    def stop_camera2(self) -> dict:
        return self.cam2.stop()

    def get_camera2_status(self) -> dict:
        return self.cam2.status()
