import importlib
import os
import sys
import types
import unittest
from unittest.mock import MagicMock, call, patch

from core import key_simulator


class KeySimulatorActionTests(unittest.TestCase):
    @unittest.skipUnless(sys.platform in ("darwin", "win32"), "desktop switching actions are platform-specific")
    def test_desktop_switch_actions_exist(self):
        self.assertIn("space_left", key_simulator.ACTIONS)
        self.assertIn("space_right", key_simulator.ACTIONS)
        self.assertEqual(key_simulator.ACTIONS["space_left"]["label"], "Previous Desktop")
        self.assertEqual(key_simulator.ACTIONS["space_right"]["label"], "Next Desktop")

    @unittest.skipUnless(sys.platform in ("darwin", "win32"), "tab switching actions are platform-specific")
    def test_tab_switch_actions_exist(self):
        self.assertIn("next_tab", key_simulator.ACTIONS)
        self.assertIn("prev_tab", key_simulator.ACTIONS)
        self.assertEqual(key_simulator.ACTIONS["next_tab"]["category"], "Browser")
        self.assertEqual(key_simulator.ACTIONS["prev_tab"]["category"], "Browser")
        self.assertTrue(len(key_simulator.ACTIONS["next_tab"]["keys"]) > 0)
        self.assertTrue(len(key_simulator.ACTIONS["prev_tab"]["keys"]) > 0)


class CustomShortcutParsingTests(unittest.TestCase):
    def test_build_custom_key_name_map_adds_common_aliases(self):
        key_map = key_simulator._build_custom_key_name_map({
            "ctrl": 1,
            "alt": 2,
            "super": 3,
            "enter": 4,
            "esc": 5,
        })

        self.assertEqual(key_map["control"], 1)
        self.assertEqual(key_map["option"], 2)
        self.assertEqual(key_map["opt"], 2)
        self.assertEqual(key_map["cmd"], 3)
        self.assertEqual(key_map["command"], 3)
        self.assertEqual(key_map["meta"], 3)
        self.assertEqual(key_map["win"], 3)
        self.assertEqual(key_map["windows"], 3)
        self.assertEqual(key_map["return"], 4)
        self.assertEqual(key_map["escape"], 5)

    def test_parse_custom_combo_accepts_digit_keys(self):
        keys = key_simulator._parse_custom_combo(
            "custom:ctrl+4",
            {"ctrl": 17, "4": 52},
        )
        self.assertEqual(keys, [17, 52])

    def test_parse_custom_combo_accepts_manual_shifted_symbols(self):
        keys = key_simulator._parse_custom_combo(
            "custom:ctrl+<",
            {"ctrl": 17, "shift": 16, "comma": 188},
        )
        self.assertEqual(keys, [17, 16, 188])

    def test_parse_custom_combo_rejects_multiple_non_modifier_keys(self):
        self.assertIsNone(
            key_simulator._parse_custom_combo(
                "custom:ctrl+a+b",
                {"ctrl": 17, "a": 65, "b": 66},
            )
        )

    def test_windows_custom_shortcut_codes_include_f13_through_f24(self):
        self.assertEqual(key_simulator.WINDOWS_FUNCTION_KEY_CODES["f1"], 0x70)
        self.assertEqual(key_simulator.WINDOWS_FUNCTION_KEY_CODES["f12"], 0x7B)
        self.assertEqual(key_simulator.WINDOWS_FUNCTION_KEY_CODES["f13"], 0x7C)
        self.assertEqual(key_simulator.WINDOWS_FUNCTION_KEY_CODES["f24"], 0x87)


class LinuxDesktopShortcutTests(unittest.TestCase):
    _SCREENSHOT_ACTIONS = {
        "screenshot_region_clip": "Screenshot Region → Clipboard",
        "screenshot_region_file": "Screenshot Region → File",
        "screenshot_full_clip": "Screenshot Full Screen → Clipboard",
        "screenshot_full_file": "Screenshot Full Screen → File",
    }

    def _reload_for_linux(self, desktop: str):
        with (
            patch.object(sys, "platform", "linux"),
            patch.dict(os.environ, {"XDG_CURRENT_DESKTOP": desktop}, clear=False),
        ):
            importlib.reload(key_simulator)
        self.addCleanup(importlib.reload, key_simulator)
        return key_simulator

    def test_gnome_uses_super_page_keys_for_workspace_switching(self):
        module = self._reload_for_linux("GNOME")

        self.assertEqual(
            module.ACTIONS["space_left"]["keys"],
            [module.KEY_LEFTMETA, module.KEY_PAGEUP],
        )
        self.assertEqual(
            module.ACTIONS["space_right"]["keys"],
            [module.KEY_LEFTMETA, module.KEY_PAGEDOWN],
        )

    def test_kde_uses_ctrl_super_arrow_for_workspace_switching(self):
        module = self._reload_for_linux("KDE")

        self.assertEqual(
            module.ACTIONS["space_left"]["keys"],
            [module.KEY_LEFTCTRL, module.KEY_LEFTMETA, module.KEY_LEFT],
        )
        self.assertEqual(
            module.ACTIONS["space_right"]["keys"],
            [module.KEY_LEFTCTRL, module.KEY_LEFTMETA, module.KEY_RIGHT],
        )

    def test_linux_custom_shortcuts_include_digit_keys_and_aliases(self):
        module = self._reload_for_linux("GNOME")

        self.assertEqual(module._KEY_NAME_TO_CODE["4"], module.KEY_4)
        self.assertIn(module.KEY_4, module._ALL_KEY_CODES)
        self.assertEqual(module._KEY_NAME_TO_CODE["control"], module.KEY_LEFTCTRL)
        self.assertEqual(module._KEY_NAME_TO_CODE["cmd"], module.KEY_LEFTMETA)
        self.assertEqual(module._KEY_NAME_TO_CODE["insert"], 110)
        self.assertIn(module._KEY_NAME_TO_CODE["semicolon"], module._ALL_KEY_CODES)
        self.assertIn(module._KEY_NAME_TO_CODE["f24"], module._ALL_KEY_CODES)

    def test_linux_screenshot_actions_are_native_requests(self):
        module = self._reload_for_linux("KDE")

        for action_id, label in self._SCREENSHOT_ACTIONS.items():
            self.assertIn(action_id, module.ACTIONS)
            self.assertEqual(module.ACTIONS[action_id]["label"], label)
            self.assertEqual(module.ACTIONS[action_id]["category"], "Screenshot")
            self.assertEqual(module.ACTIONS[action_id]["keys"], [])
            self.assertTrue(module.is_screenshot_action(action_id))

    def test_linux_screenshot_actions_dispatch_to_handler_not_keys(self):
        module = self._reload_for_linux("KDE")
        calls = []
        module.set_screenshot_action_handler(calls.append)

        with patch.object(module, "send_key_combo") as send_key_combo:
            module.execute_action("screenshot_region_file")

        self.assertEqual(calls, ["screenshot_region_file"])
        send_key_combo.assert_not_called()


class WindowsScreenshotActionTests(unittest.TestCase):
    _ACTIONS = {
        "screenshot_region_clip": "Screenshot Region → Clipboard",
        "screenshot_region_file": "Screenshot Region → File",
        "screenshot_full_clip": "Screenshot Full Screen → Clipboard",
        "screenshot_full_file": "Screenshot Full Screen → File",
    }

    def _reload_for_windows(self):
        import ctypes

        def fake_send_input(*_args):
            return 1

        fake_send_input.argtypes = []
        fake_send_input.restype = 1
        fake_windll = types.SimpleNamespace(
            user32=types.SimpleNamespace(SendInput=fake_send_input)
        )
        platform_patch = patch.object(sys, "platform", "win32")
        windll_patch = patch.object(ctypes, "windll", fake_windll, create=True)
        platform_patch.start()
        windll_patch.start()
        module = importlib.reload(key_simulator)
        self.addCleanup(importlib.reload, key_simulator)
        self.addCleanup(platform_patch.stop)
        self.addCleanup(windll_patch.stop)
        return module

    def test_windows_screenshot_actions_are_native_requests(self):
        module = self._reload_for_windows()

        for action_id, label in self._ACTIONS.items():
            self.assertIn(action_id, module.ACTIONS)
            self.assertEqual(module.ACTIONS[action_id]["label"], label)
            self.assertEqual(module.ACTIONS[action_id]["category"], "Screenshot")
            self.assertEqual(module.ACTIONS[action_id]["keys"], [])
            self.assertTrue(module.is_screenshot_action(action_id))

    def test_windows_screenshot_actions_dispatch_to_handler_not_keys(self):
        module = self._reload_for_windows()
        calls = []
        module.set_screenshot_action_handler(calls.append)

        with patch.object(module, "send_key_combo") as send_key_combo:
            module.execute_action("screenshot_full_clip")

        self.assertEqual(calls, ["screenshot_full_clip"])
        send_key_combo.assert_not_called()


class MacOSZoomActionTests(unittest.TestCase):
    _SCREENSHOT_ACTIONS = {
        "screenshot_region_clip": "Screenshot Region → Clipboard",
        "screenshot_region_file": "Screenshot Region → File",
        "screenshot_full_clip": "Screenshot Full Screen → Clipboard",
        "screenshot_full_file": "Screenshot Full Screen → File",
    }

    def _reload_for_macos(self):
        with patch.object(sys, "platform", "darwin"):
            importlib.reload(key_simulator)
        self.addCleanup(importlib.reload, key_simulator)
        return key_simulator

    def test_zoom_actions_exist(self):
        module = self._reload_for_macos()

        self.assertEqual(module.ACTIONS["zoom_in"]["label"], "Zoom In")
        self.assertEqual(module.ACTIONS["zoom_in"]["category"], "Navigation")
        self.assertEqual(module.ACTIONS["zoom_in"]["keys"], [])
        self.assertEqual(module.ACTIONS["zoom_out"]["label"], "Zoom Out")
        self.assertEqual(module.ACTIONS["zoom_out"]["category"], "Navigation")
        self.assertEqual(module.ACTIONS["zoom_out"]["keys"], [])
        self.assertEqual(module.ACTIONS["zoom_reset"]["label"], "Zoom Reset")
        self.assertEqual(module.ACTIONS["zoom_reset"]["category"], "Navigation")
        self.assertEqual(module.ACTIONS["zoom_reset"]["keys"], [])

    def _hotkey_events(self, modifiers, failing_vk=None):
        """Events posted for a hotkey, as (keycode, down, flags)."""
        module = self._reload_for_macos()
        posted = []
        quartz = MagicMock()
        quartz.CGEventCreateKeyboardEvent.side_effect = (
            lambda _source, vk, down: None if vk == failing_vk else [vk, down])
        quartz.CGEventSetFlags.side_effect = lambda ev, flags: ev.append(flags)
        quartz.CGEventPost.side_effect = lambda _tap, ev: posted.append(tuple(ev))
        masks = {
            module.kVK_Command: 0x100000, module.kVK_Shift: 0x20000,
            module.kVK_Option: 0x80000, module.kVK_Control: 0x40000,
        }
        with (
            patch.object(module, "Quartz", quartz, create=True),
            patch.object(module, "_MOD_FLAGS", masks),
        ):
            ok = module._post_hotkey_events(module.kVK_LeftArrow, modifiers)
        return module, ok, posted

    def test_desktop_switch_releases_control(self):
        # Issue #348: Control stayed down and left clicks became right clicks.
        control_fn = 0x840000   # what macOS reports for Move left a space
        module, ok, posted = self._hotkey_events(control_fn)
        self.assertTrue(ok)
        self.assertEqual(posted, [
            (module.kVK_Control, True, 0x40000),
            (module.kVK_LeftArrow, True, control_fn),
            (module.kVK_LeftArrow, False, control_fn),
            (module.kVK_Control, False, 0),
        ])

    def test_hotkey_releases_every_modifier_it_pressed(self):
        _, _, posted = self._hotkey_events(0x40000 | 0x20000)
        pressed = [vk for vk, down, _ in posted if down]
        released = [vk for vk, down, _ in posted if not down]
        self.assertCountEqual(pressed, released)
        self.assertEqual(posted[-1][2], 0)

    def test_released_modifiers_are_not_pressed_again(self):
        """A new event still carries a modifier released just before it."""
        module = self._reload_for_macos()
        stale, posted = 0x40000 | 0x20000, []
        quartz = MagicMock()
        quartz.CGEventCreateKeyboardEvent.side_effect = (
            lambda _source, vk, down: {"down": down, "flags": stale})
        quartz.CGEventGetFlags.side_effect = lambda ev: ev["flags"]
        quartz.CGEventSetFlags.side_effect = (
            lambda ev, flags: ev.update(flags=flags))
        quartz.CGEventPost.side_effect = lambda _tap, ev: posted.append(ev)
        masks = {module.kVK_Shift: 0x20000, module.kVK_Control: 0x40000}
        with (
            patch.object(module, "Quartz", quartz, create=True),
            patch.object(module, "_QUARTZ_OK", True),
            patch.object(module, "_MOD_FLAGS", masks),
        ):
            for release in (
                lambda: module.hold_modifiers("custom:ctrl+shift", False),
                lambda: module.send_key_combo(
                    [module.kVK_Control, module.kVK_Shift, 0x00], hold_ms=0),
            ):
                posted.clear()
                release()
                self.assertFalse(posted[-1]["down"])
                self.assertEqual(posted[-1]["flags"], 0)

    def test_hotkey_that_cannot_be_built_presses_nothing(self):
        _, ok, posted = self._hotkey_events(0x40000, failing_vk=0x7B)
        self.assertFalse(ok)
        self.assertEqual(posted, [])

    def test_zoom_in_sends_three_command_equal_presses(self):
        module = self._reload_for_macos()

        with patch.object(module, "send_key_combo") as send_key_combo:
            module.execute_action("zoom_in")

        expected = [module.kVK_Command, module.kVK_ANSI_Equal]
        self.assertEqual(send_key_combo.call_count, 3)
        send_key_combo.assert_has_calls([
            call(expected, hold_ms=0),
            call(expected, hold_ms=0),
            call(expected, hold_ms=0),
        ])

    def test_zoom_out_sends_three_command_minus_presses(self):
        module = self._reload_for_macos()

        with patch.object(module, "send_key_combo") as send_key_combo:
            module.execute_action("zoom_out")

        expected = [module.kVK_Command, module.kVK_ANSI_Minus]
        self.assertEqual(send_key_combo.call_count, 3)
        send_key_combo.assert_has_calls([
            call(expected, hold_ms=0),
            call(expected, hold_ms=0),
            call(expected, hold_ms=0),
        ])

    def test_zoom_reset_sends_one_command_zero_press(self):
        module = self._reload_for_macos()

        with patch.object(module, "send_key_combo") as send_key_combo:
            module.execute_action("zoom_reset")

        send_key_combo.assert_called_once_with(
            [module.kVK_Command, module.kVK_ANSI_0], hold_ms=0)

    def test_existing_alt_tab_action_still_uses_standard_key_path(self):
        module = self._reload_for_macos()

        with patch.object(module, "send_key_combo") as send_key_combo:
            module.execute_action("alt_tab")

        send_key_combo.assert_called_once_with([module.kVK_Command, module.kVK_Tab])

    def test_macos_screenshot_actions_keep_shortcut_defaults(self):
        module = self._reload_for_macos()

        for action_id, label in self._SCREENSHOT_ACTIONS.items():
            self.assertIn(action_id, module.ACTIONS)
            self.assertEqual(module.ACTIONS[action_id]["label"], label)
            self.assertEqual(module.ACTIONS[action_id]["category"], "Screenshot")
            self.assertTrue(module.ACTIONS[action_id]["keys"])
            self.assertTrue(module.is_screenshot_action(action_id))

    def test_macos_screenshot_action_without_handler_falls_back_to_shortcut(self):
        module = self._reload_for_macos()

        with patch.object(module, "send_key_combo") as send_key_combo:
            module.execute_action("screenshot_full_file")

        send_key_combo.assert_called_once_with(
            [module.kVK_Command, module.kVK_Shift, module.kVK_ANSI_3]
        )

    def test_macos_screenshot_helper_sends_existing_shortcut(self):
        module = self._reload_for_macos()

        with patch.object(module, "send_key_combo") as send_key_combo:
            handled = module.execute_screenshot_shortcut("screenshot_region_clip")

        self.assertTrue(handled)
        send_key_combo.assert_called_once_with(
            [module.kVK_Command, module.kVK_Shift, module.kVK_Control, module.kVK_ANSI_4]
        )

    def test_macos_screenshot_action_dispatches_to_registered_handler(self):
        module = self._reload_for_macos()
        calls = []
        module.set_screenshot_action_handler(calls.append)

        with patch.object(module, "send_key_combo") as send_key_combo:
            module.execute_action("screenshot_region_file")

        self.assertEqual(calls, ["screenshot_region_file"])
        send_key_combo.assert_not_called()


class CustomShortcutCaptureTests(unittest.TestCase):
    def test_custom_action_label_uses_platform_display_names(self):
        self.assertEqual(
            key_simulator.custom_action_label(
                "custom:cmd+w",
                platform_name="darwin",
            ),
            "Cmd + W",
        )
        self.assertEqual(
            key_simulator.custom_action_label(
                "custom:super+w",
                platform_name="win32",
            ),
            "Win + W",
        )
        self.assertEqual(
            key_simulator.custom_action_label(
                "custom:super+w",
                platform_name="linux",
            ),
            "Super + W",
        )

    def test_macos_swaps_qt_control_and_meta_semantics(self):
        self.assertEqual(
            key_simulator.normalize_captured_shortcut_parts(
                ["ctrl"],
                "w",
                platform_name="darwin",
            ),
            "super+w",
        )
        self.assertEqual(
            key_simulator.normalize_captured_shortcut_parts(
                ["super"],
                "w",
                platform_name="darwin",
            ),
            "ctrl+w",
        )
        self.assertEqual(
            key_simulator.normalize_captured_shortcut_parts(
                ["ctrl"],
                "ctrl",
                platform_name="darwin",
            ),
            "super",
        )
        self.assertEqual(
            key_simulator.normalize_captured_shortcut_parts(
                ["super"],
                "super",
                platform_name="darwin",
            ),
            "ctrl",
        )

    def test_non_macos_keeps_qt_control_and_meta_semantics(self):
        self.assertEqual(
            key_simulator.normalize_captured_shortcut_parts(
                ["ctrl"],
                "w",
                platform_name="linux",
            ),
            "ctrl+w",
        )
        self.assertEqual(
            key_simulator.normalize_captured_shortcut_parts(
                ["super"],
                "w",
                platform_name="linux",
            ),
            "super+w",
        )

    def test_capture_normalization_accepts_punctuation_aliases(self):
        self.assertEqual(
            key_simulator.normalize_captured_shortcut_parts(
                ["ctrl"],
                "<",
                platform_name="win32",
            ),
            "ctrl+shift+comma",
        )


class MouseButtonActionTests(unittest.TestCase):
    """Tests for the mouse-button-to-mouse-button remapping feature."""

    _MOUSE_ACTIONS = [
        "mouse_left_click",
        "mouse_right_click",
        "mouse_middle_click",
        "mouse_back_click",
        "mouse_forward_click",
    ]

    def test_mouse_button_actions_exist_in_actions_dict(self):
        for action_id in self._MOUSE_ACTIONS:
            self.assertIn(action_id, key_simulator.ACTIONS, f"{action_id} missing from ACTIONS")
            self.assertEqual(key_simulator.ACTIONS[action_id]["category"], "Mouse")
            self.assertEqual(key_simulator.ACTIONS[action_id]["keys"], [])

    def test_is_mouse_button_action_returns_true_for_mouse_actions(self):
        for action_id in self._MOUSE_ACTIONS:
            self.assertTrue(
                key_simulator.is_mouse_button_action(action_id),
                f"is_mouse_button_action({action_id!r}) should be True",
            )

    def test_modifier_hold_presses_and_releases_in_reverse(self):
        for action, expected in (
                ("custom:ctrl", True), ("custom:super+ctrl", True),
                ("custom:ctrl+c", False), ("custom:", False),
                ("alt_tab", False), (None, False)):
            with self.subTest(action):
                self.assertEqual(key_simulator.is_modifier_hold(action), expected)
        sent = []
        with patch.object(key_simulator, "send_key_state",
                          lambda keys, down: sent.append((list(keys), down))):
            key_simulator.hold_modifiers("custom:ctrl+shift", True)
            key_simulator.hold_modifiers("custom:ctrl+shift", False)
        self.assertEqual([down for _, down in sent], [True, False])
        self.assertEqual(sent[0][0], sent[1][0][::-1])
        self.assertEqual(len(sent[0][0]), 2)

    def test_is_mouse_button_action_returns_false_for_non_mouse_actions(self):
        self.assertFalse(key_simulator.is_mouse_button_action("alt_tab"))
        self.assertFalse(key_simulator.is_mouse_button_action("none"))
        self.assertFalse(key_simulator.is_mouse_button_action("custom:ctrl+c"))

    def test_mouse_button_labels_are_non_empty_strings(self):
        for action_id in self._MOUSE_ACTIONS:
            label = key_simulator.ACTIONS[action_id]["label"]
            self.assertIsInstance(label, str)
            self.assertTrue(len(label) > 0)


class WindowsZoomActionTests(unittest.TestCase):
    def _reload_for_windows(self):
        import ctypes

        def fake_send_input(*_args):
            return 1

        fake_send_input.argtypes = []
        fake_send_input.restype = 1
        fake_windll = types.SimpleNamespace(
            user32=types.SimpleNamespace(SendInput=fake_send_input)
        )
        platform_patch = patch.object(sys, "platform", "win32")
        windll_patch = patch.object(ctypes, "windll", fake_windll, create=True)
        platform_patch.start()
        windll_patch.start()
        module = importlib.reload(key_simulator)
        self.addCleanup(importlib.reload, key_simulator)
        self.addCleanup(platform_patch.stop)
        self.addCleanup(windll_patch.stop)
        return module

    def test_zoom_actions_exist(self):
        module = self._reload_for_windows()

        self.assertEqual(module.ACTIONS["zoom_in"]["label"], "Zoom In")
        self.assertEqual(module.ACTIONS["zoom_in"]["category"], "Navigation")
        self.assertEqual(
            module.ACTIONS["zoom_in"]["keys"],
            [module.VK_CONTROL, module.VK_OEM_PLUS],
        )
        self.assertEqual(module.ACTIONS["zoom_out"]["label"], "Zoom Out")
        self.assertEqual(module.ACTIONS["zoom_out"]["category"], "Navigation")
        self.assertEqual(
            module.ACTIONS["zoom_out"]["keys"],
            [module.VK_CONTROL, module.VK_OEM_MINUS],
        )
        self.assertEqual(module.ACTIONS["zoom_reset"]["label"], "Zoom Reset")
        self.assertEqual(module.ACTIONS["zoom_reset"]["category"], "Navigation")
        self.assertEqual(module.VK_0, 0x30)
        self.assertEqual(
            module.ACTIONS["zoom_reset"]["keys"],
            [module.VK_CONTROL, module.VK_0],
        )

    def test_zoom_in_sends_single_ctrl_equal_press(self):
        module = self._reload_for_windows()

        with patch.object(module, "send_key_combo") as send_key_combo:
            module.execute_action("zoom_in")

        send_key_combo.assert_called_once_with([module.VK_CONTROL, module.VK_OEM_PLUS])

    def test_zoom_out_sends_single_ctrl_minus_press(self):
        module = self._reload_for_windows()

        with patch.object(module, "send_key_combo") as send_key_combo:
            module.execute_action("zoom_out")

        send_key_combo.assert_called_once_with([module.VK_CONTROL, module.VK_OEM_MINUS])

    def test_zoom_reset_sends_single_ctrl_zero_press(self):
        module = self._reload_for_windows()

        with patch.object(module, "send_key_combo") as send_key_combo:
            module.execute_action("zoom_reset")

        send_key_combo.assert_called_once_with([module.VK_CONTROL, module.VK_0])


class LinuxZoomActionTests(unittest.TestCase):
    def _reload_for_linux(self, desktop: str = "GNOME"):
        with (
            patch.object(sys, "platform", "linux"),
            patch.dict(os.environ, {"XDG_CURRENT_DESKTOP": desktop}, clear=False),
        ):
            importlib.reload(key_simulator)
        self.addCleanup(importlib.reload, key_simulator)
        return key_simulator

    def test_zoom_actions_exist(self):
        module = self._reload_for_linux()

        self.assertEqual(module.ACTIONS["zoom_in"]["label"], "Zoom In")
        self.assertEqual(module.ACTIONS["zoom_in"]["category"], "Navigation")
        self.assertEqual(
            module.ACTIONS["zoom_in"]["keys"],
            [module.KEY_LEFTCTRL, module.KEY_EQUAL],
        )
        self.assertEqual(module.ACTIONS["zoom_out"]["label"], "Zoom Out")
        self.assertEqual(module.ACTIONS["zoom_out"]["category"], "Navigation")
        self.assertEqual(
            module.ACTIONS["zoom_out"]["keys"],
            [module.KEY_LEFTCTRL, module.KEY_MINUS],
        )
        self.assertEqual(module.ACTIONS["zoom_reset"]["label"], "Zoom Reset")
        self.assertEqual(module.ACTIONS["zoom_reset"]["category"], "Navigation")
        self.assertEqual(
            module.ACTIONS["zoom_reset"]["keys"],
            [module.KEY_LEFTCTRL, module.KEY_0],
        )

    def test_zoom_key_codes_registered_for_virtual_keyboard(self):
        module = self._reload_for_linux()

        self.assertIn(module.KEY_EQUAL, module._ALL_KEY_CODES)
        self.assertIn(module.KEY_MINUS, module._ALL_KEY_CODES)
        self.assertIn(module.KEY_0, module._ALL_KEY_CODES)

    def test_zoom_in_dispatches_single_ctrl_equal(self):
        module = self._reload_for_linux()

        with patch.object(module, "send_key_combo") as send_key_combo:
            module.execute_action("zoom_in")

        send_key_combo.assert_called_once_with([module.KEY_LEFTCTRL, module.KEY_EQUAL])

    def test_zoom_out_dispatches_single_ctrl_minus(self):
        module = self._reload_for_linux()

        with patch.object(module, "send_key_combo") as send_key_combo:
            module.execute_action("zoom_out")

        send_key_combo.assert_called_once_with([module.KEY_LEFTCTRL, module.KEY_MINUS])

    def test_zoom_reset_dispatches_single_ctrl_zero(self):
        module = self._reload_for_linux()

        with patch.object(module, "send_key_combo") as send_key_combo:
            module.execute_action("zoom_reset")

        send_key_combo.assert_called_once_with([module.KEY_LEFTCTRL, module.KEY_0])


class ScrollActionTests(unittest.TestCase):
    _EXPECTED = {
        "scroll_up": ("Scroll Up", "vertical", 120),
        "scroll_down": ("Scroll Down", "vertical", -120),
        "scroll_left": ("Scroll Left", "horizontal", -120),
        "scroll_right": ("Scroll Right", "horizontal", 120),
    }

    def test_scroll_actions_exist_in_actions_dict(self):
        for aid, (label, _axis, _delta) in self._EXPECTED.items():
            with self.subTest(action=aid):
                self.assertIn(aid, key_simulator.ACTIONS)
                self.assertEqual(key_simulator.ACTIONS[aid]["label"], label)
                self.assertEqual(key_simulator.ACTIONS[aid]["category"], "Scroll")
                self.assertEqual(key_simulator.ACTIONS[aid]["keys"], [])

    def test_is_scroll_action_classification(self):
        for aid in self._EXPECTED:
            self.assertTrue(key_simulator.is_scroll_action(aid))
            self.assertFalse(key_simulator.is_mouse_button_action(aid))
        for other in (
            "none", "switch_scroll_mode", "toggle_smart_shift",
            "mouse_middle_click", "alt_tab", "custom:ctrl+c", "", None,
        ):
            self.assertFalse(key_simulator.is_scroll_action(other), other)

    def test_scroll_action_deltas(self):
        for aid, (_label, axis, delta) in self._EXPECTED.items():
            self.assertEqual(key_simulator.SCROLL_ACTION_DELTAS[aid], (axis, delta))

    def test_scroll_actions_have_ring_icons_and_short_labels(self):
        from ui.actions_ring_overlay import (
            _ICON_DIR, RING_ICON_MAP, RING_LABEL_MAP)

        for aid in self._EXPECTED:
            with self.subTest(action=aid):
                self.assertIn(aid, RING_ICON_MAP)
                self.assertIn(aid, RING_LABEL_MAP)
                icon_file = _ICON_DIR / f"{RING_ICON_MAP[aid]}.svg"
                self.assertTrue(icon_file.is_file())

    @unittest.skipUnless(sys.platform == "darwin", "macOS execute_action path")
    def test_macos_execute_action_dispatches_to_inject_scroll(self):
        with (
            patch.object(key_simulator, "inject_scroll") as inject_scroll,
            patch.object(key_simulator, "send_key_combo") as send_key_combo,
        ):
            for aid, (_label, axis, delta) in self._EXPECTED.items():
                flags = (
                    key_simulator.MOUSEEVENTF_WHEEL
                    if axis == "vertical" else key_simulator.MOUSEEVENTF_HWHEEL
                )
                inject_scroll.reset_mock()
                key_simulator.execute_action(aid)
                inject_scroll.assert_called_once_with(flags, delta)
            send_key_combo.assert_not_called()

    @unittest.skipUnless(sys.platform == "darwin", "macOS inject_scroll path")
    def test_macos_inject_scroll_posts_line_scroll_events_with_marker(self):
        fake_event = MagicMock()
        with (
            patch.object(
                key_simulator.Quartz, "CGEventCreateScrollWheelEvent",
                return_value=fake_event) as create_ev,
            patch.object(
                key_simulator.Quartz, "CGEventSetIntegerValueField"
            ) as set_field,
            patch.object(key_simulator.Quartz, "CGEventPost") as post_ev,
        ):
            key_simulator.inject_scroll(key_simulator.MOUSEEVENTF_WHEEL, 120)
            create_ev.assert_called_with(
                None, key_simulator.Quartz.kCGScrollEventUnitLine, 1, 3)
            set_field.assert_called_with(
                fake_event, key_simulator.Quartz.kCGEventSourceUserData, 0x4D4F5554
            )
            post_ev.assert_called_with(key_simulator.Quartz.kCGHIDEventTap, fake_event)

            create_ev.reset_mock()
            key_simulator.inject_scroll(key_simulator.MOUSEEVENTF_HWHEEL, -120)
            create_ev.assert_called_with(
                None, key_simulator.Quartz.kCGScrollEventUnitLine, 2, 0, -3)


class CrossPlatformScrollActionReloadTests(unittest.TestCase):
    _EXPECTED = {
        "scroll_up": ("Scroll Up", "vertical", 120),
        "scroll_down": ("Scroll Down", "vertical", -120),
        "scroll_left": ("Scroll Left", "horizontal", -120),
        "scroll_right": ("Scroll Right", "horizontal", 120),
    }

    def _assert_actions_table(self, module):
        for aid, (label, _axis, _delta) in self._EXPECTED.items():
            self.assertIn(aid, module.ACTIONS)
            self.assertEqual(module.ACTIONS[aid]["label"], label)
            self.assertEqual(module.ACTIONS[aid]["category"], "Scroll")
            self.assertEqual(module.ACTIONS[aid]["keys"], [])

    def _reload_for_windows(self):
        import ctypes

        def fake_send_input(*_args):
            return 1

        fake_send_input.argtypes = []
        fake_send_input.restype = 1
        fake_windll = types.SimpleNamespace(
            user32=types.SimpleNamespace(SendInput=fake_send_input)
        )
        platform_patch = patch.object(sys, "platform", "win32")
        windll_patch = patch.object(ctypes, "windll", fake_windll, create=True)
        platform_patch.start()
        windll_patch.start()
        module = importlib.reload(key_simulator)
        self.addCleanup(importlib.reload, key_simulator)
        self.addCleanup(platform_patch.stop)
        self.addCleanup(windll_patch.stop)
        return module

    def test_windows_actions_and_execute_action(self):
        module = self._reload_for_windows()
        self._assert_actions_table(module)

        with (
            patch.object(module, "inject_scroll") as inject_scroll,
            patch.object(module, "send_key_combo") as send_key_combo,
        ):
            for aid, (_label, axis, delta) in self._EXPECTED.items():
                flags = (
                    module.MOUSEEVENTF_WHEEL
                    if axis == "vertical" else module.MOUSEEVENTF_HWHEEL
                )
                inject_scroll.reset_mock()
                module.execute_action(aid)
                inject_scroll.assert_called_once_with(flags, delta)
            send_key_combo.assert_not_called()

    def _reload_for_linux(self):
        with (
            patch.object(sys, "platform", "linux"),
            patch.dict(os.environ, {"XDG_CURRENT_DESKTOP": "GNOME"}, clear=False),
        ):
            importlib.reload(key_simulator)
        self.addCleanup(importlib.reload, key_simulator)
        return key_simulator

    def test_linux_actions_and_execute_action(self):
        module = self._reload_for_linux()
        self._assert_actions_table(module)

        with (
            patch.object(module, "inject_scroll") as inject_scroll,
            patch.object(module, "send_key_combo") as send_key_combo,
        ):
            for aid, (_label, axis, delta) in self._EXPECTED.items():
                flags = (
                    module.MOUSEEVENTF_WHEEL
                    if axis == "vertical" else module.MOUSEEVENTF_HWHEEL
                )
                inject_scroll.reset_mock()
                module.execute_action(aid)
                inject_scroll.assert_called_once_with(flags, delta)
            send_key_combo.assert_not_called()

    def test_linux_inject_scroll_writes_rel_wheel_detents(self):
        module = self._reload_for_linux()
        fake_kbd = MagicMock()
        with patch.object(module, "_get_virtual_kbd", return_value=fake_kbd):
            module.inject_scroll(module.MOUSEEVENTF_WHEEL, -120)
            fake_kbd.write.assert_called_once_with(
                module.EV_REL, module.REL_WHEEL, -1)
            fake_kbd.syn.assert_called_once()

            fake_kbd.reset_mock()
            module.inject_scroll(module.MOUSEEVENTF_HWHEEL, 120)
            fake_kbd.write.assert_called_once_with(
                module.EV_REL, module.REL_HWHEEL, 1)
            fake_kbd.syn.assert_called_once()

    def test_linux_virtual_device_declares_rel_wheel_capabilities(self):
        module = self._reload_for_linux()
        fake_ecodes = types.SimpleNamespace(
            EV_KEY=1, EV_REL=2, REL_WHEEL=8, REL_HWHEEL=6
        )
        uinput_ctor = MagicMock(return_value=MagicMock())
        fake_evdev = types.SimpleNamespace(ecodes=fake_ecodes, UInput=uinput_ctor)

        with (
            patch.object(module, "_virtual_kbd", None),
            patch.dict(sys.modules, {"evdev": fake_evdev}),
        ):
            kbd = module._get_virtual_kbd()

        self.assertIsNotNone(kbd)
        uinput_ctor.assert_called_once()
        caps = uinput_ctor.call_args.args[0]
        self.assertIn(fake_ecodes.EV_REL, caps)
        self.assertIn(fake_ecodes.REL_WHEEL, caps[fake_ecodes.EV_REL])
        self.assertIn(fake_ecodes.REL_HWHEEL, caps[fake_ecodes.EV_REL])
        self.assertTrue(caps[fake_ecodes.EV_KEY])

    def test_stub_platform_still_exports_scroll_actions_and_helper(self):
        with patch.object(sys, "platform", "unsupported-os"):
            module = importlib.reload(key_simulator)
        self.addCleanup(importlib.reload, key_simulator)

        self._assert_actions_table(module)
        self.assertTrue(module.is_scroll_action("scroll_down"))
        self.assertFalse(module.is_scroll_action("none"))


if __name__ == "__main__":
    unittest.main()
