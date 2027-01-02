"""The selected-hotspot pulse must stay off the CPU while nobody looks at it.

A running QML animation dirties its item every frame and Qt Quick then repaints
the whole window, so an endless pulse behind another app (or in the tray) burns
CPU for nothing. docs/cpu-usage-review.md has the measurements.
"""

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
    from PySide6.QtQuick import QQuickItem
except ModuleNotFoundError:
    QGuiApplication = None

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

SCENE = b"""
import QtQuick
Item {
    id: mousePage
    property string selectedButton: ""
    property bool windowInFront: true
    width: 400; height: 400
    Item {
        id: mouse
        width: 200; height: 200
        property real offX: 0
        property real offY: 0
        property real paintedWidth: width
        property real paintedHeight: height
    }
    HotspotDot {
        objectName: "dot"
        anchors.fill: parent; imgItem: mouse
        normX: 0.5; normY: 0.5; buttonKey: "middle"
        label: "Middle button"
    }
}
"""


def _pulse_animation(scene):
    """Return the animation that drives the glow ring's scale."""
    for obj in scene.findChildren(QObject):
        if "SequentialAnimation" in obj.metaObject().className():
            return obj
    raise RuntimeError("no pulse animation found")


def _is_running(scene):
    return bool(_pulse_animation(scene).property("running"))


def _glow_scale(scene):
    # The animation is parented to the ring it scales.
    return _pulse_animation(scene).parent().property("scale")


def measure():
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
    scene.setProperty("selectedButton", "middle")
    result["selected_in_front"] = _is_running(scene)

    scene.setProperty("windowInFront", False)
    result["selected_in_background"] = _is_running(scene)

    scene.setProperty("windowInFront", True)
    result["back_in_front"] = _is_running(scene)

    scene.setProperty("selectedButton", "")
    result["deselected"] = _is_running(scene)
    result["glow_scale_after_stop"] = _glow_scale(scene)
    result["loops"] = _pulse_animation(scene).property("loops")

    del scene, component, engine, app
    return result


@unittest.skipIf(QGuiApplication is None, "PySide6 not installed in test environment")
class HotspotPulseTests(unittest.TestCase):
    def test_pulse_only_runs_for_the_window_in_front(self):
        # Text and Quick items need a QGuiApplication. Other tests in this
        # process may already have created a plain QCoreApplication, and there
        # can be only one.
        run = subprocess.run(
            [sys.executable, os.path.abspath(__file__), "--measure"],
            capture_output=True, text=True, timeout=60)
        self.assertEqual(run.returncode, 0, run.stderr)
        measured = json.loads(run.stdout.splitlines()[-1])
        self.assertTrue(measured["selected_in_front"])
        self.assertFalse(measured["selected_in_background"])
        self.assertTrue(measured["back_in_front"])
        self.assertFalse(measured["deselected"])
        self.assertAlmostEqual(measured["glow_scale_after_stop"], 1.0)

    def test_pulse_does_not_loop_forever(self):
        run = subprocess.run(
            [sys.executable, os.path.abspath(__file__), "--measure"],
            capture_output=True, text=True, timeout=60)
        self.assertEqual(run.returncode, 0, run.stderr)
        loops = json.loads(run.stdout.splitlines()[-1])["loops"]
        # Animation.Infinite is a negative sentinel; a decorative pulse must
        # end on its own.
        self.assertGreater(loops, 0)
        self.assertLessEqual(loops, 5)

    def test_mouse_page_checks_visibility_not_just_focus(self):
        # macOS still reports Window.active after the window is hidden to the
        # tray or minimized, so the page-level flag has to look at visibility.
        path = os.path.join(ROOT, "ui", "qml", "MousePage.qml")
        with open(path, encoding="utf-8") as handle:
            source = handle.read()
        start = source.index("property bool windowInFront:")
        binding = source[start:start + 300]
        self.assertIn("Window.active", binding)
        self.assertIn("Window.Hidden", binding)
        self.assertIn("Window.Minimized", binding)


if __name__ == "__main__":
    if "--measure" in sys.argv:
        print(json.dumps(measure()), flush=True)
    else:
        unittest.main()
