"""Labels around the mouse picture must not cover it in a narrow window (#351)."""

import os
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

try:
    from PySide6.QtCore import QObject, Property, QUrl, Slot
    from PySide6.QtQml import QQmlComponent, QQmlEngine
    from PySide6.QtWidgets import QApplication
except ModuleNotFoundError:
    QApplication = None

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


@unittest.skipIf(QApplication is None, "PySide6 not installed in test environment")
class HotspotLabelTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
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

        cls.app = QApplication.instance() or QApplication([])
        cls.engine = QQmlEngine()
        cls.context = (UiState(), Locale())
        cls.engine.rootContext().setContextProperty("uiState", cls.context[0])
        cls.engine.rootContext().setContextProperty("lm", cls.context[1])

    def test_labels_stay_beside_the_mouse(self):
        component = QQmlComponent(self.engine)
        base = QUrl.fromLocalFile(os.path.join(ROOT, "ui", "qml", "Scene.qml"))
        component.setData(SCENE, base)
        scene = component.create()
        self.assertIsNotNone(scene, component.errorString())
        for width in (1180, 740, 600):
            with self.subTest(width=width):
                scene.setProperty("width", width)
                left_edge, right_edge = width / 2 - 130, width / 2 + 130
                right = scene.findChild(QObject, "right")
                left = scene.findChild(QObject, "left")
                self.assertGreaterEqual(right.property("labelX"), right_edge)
                self.assertLessEqual(
                    right.property("labelX") + right.property("labelWidth"), width)
                self.assertGreaterEqual(left.property("labelX"), 0)
                self.assertLessEqual(
                    left.property("labelX") + left.property("labelWidth"), left_edge)


if __name__ == "__main__":
    unittest.main()
