import tempfile
import time
import unittest
from pathlib import Path

from notify import Telegram
from registry import Registry


class NotifyTests(unittest.TestCase):
    def test_off_by_default_then_sends_person_details(self):
        with tempfile.TemporaryDirectory() as tmp:
            env = Path(tmp) / ".env"
            env.write_text("TELEGRAM_BOT_TOKEN=x\nTELEGRAM_CHAT_ID=1\n")
            sent = []
            bot = Telegram(env, send=sent.append, pause=0)
            reg = Registry(Path(tmp) / "p.db")
            reg.listener = bot.event
            pid = reg.add_person("Asha", "S1", "student", [[1.0] * 128])
            reg.event("ARRIVED", "Asha", pid)
            time.sleep(0.1)
            self.assertEqual(sent, [])
            bot.set_enabled(True)
            reg.event("ARRIVED", "Asha", pid)
            time.sleep(0.2)
            self.assertIn("ID: S1", sent[-1])

    def test_missing_settings_keeps_it_off(self):
        bot = Telegram(Path("/nonexistent"), send=lambda t: None)
        bot.set_enabled(True)
        self.assertFalse(bot.enabled)


if __name__ == "__main__":
    unittest.main()
