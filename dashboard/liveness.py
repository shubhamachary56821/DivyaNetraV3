"""Photo/screen detection for faces, and a check that "person" boxes are alive."""
from __future__ import annotations

from collections import deque
from pathlib import Path

import cv2
import numpy as np

# MiniFASNet (Apache-2.0, github.com/minivision-ai/Silent-Face-Anti-Spoofing):
# (file, how much of the surroundings each model looks at)
MODELS = (("antispoof_27.onnx", 2.7), ("antispoof_40.onnx", 4.0))
MIN_FACE = 48  # smaller faces carry too little detail to judge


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


class Verdict:
    """Combines several frames: True real, False photo, None not sure yet."""

    def __init__(self) -> None:
        self.scores: deque = deque(maxlen=6)
        self.value = None

    def add(self, score: float):
        self.scores.append(score)
        if len(self.scores) >= 4:
            mean = sum(self.scores) / len(self.scores)
            if mean >= 0.65:
                self.value = True
            elif mean <= 0.4:
                self.value = False
        return self.value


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
