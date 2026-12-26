import tempfile
import unittest
from datetime import date, timedelta
from pathlib import Path

import numpy as np

from body import hand_raised, posture
from github import GitHub, repo_name
from registry import Registry
from tasks import Tasks


class TaskTests(unittest.TestCase):
    def test_assign_invite_and_check(self):
        calls = []

        def fake(method, path, body=None):
            calls.append((method, path))
            if method == "POST":
                return {"full_name": "me/r", "html_url": "https://github.com/me/r"}
            if method == "GET":
                return [{"author": {"login": "stu"}, "commit": {
                    "message": "work", "committer": {"date": "2000-01-01T00:00:00Z"}}},
                    {"author": {"login": "me"}, "commit": {
                        "message": "Initial commit",
                        "committer": {"date": "2000-01-01T00:00:00Z"}}}]
            return {}

        with tempfile.TemporaryDirectory() as tmp:
            reg = Registry(Path(tmp) / "p.db")
            pid = reg.add_person("Asha", "S1", "student", [[1.0] * 128])
            tasks = Tasks(reg, GitHub(Path(tmp) / ".env", send=fake))
            due = (date.today() + timedelta(days=3)).isoformat()
            self.assertFalse(tasks.assign(pid, "Blink LED", "soon")["ok"])
            self.assertEqual(calls, [])
            self.assertTrue(tasks.assign(pid, "Blink LED", due, "stu")["ok"])
            self.assertIn(("PUT", "/repos/me/r/collaborators/stu"), calls)
            tasks.check(reg.tasks()[0]["id"])
            self.assertEqual((reg.tasks()[0]["status"], reg.tasks()[0]["commits"]),
                             ("submitted", 1))
            reg.delete_person(pid)
            self.assertEqual(reg.tasks(), [])

    def test_repo_name_is_safe(self):
        self.assertEqual(repo_name("S/1", "Blink: LED!", "01"), "dn-s-1-blink-led-01")

    def test_posture_needs_visible_knees(self):
        points = np.zeros((33, 3), np.float32)
        points[[11, 12], 1:] = (100, 1)
        points[[23, 24], 1:] = (200, 1)
        self.assertEqual(posture(points), "unknown")
        points[[25, 26], 1:] = (300, 1)
        self.assertEqual(posture(points), "standing")
        points[[25, 26], 1:] = (210, 1)
        self.assertEqual(posture(points), "sitting")
        points[0] = (0, 80, 1)
        points[15] = (0, 40, 1)
        self.assertTrue(hand_raised(points))


if __name__ == "__main__":
    unittest.main()
