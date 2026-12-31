"""Drives the real mouse page: picking a button, and changing its action."""

import copy
import os
from pathlib import Path
import unittest
from unittest.mock import MagicMock, patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from core.config import DEFAULT_CONFIG

try:
    from PySide6.QtCore import Q_ARG, QEvent, QMetaObject, QObject, Qt, QUrl
    from PySide6.QtQml import QQmlApplicationEngine
    from PySide6.QtQuick import QQuickItem
    from PySide6.QtQuickControls2 import QQuickStyle
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QApplication

    import main_qml
    from core.logi_devices import build_connected_device_info
    from ui.backend import Backend
    from ui.locale_manager import LocaleManager
except ImportError:
    Backend = None
else:
    # The page needs a full application. The first test to run would otherwise
    # create a smaller one for the whole process.
    QQuickStyle.setStyle("Material")
    _APP = QApplication.instance() or QApplication([])

ROOT = Path(__file__).resolve().parents[1]


@unittest.skipIf(Backend is None, "PySide6 not installed in test environment")
class MousePageTests(unittest.TestCase):
    def setUp(self):
        self.app = _APP
        for target in ("load_config", "save_config", "supports_login_startup"):
            patcher = patch(f"ui.backend.{target}", return_value=(
                copy.deepcopy(DEFAULT_CONFIG) if target == "load_config" else False))
            patcher.start()
            self.addCleanup(patcher.stop)
        # set_mapping writes through core.config itself.
        patcher = patch("core.config.save_config")
        patcher.start()
        self.addCleanup(patcher.stop)

        self.backend = Backend(engine=None, root_dir=str(ROOT))
        self.ui_state = main_qml.UiState(self.app)
        self.locale = LocaleManager("en")
        self.engine = QQmlApplicationEngine()
        self.engine.addImageProvider(
            "appicons", main_qml.AppIconProvider(str(ROOT)))
        self.engine.addImageProvider(
            "systemicons", main_qml.SystemIconProvider())
        context = self.engine.rootContext()
        for name, value in {
            "backend": self.backend, "uiState": self.ui_state,
            "lm": self.locale, "launchHidden": True, "appVersion": "",
            "appBuildMode": "", "appCommit": "", "appLaunchPath": "",
        }.items():
            context.setContextProperty(name, value)
        self.engine.load(QUrl.fromLocalFile(str(ROOT / "ui/qml/Main.qml")))
        self.window = self.engine.rootObjects()[0]
        self.page = next(
            o for o in self.window.findChildren(QObject)
            if o.metaObject().indexOfProperty("selectedButton") >= 0)
        self.use_mouse("MX Master 4")

    def tearDown(self):
        if hasattr(self, "engine"):
            # The page reads the backend, so it has to go first.
            self.engine.deleteLater()
            self.app.sendPostedEvents(None, QEvent.DeferredDelete)

    def use_mouse(self, name):
        device = build_connected_device_info(product_name=name)
        self.backend._mouse_connected = True
        self.backend._apply_device_layout(device)
        self.backend.mouseConnectedChanged.emit()

    def call(self, name, *args):
        QMetaObject.invokeMethod(
            self.page, name, Qt.DirectConnection,
            *[Q_ARG("QVariant", a) for a in args])

    def mapping(self, key):
        return self.backend._cfg["profiles"]["default"]["mappings"].get(key)

    def test_picking_an_action_changes_the_selected_button(self):
        self.call("selectButton", "xbutton1")
        self.assertTrue(self.page.property("panelOpen"))
        self.call("pickAction", "emoji_picker")
        self.assertEqual(self.mapping("xbutton1"), "emoji_picker")
        self.assertEqual(self.page.property("editActionId"), "emoji_picker")

    def test_each_side_of_the_horizontal_wheel_has_its_own_action(self):
        self.call("selectHScroll")
        self.assertEqual(self.page.property("editKey"), "hscroll_left")
        self.call("pickAction", "volume_down")
        self.page.setProperty("pickedKey", "hscroll_right")
        self.call("pickAction", "volume_up")
        self.assertEqual(self.mapping("hscroll_left"), "volume_down")
        self.assertEqual(self.mapping("hscroll_right"), "volume_up")

    def test_gesture_swipe_switches_between_one_and_five_actions(self):
        self.call("selectButton", "middle")
        self.assertEqual(self.page.property("editKey"), "middle")
        self.call("setGestureSwipe", True)
        self.assertEqual(self.mapping("middle"), "gesture_swipe")
        self.assertEqual(self.page.property("editKey"), "middle_tap")
        self.page.setProperty("pickedKey", "middle_up")
        self.call("pickAction", "copy")
        self.assertEqual(self.mapping("middle_up"), "copy")
        self.assertEqual(self.mapping("middle"), "gesture_swipe")
        self.call("setGestureSwipe", False)
        self.assertEqual(self.mapping("middle"), "none")
        self.assertEqual(self.page.property("editKey"), "middle")

    @staticmethod
    def _as_py(value):
        return value.toVariant() if hasattr(value, "toVariant") else value

    @staticmethod
    def _visual_items(item):
        if not isinstance(item, QQuickItem):
            return
        yield item
        for child in item.childItems():
            yield from MousePageTests._visual_items(child)

    def _wheel_hotspot_dot(self):
        # Repeater delegates live in the visual childItems() tree rather than
        # the QObject parent chain, so walk visual items to find HotspotDot.
        dots = [
            o for o in self._visual_items(self.page)
            if o.metaObject().indexOfProperty("buttonKey") >= 0
            and self._as_py(o.property("buttonKey")) == "middle"
            and not self._as_py(o.property("isHScroll"))
        ]
        self.assertEqual(len(dots), 1, "expected one middle wheel hotspot dot")
        return dots[0]

    def _action_panel(self):
        panels = [
            o for o in self.page.findChildren(QObject)
            if o.metaObject().indexOfProperty("gestureOffered") >= 0
            and o.metaObject().indexOfProperty("targets") >= 0
        ]
        self.assertEqual(len(panels), 1, "expected one ActionPanel on MousePage")
        return panels[0]

    def test_mx_master_3s_wheel_hotspot_opens_full_middle_editor_with_gesture_swipe(self):
        # Review regression guard: wheel dot must open the full middle editor
        # (selectedButton == "middle"), not a separate vertical scroll panel.
        self.use_mouse("MX Master 3S")
        self.backend._cfg["profiles"]["default"]["mappings"]["middle"] = (
            "gesture_swipe")
        self.backend.mappingsChanged.emit()
        self.app.processEvents()

        dot = self._wheel_hotspot_dot()
        self.assertEqual(self._as_py(dot.property("label")), "Middle button")

        self.assertTrue(QMetaObject.invokeMethod(
            dot, "triggerSelection", Qt.DirectConnection))
        self.app.processEvents()

        self.assertEqual(self.page.property("selectedButton"), "middle")
        self.assertTrue(self.page.property("panelOpen"))
        self.assertTrue(self.page.property("isGestureSwipeMode"))
        self.assertTrue(self.page.property("isGestureSwipeEligible"))
        self.assertTrue(self._as_py(dot.property("isSelected")))

        panel = self._action_panel()
        self.assertTrue(self._as_py(panel.property("gestureOffered")))
        self.assertTrue(self._as_py(panel.property("gestureOn")))
        target_keys = [
            self._as_py(t)["key"]
            for t in self._as_py(panel.property("targets"))
        ]
        for key in (
            "middle_tap", "middle_left", "middle_right", "middle_up",
            "middle_down", "vscroll_up", "vscroll_down",
        ):
            self.assertIn(key, target_keys)

    def test_mx_master_3s_wheel_editor_edits_middle_and_vertical_scroll(self):
        self.use_mouse("MX Master 3S")
        self.call("selectButton", "middle")
        self.app.processEvents()

        self.assertEqual(self.page.property("selectedButton"), "middle")
        self.assertEqual(self.page.property("editKey"), "middle")
        self.assertTrue(self.page.property("isGestureSwipeEligible"))

        panel = self._action_panel()
        self.assertTrue(self._as_py(panel.property("gestureOffered")))
        self.assertFalse(self._as_py(panel.property("gestureOn")))
        targets = [self._as_py(t) for t in self._as_py(panel.property("targets"))]
        self.assertEqual(
            [t["key"] for t in targets],
            ["middle", "vscroll_up", "vscroll_down"],
        )
        self.assertTrue(all(t["label"] for t in targets))

        # Defaults stay pass-through for scroll directions; middle mapping intact.
        self.assertEqual(self.mapping("vscroll_up"), "none")
        self.assertEqual(self.mapping("vscroll_down"), "none")
        self.assertEqual(self.mapping("middle"), "none")

        self.page.setProperty("pickedKey", "vscroll_up")
        self.call("pickAction", "scroll_up")
        self.page.setProperty("pickedKey", "vscroll_down")
        self.call("pickAction", "volume_down")
        self.assertEqual(self.mapping("vscroll_up"), "scroll_up")
        self.assertEqual(self.mapping("vscroll_down"), "volume_down")
        self.assertEqual(self.mapping("middle"), "none")

        # Middle click row still edits "middle" directly.
        self.page.setProperty("pickedKey", "middle")
        self.call("pickAction", "copy")
        self.assertEqual(self.mapping("middle"), "copy")

        # Enabling Gesture Swipe from the wheel editor switches on the real
        # "middle" mapping and keeps vertical scroll editable alongside it.
        self.page.setProperty("pickedKey", "")
        self.call("setGestureSwipe", True)
        self.assertEqual(self.mapping("middle"), "gesture_swipe")
        self.assertEqual(self.page.property("editKey"), "middle_tap")
        self.assertTrue(self._as_py(panel.property("gestureOn")))

    def test_panel_closes_on_second_click_and_on_escape(self):
        self.call("selectButton", "middle")
        self.call("selectButton", "middle")
        self.assertFalse(self.page.property("panelOpen"))
        self.call("selectButton", "middle")
        self.call("closePanel")
        self.assertFalse(self.page.property("panelOpen"))
        self.assertIn(
            "mousePageView.closePanel()",
            (ROOT / "ui/qml/Main.qml").read_text("utf-8"))

    def lit_buttons(self):
        pressed = self.page.property("pressedButtons")
        return set(getattr(pressed, "toVariant", lambda: pressed)())

    def test_real_presses_light_up_their_button(self):
        self.backend.buttonActivity.emit("xbutton1", True)
        self.backend.buttonActivity.emit("hscroll_right", True)
        self.assertEqual(self.lit_buttons(), {"xbutton1", "hscroll_left"})
        self.backend.buttonActivity.emit("xbutton1", False)
        self.assertEqual(self.lit_buttons(), {"hscroll_left"})
        QTest.qWait(400)    # the wheel reports no release
        self.assertEqual(self.lit_buttons(), set())

    def test_presses_are_only_read_while_the_page_is_visible(self):
        self.backend._engine = engine = MagicMock()
        wanted = engine.set_button_activity_callback
        self.window.show()
        self.app.processEvents()
        self.assertIsNotNone(wanted.call_args.args[0])
        self.window.setProperty("currentPage", 1)
        self.app.processEvents()
        self.assertIsNone(wanted.call_args.args[0])
        self.window.setProperty("currentPage", 0)
        self.app.processEvents()
        self.assertIsNotNone(wanted.call_args.args[0])
        self.window.hide()
        self.app.processEvents()
        self.assertIsNone(wanted.call_args.args[0])


class LockScreenTests(unittest.TestCase):
    @unittest.skipUnless(os.name == "nt", "Windows only")
    def test_lock_screen_does_not_send_keys(self):
        from core import key_simulator
        with (
            patch.object(key_simulator.ctypes.windll.user32,
                         "LockWorkStation", create=True) as lock,
            patch.object(key_simulator, "SendInput") as send,
        ):
            key_simulator.execute_action("lock_screen")
        lock.assert_called_once_with()
        send.assert_not_called()


if __name__ == "__main__":
    unittest.main()
