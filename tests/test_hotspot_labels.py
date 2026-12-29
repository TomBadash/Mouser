"""Labels around the mouse picture must not cover it in a narrow window (#351)."""

import json
import os
import subprocess
import sys
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

try:
    from PySide6.QtCore import QObject, Property, QUrl, Slot
    from PySide6.QtQml import QQmlComponent, QQmlEngine
    from PySide6.QtGui import QGuiApplication
except ModuleNotFoundError:
    QGuiApplication = None

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

SCENE = b"""
import QtQuick
Item {
    id: mousePage
    property string selectedButton: ""
    height: 420
    Item {
        id: mouse
        width: 260; height: 400
        anchors.centerIn: parent
        property real offX: 0
        property real offY: 0
        property real paintedWidth: width
        property real paintedHeight: height
    }
    HotspotDot {
        objectName: "right"
        anchors.fill: parent; imgItem: mouse
        normX: 0.8; normY: 0.4; buttonKey: "mode_shift"
        label: "Mode shift button"
        sublabel: "Switch Scroll Mode (Ratchet / Free Spin)"
        labelSide: "right"; labelOffX: 100
    }
    HotspotDot {
        objectName: "left"
        anchors.fill: parent; imgItem: mouse
        normX: 0.4; normY: 0.6; buttonKey: "xbutton1"
        label: "Back button"
        sublabel: "Switch Scroll Mode (Ratchet / Free Spin)"
        labelSide: "left"; labelOffX: -140
    }
}
"""


def measure():
    """Return each label's position and width for several window widths."""
    class UiState(QObject):
        darkMode = Property(bool, lambda self: False, constant=True)
        fontFamily = Property(str, lambda self: "", constant=True)

    class Locale(QObject):
        strings = Property("QVariantMap", lambda self: {}, constant=True)

        @Slot(str, result=str)
        def trButton(self, text):
            return text

        @Slot(str, result=str)
        def trAction(self, text):
            return text

    app = QGuiApplication([])
    engine = QQmlEngine()
    ui_state, locale = UiState(), Locale()
    engine.rootContext().setContextProperty("uiState", ui_state)
    engine.rootContext().setContextProperty("lm", locale)
    component = QQmlComponent(engine)
    component.setData(
        SCENE, QUrl.fromLocalFile(os.path.join(ROOT, "ui", "qml", "Scene.qml")))
    scene = component.create()
    if scene is None:
        raise RuntimeError(component.errorString())
    result = {}
    for width in (1180, 740, 600):
        scene.setProperty("width", width)
        result[width] = {
            side: [scene.findChild(QObject, side).property(name)
                   for name in ("labelX", "labelWidth")]
            for side in ("left", "right")
        }
    del scene, component, engine, app
    return result


@unittest.skipIf(QGuiApplication is None, "PySide6 not installed in test environment")
class HotspotLabelTests(unittest.TestCase):
    def test_labels_stay_beside_the_mouse(self):
        # Text needs a QGuiApplication. Other tests in this process may already
        # have created a plain QCoreApplication, and there can be only one.
        run = subprocess.run(
            [sys.executable, os.path.abspath(__file__), "--measure"],
            capture_output=True, text=True, timeout=60)
        self.assertEqual(run.returncode, 0, run.stderr)
        measured = json.loads(run.stdout.splitlines()[-1])
        self.assertEqual(len(measured), 3)
        for width, labels in measured.items():
            with self.subTest(width=width):
                middle = int(width) / 2
                x, label_width = labels["right"]
                self.assertGreaterEqual(x, middle + 130)
                self.assertLessEqual(x + label_width, int(width))
                x, label_width = labels["left"]
                self.assertGreaterEqual(x, 0)
                self.assertLessEqual(x + label_width, middle - 130)


if __name__ == "__main__":
    if "--measure" in sys.argv:
        print(json.dumps(measure()), flush=True)
    else:
        unittest.main()
