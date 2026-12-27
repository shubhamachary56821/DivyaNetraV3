"""Reads the ESP32 sensor node over USB serial and links fingerprint slots to people."""
from __future__ import annotations

import glob
import json
import threading
import time

FINGER_GAP = 30      # seconds before the same person is logged again
CLIMATE_STALE = 10
ENROLL_TIMEOUT = 45
REPLY_TIMEOUT = 5
OLD_SKETCH = "The board did not answer. Upload the new sketch to it."
STAGES = {"place_finger": "Place your finger on the sensor.",
          "remove_finger": "Lift your finger.",
          "place_again": "Place the same finger again."}


class Esp32:
    def __init__(self, registry) -> None:
        self.registry = registry
        self.enabled = False
        self.status = "off"
        self.message = ""
        self.finger = None      # True: finger on the sensor, None: not reported
        self.scan = None        # (ok | bad | info, text) of the latest scan
        self.scans: list[list[str]] = []
        self.step = 0           # enrolment step shown on the dashboard
        self._climate = None
        self._climate_at = 0.0
        self._climate_error = ""
        self._pending = None  # (person_id, started)
        self._logged: dict[int, float] = {}
        self._answered = True
        self._port = None
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._thread = None

    # connection
    def set_enabled(self, on: bool) -> None:
        if on == self.enabled:
            return
        self.enabled = on
        if on:
            self._stop.clear()
            self.status = "connecting"
            self._thread = threading.Thread(target=self._run, daemon=True)
            self._thread.start()
        else:
            self._stop.set()
            if self._thread:
                self._thread.join(timeout=3)
            self.status, self._pending, self._climate = "off", None, None
            self.finger, self.scan, self.step, self.message = None, None, 0, ""

    def _open(self):
        import serial  # imported late so the dashboard runs without pyserial

        ports = sorted(glob.glob("/dev/ttyUSB*") + glob.glob("/dev/ttyACM*"))
        if not ports:
            raise OSError("no USB serial port found")
        port = serial.Serial(baudrate=115200, timeout=0.5, write_timeout=2, exclusive=True)
        port.port, port.dtr, port.rts = ports[0], False, False
        port.open()
        return port

    def _run(self) -> None:
        while not self._stop.is_set():
            try:
                with self._open() as port:
                    self._port = port
                    self.status = f"connected on {port.port}"
                    asked = 0.0
                    heard = False
                    while not self._stop.is_set():
                        if not heard and time.time() - asked > 3:
                            self.send("S")
                            asked = time.time()
                        line = port.readline()
                        if line:
                            try:
                                heard = self.handle(line.decode("utf-8", "replace")) or heard
                            except Exception as error:  # one bad line must not stop the reader
                                self.message = f"Sensor data error: {error}"[:120]
            except ImportError:
                self.status = "pyserial is not installed"
                return
            except (OSError, ValueError) as error:  # SerialException is an OSError
                self.status = f"not connected: {error}"[:120]
            finally:
                self._port, self.finger = None, None
            self._stop.wait(3)

    def send(self, command: str) -> bool:
        with self._lock:
            if not self._port:
                return False
            try:
                self._port.write((command + "\n").encode())
                return True
            except (OSError, ValueError):
                return False

    # incoming lines
    def handle(self, line: str, now: float | None = None) -> bool:
        now = time.time() if now is None else now
        try:
            data = json.loads(line.strip())
            kind = data["type"]
        except (ValueError, KeyError, TypeError):
            return False  # boot text or a half line
        if kind == "telemetry":
            if "error" in data:
                self._climate, self._climate_error = None, str(data["error"])[:60]
            elif isinstance(data.get("temp_c"), (int, float)):
                self._climate = (data["temp_c"], data.get("humidity_pct"))
                self._climate_at, self._climate_error = now, ""
        elif kind == "status":
            self.message = (f"Fingerprint sensor ready, {data.get('templates', 0)} stored."
                            if data.get("ok") else "Fingerprint sensor not responding.")
        elif kind == "finger":
            self.finger = data.get("present") is True
        elif kind == "auth":
            self._auth(data, now)
        elif kind == "enroll":
            self._enrolled(data)
        return True

    def _auth(self, data, now) -> None:
        if data.get("status") != "matched":
            return self._scanned("bad", "Not recognised", now)
        slot = int(data.get("id", 0))
        person = self.registry.finger_owner(slot)
        if not person:
            return self._scanned("bad", f"Slot {slot} is not linked to anyone", now)
        name = person["name"]
        if now - self._logged.get(person["id"], 0) < FINGER_GAP:
            return self._scanned("info", f"{name}: already recorded just now", now)
        self._logged[person["id"]] = now
        self.registry.seen(person["id"], now)
        inside = self.registry.lab_toggle(person["id"], now) == "IN"
        self.registry.event("ENTRY" if inside else "EXIT", name, person["id"])
        self._scanned("ok", f"{name}: {'entered' if inside else 'left'} the lab", now)

    def _scanned(self, kind: str, text: str, now: float) -> None:
        self.scan = (kind, text)
        self.scans = [[time.strftime("%H:%M:%S", time.localtime(now)), text]] + self.scans[:29]

    def _enrolled(self, data) -> None:
        self._answered = True
        if "stage" in data:
            self.message = STAGES.get(data["stage"], "")
            self.step = list(STAGES).index(data["stage"]) + 1 if data["stage"] in STAGES else 0
            return
        pending, self._pending = self._pending, None
        self.step = 0
        if data.get("status") == "exists":
            slot = int(data["id"])
            owner = self.registry.finger_owner(slot)
            if owner:
                self.message = f"That finger already belongs to {owner['name']}."
                return
            data = {"status": "ok", "id": slot}  # stored earlier but linked to nobody
        if data.get("status") != "ok":
            self.message = f"Not added: {data.get('reason', 'failed')}."
            return
        slot = int(data["id"])
        if pending and any(p["id"] == pending[0] for p in self.registry.people()):
            self.registry.link_finger(slot, pending[0])
            self.step = 4
            self.message = f"Fingerprint added (slot {slot}). Lift your finger, then scan to test."
        else:
            self.send(f"D:{slot}")  # nobody to link it to

    # dashboard actions
    def enroll(self, person_id: int, consent: bool) -> dict:
        if consent is not True:
            return {"ok": False, "message": "The person must agree first."}
        if not any(p["id"] == int(person_id) for p in self.registry.people()):
            return {"ok": False, "message": "Choose a registered person."}
        if self._pending and time.time() - self._pending[1] < ENROLL_TIMEOUT:
            return {"ok": False, "message": "An enrolment is already running."}
        self._pending = (int(person_id), time.time())
        if not self.send("N"):
            self._pending = None
            return {"ok": False, "message": "Turn on ESP32 sensors and wait for it to connect."}
        self.message, self.step = "Starting...", 0
        self._answered = False
        return {"ok": True, "message": self.message}

    def forget(self, person_id: int) -> str:
        """Erase this person's templates. Returns a warning if that was not possible."""
        left = [s for s in self.registry.finger_slots(person_id) if not self.send(f"D:{s}")]
        self._logged.pop(person_id, None)
        if left:
            return f"Sensor offline: fingerprint slot(s) {left} are still stored on it."
        return ""

    def state(self) -> dict:
        if (not self._answered and self._pending
                and time.time() - self._pending[1] > REPLY_TIMEOUT):
            self._pending, self._answered, self.message = None, True, OLD_SKETCH
        fresh = self._climate and time.time() - self._climate_at < CLIMATE_STALE
        return {"status": self.status, "message": self.message,
                "connected": self.status.startswith("connected"),
                "finger": self.finger, "scan": self.scan, "scans": self.scans, "step": self.step,
                "temp_c": self._climate[0] if fresh else None,
                "humidity": self._climate[1] if fresh else None,
                "climate_error": self._climate_error,
                "inside": self.registry.lab_inside(time.time()) if self.enabled else []}
