from pathlib import Path
import unittest


ROOT = Path(__file__).resolve().parents[1]
MAIN_QML = (ROOT / "ui" / "qml" / "Main.qml").read_text(encoding="utf-8")
MOUSE_PAGE_QML = (ROOT / "ui" / "qml" / "MousePage.qml").read_text(
    encoding="utf-8"
)
RING_PAGE_QML = (ROOT / "ui" / "qml" / "ActionsRingConfig.qml").read_text(
    encoding="utf-8"
)


class MainQmlShortcutGuardTests(unittest.TestCase):
    def test_mouse_page_exposes_blocking_dialog_flag(self):
        self.assertIn("readonly property bool hasBlockingDialog", MOUSE_PAGE_QML)
        self.assertIn("keyCaptureDialog.visible", MOUSE_PAGE_QML)
        self.assertIn("addAppDialog.visible", MOUSE_PAGE_QML)
        self.assertIn("deleteDialog.visible", MOUSE_PAGE_QML)

    def test_hide_to_tray_shortcuts_are_window_scoped_and_gated(self):
        self.assertIn("readonly property bool shortcutsBlocked", MAIN_QML)
        self.assertIn("mousePageView.hasBlockingDialog", MAIN_QML)
        self.assertEqual(MAIN_QML.count("context: Qt.WindowShortcut"), 3)
        self.assertEqual(
            MAIN_QML.count("enabled: root.visible && !root.shortcutsBlocked"),
            3,
        )

    def test_ring_page_blocks_shortcuts_and_closes_its_panel_first(self):
        self.assertIn("|| ringPage.hasBlockingDialog", MAIN_QML)
        self.assertIn("ringPage.item.closePanel()", MAIN_QML)
        self.assertIn("function closePanel()", RING_PAGE_QML)
        self.assertIn(
            "hasBlockingDialog: ringKeyCaptureDialog.visible", RING_PAGE_QML)


if __name__ == "__main__":
    unittest.main()
