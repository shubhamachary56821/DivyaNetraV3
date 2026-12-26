import tempfile
import unittest
from pathlib import Path

import numpy as np

from registry import Registry
from vision import Engine, Tracker


def unit(i):
    v = np.zeros(128, np.float32)
    v[i] = 1
    return v


class VisionTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.folder = Path(self.tmp.name)
        self.reg = Registry(self.folder / "p.db")

    def tearDown(self):
        self.tmp.cleanup()

    def test_match_and_delete(self):
        pid = self.reg.add_person("Asha", "S1", "student", [unit(0)])
        self.assertEqual(self.reg.match(unit(0))[0]["name"], "Asha")
        self.assertIsNone(self.reg.match(unit(1))[0])
        self.reg.seen(pid, 100.0)
        self.reg.event("ARRIVED", "Asha", pid)
        self.reg.delete_person(pid)
        self.assertIsNone(self.reg.match(unit(0))[0])
        self.assertEqual(self.reg.recent_events(), [])

    def test_visits_and_safe_export(self):
        pid = self.reg.add_person("=cmd", "S2", "faculty", [unit(2)])
        for t in (0.0, 30.0, 500.0):
            self.reg.seen(pid, t)
        lines = self.reg.export_visits(self.folder).read_text().splitlines()
        self.assertEqual(len(lines), 3)
        self.assertIn("'=cmd", lines[1])

    def test_tracker_keeps_identity(self):
        tracker = Tracker()
        first = tracker.update([(10, 10, 50, 50)], 0.0)[0][0]
        self.assertIs(tracker.update([(15, 12, 50, 50)], 0.1)[0][0], first)
        tracker.update([], 0.5)
        self.assertEqual(tracker.update([], 3.0)[1], [first])

    def test_one_arrival_per_visit(self):
        pid = self.reg.add_person("Asha", "S1", "student", [unit(0)])
        engine = Engine(self.folder, self.reg)
        for now in (0.0, 10.0, 25.0):  # a new track each time
            track = Tracker().update([(0, 0, 9, 9)], now)[0][0]
            track.person = {"id": pid, "name": "Asha"}
            engine._expire(now)
            engine._arrive(track, now)
        engine._expire(100.0)
        self.assertEqual([e[1] for e in self.reg.recent_events()], ["LEFT", "ARRIVED"])

    def test_enrolment_needs_consent(self):
        engine = Engine(self.folder, self.reg)
        self.assertFalse(engine.enroll("A", "1", "student", False)["ok"])
        self.assertFalse(engine.enroll("", "1", "student", True)["ok"])
        self.assertTrue(engine.enroll("A", "1", "student", True)["ok"])

    def test_recognition_toggle_controls_faces(self):
        engine = Engine(self.folder, self.reg)
        engine.set_toggle("recognise", True)
        self.assertTrue(engine.toggles["faces"])
        engine.set_toggle("faces", False)
        self.assertFalse(engine.toggles["recognise"])


if __name__ == "__main__":
    unittest.main()
