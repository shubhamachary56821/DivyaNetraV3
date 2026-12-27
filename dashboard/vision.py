"""Face detection, tracking, recognition, enrolment and object detection.

Everything runs on the CPU with OpenCV DNN. No frame is written to disk.
A face counts as present only after it turns (a flat photo cannot) and the
anti-spoof model does not call it a photo. A replayed video could still pass.
"""
from __future__ import annotations

import threading
import time
from collections import Counter, deque
from pathlib import Path

import cv2
import numpy as np

import body
import liveness

SAMPLES = 8
ENROLL_TIMEOUT = 40
HEAD_LIMIT = 20  # seconds a name may be held by the head alone
PRESENCE_GAP = 30  # seconds unseen before a person counts as gone
COCO = ("person,bicycle,car,motorcycle,airplane,bus,train,truck,boat,traffic light,"
        "fire hydrant,stop sign,parking meter,bench,bird,cat,dog,horse,sheep,cow,elephant,"
        "bear,zebra,giraffe,backpack,umbrella,handbag,tie,suitcase,frisbee,skis,snowboard,"
        "sports ball,kite,baseball bat,baseball glove,skateboard,surfboard,tennis racket,"
        "bottle,wine glass,cup,fork,knife,spoon,bowl,banana,apple,sandwich,orange,broccoli,"
        "carrot,hot dog,pizza,donut,cake,chair,couch,potted plant,bed,dining table,toilet,"
        "tv,laptop,mouse,remote,keyboard,cell phone,microwave,oven,toaster,sink,refrigerator,"
        "book,clock,vase,scissors,teddy bear,hair drier,toothbrush").split(",")


def inside(box, person) -> float:
    """Share of box that lies within the person box."""
    w = min(box[0] + box[2], person[0] + person[2]) - max(box[0], person[0])
    h = min(box[1] + box[3], person[1] + person[3]) - max(box[1], person[1])
    return max(w, 0) * max(h, 0) / max(box[2] * box[3], 1)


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
        self.face_at = 0.0
        self.real = liveness.Verdict()
        self.live_at = 0.0
        self.reviewed = False
        self.anchor = None  # head position inside the person box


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
        self.liveness = liveness.Liveness(folder)
        self.yolox = cv2.dnn.readNet(path("object_detection_yolox_2022nov.onnx"))
        grids, strides = [], []
        for stride in (8, 16, 32):
            n = 640 // stride
            xs, ys = np.meshgrid(np.arange(n), np.arange(n))
            grids.append(np.stack((xs, ys), 2).reshape(-1, 2))
            strides.append(np.full((n * n, 1), stride))
        self.grid, self.stride = np.concatenate(grids), np.concatenate(strides)

    def faces(self, image) -> np.ndarray:
        # Detect on a smaller copy: faster, and YuNet misses very large faces.
        scale = min(1.0, 640 / image.shape[1])
        small = image if scale == 1.0 else cv2.resize(image, None, fx=scale, fy=scale)
        self.detector.setInputSize((small.shape[1], small.shape[0]))
        found = self.detector.detect(small)[1]
        if found is None:
            return np.empty((0, 15), np.float32)
        found = found.copy()
        found[:, :14] /= scale  # back to full-size coordinates for the other models
        return found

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
        self.toggles = {"faces": False, "recognise": False, "objects": False, "body": False}
        self.models = None
        self.pose = None
        self._gate = liveness.PersonGate()
        self._spoof_at = 0.0
        self._people: list[tuple] = []  # person boxes
        self._bodies: list[np.ndarray] = []
        self._posture: dict[int, list] = {}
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
            if not self.toggles["body"]:
                self._bodies, self._posture = [], {}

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
                            "next": 0.0, "deadline": time.time() + ENROLL_TIMEOUT,
                            "turn": liveness.TurnCheck()}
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
            self._people, self._bodies, self._posture = [], [], {}
            self._gate = liveness.PersonGate()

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
        if (want["objects"] or want["body"]) and now - self._objects_at > 0.7:
            found = self.models.objects(frame)
            persons = [o for o in found if o[1] == "person"]
            faces_now = rows if want["faces"] else self.models.faces(frame)
            photos = [t.box for t in self._tracker.tracks if t.real.value is False]
            faces_now = [f for f in faces_now
                         if not any(iou(tuple(f[:4]), p) > 0.4 for p in photos)]
            alive = self._gate.update(frame, [o[0] for o in persons], faces_now, now)
            static = [o for o, ok in zip(persons, alive) if not ok]
            found = [o if o not in static else (o[0], "static shape", o[2]) for o in found]
            with self._lock:
                self._objects_at = now
                self._people = [o[0] for o, ok in zip(persons, alive) if ok][:3]
                if self.toggles["objects"]:
                    self._objects = found
        heads = self._bodies_step(frame) if want["body"] else []
        if want["faces"]:
            self._follow(frame, rows, heads, want["recognise"] and not enrolling, now)
        if want["body"]:
            self._watch_posture(now)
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
            turned = job["turn"].add(rows[0], now)
            if len(job["vectors"]) == SAMPLES:
                if turned:
                    self._save(job)
                return
            if now < job["next"]:
                return
        if self.models.liveness.score(frame, rows[0]) <= 0.2:
            self.enroll_message = "This looks like a photo or screen. Use a real face, in good light."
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
                if job["turn"].passed:
                    self._save(job)
                else:
                    self.enroll_message = "Now slowly turn your head to one side."

    def _save(self, job) -> None:
        person = self.registry.add_person(
            job["name"], job["code"], job["role"], job["vectors"])
        self.registry.event("REGISTERED", f"{job['name']} ({job['role']})", person)
        self._enroll, self.enroll_message = None, f"Registered {job['name']}."

    def _bodies_step(self, frame) -> list:
        if self.pose is None:
            self.pose = body.Pose(self.model_dir)
        bodies = [p for p in (self.pose.run(frame, box) for box in self._people)
                  if p is not None]
        with self._lock:
            if self.toggles["body"]:
                self._bodies = bodies
        return [h for h in (body.head_box(p) for p in bodies) if h]

    def _watch_posture(self, now) -> None:
        """Log stand, sit and raised hand for recognised people."""
        with self._lock:
            for points in self._bodies:
                head = body.head_box(points)
                track = next((t for t in self._tracker.tracks if head and t.person
                              and t.missed_since is None and iou(t.box, head) > 0.15), None)
                if not track or not track.real.value:
                    continue
                pid, name = track.person["id"], track.person["name"]
                seen = (body.posture(points), body.hand_raised(points))
                state = self._posture.setdefault(pid, [seen, 0, "unknown", False])
                state[1] = state[1] + 1 if seen == state[0] else 1
                state[0] = seen
                if state[1] < 4:
                    continue  # must be steady before it counts
                pose_now, raised = seen
                if pose_now != "unknown" and pose_now != state[2]:
                    if state[2] != "unknown":
                        kind = "STOOD UP" if pose_now == "standing" else "SAT DOWN"
                        self.registry.event(kind, name, pid)
                    state[2] = pose_now
                if raised and not state[3]:
                    self.registry.event("HAND UP", name, pid)
                state[3] = raised

    def _follow(self, frame, rows, heads, recognise, now) -> None:
        boxes = [tuple(int(v) for v in row[:4]) for row in rows]
        with self._lock:
            people = list(self._people) if self.toggles["body"] else []
            faces = len(boxes)
            # A head may continue an existing face track, never start a new one.
            for head in heads:
                if any(iou(head, box) > 0.15 for box in boxes):
                    continue
                if any(iou(head, t.box) >= 0.25 and now - t.face_at < HEAD_LIMIT
                       for t in self._tracker.tracks):
                    boxes.append(head)
            # No face and no pose head: place the head from the person box.
            for t in self._tracker.tracks:
                if not t.anchor or now - t.face_at >= HEAD_LIMIT:
                    continue
                if any(iou(t.box, box) > 0.15 for box in boxes):
                    continue
                rx, ry, rw, rh = t.anchor
                for px, py, pw, ph in people:
                    guess = (int(px + rx * pw), int(py + ry * ph), int(rw * pw), int(rh * ph))
                    if iou(guess, t.box) >= 0.25:
                        boxes.append(guess)
                        break
            matched, expired = self._tracker.update(boxes, now)
        if recognise:
            self._expire(now)
        for track in matched[faces:]:
            if recognise and track.person and track.real.value:
                self._arrive(track, now)
        for track, row in zip(matched, rows):
            track.face_at = now
            for px, py, pw, ph in people:
                if inside(track.box, (px, py, pw, ph)) > 0.8:
                    track.anchor = ((track.box[0] - px) / pw, (track.box[1] - py) / ph,
                                    track.box[2] / pw, track.box[3] / ph)
                    break
            if recognise and now - track.last_check > (1.5 if track.status == "known" else 0.3):
                track.last_check = now
                self._vote(track, self.registry.match(self.models.embed(frame, row))[0], now)
            track.real.look(row, now)
            if now - track.live_at >= 0.25:
                track.live_at = now
                track.real.hint = liveness.usable(frame, row)
                if not track.real.hint:
                    if track.real.add(self.models.liveness.score(frame, row)) is False:
                        self._photo(track, now)
            if recognise and track.person and track.real.value:
                self._arrive(track, now)
        with self._lock:
            if self.toggles["faces"]:
                self._faces = matched

    def _photo(self, track, now) -> None:
        if now - self._spoof_at < 30:
            return
        self._spoof_at = now
        person = track.person
        self.registry.event("SPOOF", person["name"] if person else "Unknown face",
                            person["id"] if person else None)

    def _vote(self, track, person, now) -> None:
        track.votes.append(person["id"] if person else 0)
        winner, count = Counter(track.votes).most_common(1)[0]
        if count < 3:
            track.status = "known" if track.person else "checking"
            return
        if winner == 0:
            if track.person and count < track.votes.maxlen:
                return  # a turned head must not erase a confirmed identity
            track.person, track.status = None, "unknown"
            # Wait for the photo check, unless the face is too small to check at all.
            judged = track.real.value is not False and (track.real.judged or not track.live_at)
            if judged and not track.reviewed and now - self._unknown_at > 30:
                track.reviewed, self._unknown_at = True, now
                self.registry.event("REVIEW", "Unregistered face in view")
        elif person and person["id"] == winner:
            if not track.person or track.person["id"] != winner:
                track.last_saved = 0.0
                if track.person:  # a different person must prove themselves again
                    track.real = liveness.Verdict()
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
            faces = [(t.box, "photo" if t.real.value is False else t.status, t.person, t.id,
                      t.face_at < self._updated, t.real.value,
                      t.real.hint) for t in self._faces
                     if t.missed_since is None]
            objects = list(self._objects)
            bodies = list(self._bodies)
        thick = max(2, image.shape[1] // 400)
        for points in bodies:
            body.draw(image, points)
        for (x, y, w, h), label, score in objects:
            tint = (130, 130, 130) if label == "static shape" else (255, 180, 60)
            cv2.rectangle(image, (x, y), (x + w, y + h), tint, 1)
            self._label(image, f"{label} {score:.0%}", x, y + h - 6, tint)
        for (x, y, w, h), status, person, track_id, head_only, real, hint in faces:
            colour = {"known": (90, 230, 90), "unknown": (40, 160, 255)}.get(status, (255, 232, 79))
            text = person["name"] if person else {"unknown": "Unregistered",
                                                  "checking": "Checking"}.get(status, "Face")
            if status == "photo":
                colour, text = (60, 60, 255), "PHOTO/SCREEN" + (f" of {text}" if person else "")
            elif real is None:
                colour = (40, 220, 255)
                text += f": {hint}" if hint else ": turn your head"
            else:
                text += " - live"
            for dx, dy, sx, sy in ((0, 0, 1, 1), (w, 0, -1, 1), (0, h, 1, -1), (w, h, -1, -1)):
                corner = (x + dx, y + dy)
                cv2.line(image, corner, (x + dx + sx * w // 4, y + dy), colour, thick)
                cv2.line(image, corner, (x + dx, y + dy + sy * h // 4), colour, thick)
            if head_only:
                text += " (head)"
            self._label(image, f"#{track_id} {text}", x, y - 6, colour)

    @staticmethod
    def _label(image, text, x, y, colour) -> None:
        text = text.encode("ascii", "replace").decode()
        size = max(0.5, image.shape[1] / 1600)
        cv2.putText(image, text, (max(x, 0), max(y, int(24 * size))), cv2.FONT_HERSHEY_SIMPLEX,
                    size, colour, 2 if size > 0.6 else 1, cv2.LINE_AA)

    def state(self) -> dict:
        with self._lock:
            visible = [t for t in self._faces if t.missed_since is None]
            return {
                "toggles": dict(self.toggles),
                "present": [[t.person["name"], t.person["role"] if t.real.value
                             else "turn head to verify"] for t in visible
                            if t.person and t.real.value is not False],
                "photos": sum(t.real.value is False for t in visible),
                "faces": sum(t.real.value is not False for t in visible),
                "unknown": sum(t.status == "unknown" and t.real.value is not False
                               for t in visible),
                "bodies": len(self._bodies),
                "postures": [body.posture(p) for p in self._bodies],
                "hands_up": sum(body.hand_raised(p) for p in self._bodies),
                "objects": sorted(Counter(o[1] for o in self._objects
                                          if o[1] != "static shape").items()),
                "enrolling": self._enroll is not None,
                "message": self.enroll_message,
                "error": self.error,
                "millis": self.millis,
            }
