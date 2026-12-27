import unittest

import numpy as np

from liveness import PersonGate, Verdict, crop, usable


def face(angle, depth=3.5):
    """Eyes and nose (cm) turned by angle, seen by a camera 45 cm away.
    depth is how far the nose sticks out; 0 is a flat photo."""
    points = np.array([(-3.2, 0, 0), (3.2, 0, 0), (0, 3.5, -depth)], float)
    a = np.radians(angle)
    x = points[:, 0] * np.cos(a) + points[:, 2] * -np.sin(a)
    z = 45 + points[:, 0] * np.sin(a) + points[:, 2] * np.cos(a)
    marks = np.stack((640 + 900 * x / z, 360 + 900 * points[:, 1] / z), 1)
    return [500, 200, 250, 300, *marks.ravel()]


class LivenessTests(unittest.TestCase):
    def test_model_alone_never_proves_a_face_real(self):
        real, photo = Verdict(), Verdict()
        self.assertEqual([real.add(0.99) for _ in range(10)][-1], None)
        self.assertIs([photo.add(0.05) for _ in range(6)][-1], False)

    def test_turning_head_is_live(self):
        verdict = Verdict()
        for _ in range(6):
            verdict.add(0.45)  # a real face the model is unsure about
        for t, angle in enumerate([0, 0, 0, 10, 20, 30, 40, 40, 40]):
            verdict.look(face(angle), t * 0.2)
        self.assertTrue(verdict.value)

    def test_tilted_photo_is_not_live(self):
        verdict = Verdict()
        for _ in range(6):
            verdict.add(0.6)
        for t in range(40):
            verdict.look(face(60 * np.sin(t / 4), depth=0.0), t * 0.2)
        self.assertIsNone(verdict.value)

    def test_one_glitch_is_not_a_turn(self):
        verdict = Verdict()
        for t, angle in enumerate([0, 0, 0, 40, 0, 0, 0]):
            verdict.look(face(angle), t * 0.2)
        self.assertFalse(verdict.turn.passed)

    def test_poor_frames_are_not_judged(self):
        image = np.full((720, 1280, 3), 10, np.uint8)
        self.assertEqual(usable(image, (100, 100, 40, 50)), "come closer")
        self.assertEqual(usable(image, (100, 100, 200, 240)), "too dark")

    def test_crop_at_the_edge(self):
        self.assertEqual(crop(np.zeros((480, 640, 3), np.uint8), (600, 0, 60, 80), 4.0).shape,
                         (80, 80, 3))

    def test_still_shape_is_not_a_person(self):
        gate, box = PersonGate(), [100, 100, 200, 300]
        still = np.full((480, 640, 3), 90, np.uint8)
        for t in range(5):
            self.assertEqual(gate.update(still, [box], [], t), [False])
        self.assertEqual(gate.update(still, [box], [(160, 120, 60, 70)], 6), [True])

    def test_movement_confirms_a_person(self):
        gate, box, out = PersonGate(), [100, 100, 200, 300], []
        for t in range(4):
            image = np.full((480, 640, 3), 90, np.uint8)
            image[150:300, 120 + t * 30:180 + t * 30] = 220
            out = gate.update(image, [box], [], t)
        self.assertEqual(out, [True])


if __name__ == "__main__":
    unittest.main()
