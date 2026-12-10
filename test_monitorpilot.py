"""Test the dashboard's test-off lifecycle without sending monitor commands."""
import ast
from datetime import datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
import unittest

# Load only the actual lifecycle methods, without importing Qt or calling Win32.
source = ast.parse(Path(__file__).with_name("monitorpilot.py").read_text(encoding="utf-8"))
pilot_class = next(n for n in source.body if isinstance(n, ast.ClassDef) and n.name == "Pilot")
names = {"scheduled_off", "test_off", "finish_test", "wake", "resume", "tick"}
pilot_class.bases = []
pilot_class.body = [n for n in pilot_class.body if isinstance(n, ast.FunctionDef) and n.name in names]
scope = {"datetime": datetime, "TEST_OFF_MS": 5000, "active_window": lambda now, cfg: cfg["window"],
         "bounds": lambda *_: []}
exec(compile(ast.Module(body=[pilot_class], type_ignores=[]), "monitorpilot.py", "exec"), scope)


class Timer:
    delay = None

    def start(self, delay):
        self.delay = delay

    def stop(self):
        self.delay = None

    def isActive(self):
        return self.delay is not None


class TestOff(unittest.TestCase):
    def setUp(self):
        self.app = app = scope["Pilot"]()
        app.test_timer = Timer()
        self.calls = []
        app.cfg = {"window": None, "enabled": True, "wake": "Ctrl+Alt+F9", "keep_awake": True, "enforce": True}
        app.override = None
        app.requested_off = False
        app.last_off = datetime.min
        app.hotkeys_ok = True
        app.power = self.power
        ignore = lambda value: None
        app.kernel = SimpleNamespace(SetThreadExecutionState=ignore)
        app.status = app.next = SimpleNamespace(setText=ignore)
        app.tray = SimpleNamespace(setToolTip=ignore)
        app.test_button = SimpleNamespace(setEnabled=ignore)
        self.window = (datetime.now(), datetime.now() + timedelta(hours=1))

    def power(self, off):
        self.calls.append(off)
        self.app.requested_off = off
        return True

    def test_button_and_timeout_while_schedule_disabled(self):
        self.app.cfg["enabled"] = False
        self.app.test_off()
        self.assertEqual(self.app.test_timer.delay, 5000)
        self.app.test_off()
        self.app.tick()
        self.app.finish_test()
        self.assertEqual(self.calls, [True, False])
        self.assertFalse(self.app.test_timer.isActive())
        self.assertFalse(self.app.cfg["enabled"])

    def test_wake_shortcut_cancels_early(self):
        self.app.test_off()
        self.app.wake()
        self.assertFalse(self.app.test_timer.isActive())
        self.assertEqual(self.calls, [True, False])

    def test_schedule_overlap_does_not_reblank(self):
        self.app.test_off()
        self.app.cfg["window"] = self.window
        self.app.tick()
        self.app.finish_test()
        self.app.tick()
        self.assertEqual(self.calls, [True, False])
        self.assertEqual(self.app.override, self.window)
        self.app.resume()
        self.assertEqual(self.calls, [True, False, True])

    def test_requires_available_shortcuts(self):
        self.app.hotkeys_ok = False
        self.app.test_off()
        self.assertEqual(self.calls, [])
        self.assertFalse(self.app.test_timer.isActive())


if __name__ == "__main__":
    unittest.main()
