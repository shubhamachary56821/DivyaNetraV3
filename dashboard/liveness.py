"""Photo/screen detection for faces, and a check that "person" boxes are alive."""
from __future__ import annotations

from collections import deque
from pathlib import Path

import cv2
import numpy as np

# MiniFASNet (Apache-2.0, github.com/minivision-ai/Silent-Face-Anti-Spoofing):
# (file, how much of the surroundings each model looks at)
MODELS = (("antispoof_27.onnx", 2.7), ("antispoof_40.onnx", 4.0))
MIN_FACE = 80  # pixels; smaller faces carry too little detail to judge


def crop(image, box, scale):
    """Cut an 80x80 patch around the face, shifted to stay inside the picture."""
    height, width = image.shape[:2]
    x, y, w, h = (float(v) for v in box[:4])
    scale = min((height - 1) / h, (width - 1) / w, scale)
    cw, ch = w * scale, h * scale
    left = min(max(x + w / 2 - cw / 2, 0), width - 1 - cw)
    top = min(max(y + h / 2 - ch / 2, 0), height - 1 - ch)
    patch = image[int(top):int(top + ch) + 1, int(left):int(left + cw) + 1]
    return cv2.resize(patch, (80, 80))


class Liveness:
    def __init__(self, folder: Path) -> None:
        self.nets = []
        for name, scale in MODELS:
            if not (folder / name).is_file():
                raise FileNotFoundError(f"Missing model: {folder / name}")
            self.nets.append((cv2.dnn.readNet(str(folder / name)), scale))

    def score(self, image, box) -> float:
        """Probability (0 to 1) that the face is real, not a photo or screen."""
        total = 0.0
        for net, scale in self.nets:
            net.setInput(cv2.dnn.blobFromImage(crop(image, box, scale)))
            out = net.forward()[0]
            exp = np.exp(out - out.max())
            total += float(exp[1] / exp.sum())
        return total / len(self.nets)


def usable(image, box):
    """Why this frame cannot be judged, or "" if it can."""
    x, y, w, h = (int(v) for v in box[:4])
    if w < MIN_FACE:
        return "come closer"
    face = image[max(y, 0):y + h, max(x, 0):x + w]
    if face.size == 0:
        return "show your whole face"
    gray = cv2.cvtColor(cv2.resize(face, (128, 128)), cv2.COLOR_BGR2GRAY)
    if gray.mean() < 50:
        return "too dark"
    if gray.mean() > 210:
        return "too bright"
    if cv2.Laplacian(gray, cv2.CV_64F).var() < 15:
        return "hold still"
    return ""


def turn_amount(face) -> float:
    """How far the nose sits to one side of the eyes (YuNet landmarks)."""
    right, left, nose = np.asarray(face[4:10], float).reshape(3, 2)
    axis = left - right
    return float(np.dot(nose - (left + right) / 2, axis) / (np.dot(axis, axis) + 1e-9))


class TurnCheck:
    """A head is solid: turning it moves the nose relative to the eyes. In a flat
    photo it stays put, however the photo is held or tilted."""

    NEEDED = 0.3  # change in turn_amount, roughly a 30 degree head turn
    WINDOW = 6.0  # seconds in which the turn must happen

    def __init__(self) -> None:
        self.recent: deque = deque(maxlen=3)
        self.history: deque = deque()  # (time, smoothed value)
        self.passed = False

    def add(self, face, now: float) -> bool:
        if self.passed or face[2] < MIN_FACE:
            return self.passed
        if self.history and now - self.history[-1][0] > 1.5:
            self.recent.clear()
            self.history.clear()  # lost sight of the face: start again
        self.recent.append(turn_amount(face))
        if len(self.recent) < 3:
            return False
        self.history.append((now, sorted(self.recent)[1]))  # median drops glitches
        while now - self.history[0][0] > self.WINDOW:
            self.history.popleft()
        values = [v for _, v in self.history]
        self.passed = max(values) - min(values) >= self.NEEDED
        return self.passed


class Verdict:
    """True: a live face (it turned). False: the model is confident it is a photo
    or screen. None: not proven either way.

    The model alone cannot prove a face is real: on ordinary webcams real faces
    and good photos get overlapping scores."""

    def __init__(self) -> None:
        self.scores: deque = deque(maxlen=10)
        self.turn = TurnCheck()
        self.value = None
        self.hint = ""  # why recent frames could not be judged

    @property
    def mean(self):
        return sum(self.scores) / len(self.scores) if self.scores else None

    @property
    def judged(self) -> bool:
        return len(self.scores) >= 6

    def _decide(self):
        if not self.judged:
            self.value = None
        elif self.mean <= (0.1 if self.turn.passed else 0.2):
            self.value = False
        else:
            self.value = True if self.turn.passed else None
        return self.value

    def add(self, score: float):
        self.scores.append(score)
        return self._decide()

    def look(self, face, now: float):
        self.turn.add(face, now)
        return self._decide()


def _overlap(a, b) -> float:
    w = min(a[0] + a[2], b[0] + b[2]) - max(a[0], b[0])
    h = min(a[1] + a[3], b[1] + b[3]) - max(a[1], b[1])
    inter = max(w, 0) * max(h, 0)
    return inter / (a[2] * a[3] + b[2] * b[3] - inter or 1)


class PersonGate:
    """A "person" box counts only if it has a face or has moved. Hanging clothes
    do neither. Meant for a camera that stays still."""

    KEEP = 120  # seconds a confirmed person may stay motionless

    def __init__(self) -> None:
        self.previous = None
        self.seen: list[list] = []  # [box, movements, last proof time, confirmed]

    def update(self, image, boxes, faces, now: float) -> list[bool]:
        scale = 320 / image.shape[1]
        gray = cv2.cvtColor(cv2.resize(image, None, fx=scale, fy=scale), cv2.COLOR_BGR2GRAY)
        gray = cv2.GaussianBlur(gray, (5, 5), 0).astype(np.int16)
        moved = None
        if self.previous is not None and self.previous.shape == gray.shape:
            change = gray - self.previous
            moved = np.abs(change - np.median(change)) > 18  # ignores overall lighting
        self.previous = gray
        result, current = [], []
        for box in boxes:
            old = max(self.seen, key=lambda s: _overlap(s[0], box), default=None)
            hits, proof, confirmed = (old[1:] if old and _overlap(old[0], box) > 0.5
                                      else (0, now, False))
            x, y, w, h = box
            if any(x <= f[0] + f[2] / 2 <= x + w and y <= f[1] + f[3] / 2 <= y + h * 0.6
                   for f in faces):
                confirmed, proof = True, now
            if moved is not None:
                part = moved[max(int(y * scale), 0):int((y + h) * scale),
                             max(int(x * scale), 0):int((x + w) * scale)]
                if part.size and part.mean() > 0.015:
                    hits, proof = hits + 1, now
                    confirmed = confirmed or hits >= 2
            if now - proof > self.KEEP:
                confirmed, hits = False, 0
            current.append([box, hits, proof, confirmed])
            result.append(confirmed)
        self.seen = current
        return result
