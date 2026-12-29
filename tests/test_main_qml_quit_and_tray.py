"""The app closes on a system request, and the tray icon shows the battery."""

import os
import signal
import subprocess
import sys
import time
import unittest
from pathlib import Path
from types import SimpleNamespace

try:
    import main_qml
except Exception:  # pragma: no cover - env without PySide6 / project deps
    main_qml = None

ROOT = Path(__file__).resolve().parent.parent

APP = """
import signal, sys
from PySide6.QtCore import QCoreApplication, QTimer
import main_qml
app = QCoreApplication([])
if {guarded}:
    from core.mouse_hook_linux import MouseHook
main_qml._install_quit_signals(app)
if {guarded}:
    hook = MouseHook()
    hook._cleanup_evdev = lambda: print("released", flush=True)
    hook._install_crash_guard()
QTimer.singleShot(0, lambda: print("ready", flush=True))
code = app.exec()
import time
time.sleep({closing})  # stopping the engine takes a moment, or hangs
print("clean", flush=True)
sys.exit(code)
"""


@unittest.skipIf(main_qml is None, "main_qml / PySide6 not available")
@unittest.skipUnless(sys.platform.startswith("linux"), "Linux only")
class QuitSignalTests(unittest.TestCase):
    def _run(self, signum, guarded=False, times=1, closing=0.3):
        env = dict(os.environ, QT_QPA_PLATFORM="offscreen")
        with subprocess.Popen(
            [sys.executable, "-c", APP.format(guarded=guarded, closing=closing)],
            cwd=ROOT, env=env, text=True,
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
        ) as proc:
            try:
                for line in proc.stdout:
                    if line.rstrip().endswith("ready"):  # the log adds a time
                        break
                for _ in range(times):
                    proc.send_signal(signum)
                    time.sleep(0.005)
                if closing > 5:
                    time.sleep(2.2)
                    proc.send_signal(signum)
                output, _ = proc.communicate(timeout=10)
            except subprocess.TimeoutExpired:
                self.fail("the app ignored the signal")
            finally:
                if proc.poll() is None:
                    proc.kill()
        return proc.returncode, output

    def test_each_quit_signal_ends_the_loop_normally(self):
        for signum in (signal.SIGTERM, signal.SIGINT, signal.SIGHUP):
            with self.subTest(signum=signum):
                code, output = self._run(signum)
                self.assertEqual(code, 0, output)
                self.assertIn("clean", output)

    def test_the_same_signal_twice_still_closes_normally(self):
        code, output = self._run(signal.SIGTERM, guarded=True, times=2)
        self.assertEqual(code, 0, output)
        self.assertIn("clean", output)

    def test_a_later_signal_ends_a_close_that_hangs(self):
        code, output = self._run(signal.SIGTERM, guarded=True, closing=30)
        self.assertEqual(code, -signal.SIGTERM, output)
        self.assertNotIn("clean", output)

    def test_mouse_is_released_and_the_app_still_closes_normally(self):
        code, output = self._run(signal.SIGTERM, guarded=True)
        self.assertEqual(code, 0, output)
        self.assertIn("released", output)
        self.assertIn("clean", output)


@unittest.skipIf(main_qml is None, "main_qml / PySide6 not available")
class TrayTooltipTests(unittest.TestCase):
    def _tooltip(self, connected=True, level=-1, charging=False,
                 remote_paused=False):
        backend = SimpleNamespace(
            remotePaused=remote_paused,
            mouseConnected=connected, deviceDisplayName="MX Master 4",
            batteryLevel=level, batteryCharging=charging,
        )
        return main_qml._tray_tooltip(
            backend, {"mouse.battery_charging": "Charging",
                      "session.remote_paused": "Paused"}.__getitem__
        )

    def test_shows_what_is_known(self):
        self.assertEqual(self._tooltip(connected=False, level=80), "Mouser")
        self.assertEqual(self._tooltip(), "Mouser\nMX Master 4")
        self.assertEqual(self._tooltip(level=80), "Mouser\nMX Master 4: 80%")
        self.assertEqual(self._tooltip(level=0), "Mouser\nMX Master 4: 0%")

    def test_a_remote_session_pause_is_shown_instead_of_the_mouse(self):
        self.assertEqual(self._tooltip(remote_paused=True, level=80),
                         "Mouser\nPaused")

    def test_charging_with_and_without_a_level(self):
        self.assertEqual(
            self._tooltip(level=55, charging=True),
            "Mouser\nMX Master 4: Charging 55%",
        )
        self.assertEqual(
            self._tooltip(charging=True), "Mouser\nMX Master 4: Charging"
        )


if __name__ == "__main__":
    unittest.main()
