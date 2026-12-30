"""Vertical scroll hotspot & editor wiring in QML (spec section 2)."""

import json
import os
import subprocess
import sys
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

try:
    from PySide6.QtGui import QGuiApplication
except ModuleNotFoundError:
    QGuiApplication = None

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

SCENE = b"""
import QtQuick
Item {
    id: mousePage
    property string selectedButton: ""
    property int vscrollCalls: 0
    property string lastButtonCall: ""
    function selectVScroll() {
        vscrollCalls += 1
        selectedButton = selectedButton === "vscroll_up" ? "" : "vscroll_up"
    }
    function selectHScroll() {
        selectedButton = selectedButton === "hscroll_left" ? "" : "hscroll_left"
    }
    function selectButton(key) {
        lastButtonCall = key
        selectedButton = selectedButton === key ? "" : key
    }
    width: 400; height: 300
    Item {
        id: mouse
        property real offX: 0
        property real offY: 0
        property real paintedWidth: 200
        property real paintedHeight: 200
    }
    HotspotDot {
        objectName: "vscrollDot"
        anchors.fill: parent; imgItem: mouse
        normX: 0.2458; normY: 0.3897; buttonKey: "middle"
        label: "Vertical scroll"; isVScroll: true
    }
    HotspotDot {
        objectName: "plainDot"
        anchors.fill: parent; imgItem: mouse
        normX: 0.6; normY: 0.5; buttonKey: "middle"
        label: "Middle button"
    }
}
"""

SUBPROCESS_SCRIPT = r"""
import json, os, sys
root, scene_bytes = sys.argv[1], sys.argv[2].encode("latin1")
sys.path.insert(0, os.path.join(root, "ui", "qml"))
from PySide6.QtCore import QObject, Property, QMetaObject, Qt, QUrl, Slot
from PySide6.QtQml import QQmlComponent, QQmlEngine
from PySide6.QtGui import QGuiApplication

class UiState(QObject):
    darkMode = Property(bool, lambda self: False, constant=True)
    fontFamily = Property(str, lambda self: "", constant=True)

class Locale(QObject):
    strings = Property("QVariantMap", lambda self: {}, constant=True)
    @Slot(str, result=str)
    def trButton(self, text): return text
    @Slot(str, result=str)
    def trAction(self, text): return text

app = QGuiApplication([])
engine = QQmlEngine()
engine.rootContext().setContextProperty("uiState", UiState())
engine.rootContext().setContextProperty("lm", Locale())
engine.addImportPath(os.path.join(root, "ui", "qml"))
component = QQmlComponent(engine)
component.setData(
    scene_bytes,
    QUrl.fromLocalFile(os.path.join(root, "ui", "qml", "Scene.qml")),
)
scene = component.create()
assert scene is not None, component.errorString()
vdot = scene.findChild(QObject, "vscrollDot")
pdot = scene.findChild(QObject, "plainDot")

out = {}
out["initial_selected"] = vdot.property("isSelected")
QMetaObject.invokeMethod(vdot, "triggerSelection", Qt.DirectConnection)
out["vscroll_calls"] = scene.property("vscrollCalls")
out["selected_after_vscroll"] = scene.property("selectedButton")
out["vdot_selected"] = vdot.property("isSelected")
out["pdot_selected_when_vscroll_selected"] = pdot.property("isSelected")
QMetaObject.invokeMethod(vdot, "triggerSelection", Qt.DirectConnection)
out["selected_after_toggle"] = scene.property("selectedButton")
out["vdot_selected_after_toggle"] = vdot.property("isSelected")
QMetaObject.invokeMethod(pdot, "triggerSelection", Qt.DirectConnection)
out["selected_after_plain"] = scene.property("selectedButton")
out["last_button_call"] = scene.property("lastButtonCall")
out["pdot_selected_plain"] = pdot.property("isSelected")
out["vdot_selected_when_plain"] = vdot.property("isSelected")
print(json.dumps(out))
"""


@unittest.skipIf(QGuiApplication is None, "PySide6 not installed in test environment")
class VScrollQmlTests(unittest.TestCase):
    def test_hotspot_dot_vscroll_selection(self):
        run = subprocess.run(
            [
                sys.executable,
                "-c",
                SUBPROCESS_SCRIPT,
                ROOT,
                SCENE.decode("latin1"),
            ],
            capture_output=True,
            text=True,
            timeout=60,
        )
        self.assertEqual(run.returncode, 0, run.stderr)
        data = json.loads(run.stdout.strip().splitlines()[-1])
        self.assertFalse(data["initial_selected"])
        self.assertEqual(data["vscroll_calls"], 1)
        self.assertEqual(data["selected_after_vscroll"], "vscroll_up")
        self.assertTrue(data["vdot_selected"])
        self.assertFalse(data["pdot_selected_when_vscroll_selected"])
        self.assertEqual(data["selected_after_toggle"], "")
        self.assertFalse(data["vdot_selected_after_toggle"])
        self.assertEqual(data["selected_after_plain"], "middle")
        self.assertEqual(data["last_button_call"], "middle")
        self.assertTrue(data["pdot_selected_plain"])
        self.assertFalse(data["vdot_selected_when_plain"])

    def test_mouse_page_editor_wiring(self):
        with open(
            os.path.join(ROOT, "ui", "qml", "MousePage.qml"), encoding="utf-8"
        ) as fh:
            qml = fh.read()

        self.assertIn('isVScroll: hotspot["isVScroll"] === true', qml)
        self.assertIn("function selectVScroll()", qml)
        self.assertIn('if (hotspot.summaryType === "vscroll")', qml)
        self.assertIn('"U: " + lm.trAction(vscrollUpActionLabel)', qml)
        self.assertIn('s["mouse.vertical_scroll"] || "Vertical Scroll"', qml)
        self.assertIn('s["mouse.configure_vscroll_actions"]', qml)
        self.assertIn('s["mouse.scroll_up"] || "SCROLL UP"', qml)
        self.assertIn('s["mouse.scroll_down"] || "SCROLL DOWN"', qml)
        self.assertIn('s["mouse.middle_click"] || "MIDDLE CLICK"', qml)
        self.assertIn('selectedProfile, "vscroll_up", aid', qml)
        self.assertIn('selectedProfile, "vscroll_down", aid', qml)
        self.assertIn('selectedProfile, "middle", aid', qml)
        self.assertIn('selectedButton !== "vscroll_up"', qml)

        # The three vscroll chip groups must each hide activate_actions_ring.
        block = qml.split("// Vertical scroll: up + down + middle click rows", 1)[1]
        block = block.split("// Single button: categorized chips", 1)[0]
        self.assertEqual(block.count('modelData.id !== "activate_actions_ring"'), 3)


if __name__ == "__main__":
    unittest.main()
