"""Face detection, tracking, recognition, enrolment and object detection.

Everything runs on the CPU with OpenCV DNN. No frame is written to disk.
Recognition has no liveness check: a photo of a registered face can match.
"""
from __future__ import annotations

import threading
import time
from collections import Counter, deque
from pathlib import Path

import cv2
import numpy as np

SAMPLES = 8
ENROLL_TIMEOUT = 40
PRESENCE_GAP = 30  # seconds unseen before a person counts as gone
COCO = ("person,bicycle,car,motorcycle,airplane,bus,train,truck,boat,traffic light,"
        "fire hydrant,stop sign,parking meter,bench,bird,cat,dog,horse,sheep,cow,elephant,"
        "bear,zebra,giraffe,backpack,umbrella,handbag,tie,suitcase,frisbee,skis,snowboard,"
        "sports ball,kite,baseball bat,baseball glove,skateboard,surfboard,tennis racket,"
        "bottle,wine glass,cup,fork,knife,spoon,bowl,banana,apple,sandwich,orange,broccoli,"
        "carrot,hot dog,pizza,donut,cake,chair,couch,potted plant,bed,dining table,toilet,"
        "tv,laptop,mouse,remote,keyboard,cell phone,microwave,oven,toaster,sink,refrigerator,"
        "book,clock,vase,scissors,teddy bear,hair drier,toothbrush").split(",")


def iou(a, b) -> float:
    ax, ay, aw, ah = a
    bx, by, bw, bh = b
    w = max(0, min(ax + aw, bx + bw) - max(ax, bx))
    h = max(0, min(ay + ah, by + bh) - max(ay, by))
    union = aw * ah + bw * bh - w * h
    return w * h / union if union > 0 else 0.0


class Track:
    def __init__(self, track_id: int, box) -> None:
        self.id, self.box = track_id, box
        self.missed_since = None
        self.votes = deque(maxlen=5)
        self.person = None
        self.status = "face"  # face | checking | known | unknown
        self.last_check = 0.0
        self.last_saved = 0.0


class Tracker:
    """Greedy overlap tracker. A track survives short detection gaps."""

    def __init__(self, keep_seconds=1.5) -> None:
        self.tracks: list[Track] = []
        self.keep = keep_seconds
        self._next = 1

    def update(self, boxes, now):
        """Return (tracks matched to each box, tracks that expired)."""
        pairs = sorted(((iou(t.box, b), ti, bi) for ti, t in enumerate(self.tracks)
                        for bi, b in enumerate(boxes)), reverse=True)
        used_t, matched = set(), [None] * len(boxes)
        for score, ti, bi in pairs:
            if score < 0.25 or ti in used_t or matched[bi]:
                continue
            used_t.add(ti)
            matched[bi] = self.tracks[ti]
        for ti, track in enumerate(self.tracks):
            if ti not in used_t and track.missed_since is None:
                track.missed_since = now
        expired = [t for t in self.tracks
                   if t.missed_since is not None and now - t.missed_since > self.keep]
        self.tracks = [t for t in self.tracks if t not in expired]
        for bi, box in enumerate(boxes):
            if matched[bi] is None:
                matched[bi] = Track(self._next, box)
                self._next += 1
                self.tracks.append(matched[bi])
            matched[bi].box, matched[bi].missed_since = box, None
        return matched, expired


class Models:
    def __init__(self, folder: Path) -> None:
        def path(name):
            file = folder / name
            if not file.is_file():
                raise FileNotFoundError(f"Missing model: {file}")
            return str(file)

        self.detector = cv2.FaceDetectorYN.create(
            path("face_detection_yunet_2023mar.onnx"), "", (320, 320), 0.8, 0.3, 50)
        self.recognizer = cv2.FaceRecognizerSF.create(
            path("face_recognition_sface_2021dec.onnx"), "")
        self.yolox = cv2.dnn.readNet(path("object_detection_yolox_2022nov.onnx"))
        grids, strides = [], []
        for stride in (8, 16, 32):
            n = 640 // stride
            xs, ys = np.meshgrid(np.arange(n), np.arange(n))
            grids.append(np.stack((xs, ys), 2).reshape(-1, 2))
            strides.append(np.full((n * n, 1), stride))
        self.grid, self.stride = np.concatenate(grids), np.concatenate(strides)

    def faces(self, image) -> np.ndarray:
        self.detector.setInputSize((image.shape[1], image.shape[0]))
        found = self.detector.detect(image)[1]
        return found if found is not None else np.empty((0, 15), np.float32)

    def embed(self, image, face) -> np.ndarray:
        vector = self.recognizer.feature(self.recognizer.alignCrop(image, face)).flatten()
        return vector / (np.linalg.norm(vector) + 1e-9)

    def objects(self, image, threshold=0.5) -> list[tuple]:
        scale = min(640 / image.shape[0], 640 / image.shape[1])
        small = cv2.resize(image, (int(image.shape[1] * scale), int(image.shape[0] * scale)))
        canvas = np.full((640, 640, 3), 114, np.uint8)
        canvas[:small.shape[0], :small.shape[1]] = small
        self.yolox.setInput(cv2.dnn.blobFromImage(canvas, swapRB=True))
        out = self.yolox.forward()[0]
        xy = (out[:, :2] + self.grid) * self.stride
        wh = np.exp(out[:, 2:4]) * self.stride
        scores = out[:, 4:5] * out[:, 5:]
        classes = scores.argmax(1)
        best = scores[np.arange(len(classes)), classes]
        keep = best >= threshold
        boxes = (np.concatenate((xy - wh / 2, wh), 1)[keep] / scale).tolist()
        conf, ids = best[keep].tolist(), classes[keep].tolist()
        picked = cv2.dnn.NMSBoxesBatched(boxes, conf, ids, threshold, 0.5) if boxes else []
        return [([int(v) for v in boxes[i]], COCO[ids[i]], conf[i])
                for i in np.array(picked).reshape(-1)]


class Engine:
    def __init__(self, model_dir: Path, registry) -> None:
        self.model_dir, self.registry = model_dir, registry
        self.toggles = {"faces": False, "recognise": False, "objects": False}
        self.models = None
        self.error = ""
        self.millis = 0
        self._lock = threading.RLock()
        self._frame = None
        self._ready = threading.Event()
        self._stop = threading.Event()
        self._tracker = Tracker()
        self._faces: list[Track] = []
        self._objects: list[tuple] = []
        self._objects_at = 0.0
        self._updated = 0.0
        self._enroll = None
        self.enroll_message = ""
        self._unknown_at = 0.0
        self._present: dict[int, list] = {}  # person id -> [name, last seen]
        self._thread = None

    def set_toggle(self, name: str, on: bool) -> None:
        with self._lock:
            if name not in self.toggles:
                return
            self.toggles[name] = bool(on)
            if name == "recognise" and on:
                self.toggles["faces"] = True
            if name == "faces" and not on:
                self.toggles["recognise"] = False
            if not self.toggles["faces"]:
                self._faces, self._tracker = [], Tracker()
            if not self.toggles["recognise"]:
                for track in self._tracker.tracks:
                    track.person, track.status = None, "face"
                    track.votes.clear()
            if not self.toggles["objects"]:
                self._objects = []

    def enroll(self, name, code, role, consent) -> dict:
        name, code = " ".join(str(name).split())[:40], str(code).strip()[:24]
        if consent is not True:
            return {"ok": False, "message": "The person's consent is required."}
        if not name or not code or role not in ("student", "faculty"):
            return {"ok": False, "message": "Enter a name, an ID and a role."}
        if self.registry.code_exists(code):
            return {"ok": False, "message": f"ID {code} is already registered."}
        with self._lock:
            self._enroll = {"name": name, "code": code, "role": role, "vectors": [],
                            "next": 0.0, "deadline": time.time() + ENROLL_TIMEOUT}
            self.enroll_message = "Look at the camera, then turn your head slightly."
        return {"ok": True, "message": self.enroll_message}

    def cancel_enroll(self) -> None:
        with self._lock:
            if self._enroll:
                self._enroll = None
                self.enroll_message = "Registration cancelled."

    def submit(self, frame) -> None:
        if self._thread is None:
            self._stop.clear()
            self._thread = threading.Thread(target=self._run, daemon=True)
            self._thread.start()
        self._frame = frame  # only the newest frame is kept
        self._ready.set()

    def reset(self) -> None:
        """Stop processing. Called when the camera stops."""
        self._stop.set()
        self._ready.set()
        if self._thread:
            self._thread.join(timeout=5)
        self._thread, self._frame = None, None
        self.cancel_enroll()
        with self._lock:
            self._expire(float("inf"))
            self._tracker, self._faces, self._objects = Tracker(), [], []

    def _run(self) -> None:
        while not self._stop.is_set():
            self._ready.wait(0.5)
            self._ready.clear()
            frame, self._frame = self._frame, None
            if frame is None or self._stop.is_set():
                continue
            try:
                self.process(frame, time.time())
                self.error = ""
            except Exception as error:  # keep the video running
                self.error = f"{type(error).__name__}: {error}"
                self._stop.wait(2)

    def process(self, frame, now: float) -> None:
        with self._lock:
            want = dict(self.toggles)
            enrolling = self._enroll
        if not (any(want.values()) or enrolling):
            return
        if self.models is None:
            self.models = Models(self.model_dir)
        started = time.perf_counter()
        rows = self.models.faces(frame) if want["faces"] or enrolling else []
        if enrolling:
            self._collect(frame, rows, enrolling, now)
        if want["faces"]:
            self._follow(frame, rows, want["recognise"] and not enrolling, now)
        if want["objects"] and now - self._objects_at > 0.7:
            found = self.models.objects(frame)
            with self._lock:
                if self.toggles["objects"]:
                    self._objects, self._objects_at = found, now
        self._updated = now
        self.millis = int((time.perf_counter() - started) * 1000)

    def _collect(self, frame, rows, job, now) -> None:
        with self._lock:
            if self._enroll is not job:
                return
            if now > job["deadline"]:
                self._enroll, self.enroll_message = None, "Timed out. Try again."
                return
            if len(rows) != 1 or rows[0][2] < 90:
                self.enroll_message = "Need exactly one face, close to the camera."
                return
            if now < job["next"]:
                return
        vector = self.models.embed(frame, rows[0])
        other, _ = self.registry.match(vector, threshold=0.5)
        with self._lock:
            if self._enroll is not job:
                return
            if other:
                self._enroll = None
                self.enroll_message = f"This face is already registered as {other['name']}."
                return
            if job["vectors"] and float(np.dot(vector, job["vectors"][0])) < 0.3:
                self.enroll_message = "Face changed. Only one person during registration."
                return
            job["vectors"].append(vector)
            job["next"] = now + 0.6
            self.enroll_message = f"Captured {len(job['vectors'])}/{SAMPLES}"
            if len(job["vectors"]) == SAMPLES:
                person = self.registry.add_person(
                    job["name"], job["code"], job["role"], job["vectors"])
                self.registry.event("REGISTERED", f"{job['name']} ({job['role']})", person)
                self._enroll, self.enroll_message = None, f"Registered {job['name']}."

    def _follow(self, frame, rows, recognise, now) -> None:
        boxes = [tuple(int(v) for v in row[:4]) for row in rows]
        with self._lock:
            matched, expired = self._tracker.update(boxes, now)
        if recognise:
            self._expire(now)
        for track, row in zip(matched, rows):
            if recognise and now - track.last_check > (1.5 if track.status == "known" else 0.3):
                track.last_check = now
                self._vote(track, self.registry.match(self.models.embed(frame, row))[0], now)
            if recognise and track.person:
                self._arrive(track, now)
        with self._lock:
            if self.toggles["faces"]:
                self._faces = matched

    def _vote(self, track, person, now) -> None:
        track.votes.append(person["id"] if person else 0)
        winner, count = Counter(track.votes).most_common(1)[0]
        if count < 3:
            track.status = "known" if track.person else "checking"
            return
        if winner == 0:
            if track.person and count < track.votes.maxlen:
                return  # a turned head must not erase a confirmed identity
            if track.status != "unknown":
                track.person, track.status = None, "unknown"
                if now - self._unknown_at > 30:
                    self._unknown_at = now
                    self.registry.event("REVIEW", "Unregistered face in view")
        elif person and person["id"] == winner:
            if not track.person or track.person["id"] != winner:
                track.last_saved = 0.0
            track.person, track.status = person, "known"

    def _arrive(self, track, now) -> None:
        with self._lock:
            pid, name = track.person["id"], track.person["name"]
            if pid not in self._present:
                self.registry.event("ARRIVED", name, pid)
            self._present[pid] = [name, now]
            if now - track.last_saved > 5:
                track.last_saved = now
                self.registry.seen(pid, now)

    def _expire(self, now) -> None:
        with self._lock:
            for pid, (name, last) in list(self._present.items()):
                if now - last > PRESENCE_GAP:
                    del self._present[pid]
                    self.registry.event("LEFT", name, pid)

    def forget(self, person_id: int) -> None:
        with self._lock:
            self._present.pop(person_id, None)
            for track in self._tracker.tracks:
                if track.person and track.person["id"] == person_id:
                    track.person, track.status = None, "checking"
                    track.votes.clear()
        self.registry.delete_person(person_id)

    def draw(self, image) -> None:
        if time.time() - self._updated > 2:
            return  # never show stale boxes
        with self._lock:
            faces = [(t.box, t.status, t.person, t.id) for t in self._faces
                     if t.missed_since is None]
            objects = list(self._objects)
        for (x, y, w, h), label, score in objects:
            cv2.rectangle(image, (x, y), (x + w, y + h), (255, 180, 60), 1)
            self._label(image, f"{label} {score:.0%}", x, y + h + 14, (255, 180, 60))
        for (x, y, w, h), status, person, track_id in faces:
            colour = {"known": (90, 230, 90), "unknown": (40, 160, 255)}.get(status, (255, 232, 79))
            text = person["name"] if person else {"unknown": "Unregistered",
                                                  "checking": "Checking"}.get(status, "Face")
            for dx, dy, sx, sy in ((0, 0, 1, 1), (w, 0, -1, 1), (0, h, 1, -1), (w, h, -1, -1)):
                corner = (x + dx, y + dy)
                cv2.line(image, corner, (x + dx + sx * w // 4, y + dy), colour, 2)
                cv2.line(image, corner, (x + dx, y + dy + sy * h // 4), colour, 2)
            self._label(image, f"#{track_id} {text}", x, y - 6, colour)

    @staticmethod
    def _label(image, text, x, y, colour) -> None:
        text = text.encode("ascii", "replace").decode()
        cv2.putText(image, text, (max(x, 0), max(y, 12)), cv2.FONT_HERSHEY_SIMPLEX,
                    0.5, colour, 1, cv2.LINE_AA)

    def state(self) -> dict:
        with self._lock:
            visible = [t for t in self._faces if t.missed_since is None]
            return {
                "toggles": dict(self.toggles),
                "present": [[t.person["name"], t.person["role"]] for t in visible if t.person],
                "faces": len(visible),
                "unknown": sum(t.status == "unknown" for t in visible),
                "objects": sorted(Counter(o[1] for o in self._objects).items()),
                "enrolling": self._enroll is not None,
                "message": self.enroll_message,
                "error": self.error,
                "millis": self.millis,
            }
