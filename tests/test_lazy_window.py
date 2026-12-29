"""A hidden start must leave the settings window unloaded until it is opened."""

import json
import os
import subprocess
import sys
import tempfile
import unittest

try:
    import PySide6  # noqa: F401
except ImportError:
    PySide6 = None

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# main() owns the process (QApplication, single instance, sys.exit), so it runs
# in its own one.
SCRIPT = r"""
import json, os, sys
sys.path.insert(0, os.getcwd())
sys.argv = ["main_qml.py", *sys.argv[1:]]
import main_qml
from PySide6.QtCore import QTimer
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import QApplication, QSystemTrayIcon

loads = []
Engine = main_qml.QQmlApplicationEngine

class CountingEngine(Engine):
    def load(self, url):
        loads.append(url)
        super().load(url)

main_qml.QQmlApplicationEngine = CountingEngine
main_qml._maybe_relaunch_with_mouser_process_name = lambda: None
main_qml._check_accessibility = lambda *_: True
main_qml._schedule_engine_start = lambda *_, **__: True
main_qml._single_instance_server_name = lambda: "mouser_test_%d" % os.getpid()

def state():
    visible = sum(w.isVisible() for w in QGuiApplication.topLevelWindows())
    return [len(loads), visible]

def check():
    seen = [state()]
    tray = QApplication.instance().findChildren(QSystemTrayIcon)[0]
    open_settings = tray.contextMenu().actions()[0]
    for _ in range(2):
        open_settings.trigger()
        QApplication.processEvents()
        seen.append(state())
    sys.__stdout__.write("RESULT " + json.dumps(seen) + "\n")
    sys.__stdout__.flush()
    os._exit(0)

_print_startup_times = main_qml._print_startup_times
def started():
    _print_startup_times()
    # Queued from main(), so it runs once the event loop does.
    main_qml._schedule_engine_start = lambda *_, **__: QTimer.singleShot(300, check)
main_qml._print_startup_times = started
main_qml.main()
"""


@unittest.skipIf(PySide6 is None, "PySide6 not available")
class LazyWindowTests(unittest.TestCase):
    def _run(self, *args):
        with tempfile.TemporaryDirectory() as home:
            env = dict(os.environ, QT_QPA_PLATFORM="offscreen")
            for name in ("HOME", "USERPROFILE", "APPDATA", "LOCALAPPDATA", "XDG_CONFIG_HOME"):
                env[name] = home
            result = subprocess.run(
                [sys.executable, "-c", SCRIPT, *args],
                cwd=ROOT, env=env, capture_output=True, text=True, timeout=60,
            )
        lines = [l for l in result.stdout.splitlines() if l.startswith("RESULT ")]
        self.assertTrue(lines, result.stdout + result.stderr)
        return json.loads(lines[0][len("RESULT "):])

    def test_hidden_start_loads_the_window_once_on_first_open(self):
        self.assertEqual(self._run("--start-hidden"), [[0, 0], [1, 1], [1, 1]])

    def test_normal_start_shows_the_window(self):
        self.assertEqual(self._run("--show-window"), [[1, 1], [1, 1], [1, 1]])


if __name__ == "__main__":
    unittest.main()
