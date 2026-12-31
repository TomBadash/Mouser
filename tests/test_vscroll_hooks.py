"""Vertical scroll wheel hook events across platforms.

Covers ``vscroll_event_type`` and the macOS / Windows / Linux wheel paths when
``vscroll_up`` / ``vscroll_down`` are mapped versus left at their ``"none"``
default (pass-through). Runs on every host OS: Windows and Linux modules are
exercised with the same reload/fake-evdev harnesses used in ``test_mouse_hook``.
"""

import ctypes
import importlib
import sys
import unittest
from types import SimpleNamespace
from unittest.mock import MagicMock, Mock, call, patch

import core
from core import mouse_hook
from core.mouse_hook_types import MouseEvent, vscroll_event_type


def _load_windows_hook_module():
    if "core.mouse_hook_windows" in sys.modules:
        return sys.modules["core.mouse_hook_windows"]
    if sys.platform == "win32":
        return importlib.import_module("core.mouse_hook_windows")
    with patch.object(ctypes, "windll", MagicMock(), create=True):
        return importlib.import_module("core.mouse_hook_windows")


class _FakeEvdevDevice:
    def __init__(self, *, name, path, vendor, capabilities, product=0, fd=11,
                 active_keys=()):
        self.name = name
        self.path = path
        self.fd = fd
        self.info = SimpleNamespace(
            vendor=vendor,
            product=product,
            version=1,
            bustype=0x03,
        )
        self._capabilities = capabilities
        self._active_keys = list(active_keys)
        self.grab = Mock()
        self.ungrab = Mock()
        self.close = Mock()
        self.read = Mock(return_value=[])

    def capabilities(self, absinfo=False):
        return self._capabilities

    def active_keys(self, verbose=False):
        return list(self._active_keys)

    def set_active_keys(self, keys):
        self._active_keys = list(keys)


class _FakeLinuxEcodes:
    EV_SYN = 0x00
    EV_REL = 0x02
    EV_KEY = 0x01
    EV_ABS = 0x03
    REL_X = 0x00
    REL_Y = 0x01
    REL_WHEEL = 0x08
    REL_HWHEEL = 0x06
    REL_WHEEL_HI_RES = 0x0B
    REL_HWHEEL_HI_RES = 0x0C
    BTN_LEFT = 0x110
    BTN_RIGHT = 0x111
    BTN_MIDDLE = 0x112
    BTN_SIDE = 0x113
    BTN_EXTRA = 0x114
    KEY_LEFTSHIFT = 42
    KEY_RIGHTSHIFT = 54


class _FakeLinuxUInput:
    def __init__(self, *args, **kwargs):
        self.args = args
        self.kwargs = kwargs
        self.write_event = Mock()
        self.write = Mock()
        self.close = Mock()


class VScrollEventTypeTests(unittest.TestCase):
    def test_direction_mapping(self):
        self.assertEqual(vscroll_event_type(120), "vscroll_up")
        self.assertEqual(vscroll_event_type(1.5), "vscroll_up")
        self.assertEqual(vscroll_event_type(-120), "vscroll_down")
        self.assertEqual(vscroll_event_type(-1.5), "vscroll_down")
        self.assertEqual(vscroll_event_type(0), "")
        self.assertEqual(vscroll_event_type(0.0), "")

    def test_mouse_event_constants(self):
        self.assertEqual(MouseEvent.VSCROLL_UP, "vscroll_up")
        self.assertEqual(MouseEvent.VSCROLL_DOWN, "vscroll_down")


class WindowsVScrollHookTests(unittest.TestCase):
    def setUp(self):
        self.module = _load_windows_hook_module()
        self.hook = self.module.MouseHook()
        self.hook._ri_hwnd = 4242
        self.hook.invert_vscroll = False
        self.hook.invert_hscroll = False
        self.hook.wheel_native_invert_active = False
        self.hook.shift_wheel_hscroll = False
        self.hook.hscroll_speed = 1.0
        for target, name, value in (
            (self.hook, "_should_intercept_events", lambda: True),
            (self.hook, "_note_os_mouse_activity", lambda: None),
            (self.hook, "_check_raw_mouse_gesture", lambda *a: None),
            (self.module, "CallNextHookEx", lambda *a: 0),
        ):
            patcher = patch.object(target, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)

    def _vscroll(self, delta, flags=0):
        data = self.module.MSLLHOOKSTRUCT(
            mouseData=(delta << 16) & 0xFFFFFFFF,
            flags=flags,
            dwExtraInfo=0,
        )
        with patch.object(self.module, "GetAsyncKeyState", return_value=0):
            return self.hook._low_level_handler_inner(
                self.module.HC_ACTION, self.module.WM_MOUSEWHEEL,
                SimpleNamespace(contents=data))

    def test_mapped_vertical_wheel_dispatches_and_blocks(self):
        self.hook.block("vscroll_up")
        self.hook.block("vscroll_down")

        self.assertEqual(self._vscroll(120), 1)
        ev_up = self.hook._dispatch_queue.get_nowait()
        self.assertEqual(ev_up.event_type, "vscroll_up")
        self.assertEqual(ev_up.raw_data, 120)

        self.assertEqual(self._vscroll(-120), 1)
        ev_down = self.hook._dispatch_queue.get_nowait()
        self.assertEqual(ev_down.event_type, "vscroll_down")
        self.assertEqual(ev_down.raw_data, 120)
        self.assertTrue(self.hook._dispatch_queue.empty())

    def test_default_unmapped_vertical_wheel_passes_through(self):
        self.assertEqual(self._vscroll(120), 0)
        self.assertEqual(self._vscroll(-120), 0)

    def test_injected_vertical_wheel_is_not_remapped_or_blocked(self):
        self.hook.block("vscroll_up")
        self.assertEqual(
            self._vscroll(120, flags=self.module.INJECTED_FLAG), 0)
        self.assertTrue(self.hook._dispatch_queue.empty())

    def test_invert_vscroll_still_posts_when_unmapped(self):
        self.hook.invert_vscroll = True
        with patch.object(self.module, "PostMessageW", return_value=1) as pm:
            self.assertEqual(self._vscroll(120), 1)
        self.assertTrue(pm.called)
        self.assertTrue(self.hook._dispatch_queue.empty())

    def test_mapped_vertical_wheel_does_not_also_invert_post(self):
        self.hook.block("vscroll_down")
        self.hook.invert_vscroll = True
        with patch.object(self.module, "PostMessageW", return_value=1) as pm:
            self.assertEqual(self._vscroll(-120), 1)
        self.assertFalse(pm.called)
        ev = self.hook._dispatch_queue.get_nowait()
        self.assertEqual(ev.event_type, "vscroll_down")
        self.assertTrue(self.hook._dispatch_queue.empty())

    def test_shift_wheel_translation_takes_precedence_over_vscroll(self):
        self.hook.shift_wheel_hscroll = True
        self.hook.block("vscroll_up")
        data = self.module.MSLLHOOKSTRUCT(
            mouseData=120 << 16, flags=0, dwExtraInfo=0)
        with (
            patch.object(self.module, "GetAsyncKeyState", return_value=0x8000),
            patch.object(self.module, "PostMessageW", return_value=1) as pm,
        ):
            self.assertEqual(
                self.hook._low_level_handler_inner(
                    self.module.HC_ACTION, self.module.WM_MOUSEWHEEL,
                    SimpleNamespace(contents=data)),
                1,
            )
        self.assertTrue(pm.called)
        self.assertEqual(pm.call_args.args[1], self.module.WM_APP_INJECT_SHIFT_HSCROLL)
        self.assertTrue(self.hook._dispatch_queue.empty())


@unittest.skipUnless(sys.platform == "darwin", "macOS-only tests")
class MacOSVScrollHookTests(unittest.TestCase):
    def setUp(self):
        self._orig_quartz = getattr(mouse_hook, "Quartz", None)
        self.mock_quartz = MagicMock(name="Quartz")
        self.mock_quartz.kCGEventScrollWheel = 22
        mouse_hook.Quartz = self.mock_quartz

    def tearDown(self):
        if self._orig_quartz is not None:
            mouse_hook.Quartz = self._orig_quartz
        elif hasattr(mouse_hook, "Quartz") and isinstance(
                mouse_hook.Quartz, MagicMock):
            del mouse_hook.Quartz

    def _make_hook(self):
        hook = mouse_hook.MouseHook()
        hook._running = True
        hook._tap = MagicMock(name="tap")
        hook._hid_gesture = None
        hook._connected_device = SimpleNamespace(
            key="mx_master_3s",
            thumb_button_via_hid=False,
            gesture_via_sense_panel=False,
        )
        hook.invert_vscroll = False
        hook.invert_hscroll = False
        hook.hscroll_speed = 1.0
        hook.shift_wheel_hscroll = False
        hook.wheel_native_invert_active = False
        hook.debug_mode = False
        while not hook._dispatch_queue.empty():
            hook._dispatch_queue.get_nowait()
        return hook

    def _vscroll_result(self, hook, v_delta, source_user_data=0):
        cg_event = MagicMock(name="cg_event")
        mq = self.mock_quartz
        mq.CGEventGetFlags.return_value = 0
        mq.kCGEventFlagMaskShift = 0x20000
        mq.kCGEventSourceUserData = 42

        def _get(event, field):
            if field == mq.kCGEventSourceUserData:
                return source_user_data
            if field == mq.kCGScrollWheelEventFixedPtDeltaAxis1:
                return int(v_delta * 65536)
            return 0

        mq.CGEventGetIntegerValueField.side_effect = _get
        result = hook._event_tap_callback(
            None, self.mock_quartz.kCGEventScrollWheel, cg_event, None)
        return result, cg_event

    def test_mac_mapped_vscroll_up_and_down_dispatched_and_blocked(self):
        hook = self._make_hook()
        hook.block("vscroll_up")
        hook.block("vscroll_down")

        result_up, _ = self._vscroll_result(hook, 2.0)
        self.assertIsNone(result_up)
        ev_up = hook._dispatch_queue.get_nowait()
        self.assertEqual(ev_up.event_type, "vscroll_up")
        self.assertAlmostEqual(ev_up.raw_data, 2.0)

        result_down, _ = self._vscroll_result(hook, -2.0)
        self.assertIsNone(result_down)
        ev_down = hook._dispatch_queue.get_nowait()
        self.assertEqual(ev_down.event_type, "vscroll_down")
        self.assertAlmostEqual(ev_down.raw_data, 2.0)

    def test_mac_default_unmapped_vscroll_passes_through(self):
        hook = self._make_hook()
        result, cg_event = self._vscroll_result(hook, 2.0)
        self.assertIs(result, cg_event)
        self.assertFalse(self.mock_quartz.CGEventCreateScrollWheelEvent.called)

    def test_mac_mapped_vscroll_does_not_also_invert_post(self):
        hook = self._make_hook()
        hook.invert_vscroll = True
        hook.block("vscroll_up")
        result, _ = self._vscroll_result(hook, 1.0)
        self.assertIsNone(result)
        self.assertFalse(self.mock_quartz.CGEventCreateScrollWheelEvent.called)
        ev = hook._dispatch_queue.get_nowait()
        self.assertEqual(ev.event_type, "vscroll_up")

    def test_mac_unmapped_invert_vscroll_still_posts(self):
        hook = self._make_hook()
        hook.invert_vscroll = True
        result, _ = self._vscroll_result(hook, 1.0)
        self.assertIsNone(result)
        self.assertTrue(self.mock_quartz.CGEventCreateScrollWheelEvent.called)

    def test_mac_injected_marker_scroll_passes_through_untouched(self):
        hook = self._make_hook()
        hook.block("vscroll_up")
        result, cg_event = self._vscroll_result(
            hook, 2.0, source_user_data=0x4D4F5554)
        self.assertIs(result, cg_event)
        self.assertTrue(hook._dispatch_queue.empty())


class LinuxVScrollHookTests(unittest.TestCase):
    def _reload_for_linux(self):
        fake_evdev = SimpleNamespace(
            ecodes=_FakeLinuxEcodes,
            UInput=_FakeLinuxUInput,
            InputDevice=Mock(name="InputDevice"),
        )
        with (
            patch.object(sys, "platform", "linux"),
            patch.dict(sys.modules, {"evdev": fake_evdev}),
        ):
            sys.modules.pop("core.mouse_hook_linux", None)
            if hasattr(core, "mouse_hook_linux"):
                delattr(core, "mouse_hook_linux")
            importlib.import_module("core.mouse_hook_linux")
            importlib.reload(mouse_hook)

        def cleanup():
            sys.modules.pop("core.mouse_hook_linux", None)
            if hasattr(core, "mouse_hook_linux"):
                delattr(core, "mouse_hook_linux")
            importlib.reload(mouse_hook)

        self.addCleanup(cleanup)
        return mouse_hook

    def _make_keyboard(self, *, path="/dev/input/event5", active_keys=()):
        ecodes = _FakeLinuxEcodes
        return _FakeEvdevDevice(
            name="Fake Keyboard",
            path=path,
            vendor=0x1234,
            capabilities={
                ecodes.EV_KEY: [
                    ecodes.KEY_LEFTSHIFT,
                    ecodes.KEY_RIGHTSHIFT,
                ],
            },
            active_keys=active_keys,
        )

    def _install_hook(self, module, *, keyboards):
        ecodes = module._ecodes
        rel_caps = [ecodes.REL_X, ecodes.REL_Y, ecodes.REL_WHEEL, ecodes.REL_HWHEEL]
        mouse = _FakeEvdevDevice(
            name="MX Master 3S",
            path="/dev/input/event1",
            vendor=module._LOGI_VENDOR,
            capabilities={
                ecodes.EV_REL: rel_caps,
                ecodes.EV_KEY: [
                    ecodes.BTN_LEFT,
                    ecodes.BTN_RIGHT,
                    ecodes.BTN_MIDDLE,
                ],
            },
        )
        devices_by_path = {kb.path: kb for kb in keyboards}
        devices_by_path[mouse.path] = mouse
        fake_evdev_mod = SimpleNamespace(
            list_devices=lambda: list(devices_by_path)
        )

        def fake_input_device(path):
            return devices_by_path[path]

        hook = module.MouseHook()
        hook._evdev_device = mouse
        hook._uinput = _FakeLinuxUInput()
        hook._set_evdev_remap_ready(True)
        hook.invert_vscroll = False
        patches = (
            patch.object(module, "_evdev_mod", fake_evdev_mod),
            patch.object(module, "_InputDevice", side_effect=fake_input_device),
        )
        for p in patches:
            p.start()
            self.addCleanup(p.stop)
        return hook, mouse

    def _make_rel_event(self, code, value):
        return SimpleNamespace(type=_FakeLinuxEcodes.EV_REL, code=code, value=value)

    def test_rel_wheel_dispatches_and_blocks_only_mapped_direction(self):
        module = self._reload_for_linux()
        ecodes = module._ecodes
        hook, _ = self._install_hook(module, keyboards=[])
        hook._dispatch = Mock()
        hook.block("vscroll_up")

        # Mapped direction blocks both low-res and hi-res from uinput, and
        # dispatches once on REL_WHEEL (hi-res alone must not double-fire).
        hook._handle_rel(self._make_rel_event(ecodes.REL_WHEEL, 1))
        hook._handle_rel(self._make_rel_event(ecodes.REL_WHEEL_HI_RES, 120))

        types = [c.args[0].event_type for c in hook._dispatch.call_args_list]
        self.assertEqual(types, ["vscroll_up"])
        hook._uinput.write_event.assert_not_called()
        hook._uinput.write.assert_not_called()

        # Unmapped direction still passes straight through to uinput.
        hook._dispatch.reset_mock()
        hook._uinput.write.reset_mock()
        hook._uinput.write_event.reset_mock()
        down = self._make_rel_event(ecodes.REL_WHEEL, -1)
        hook._handle_rel(down)

        hook._uinput.write_event.assert_called_once_with(down)
        types = [c.args[0].event_type for c in hook._dispatch.call_args_list]
        self.assertEqual(types, ["vscroll_down"])

    def test_unmapped_rel_wheel_passes_through_to_uinput(self):
        module = self._reload_for_linux()
        ecodes = module._ecodes
        hook, _ = self._install_hook(module, keyboards=[])
        hook._dispatch = Mock()

        up = self._make_rel_event(ecodes.REL_WHEEL, 1)
        hi = self._make_rel_event(ecodes.REL_WHEEL_HI_RES, 120)
        hook._handle_rel(up)
        hook._handle_rel(hi)

        self.assertEqual(
            hook._uinput.write_event.call_args_list, [call(up), call(hi)])

    def test_shift_wheel_still_translates_instead_of_vscroll(self):
        module = self._reload_for_linux()
        ecodes = module._ecodes
        keyboard = self._make_keyboard(active_keys=[ecodes.KEY_LEFTSHIFT])
        hook, _ = self._install_hook(module, keyboards=[keyboard])
        hook._ensure_keyboard_devices()
        hook._dispatch = Mock()
        hook.block("vscroll_up")

        hook._handle_rel(self._make_rel_event(ecodes.REL_WHEEL, 1))

        hook._uinput.write.assert_called_once_with(
            ecodes.EV_REL, ecodes.REL_HWHEEL, 1)
        hook._dispatch.assert_not_called()


if __name__ == "__main__":
    unittest.main()
