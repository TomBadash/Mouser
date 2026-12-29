import unittest
from unittest.mock import Mock, patch

from core import key_capture


class ClassifyKeyEventTests(unittest.TestCase):
    def test_windows_key_press_and_release_are_swallowed(self):
        for vk in (key_capture.VK_LWIN, key_capture.VK_RWIN):
            with self.subTest(vk=vk):
                self.assertEqual(
                    key_capture.classify_key_event(vk, 0, key_capture.WM_KEYDOWN),
                    (True, True),
                )
                self.assertEqual(
                    key_capture.classify_key_event(vk, 0, key_capture.WM_KEYUP),
                    (True, False),
                )

    def test_system_variants_of_the_windows_key_are_swallowed_too(self):
        self.assertEqual(
            key_capture.classify_key_event(
                key_capture.VK_LWIN, 0, key_capture.WM_SYSKEYDOWN
            ),
            (True, True),
        )
        self.assertEqual(
            key_capture.classify_key_event(
                key_capture.VK_LWIN, 0, key_capture.WM_SYSKEYUP
            ),
            (True, False),
        )

    def test_other_keys_reach_the_application(self):
        # 0x41 == "A": Qt still needs it to build the recorded combo.
        self.assertEqual(
            key_capture.classify_key_event(0x41, 0, key_capture.WM_KEYDOWN),
            (False, None),
        )

    def test_injected_windows_key_is_never_swallowed(self):
        # Shortcuts Mouser itself sends must not be eaten by the guard.
        self.assertEqual(
            key_capture.classify_key_event(
                key_capture.VK_LWIN,
                key_capture.LLKHF_INJECTED,
                key_capture.WM_KEYDOWN,
            ),
            (False, None),
        )

    def test_unknown_message_swallows_without_changing_state(self):
        swallow, super_down = key_capture.classify_key_event(
            key_capture.VK_LWIN, 0, 0x0007
        )
        self.assertTrue(swallow)
        self.assertIsNone(super_down)


class GuardFactoryTests(unittest.TestCase):
    def test_windows_gets_the_hook_guard(self):
        guard = key_capture.create_super_key_guard("win32")
        self.assertIsInstance(guard, key_capture.WindowsSuperKeyGuard)

    def test_other_platforms_get_the_no_op_guard(self):
        for platform_name in ("linux", "freebsd"):
            with self.subTest(platform=platform_name):
                guard = key_capture.create_super_key_guard(platform_name)
                self.assertNotIsInstance(guard, key_capture.WindowsSuperKeyGuard)
                self.assertFalse(guard.start())
                self.assertFalse(guard.active)
                self.assertFalse(guard.super_held)
                guard.stop()  # must stay a no-op


class MacSystemShortcutGuardTests(unittest.TestCase):
    """#204: Cmd+Ctrl+Shift+4 took a screenshot instead of being recorded."""

    def setUp(self):
        self.carbon = Mock()
        self.carbon.PushSymbolicHotKeyMode.return_value = 0x1234
        patcher = patch.object(key_capture, "_carbon", return_value=self.carbon)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.guard = key_capture.create_super_key_guard("darwin")

    def test_system_shortcuts_are_held_back_only_while_recording(self):
        self.assertTrue(self.guard.start())
        self.carbon.PushSymbolicHotKeyMode.assert_called_once_with(1)
        self.guard.stop()
        self.carbon.PopSymbolicHotKeyMode.assert_called_once_with(0x1234)
        self.assertFalse(self.guard.active)

    def test_repeated_calls_stay_balanced(self):
        self.guard.start()
        self.guard.start()
        self.guard.stop()
        self.guard.stop()
        self.assertEqual(self.carbon.PushSymbolicHotKeyMode.call_count, 1)
        self.assertEqual(self.carbon.PopSymbolicHotKeyMode.call_count, 1)

    def test_a_refused_request_is_not_reported_as_active(self):
        self.carbon.PushSymbolicHotKeyMode.return_value = None
        self.assertFalse(self.guard.start())
        self.guard.stop()
        self.carbon.PopSymbolicHotKeyMode.assert_not_called()


class WindowsGuardStateTests(unittest.TestCase):
    """State bookkeeping is platform-independent; only the hook thread is not."""

    def setUp(self):
        self.guard = key_capture.WindowsSuperKeyGuard()

    def test_stop_without_start_is_safe(self):
        self.guard.stop()
        self.assertFalse(self.guard.active)
        self.assertFalse(self.guard.super_held)

    def test_super_state_changes_notify_once_per_transition(self):
        seen = []
        self.guard._on_super_changed = seen.append

        self.guard._set_super_held(True)
        self.guard._set_super_held(True)
        self.guard._set_super_held(False)

        self.assertEqual(seen, [True, False])
        self.assertFalse(self.guard.super_held)

    def test_stopping_releases_a_held_super_key(self):
        seen = []
        self.guard._on_super_changed = seen.append
        self.guard._set_super_held(True)

        self.guard.stop()

        self.assertFalse(self.guard.super_held)
        self.assertEqual(seen[-1], False)

    def test_callback_errors_do_not_escape_the_hook(self):
        def boom(_held):
            raise RuntimeError("UI went away")

        self.guard._on_super_changed = boom
        self.guard._set_super_held(True)  # must not raise
        self.assertTrue(self.guard.super_held)

    def test_hook_types_are_shared_between_recordings(self):
        # ctypes never frees a type passed to POINTER(); one set per opened
        # dialog leaked.
        self.assertIs(key_capture._hook_types(), key_capture._hook_types())


if __name__ == "__main__":
    unittest.main()
