import unittest

import numpy as np

from liveness import PersonGate, Verdict, crop


class LivenessTests(unittest.TestCase):
    def test_verdict_needs_several_frames(self):
        real, photo = Verdict(), Verdict()
        self.assertEqual([real.add(0.9) for _ in range(4)], [None, None, None, True])
        self.assertIs([photo.add(0.05) for _ in range(4)][-1], False)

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
