import tempfile
import unittest
from pathlib import Path

from esp32 import Esp32
from registry import Registry


class Esp32Tests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.reg = Registry(Path(self.tmp.name) / "p.db")
        self.pid = self.reg.add_person("Asha", "S1", "student", [[1.0] * 128])
        self.hub = Esp32(self.reg)
        self.sent = []
        self.hub.send = lambda command: self.sent.append(command) or True

    def tearDown(self):
        self.tmp.cleanup()

    def test_enroll_match_and_delete(self):
        self.assertFalse(self.hub.enroll(self.pid, False)["ok"])
        self.assertTrue(self.hub.enroll(self.pid, True)["ok"])
        self.hub.handle('{"type":"enroll","status":"ok","id":27}')
        for now in (100, 105, 200):
            self.hub.handle('{"type":"auth","status":"matched","id":27}', now)
        kinds = [e[1] for e in self.reg.recent_events(12)]
        self.assertEqual((kinds.count("ENTRY"), kinds.count("EXIT")), (1, 1))
        self.assertEqual(self.hub.forget(self.pid), "")
        self.reg.delete_person(self.pid)
        self.assertEqual(self.sent, ["N", "D:27"])
        self.assertIsNone(self.reg.finger_owner(27))

    def test_in_out_and_new_day(self):
        day = 86400
        self.assertEqual([self.reg.lab_toggle(self.pid, t) for t in (1000, 2000, 3000)],
                         ["IN", "OUT", "IN"])
        self.assertEqual(len(self.reg.lab_inside(3000)), 1)
        self.assertEqual(self.reg.lab_inside(3000 + day), [])
        self.assertEqual(self.reg.lab_toggle(self.pid, 3000 + day), "IN")

    def test_stored_but_unlinked_finger_is_linked(self):
        self.hub.enroll(self.pid, True)
        self.hub.handle('{"type":"enroll","status":"exists","id":5}')
        self.assertEqual(self.reg.finger_owner(5)["id"], self.pid)

    def test_silent_board_is_reported(self):
        self.hub.enroll(self.pid, True)
        self.hub._pending = (self.pid, 0)
        self.assertIn("Upload the new sketch", self.hub.state()["message"])

    def test_finger_presence_and_enrol_steps(self):
        self.assertIsNone(self.hub.state()["finger"])
        self.hub.handle('{"type":"finger","present":true}')
        self.assertTrue(self.hub.state()["finger"])
        self.hub.handle('{"type":"finger","present":false}')
        self.assertFalse(self.hub.state()["finger"])
        self.hub.enroll(self.pid, True)
        steps = []
        for stage in ("place_finger", "remove_finger", "place_again"):
            self.hub.handle('{"type":"enroll","stage":"%s"}' % stage)
            steps.append(self.hub.state()["step"])
        self.hub.handle('{"type":"enroll","status":"ok","id":9}')
        self.assertEqual(steps + [self.hub.state()["step"]], [1, 2, 3, 4])

    def test_bad_lines_and_unlinked_slot(self):
        for line in ('atch"}', "[1]", "", "\ufffd\ufffd"):
            self.assertFalse(self.hub.handle(line))
        self.hub.handle('{"type":"auth","status":"matched","id":3}')
        self.assertIn("not linked", self.hub.state()["scan"][1])
        self.hub.handle('{"type":"telemetry","temp_c":27.5,"humidity_pct":60.0}')
        self.assertEqual(self.hub.state()["temp_c"], 27.5)
        self.hub.handle('{"type":"telemetry","error":"dht11 not responding"}')
        self.assertIsNone(self.hub.state()["temp_c"])


if __name__ == "__main__":
    unittest.main()
