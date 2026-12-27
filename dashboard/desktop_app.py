from __future__ import annotations

import json
import os
import subprocess
import threading
from pathlib import Path

import webview

# Keep a lost phone stream from filling the terminal. Set before OpenCV loads.
os.environ.setdefault("OPENCV_LOG_LEVEL", "SILENT")
os.environ.setdefault("OPENCV_FFMPEG_LOGLEVEL", "-8")

from camera import CameraFeed, TaggedRegistry
from esp32 import Esp32
from github import GitHub
from notify import Telegram, load_env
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


class Bridge:
    def __init__(self) -> None:
        self._busy = threading.Lock()
        self._registry = Registry(PEOPLE_DB)
        self._engine = Engine(MODEL_DIR, self._registry)
        self._telegram = Telegram(ROOT / ".env")
        self._registry.listener = self._telegram.event
        self._esp32 = Esp32(self._registry)
        self._tasks = Tasks(self._registry, GitHub(ROOT / ".env"), self._telegram)
        self._feed = CameraFeed(self._engine, camera_index)
        self._engine_b = Engine(MODEL_DIR, TaggedRegistry(self._registry, "phone"))
        self._feed_b = CameraFeed(self._engine_b,
                                  lambda: load_env(ROOT / ".env").get("CAMERA_B_URL") or None)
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

    def set_camera_b(self, on: bool) -> None:
        if on is True:
            self._feed_b.start()
        else:
            self._feed_b.stop()

    def get_frame_b(self) -> dict:
        return {"frame": self._feed_b.frame, "message": self._feed_b.message}

    def set_toggle_b(self, name: str, on: bool) -> None:
        self._engine_b.set_toggle(str(name), on is True)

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
        return {**state, "b": self._engine_b.state(), "telegram": self._telegram.status, "sensors": self._esp32.state(),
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
        self._engine_b.forget(int(person_id))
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
        self._feed_b.stop()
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
