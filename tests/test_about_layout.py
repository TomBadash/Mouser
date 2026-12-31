"""Check the real About dialog with translations and a long launch path."""

import importlib.util
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]


@unittest.skipUnless(importlib.util.find_spec("PySide6"), "PySide6 not installed")
class AboutLayoutTests(unittest.TestCase):
    def test_metadata_columns(self):
        # Other tests may already have a non-GUI QCoreApplication. Run the
        # window in its own process with a disposable Mouser configuration.
        # Windows can remove the log only after the child has exited.
        with tempfile.TemporaryDirectory() as home:
            run = subprocess.run(
                [sys.executable, "-X", "utf8", __file__, "--measure", home],
                cwd=ROOT, capture_output=True, text=True, encoding="utf-8", timeout=60)
        self.assertEqual(run.returncode, 0, run.stdout + run.stderr)

    def measure(self):
        from PySide6.QtCore import QMetaObject, QPointF
        from PySide6.QtQml import QQmlEngine
        from PySide6.QtQuick import QQuickItem
        from tools.memory_soak import Ui

        ui = Ui()
        ui.window.resize(920, 620)
        context = QQmlEngine.contextForObject(ui.window)
        dialog = context.objectForName("aboutDialog")
        column = context.objectForName("metadataColumn")
        self.assertIsInstance(column, QQuickItem)
        path = "/Applications/Mouser.app/Contents/MacOS/Mouser"
        ui.qml.rootContext().setContextProperty("appBuildMode", "Packaged app")
        ui.qml.rootContext().setContextProperty("appCommit", "0123456789ab")
        ui.qml.rootContext().setContextProperty("appLaunchPath", path)
        QMetaObject.invokeMethod(dialog, "open")
        ui.pump(0.3)  # Let the Material opening transition finish before mapping to the scene.
        for language in ("en", "fr"):
            ui.locale.setLanguage(language)
            ui.pump()
            rows = [row.childItems() for row in column.childItems() if row.childItems()]
            self.assertEqual(len(rows), 3)
            self.assertEqual(len({value.x() for _, value in rows}), 1)
            for label, value in rows:
                self.assertLess(label.x() + label.implicitWidth(), value.x(),
                                label.property("text"))
                self.assertLessEqual(value.x() + value.property("contentWidth"), column.width())
            self.assertEqual(rows[-1][1].property("text"), path)
            self.assertFalse(rows[-1][1].property("truncated"))
        ui.qml.rootContext().setContextProperty("appLaunchPath", "/" + "x" * 500)
        ui.pump()
        self.assertTrue(rows[-1][1].property("truncated"))
        bottom = column.mapToScene(QPointF(0, column.height())).y()
        self.assertLessEqual(bottom + 16, dialog.property("y") + dialog.property("height"))
        self.assertLessEqual(dialog.property("height"), ui.window.height())
        ui.window.deleteLater()
        ui.qml.deleteLater()
        ui.pump()


if __name__ == "__main__":
    if sys.argv[1:2] == ["--measure"]:
        sys.path.insert(0, str(ROOT))
        home = sys.argv[2]
        os.environ.update(HOME=home, USERPROFILE=home, APPDATA=home,
                          LOCALAPPDATA=home, XDG_CONFIG_HOME=home,
                          QT_QPA_PLATFORM="offscreen", QT_QUICK_BACKEND="software")
        AboutLayoutTests().measure()
    else:
        unittest.main()
