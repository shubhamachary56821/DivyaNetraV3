"""Body, head and hand points with MediaPipe Pose (ONNX) on person boxes."""
from __future__ import annotations

from pathlib import Path

import cv2
import numpy as np

BONES = [(11, 12), (11, 13), (13, 15), (12, 14), (14, 16), (11, 23), (12, 24),
         (23, 24), (23, 25), (25, 27), (24, 26), (26, 28)]
SEEN = 0.6  # visibility needed to use a point


def clean(points, width, height):
    """Hide points outside the picture and arms with impossible proportions."""
    x, y = points[:, 0], points[:, 1]
    points[(x < 0) | (y < 0) | (x >= width) | (y >= height), 2] = 0
    shoulders = np.linalg.norm(points[11, :2] - points[12, :2])
    for shoulder, elbow, wrist, hand in ((11, 13, 15, (17, 19, 21)), (12, 14, 16, (18, 20, 22))):
        upper = np.linalg.norm(points[shoulder, :2] - points[elbow, :2])
        fore = np.linalg.norm(points[elbow, :2] - points[wrist, :2])
        if upper < 0.4 * shoulders or fore < 0.35 * shoulders:
            points[[wrist, *hand], 2] = 0
    return points


def head_box(points):
    face = points[:11][points[:11, 2] > SEEN]
    if len(face) < 3:
        return None
    cx, cy = face[:, :2].mean(0)
    size = np.ptp(face[:, 0]) * 1.6
    if points[11, 2] > SEEN and points[12, 2] > SEEN:
        size = max(size, abs(points[11, 0] - points[12, 0]) * 0.55)
    if size < 20:
        return None
    return (int(cx - size / 2), int(cy - size * 0.55), int(size), int(size * 1.15))


def posture(points) -> str:
    """standing, sitting or unknown. Knees must be in view."""
    if not all(points[i, 2] > SEEN for i in (11, 12, 23, 24, 25, 26)):
        return "unknown"
    shoulder = points[[11, 12], 1].mean()
    hip = points[[23, 24], 1].mean()
    torso = hip - shoulder
    if torso <= 0:
        return "unknown"
    thigh = (points[[25, 26], 1].mean() - hip) / torso
    return "standing" if thigh > 0.65 else "sitting" if thigh < 0.4 else "unknown"


def hand_raised(points) -> bool:
    return any(points[w, 2] > SEEN and points[0, 2] > SEEN and points[w, 1] < points[0, 1]
               for w in (15, 16))


class Pose:
    def __init__(self, folder: Path) -> None:
        file = folder / "pose_estimation_mediapipe_2023mar.onnx"
        if not file.is_file():
            raise FileNotFoundError(f"Missing model: {file}")
        self.net = cv2.dnn.readNet(str(file))

    def run(self, image, box):
        """Return 33 rows of (x, y, visibility) for one person box, or None."""
        x, y, w, h = box
        if max(w, h) < 40:
            return None
        # (crop size, downward shift): wider crops cover head-and-shoulders views.
        for scale, shift in ((1.2, 0.0), (2.0, 0.0), (2.5, 0.4)):
            side = int(max(w, h) * scale)
            points = self._infer(image, x + w / 2, y + h / 2 + shift * side / 2, side)
            if points is not None:
                return points
        return None

    def _infer(self, image, cx, cy, side):
        if side < 40:
            return None
        left, top = int(cx - side / 2), int(cy - side / 2)
        matrix = np.float32([[256 / side, 0, -left * 256 / side],
                             [0, 256 / side, -top * 256 / side]])
        crop = cv2.warpAffine(image, matrix, (256, 256))
        blob = cv2.cvtColor(crop, cv2.COLOR_BGR2RGB).astype(np.float32)[None] / 255.0
        self.net.setInput(blob)
        outputs = self.net.forward(self.net.getUnconnectedOutLayersNames())
        by_size = {o.size: o for o in outputs}
        if float(by_size[1].reshape(-1)[0]) < 0.5:
            return None
        marks = by_size[195].reshape(39, 5)[:33]
        points = np.empty((33, 3), np.float32)
        points[:, 0] = marks[:, 0] * side / 256 + left
        points[:, 1] = marks[:, 1] * side / 256 + top
        sure = 1 / (1 + np.exp(-marks[:, 3:5]))
        points[:, 2] = sure.min(1)  # visible and present
        return clean(points, image.shape[1], image.shape[0])


def draw(image, points) -> None:
    for a, b in BONES:
        if points[a, 2] > SEEN and points[b, 2] > SEEN:
            cv2.line(image, tuple(map(int, points[a, :2])), tuple(map(int, points[b, :2])),
                     (255, 232, 79), 2, cv2.LINE_AA)
    for wrist in (15, 16):
        if points[wrist, 2] > SEEN:
            cv2.circle(image, tuple(map(int, points[wrist, :2])), 9, (80, 180, 255), 2)
    head = head_box(points)
    if head:
        x, y, w, h = head
        cv2.ellipse(image, (x + w // 2, y + h // 2), (w // 2, h // 2), 0, 0, 360,
                    (200, 120, 255), 1, cv2.LINE_AA)
