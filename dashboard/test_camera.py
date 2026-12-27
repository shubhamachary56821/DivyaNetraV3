import tempfile
import unittest
from pathlib import Path

from camera import CameraFeed, TaggedRegistry
from notify import format_message
from registry import Registry


class CameraTests(unittest.TestCase):
    def test_phone_events_are_tagged(self):
        with tempfile.TemporaryDirectory() as tmp:
            reg = Registry(Path(tmp) / "p.db")
            pid = reg.add_person("Asha", "S1", "student", [[1.0] * 128])
            seen = []
            reg.listener = lambda kind, detail, person: seen.append(
                format_message(kind, detail, person, 0))
            phone = TaggedRegistry(reg, "phone")
            phone.event("ARRIVED", "Asha", pid)
            self.assertEqual(phone.people()[0]["name"], "Asha")
            self.assertEqual(reg.recent_events(1)[0][2], "Asha @ phone")
            self.assertIn("Camera: phone", seen[0])

    def test_missing_address(self):
        feed = CameraFeed(None, lambda: None)
        feed.start()
        feed._thread.join(timeout=5)
        self.assertIn("CAMERA_B_URL", feed.message)
        self.assertIsNone(feed.frame)


if __name__ == "__main__":
    unittest.main()
