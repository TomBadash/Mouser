import ctypes
import importlib
import queue
import sys
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, MagicMock, call, patch

import core
from core import mouse_hook
from core.mouse_hook_base import BaseMouseHook
from core.mouse_hook_types import HidRuntimeState, MouseEvent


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


class _CapturingListener:
    def __init__(self, on_down=None, on_up=None, on_move=None,
                 on_connect=None, on_disconnect=None, extra_diverts=None,
                 on_thumb_button_down=None, on_thumb_button_up=None,
                 on_thumb_button_move=None, **_kwargs):
        self.on_down = on_down
        self.on_up = on_up
        self.on_move = on_move
        self.on_connect = on_connect
        self.on_disconnect = on_disconnect
        self.extra_diverts = extra_diverts or {}
        self.on_thumb_button_down = on_thumb_button_down
        self.on_thumb_button_up = on_thumb_button_up
        self.on_thumb_button_move = on_thumb_button_move
        self.connected_device = None
        self.started = False
        self.stopped = False
        self.thumb_rawxy_enabled = False

    def set_thumb_rawxy_enabled(self, enabled):
        self.thumb_rawxy_enabled = bool(enabled)

    def start(self):
        self.started = True
        return True

    def stop(self):
        self.stopped = True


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


class BaseMouseHookRuntimeStateTests(unittest.TestCase):
    def test_default_runtime_state_is_disconnected(self):
        hook = BaseMouseHook()

        self.assertEqual(hook.hid_runtime_state, HidRuntimeState())

    def test_runtime_state_projects_hid_identity(self):
        hook = BaseMouseHook()
        device = SimpleNamespace(name="MX Master 3S")
        hook._hid_gesture = SimpleNamespace(connected_device=device)

        hook._on_hid_connect()

        state = hook.hid_runtime_state
        self.assertTrue(state.input_ready)
        self.assertTrue(state.hid_ready)
        self.assertIs(state.connected_device, device)

    def test_status_callback_is_optional(self):
        hook = BaseMouseHook()
        hook._emit_status("ignored")
        messages = []

        hook.set_status_callback(messages.append)
        hook._emit_status("Linux evdev remapping restored.")

        self.assertEqual(messages, ["Linux evdev remapping restored."])

    def test_should_intercept_events_defaults_to_false(self):
        """Fresh hook, no Logitech bound -- platform taps must stand
        down so non-Logitech mice are not silently remapped."""
        hook = BaseMouseHook()

        self.assertFalse(hook._should_intercept_events())

    def test_should_intercept_events_flips_on_hid_connect(self):
        hook = BaseMouseHook()
        device = SimpleNamespace(name="MX Master 3S")
        hook._hid_gesture = SimpleNamespace(connected_device=device)

        hook._on_hid_connect()

        self.assertTrue(hook._should_intercept_events())

    def test_should_intercept_events_flips_off_on_hid_disconnect(self):
        """KVM switch / sleep wake: the moment HID++ drops the device,
        the next OS event must pass through untouched."""
        hook = BaseMouseHook()
        device = SimpleNamespace(name="MX Master 3S")
        hook._hid_gesture = SimpleNamespace(connected_device=device)
        hook._on_hid_connect()
        self.assertTrue(hook._should_intercept_events())

        hook._on_hid_disconnect()

        self.assertFalse(hook._should_intercept_events())


class _MacOSNotificationCenter:
    """Minimal NSWorkspace notification-center stand-in for wake tests."""

    def __init__(self):
        self.callbacks = {}
        self.removed = []

    def addObserverForName_object_queue_usingBlock_(
        self, name, _object, _queue, callback
    ):
        token = object()
        self.callbacks[name] = (token, callback)
        return token

    def removeObserver_(self, token):
        self.removed.append(token)


class MacOSWakeRecoveryTests(unittest.TestCase):
    """Unit-test the macOS wake recovery without requiring PyObjC or hardware."""

    _WAKE = "NSWorkspaceDidWakeNotification"
    _SCREENS_WAKE = "NSWorkspaceScreensDidWakeNotification"
    _SESSION_ACTIVE = "NSWorkspaceSessionDidBecomeActiveNotification"

    def setUp(self):
        # CI is Linux-only. Import the macOS hook against lightweight PyObjC
        # stand-ins so these recovery semantics stay covered there too.
        self._module_name = "core.mouse_hook_macos"
        self._loaded_test_module = False
        self.module = sys.modules.get(self._module_name)
        if self.module is None:
            fake_objc = SimpleNamespace(autorelease_pool=MagicMock())
            fake_quartz = MagicMock(name="Quartz")
            with patch.dict(sys.modules, {"objc": fake_objc, "Quartz": fake_quartz}):
                self.module = importlib.import_module(self._module_name)
            self._loaded_test_module = True
            self.addCleanup(self._unload_module)

        self.hook = self.module.MouseHook()
        self.hook._running = True
        self.hook._device_connected = True
        self.listener = Mock()
        self.hook._hid_gesture = self.listener

    def _unload_module(self):
        if self._loaded_test_module and sys.modules.get(self._module_name) is self.module:
            sys.modules.pop(self._module_name, None)
        if self._loaded_test_module and getattr(core, "mouse_hook_macos", None) is self.module:
            delattr(core, "mouse_hook_macos")

    def _register_observers(self):
        center = _MacOSNotificationCenter()
        workspace = SimpleNamespace(notificationCenter=lambda: center)
        fake_appkit = SimpleNamespace(
            NSWorkspace=SimpleNamespace(sharedWorkspace=lambda: workspace)
        )
        with patch.dict(sys.modules, {"AppKit": fake_appkit}):
            self.hook._register_wake_observer()
        return center, fake_appkit

    @staticmethod
    def _capturing_thread_class(created):
        class CapturingThread:
            def __init__(self, *, target, daemon, name):
                self.target = target
                self.daemon = daemon
                self.name = name
                created.append(self)

            def start(self):
                pass

        return CapturingThread

    def test_system_and_screens_wake_coalesce_to_one_recovery_worker(self):
        center, _ = self._register_observers()
        workers = []

        with (
            patch.object(
                self.module.threading,
                "Thread",
                self._capturing_thread_class(workers),
            ),
            patch.object(self.module.time, "monotonic", return_value=100.0),
        ):
            center.callbacks[self._SCREENS_WAKE][1](None)
            center.callbacks[self._WAKE][1](None)

        self.assertEqual(len(workers), 1)
        self.assertEqual(workers[0].name, "MouseHook-resume")
        self.assertTrue(workers[0].daemon)

    def test_later_wake_outside_dedupe_window_schedules_another_worker(self):
        center, _ = self._register_observers()
        workers = []

        with (
            patch.object(
                self.module.threading,
                "Thread",
                self._capturing_thread_class(workers),
            ),
            patch.object(self.module.time, "monotonic", side_effect=(100.0, 106.0)),
        ):
            center.callbacks[self._WAKE][1](None)
            center.callbacks[self._SCREENS_WAKE][1](None)

        self.assertEqual(len(workers), 2)

    def test_resume_worker_does_not_reconnect_after_stop(self):
        self.hook._running = False

        with patch.object(self.module.time, "sleep") as sleep:
            self.hook._resume_recovery_worker()

        sleep.assert_called_once_with(self.hook._RESUME_RECONNECT_DELAY_S)
        self.listener.force_reconnect.assert_not_called()

    def test_resume_worker_skips_disconnected_or_missing_listener(self):
        for connected, listener in ((False, self.listener), (True, None)):
            with self.subTest(connected=connected, listener=listener is not None):
                self.hook._running = True
                self.hook._device_connected = connected
                self.hook._hid_gesture = listener
                with patch.object(self.module.time, "sleep"):
                    self.hook._resume_recovery_worker()
                if listener is not None:
                    listener.force_reconnect.assert_not_called()

    def test_resume_worker_contains_and_logs_reconnect_failure(self):
        self.listener.force_reconnect.side_effect = RuntimeError("boom")

        with (
            patch.object(self.module.time, "sleep"),
            patch("builtins.print") as print_mock,
        ):
            self.hook._resume_recovery_worker()

        self.assertTrue(
            any(
                "resume reconnect request failed: boom" in str(call.args)
                for call in print_mock.call_args_list
            )
        )

    def test_registration_stores_every_observer_including_screens_wake(self):
        center, _ = self._register_observers()

        self.assertEqual(
            set(center.callbacks),
            {
                self._WAKE,
                self._SCREENS_WAKE,
                "NSWorkspaceSessionDidResignActiveNotification",
                self._SESSION_ACTIVE,
            },
        )
        for attr in (
            "_wake_observer",
            "_screens_wake_observer",
            "_session_resign_observer",
            "_session_activate_observer",
        ):
            self.assertIsNotNone(getattr(self.hook, attr))

    def test_unregistration_removes_and_clears_every_observer(self):
        center, fake_appkit = self._register_observers()
        tokens = {
            self.hook._wake_observer,
            self.hook._screens_wake_observer,
            self.hook._session_resign_observer,
            self.hook._session_activate_observer,
        }

        with patch.dict(sys.modules, {"AppKit": fake_appkit}):
            self.hook._unregister_wake_observer()

        self.assertCountEqual(center.removed, tokens)
        for attr in (
            "_wake_observer",
            "_screens_wake_observer",
            "_session_resign_observer",
            "_session_activate_observer",
        ):
            self.assertIsNone(getattr(self.hook, attr))

    def test_session_activation_keeps_its_separate_direct_reconnect_path(self):
        center, _ = self._register_observers()

        center.callbacks[self._SESSION_ACTIVE][1](None)

        self.listener.force_reconnect.assert_called_once_with()


class _FakeHidListener:
    """Stand-in exposing just the liveness surface the watchdog uses."""

    def __init__(self, silence):
        self._silence = silence
        self.pings = 0
        self.connected_device = SimpleNamespace(name="MX Master 4")

    def seconds_since_last_report(self):
        return self._silence

    def request_liveness_ping(self):
        self.pings += 1


class BaseMouseHookLivenessTests(unittest.TestCase):
    """The watchdog that stops a silently-dead HID++ handle from surviving
    until the user restarts Mouser (issue #263, and #257 / #246 without the
    sleep). It must probe when the mouse is provably in use and the handle
    has gone quiet -- and must stay silent in every other case, because a
    needless probe wakes an idle mouse to learn nothing."""

    def _connected_hook(self, silence):
        hook = BaseMouseHook()
        listener = _FakeHidListener(silence)
        hook._hid_gesture = listener
        hook._on_hid_connect()
        return hook, listener

    def test_probes_when_mouse_in_use_and_hid_has_gone_quiet(self):
        hook, listener = self._connected_hook(silence=120.0)
        now = 1000.0
        hook._note_os_mouse_activity(now - 1.0)

        self.assertTrue(hook._check_hid_liveness(now=now))
        self.assertEqual(listener.pings, 1)

    def test_no_probe_while_the_mouse_is_idle(self):
        """An idle mouse is silent on every channel -- that is not a symptom,
        and probing it would only cost battery."""
        hook, listener = self._connected_hook(silence=600.0)
        now = 1000.0
        hook._note_os_mouse_activity(now - 300.0)

        self.assertFalse(hook._check_hid_liveness(now=now))
        self.assertEqual(listener.pings, 0)

    def test_no_probe_while_hid_is_reporting(self):
        hook, listener = self._connected_hook(silence=5.0)
        now = 1000.0
        hook._note_os_mouse_activity(now)

        self.assertFalse(hook._check_hid_liveness(now=now))
        self.assertEqual(listener.pings, 0)

    def test_no_probe_when_no_device_is_connected(self):
        """The reconnect loop already owns this case; probing would race it."""
        hook = BaseMouseHook()
        listener = _FakeHidListener(silence=600.0)
        hook._hid_gesture = listener
        hook._note_os_mouse_activity(1000.0)

        self.assertFalse(hook._check_hid_liveness(now=1000.0))
        self.assertEqual(listener.pings, 0)

    def test_one_probe_per_silence_window(self):
        """A dead handle must not be hammered every poll while its reconnect
        is still in flight."""
        hook, listener = self._connected_hook(silence=120.0)
        now = 1000.0
        hook._note_os_mouse_activity(now)

        self.assertTrue(hook._check_hid_liveness(now=now))
        self.assertFalse(hook._check_hid_liveness(now=now + 5.0))
        self.assertFalse(hook._check_hid_liveness(now=now + 30.0))
        self.assertEqual(listener.pings, 1)

    def test_probes_again_after_the_window_elapses(self):
        hook, listener = self._connected_hook(silence=120.0)
        now = 1000.0
        hook._note_os_mouse_activity(now)
        hook._check_hid_liveness(now=now)

        later = now + hook._LIVENESS_HID_SILENCE_S + 1.0
        hook._note_os_mouse_activity(later)

        self.assertTrue(hook._check_hid_liveness(now=later))
        self.assertEqual(listener.pings, 2)

    def test_listener_without_liveness_surface_is_tolerated(self):
        """Older/stub listeners must not take the watchdog thread down."""
        hook = BaseMouseHook()
        hook._hid_gesture = SimpleNamespace(connected_device=object())
        hook._on_hid_connect()
        hook._note_os_mouse_activity(1000.0)

        self.assertFalse(hook._check_hid_liveness(now=1000.0))

    def test_platform_liveness_check_defaults_to_noop(self):
        self.assertIsNone(BaseMouseHook()._platform_liveness_check())


def _load_windows_hook_module():
    """Import the Windows hook regardless of host OS.

    Its recovery logic -- when a dropped hook is worth reinstalling, when a
    burst of resume messages is one wake -- is pure decision-making that needs
    no real Win32 to exercise, and CI runs Linux-only, so without this the
    code that fixes issue #263 would ship with no test behind it at all.
    """
    if "core.mouse_hook_windows" in sys.modules:
        return sys.modules["core.mouse_hook_windows"]
    if sys.platform == "win32":
        return importlib.import_module("core.mouse_hook_windows")
    with patch.object(ctypes, "windll", MagicMock(), create=True):
        return importlib.import_module("core.mouse_hook_windows")


class WindowsHookWatchdogTests(unittest.TestCase):
    """Windows removes a low-level hook whose proc overruns
    LowLevelHooksTimeout and never says so -- the HHOOK stays valid and simply
    stops firing, which is how users end up with a live-looking Mouser that
    remaps nothing (#263 after sleep, #257 / #246 at random). Raw input is the
    independent witness that tells a dropped hook from an untouched mouse."""

    def setUp(self):
        self.module = _load_windows_hook_module()
        self.hook = self.module.MouseHook()
        self.hook._running = True
        self.hook._ri_hwnd = 4242

    def _active_mouse(self, now):
        self.hook._last_raw_input_at = now - 0.1

    def test_reinstalls_when_raw_input_is_live_but_the_hook_is_silent(self):
        now = 500.0
        self._active_mouse(now)
        self.hook._last_hook_event_at = now - 30.0

        with patch.object(self.module, "PostMessageW") as post:
            self.assertTrue(self.hook._platform_liveness_check(now=now))

        post.assert_called_once()
        self.assertEqual(post.call_args[0][1], self.module.WM_APP_REARM)

    def test_idle_mouse_is_not_a_dropped_hook(self):
        """Both channels silent just means nobody is touching the mouse."""
        now = 500.0
        self.hook._last_raw_input_at = now - 600.0
        self.hook._last_hook_event_at = now - 600.0

        with patch.object(self.module, "PostMessageW") as post:
            self.assertFalse(self.hook._platform_liveness_check(now=now))

        post.assert_not_called()

    def test_live_hook_is_left_alone(self):
        now = 500.0
        self._active_mouse(now)
        self.hook._last_hook_event_at = now - 0.1

        self.assertFalse(self.hook._platform_liveness_check(now=now))

    def test_second_verdict_waits_for_the_reinstall_to_land(self):
        """Re-arm is posted to the hook thread, so it completes after this
        returns; a second verdict meanwhile would queue a redundant rehook."""
        now = 500.0
        self._active_mouse(now)
        self.hook._last_hook_event_at = now - 30.0

        with patch.object(self.module, "PostMessageW"):
            self.assertTrue(self.hook._platform_liveness_check(now=now))
            self._active_mouse(now + 1.0)
            self.assertFalse(self.hook._platform_liveness_check(now=now + 1.0))

    def test_stopped_hook_is_not_rearmed(self):
        self.hook._running = False
        now = 500.0
        self._active_mouse(now)
        self.hook._last_hook_event_at = now - 30.0

        self.assertFalse(self.hook._platform_liveness_check(now=now))

    def test_never_fires_before_either_channel_has_reported(self):
        """At startup both clocks are zero -- that is "no data yet", not a
        30-year-old hook event."""
        self.assertFalse(self.hook._platform_liveness_check(now=500.0))

    def _run_watchdog(self, seconds, hook_revives):
        """Mouse in constant use, hook silent. Returns the re-arm times."""
        self.hook._last_hook_event_at = 1000.0
        rearms = []
        with patch.object(self.module, "PostMessageW"):
            for now in range(1005, 1005 + seconds, 5):
                self._active_mouse(float(now))
                if self.hook._platform_liveness_check(now=float(now)):
                    rearms.append(now)
                    self.hook._hook_seen_since_rearm = hook_revives
        return rearms

    def test_a_hook_that_stays_silent_is_not_reinstalled_forever(self):
        self.assertLess(len(self._run_watchdog(600, hook_revives=False)), 10)

    def test_a_revived_hook_that_drops_again_is_caught_at_once(self):
        self.assertEqual(len(self._run_watchdog(100, hook_revives=True)), 20)


class SideWheelSpeedTests(unittest.TestCase):
    def test_fractions_are_carried_and_dropped_on_a_turn(self):
        from core.mouse_hook_base import BaseMouseHook

        hook = BaseMouseHook()
        self.assertEqual(hook._scale_hscroll(3), 3)
        hook.hscroll_speed = 0.6
        self.assertEqual([hook._scale_hscroll(1) for _ in range(5)], [0, 1, 0, 1, 1])
        hook._scale_hscroll(1)
        self.assertEqual([hook._scale_hscroll(-1) for _ in range(2)], [0, -1])


@unittest.skipUnless(sys.platform == "darwin", "macOS-only tests")
class MacOSSideWheelSpeedTests(unittest.TestCase):
    """#130, with real CGEvents."""

    def _posted(self, wheel_v, wheel_h, **settings):
        import Quartz
        from core import mouse_hook_macos

        hook = mouse_hook_macos.MouseHook()
        hook._connected_device = object()
        for name, value in settings.items():
            setattr(hook, name, value)
        event = Quartz.CGEventCreateScrollWheelEvent(
            None, Quartz.kCGScrollEventUnitLine, 2, wheel_v, wheel_h)
        posted = []
        with patch.object(mouse_hook_macos, "Quartz", Quartz, create=True), \
                patch.object(Quartz, "CGEventPost", lambda _tap, e: posted.append(e)):
            result = hook._event_tap_callback(
                None, Quartz.kCGEventScrollWheel, event, None)
        if not posted:
            self.assertIs(result, event)
            return None
        self.assertIsNone(result)
        get = Quartz.CGEventGetIntegerValueField
        return tuple(get(posted[0], field) for field in (
            Quartz.kCGScrollWheelEventDeltaAxis1,
            Quartz.kCGScrollWheelEventDeltaAxis2,
            Quartz.kCGScrollWheelEventFixedPtDeltaAxis2))

    def test_only_the_side_wheel_changes(self):
        self.assertIsNone(self._posted(0, 2, hscroll_speed=1.0))
        self.assertIsNone(self._posted(2, 0, hscroll_speed=2.0))
        self.assertEqual(self._posted(0, 2, hscroll_speed=2.0), (0, 4, 4 * 65536))
        self.assertEqual(
            self._posted(0, 2, hscroll_speed=2.0, invert_hscroll=True),
            (0, -4, -4 * 65536))
        # The mouse already inverts by itself: only the speed is left to do.
        self.assertEqual(
            self._posted(3, 2, hscroll_speed=2.0, invert_hscroll=True,
                         invert_vscroll=True, wheel_native_invert_active=True),
            (3, 4, 4 * 65536))


class WindowsWheelTests(unittest.TestCase):
    """Sideways touchpad scrolling fired the side-wheel mappings (#205)."""

    TOUCHPAD, MOUSE = 11, 22

    def setUp(self):
        self.module = _load_windows_hook_module()
        self.hook = self.module.MouseHook()
        self.hook._ri_hwnd = 4242
        self.hook.block(MouseEvent.HSCROLL_LEFT)
        self.hook.block(MouseEvent.HSCROLL_RIGHT)
        self.now = 500.0
        for target, name, value in (
            (self.hook, "_should_intercept_events", lambda: True),
            (self.hook, "_note_os_mouse_activity", lambda: None),
            (self.hook, "_check_raw_mouse_gesture", lambda *a: None),
            (self.hook, "_get_device_name",
             lambda h: "VID_046D" if h == self.MOUSE else "VID_0B05"),
            (self.module, "CallNextHookEx", lambda *a: 0),
            (self.module.time, "monotonic", lambda: self.now),
        ):
            patcher = patch.object(target, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)

    def _raw(self, device, dw_type, body=b""):
        module = self.module
        header = module.RAWINPUTHEADER(dwType=dw_type, hDevice=device)
        payload = bytes(header) + body

        def read(_handle, _command, buffer, size, _header_size):
            if buffer is None:
                size._obj.value = len(payload)
                return 0
            ctypes.memmove(buffer, payload, len(payload))
            return len(payload)

        def info(handle, _command, out, _size):
            out._obj.dwType = module.RIM_TYPEHID
            out._obj.usUsagePage, out._obj.usUsage = (
                module.TOUCHPAD_USAGE if handle == self.TOUCHPAD else (0x0C, 0x01))
            return 32

        with patch.object(module, "GetRawInputData", read), \
                patch.object(module, "GetRawInputDeviceInfoW", info):
            self.hook._process_raw_input(0)

    def _touch(self):
        self._raw(self.TOUCHPAD, self.module.RIM_TYPEHID)

    def _side_scroll(self):
        """True when Mouser took the scroll for a mapping."""
        data = self.module.MSLLHOOKSTRUCT(mouseData=120 << 16)
        return self.hook._low_level_handler_inner(
            self.module.HC_ACTION, self.module.WM_MOUSEHWHEEL,
            SimpleNamespace(contents=data)) == 1

    def test_side_wheel_still_fires(self):
        self.assertTrue(self._side_scroll())

    def test_touchpad_scroll_and_its_glide_pass_through(self):
        self._touch()
        for _ in range(20):
            self.now += 0.05
            self.assertFalse(self._side_scroll())
        self.now += 1.0
        self.assertTrue(self._side_scroll())

    def test_side_wheel_ends_a_glide(self):
        self._touch()
        self.now += 0.2
        self.assertFalse(self._side_scroll())
        self.now += 0.1
        wheel = self.module.RAWMOUSE(usButtonFlags=self.module.RI_MOUSE_HWHEEL)
        self._raw(self.MOUSE, self.module.RIM_TYPEMOUSE, bytes(wheel))
        self.assertTrue(self._side_scroll())

    def test_other_hid_input_is_not_a_touchpad(self):
        self._raw(33, self.module.RIM_TYPEHID)
        self.assertTrue(self._side_scroll())

    def test_setting_turned_off(self):
        self.hook.ignore_trackpad = False
        self._touch()
        self.assertTrue(self._side_scroll())

    def test_shift_wheel_translation_can_be_turned_off(self):
        """#309: MS Project does its own thing with Shift and the wheel."""
        data = self.module.MSLLHOOKSTRUCT(mouseData=120 << 16)
        for enabled, handled in ((True, 1), (False, 0)):
            with self.subTest(enabled=enabled), \
                    patch.object(self.module, "GetAsyncKeyState", lambda _k: 0x8000), \
                    patch.object(self.module, "PostMessageW", lambda *a: 1):
                self.hook.shift_wheel_hscroll = enabled
                self.assertEqual(self.hook._low_level_handler_inner(
                    self.module.HC_ACTION, self.module.WM_MOUSEWHEEL,
                    SimpleNamespace(contents=data)), handled)

    def _scrolled(self, deltas, *, speed, **settings):
        """Side-wheel deltas in, what Mouser sends to Windows instead out."""
        module, sent, queue = self.module, [], []
        self.hook._blocked_events.clear()
        self.hook.hscroll_speed = speed
        for name, value in settings.items():
            setattr(self.hook, name, value)

        def post(*message):
            queue.append(message)
            return 1

        with patch.object(module, "PostMessageW", post), \
                patch.object(module, "_inject_scroll_impl",
                             lambda _flag, delta: sent.append(delta)):
            for delta in deltas:
                data = module.MSLLHOOKSTRUCT(mouseData=(delta & 0xFFFF) << 16)
                self.hook._low_level_handler_inner(
                    module.HC_ACTION, module.WM_MOUSEHWHEEL,
                    SimpleNamespace(contents=data))
                while queue:
                    self.hook._ri_wndproc(*queue.pop())
        return sent

    def test_side_wheel_speed(self):
        """#130: horizontal scrolling can be made faster or slower."""
        self.assertEqual(self._scrolled([120, -120], speed=1.0), [])
        self.assertEqual(self._scrolled([120, -120], speed=2.5), [300, -300])
        self.assertEqual(self._scrolled([15, 15], speed=0.5), [7, 8])
        self.assertEqual(
            self._scrolled([120], speed=2.0, invert_hscroll=True), [-240])
        # The mouse already inverts by itself: only the speed is left to do.
        self.assertEqual(
            self._scrolled([120], speed=2.0, wheel_native_invert_active=True), [240])

    def test_structures_match_windows(self):
        self.assertEqual(self.module.RAWMOUSE.usButtonFlags.offset, 4)
        if sys.platform == "win32":  # c_ulong is wider elsewhere
            self.assertEqual(ctypes.sizeof(self.module.RID_DEVICE_INFO_HID), 32)
            self.assertEqual(ctypes.sizeof(self.module.RAWMOUSE), 24)


class WindowsButtonGestureTests(unittest.TestCase):
    """#311: Gesture Swipe freezes the cursor on Windows, like macOS and Linux.

    macOS (event tap returns None for motion) and Linux (drops REL_X/REL_Y)
    swallow pointer motion while a non-dedicated button is armed as a gesture
    pad. The Windows hook passed WM_MOUSEMOVE through, so the cursor travelled
    along with the swipe. It now returns 1 (blocked) while armed and feeds the
    shared recognizer from raw-input relative deltas (RAWMOUSE.lLastX/lLastY):
    a blocked move never advances the absolute pt the old sampling difference
    relied on.
    """

    DEVICE, OTHER = 42, 43

    def setUp(self):
        self.module = _load_windows_hook_module()
        self.hook = self.module.MouseHook()
        self.hook._ri_hwnd = 4242
        self.hook._raw_mouse_registered = True
        self.now = 500.0
        self.hook.configure_button_gestures(
            owners={"middle", "xbutton1"}, threshold=30,
            commit_window_ms=400, settle_ms=90, cross_ratio=0.5,
            timeout_ms=3000,
        )
        for target, name, value in (
            (self.hook, "_should_intercept_events", lambda: True),
            (self.hook, "_note_os_mouse_activity", lambda: None),
            (self.hook, "_check_raw_mouse_gesture", lambda *a: None),
            (self.hook, "_get_device_name",
             lambda h: "VID_046D" if h == self.DEVICE else "VID_0B05"),
            (self.module, "CallNextHookEx", lambda *a: 0),
            (self.module.time, "monotonic", lambda: self.now),
        ):
            patcher = patch.object(target, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)

    def _events(self):
        """Drain what the Windows hook queued for its dispatch worker."""
        events = []
        while not self.hook._dispatch_queue.empty():
            events.append(self.hook._dispatch_queue.get_nowait())
        return events

    def _move(self, x=100, y=100):
        data = self.module.MSLLHOOKSTRUCT()
        data.pt.x, data.pt.y = x, y
        return self.hook._low_level_handler_inner(
            self.module.HC_ACTION, self.module.WM_MOUSEMOVE,
            SimpleNamespace(contents=data))

    def _raw_mouse(self, dx=0, dy=0, *, us_flags=0, device=None):
        module = self.module
        header = module.RAWINPUTHEADER(
            dwType=module.RIM_TYPEMOUSE,
            hDevice=self.DEVICE if device is None else device)
        body = bytes(module.RAWMOUSE(
            usFlags=us_flags, lLastX=dx, lLastY=dy))
        payload = bytes(header) + body

        def read(_handle, _command, buffer, size, _header_size):
            if buffer is None:
                size._obj.value = len(payload)
                return 0
            ctypes.memmove(buffer, payload, len(payload))
            return len(payload)

        with patch.object(module, "GetRawInputData", read):
            self.hook._process_raw_input(0)

    def _slide(self, dx=20, dy=0, steps=12):
        results = []
        for _ in range(steps):
            self.now += 0.01
            self._raw_mouse(dx, dy)
            results.append(self._move())
        return results

    def test_motion_is_swallowed_while_armed(self):
        self.assertTrue(self.hook.arm_button_gesture("middle"))
        self.assertEqual(self._move(), 1)
        self.hook.abort_button_gesture("test")
        self.assertEqual(self._move(), 0)

    def test_raw_relative_motion_fires_the_swipe_while_cursor_is_frozen(self):
        self.assertTrue(self.hook.arm_button_gesture("middle"))
        self.assertEqual(self._slide(dx=20), [1] * 12)
        events = self._events()
        self.assertEqual([e.event_type for e in events], ["button_swipe_right"])
        self.assertEqual(events[0].raw_data["gesture_owner"], "middle")

    def test_non_logitech_raw_motion_does_not_feed_the_gesture(self):
        self.hook.arm_button_gesture("middle")
        for _ in range(12):
            self.now += 0.01
            self._raw_mouse(20, 0, device=self.OTHER)
        self.assertEqual(self._events(), [])

    def test_absolute_raw_motion_does_not_feed_the_gesture(self):
        self.hook.arm_button_gesture("middle")
        for _ in range(12):
            self.now += 0.01
            self._raw_mouse(20, 0, us_flags=self.module.MOUSE_MOVE_ABSOLUTE)
        self.assertEqual(self._events(), [])

    def test_without_raw_input_window_motion_passes_through_and_samples(self):
        # No raw-input window means no relative deltas: keep the old
        # pass-through pt sampling so the gesture still works.
        self.hook._ri_hwnd = None
        self.hook.arm_button_gesture("middle")
        self.assertEqual(self._move(100, 100), 0)   # origin, not sampled yet
        results = [self._move(120 + 20 * i, 100) for i in range(12)]
        self.assertEqual(results, [0] * 12)
        self.assertEqual(
            [e.event_type for e in self._events()], ["button_swipe_right"])

    def test_failed_raw_input_registration_does_not_freeze_the_cursor(self):
        # The window exists but the mouse registration failed, so no relative
        # deltas would arrive: do not swallow motion that cannot be sampled.
        self.hook._raw_mouse_registered = False
        self.hook.arm_button_gesture("middle")
        self.assertEqual(self._move(100, 100), 0)   # origin, not sampled yet
        results = [self._move(120 + 20 * i, 100) for i in range(12)]
        self.assertEqual(results, [0] * 12)
        self.assertEqual(
            [e.event_type for e in self._events()], ["button_swipe_right"])

    def test_stuck_hold_releases_the_cursor_after_the_timeout(self):
        self.hook.arm_button_gesture("middle")
        self.assertEqual(self._move(), 1)
        self.now += 3.5
        self._raw_mouse(5, 0)   # the timeout check inside the sample aborts
        self.assertIsNone(self.hook._button_gesture_active_owner)
        self.assertEqual(self._move(), 0)

    def test_middle_press_arms_swallows_motion_and_release_resolves(self):
        data = self.module.MSLLHOOKSTRUCT()
        down = self.hook._low_level_handler_inner(
            self.module.HC_ACTION, self.module.WM_MBUTTONDOWN,
            SimpleNamespace(contents=data))
        self.assertEqual(down, 1)
        self.assertEqual(self.hook._button_gesture_active_owner, "middle")
        self.assertEqual(self._move(), 1)
        self.assertEqual(self._slide(dx=20)[0], 1)
        up = self.hook._low_level_handler_inner(
            self.module.HC_ACTION, self.module.WM_MBUTTONUP,
            SimpleNamespace(contents=data))
        self.assertEqual(up, 1)
        self.assertIsNone(self.hook._button_gesture_active_owner)
        self.assertEqual(
            [e.event_type for e in self._events()], ["button_swipe_right"])


class WindowsResumeRecoveryTests(unittest.TestCase):
    """One wake raises several cues (APM resume, then display-on, then
    unlock). They must collapse into a single recovery pass, and that pass has
    to retry: the Bolt stack comes back over seconds, so reconnecting once on
    the first message can probe a receiver whose mouse has not re-paired
    (issue #81)."""

    def setUp(self):
        self.module = _load_windows_hook_module()
        self.hook = self.module.MouseHook()
        self.hook._running = True
        self.hook._ri_hwnd = 4242

    def test_a_burst_of_resume_cues_is_one_recovery(self):
        with patch.object(self.module.threading, "Thread") as thread:
            self.assertTrue(self.hook._on_system_resume("power resume"))
            self.assertFalse(self.hook._on_system_resume("display on"))
            self.assertFalse(self.hook._on_system_resume("session unlock"))

        self.assertEqual(thread.call_count, 1)

    def test_unlock_seven_seconds_later_joins_active_recovery(self):
        """Regression from a real Modern Standby log: the old five-second
        dedupe spawned a second ladder whose delayed request killed the newly
        restored connection."""
        with patch.object(self.module.threading, "Thread") as thread:
            self.assertTrue(self.hook._on_system_resume("display on"))
            self.hook._last_resume_at -= 7.0
            self.assertFalse(self.hook._on_system_resume("session unlock"))

        self.assertEqual(thread.call_count, 1)

    def test_a_later_wake_recovers_again(self):
        with patch.object(self.module.threading, "Thread") as thread:
            self.assertTrue(self.hook._on_system_resume("power resume"))
            self.hook._resume_worker_thread = None
            self.hook._last_resume_at -= self.hook._RESUME_DEDUPE_S + 1.0
            self.assertTrue(self.hook._on_system_resume("power resume"))

        self.assertEqual(thread.call_count, 2)

    def test_recovery_rearms_and_drops_the_hid_handle_on_the_first_pass(self):
        """After a resume the handle can stay open against a device stack
        Windows already replaced, and from outside that looks healthy -- so
        the first pass reconnects unconditionally."""
        listener = Mock()
        self.hook._hid_gesture = listener
        self.hook._device_connected = True

        with (
            patch.object(self.module.time, "sleep"),
            patch.object(self.module, "PostMessageW") as post,
        ):
            self.hook._resume_recovery_worker("power resume")

        self.assertEqual(listener.force_reconnect.call_count, 1)
        self.assertEqual(post.call_count, len(self.hook._RESUME_REARM_DELAYS_S))

    def test_recovery_keeps_retrying_while_the_device_stays_away(self):
        listener = Mock()
        self.hook._hid_gesture = listener
        self.hook._device_connected = False

        with (
            patch.object(self.module.time, "sleep"),
            patch.object(self.module, "PostMessageW"),
        ):
            self.hook._resume_recovery_worker("power resume")

        self.assertEqual(
            listener.force_reconnect.call_count,
            len(self.hook._RESUME_REARM_DELAYS_S),
        )

    def test_recovery_stops_if_the_hook_is_torn_down_mid_ladder(self):
        listener = Mock()
        self.hook._hid_gesture = listener
        self.hook._running = False

        with (
            patch.object(self.module.time, "sleep"),
            patch.object(self.module, "PostMessageW") as post,
        ):
            self.hook._resume_recovery_worker("power resume")

        post.assert_not_called()
        listener.force_reconnect.assert_not_called()

    def test_device_change_wakes_hid_rescan_even_when_rehook_is_debounced(self):
        listener = Mock()
        self.hook._hid_gesture = listener
        self.hook._last_rehook_time = self.module.time.time()

        self.hook._on_device_change()

        listener.request_rescan.assert_called_once_with()

    def _notify(self, state, guid=None):
        setting = self.module.POWERBROADCAST_SETTING()
        setting.PowerSetting = self.module.GUID.from_parts(
            *(guid or self.module.GUID_CONSOLE_DISPLAY_STATE)
        )
        setting.DataLength = 1
        setting.Data[0] = state
        return self.hook._display_just_turned_on(ctypes.addressof(setting))

    def test_display_off_then_on_is_a_wake(self):
        self.assertFalse(self._notify(1))
        self.assertFalse(self._notify(0))
        self.assertTrue(self._notify(1))

    def test_initial_display_state_is_not_a_wake(self):
        """Windows reports the current state as soon as we subscribe."""
        self.assertFalse(self._notify(1))

    def test_dimmed_display_coming_back_is_not_a_wake(self):
        self._notify(1)
        self.assertFalse(self._notify(2))
        self.assertFalse(self._notify(1))

    def test_unrelated_power_setting_is_ignored(self):
        self._notify(0)
        self.assertFalse(
            self._notify(1, guid=(0xDEADBEEF, 0x1234, 0x5678, (0,) * 8))
        )
        self.assertTrue(self._notify(1))


class BaseMouseHookDispatchQueueTests(unittest.TestCase):
    def test_enqueue_keeps_queue_bounded_and_drops_oldest(self):
        hook = BaseMouseHook()
        hook._init_dispatch_queue(maxsize=2)

        hook._enqueue_dispatch_event(SimpleNamespace(event_type="e1", raw_data=None))
        hook._enqueue_dispatch_event(SimpleNamespace(event_type="e2", raw_data=None))
        hook._enqueue_dispatch_event(SimpleNamespace(event_type="e3", raw_data=None))

        self.assertEqual(hook._dispatch_queue.qsize(), 2)
        first = hook._dispatch_queue.get_nowait()
        second = hook._dispatch_queue.get_nowait()
        self.assertEqual(first.event_type, "e2")
        self.assertEqual(second.event_type, "e3")

    def test_enqueue_drops_and_emits_debug_when_still_full(self):
        hook = BaseMouseHook()
        hook._init_dispatch_queue(maxsize=1)
        hook.debug_mode = True
        hook.set_debug_callback(Mock())

        hook._dispatch_queue.put_nowait(SimpleNamespace(event_type="old", raw_data=None))
        with patch.object(hook._dispatch_queue, "get_nowait", side_effect=queue.Empty):
            with patch.object(hook._dispatch_queue, "put_nowait", side_effect=[queue.Full, queue.Full]):
                hook._enqueue_dispatch_event(SimpleNamespace(event_type="new", raw_data=None))

        hook._debug_callback.assert_called_once()
        self.assertIn("Dropped event due to full dispatch queue", hook._debug_callback.call_args[0][0])


class LinuxMouseHookReconnectTests(unittest.TestCase):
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
            mouse_hook_linux = importlib.import_module("core.mouse_hook_linux")
            importlib.reload(mouse_hook)

        def cleanup():
            sys.modules.pop("core.mouse_hook_linux", None)
            if hasattr(core, "mouse_hook_linux"):
                delattr(core, "mouse_hook_linux")
            importlib.reload(mouse_hook)

        self.addCleanup(cleanup)
        return mouse_hook

    def _fake_caps(self, module, *, include_side=True):
        ecodes = module._ecodes
        key_codes = [ecodes.BTN_LEFT, ecodes.BTN_RIGHT, ecodes.BTN_MIDDLE]
        if include_side:
            key_codes.extend([ecodes.BTN_SIDE, ecodes.BTN_EXTRA])
        return {
            ecodes.EV_REL: [ecodes.REL_X, ecodes.REL_Y],
            ecodes.EV_KEY: key_codes,
        }

    def _patch_evdev_lookup(self, module, devices_by_path):
        fake_evdev_mod = SimpleNamespace(list_devices=lambda: list(devices_by_path))

        def fake_input_device(path):
            return devices_by_path[path]

        return (
            patch.object(module, "_evdev_mod", fake_evdev_mod),
            patch.object(module, "_InputDevice", side_effect=fake_input_device),
        )

    def test_find_mouse_device_prefers_logitech_candidates(self):
        module = self._reload_for_linux()
        logi = _FakeEvdevDevice(
            name="MX Master 3S",
            path="/dev/input/event1",
            vendor=module._LOGI_VENDOR,
            capabilities=self._fake_caps(module),
        )
        generic = _FakeEvdevDevice(
            name="Generic Mouse",
            path="/dev/input/event0",
            vendor=0x1234,
            capabilities=self._fake_caps(module),
        )

        patches = self._patch_evdev_lookup(
            module,
            {
                generic.path: generic,
                logi.path: logi,
            },
        )
        with patches[0], patches[1]:
            chosen = module.MouseHook()._find_mouse_device()

        self.assertIs(chosen, logi)
        self.assertTrue(generic.close.called)
        self.assertFalse(logi.close.called)

    def test_find_mouse_device_prefers_known_supported_logitech_model(self):
        module = self._reload_for_linux()
        legacy = _FakeEvdevDevice(
            name="Logitech Performance MX",
            path="/dev/input/event11",
            vendor=module._LOGI_VENDOR,
            product=0x101A,
            capabilities=self._fake_caps(module),
        )
        modern = _FakeEvdevDevice(
            name="Logitech MX Master 3S",
            path="/dev/input/event22",
            vendor=module._LOGI_VENDOR,
            product=0xB034,
            capabilities=self._fake_caps(module),
        )

        patches = self._patch_evdev_lookup(
            module,
            {
                legacy.path: legacy,
                modern.path: modern,
            },
        )
        with patches[0], patches[1]:
            chosen = module.MouseHook()._find_mouse_device()

        self.assertIs(chosen, modern)
        self.assertTrue(legacy.close.called)
        self.assertFalse(modern.close.called)

    def test_find_mouse_device_skips_keyboard_touchpad_combo(self):
        # Regression: a Logitech K400 Plus (keyboard + touchpad on one evdev
        # node, higher event number) was chosen and grabbed, killing its keys.
        module = self._reload_for_linux()
        mouse = _FakeEvdevDevice(
            name="Logitech USB Receiver Mouse",
            path="/dev/input/event3",
            vendor=module._LOGI_VENDOR,
            capabilities=self._fake_caps(module),
        )
        combo_caps = self._fake_caps(module)
        combo_caps[module._ecodes.EV_KEY] = list(combo_caps[module._ecodes.EV_KEY]) + [30, 44, 57]
        combo = _FakeEvdevDevice(
            name="Logitech K400 Plus",
            path="/dev/input/event8",
            vendor=module._LOGI_VENDOR,
            product=0x404D,
            capabilities=combo_caps,
        )
        patches = self._patch_evdev_lookup(
            module, {mouse.path: mouse, combo.path: combo}
        )
        with patches[0], patches[1]:
            chosen = module.MouseHook()._find_mouse_device()

        self.assertIs(chosen, mouse)
        self.assertTrue(combo.close.called)
        self.assertFalse(mouse.close.called)

    def test_find_mouse_device_keeps_mice_that_expose_keyboard_keys(self):
        # Behind a Unifying receiver the kernel gives mice a keyboard too.
        module = self._reload_for_linux()
        caps = self._fake_caps(module)
        caps[module._ecodes.EV_KEY] = (
            list(caps[module._ecodes.EV_KEY]) + list(range(1, 120)))
        for name in (
            "Logitech MX Vertical",
            "Logitech Wireless Mouse MX Master 3",
            "Logitech M720 Triathlon",
            "Logitech Wireless Mouse PID:4082",
        ):
            with self.subTest(name=name):
                mouse = _FakeEvdevDevice(
                    name=name,
                    path="/dev/input/event6",
                    vendor=module._LOGI_VENDOR,
                    capabilities=caps,
                )
                patches = self._patch_evdev_lookup(module, {mouse.path: mouse})
                with patches[0], patches[1]:
                    chosen = module.MouseHook()._find_mouse_device()
                self.assertIs(chosen, mouse)

    def test_find_mouse_device_returns_none_when_only_non_logitech_candidates_exist(self):
        module = self._reload_for_linux()
        generic_one = _FakeEvdevDevice(
            name="Generic Mouse A",
            path="/dev/input/event0",
            vendor=0x1234,
            capabilities=self._fake_caps(module),
        )
        generic_two = _FakeEvdevDevice(
            name="Generic Mouse B",
            path="/dev/input/event1",
            vendor=0x4321,
            capabilities=self._fake_caps(module),
        )

        patches = self._patch_evdev_lookup(
            module,
            {
                generic_one.path: generic_one,
                generic_two.path: generic_two,
            },
        )
        with patches[0], patches[1]:
            chosen = module.MouseHook()._find_mouse_device()

        self.assertIsNone(chosen)

    def test_find_mouse_device_logs_permission_errors_opening_evdev(self):
        module = self._reload_for_linux()
        fake_evdev_mod = SimpleNamespace(list_devices=lambda: ["/dev/input/event0"])

        with (
            patch.object(module, "_evdev_mod", fake_evdev_mod),
            patch.object(module, "_InputDevice", side_effect=PermissionError("denied")),
            patch("builtins.print") as print_mock,
        ):
            chosen = module.MouseHook()._find_mouse_device()

        self.assertIsNone(chosen)
        messages = [
            " ".join(str(arg) for arg in call.args)
            for call in print_mock.call_args_list
        ]
        self.assertTrue(
            any("Permission denied opening /dev/input/event0" in msg for msg in messages)
        )

    def test_find_mouse_device_falls_back_to_glob_when_evdev_list_is_empty(self):
        module = self._reload_for_linux()
        logi = _FakeEvdevDevice(
            name="MX Master 3S",
            path="/dev/input/event4",
            vendor=module._LOGI_VENDOR,
            capabilities=self._fake_caps(module),
        )
        fake_evdev_mod = SimpleNamespace(list_devices=lambda: [])

        with (
            patch.object(module, "_evdev_mod", fake_evdev_mod),
            patch.object(module.glob, "glob", return_value=[logi.path]),
            patch.object(module, "_InputDevice", return_value=logi),
            patch("builtins.print") as print_mock,
        ):
            module._LOG_ONCE_KEYS.clear()
            chosen = module.MouseHook()._find_mouse_device()

        self.assertIs(chosen, logi)
        messages = [
            " ".join(str(arg) for arg in call.args)
            for call in print_mock.call_args_list
        ]
        self.assertTrue(
            any("falling back to visible /dev/input/event* nodes" in msg for msg in messages)
        )

    def test_hid_reconnect_requests_rescan_for_fallback_evdev_device(self):
        module = self._reload_for_linux()
        hook = module.MouseHook()
        hook._running = True
        hook._hid_gesture = SimpleNamespace(connected_device={"name": "MX Master 3S"})
        hook._evdev_device = SimpleNamespace(info=SimpleNamespace(vendor=0x1234))

        hook._on_hid_connect()

        self.assertFalse(hook.device_connected)
        self.assertTrue(hook.hid_ready)
        self.assertEqual(hook.connected_device, {"name": "MX Master 3S"})
        self.assertEqual(
            hook.hid_runtime_state,
            HidRuntimeState(
                input_ready=False,
                hid_ready=True,
                connected_device={"name": "MX Master 3S"},
            ),
        )
        self.assertTrue(hook._rescan_requested.is_set())
        self.assertTrue(hook._evdev_wakeup.is_set())

    def test_hid_connect_wakes_evdev_scan_when_no_evdev_device_is_grabbed(self):
        module = self._reload_for_linux()
        hook = module.MouseHook()
        hook._running = True
        hook._hid_gesture = SimpleNamespace(connected_device={"name": "MX Master 3S"})

        hook._on_hid_connect()

        self.assertTrue(hook.hid_ready)
        self.assertTrue(hook._rescan_requested.is_set())
        self.assertTrue(hook._evdev_wakeup.is_set())

    def test_hid_reconnect_does_not_rescan_when_evdev_already_grabs_logitech(self):
        module = self._reload_for_linux()
        hook = module.MouseHook()
        hook._hid_gesture = SimpleNamespace(connected_device={"name": "MX Master 3S"})
        hook._evdev_device = SimpleNamespace(
            info=SimpleNamespace(vendor=module._LOGI_VENDOR)
        )
        hook._evdev_connected_device = {"name": "MX Master 3S"}
        hook._set_evdev_ready(True)

        hook._on_hid_connect()

        self.assertTrue(hook.device_connected)
        self.assertFalse(hook._rescan_requested.is_set())
        self.assertEqual(
            hook.hid_runtime_state,
            HidRuntimeState(
                input_ready=True,
                hid_ready=True,
                connected_device={"name": "MX Master 3S"},
            ),
        )

    def test_hid_connect_rescans_when_evdev_grabs_a_different_logitech_device(self):
        # An MX Keys keyboard exposes a Logitech pointer node ("MX Keys Mouse").
        # If it was grabbed before the real mouse connected, the HID++ connect
        # for the mouse must trigger a rescan instead of keeping the keyboard.
        module = self._reload_for_linux()
        hook = module.MouseHook()
        hook._running = True
        hook._hid_gesture = SimpleNamespace(
            connected_device=SimpleNamespace(product_id=0xB020, transport="Bluetooth")
        )
        hook._evdev_device = SimpleNamespace(
            info=SimpleNamespace(vendor=module._LOGI_VENDOR, product=0xB35B)
        )
        hook._set_evdev_ready(True)

        hook._on_hid_connect()

        self.assertTrue(hook._rescan_requested.is_set())
        self.assertTrue(hook._evdev_wakeup.is_set())

    def test_hid_connect_keeps_receiver_evdev_device_despite_pid_mismatch(self):
        # Receiver-attached devices report the receiver PID over HID++, which
        # never matches the per-device evdev node, so it must not force a rescan.
        module = self._reload_for_linux()
        hook = module.MouseHook()
        hook._running = True
        hook._hid_gesture = SimpleNamespace(
            connected_device=SimpleNamespace(product_id=0xC548, transport="Logi Bolt")
        )
        hook._evdev_device = SimpleNamespace(
            info=SimpleNamespace(vendor=module._LOGI_VENDOR, product=0x4082)
        )
        hook._set_evdev_ready(True)

        hook._on_hid_connect()

        self.assertFalse(hook._rescan_requested.is_set())

    def test_find_mouse_device_prefers_node_matching_hid_device(self):
        module = self._reload_for_linux()
        keyboard_pointer = _FakeEvdevDevice(
            name="MX Keys Mouse",
            path="/dev/input/event16",
            vendor=module._LOGI_VENDOR,
            product=0xB35B,
            capabilities=self._fake_caps(module, include_side=False),
        )
        mouse = _FakeEvdevDevice(
            name="Logitech Unlisted Mouse",
            path="/dev/input/event9",
            vendor=module._LOGI_VENDOR,
            product=0xB0AA,
            capabilities=self._fake_caps(module, include_side=False),
        )
        hook = module.MouseHook()
        hook._hid_ready = True
        hook._hid_gesture = SimpleNamespace(
            connected_device=SimpleNamespace(product_id=0xB0AA, transport="Bluetooth")
        )

        patches = self._patch_evdev_lookup(
            module,
            {
                keyboard_pointer.path: keyboard_pointer,
                mouse.path: mouse,
            },
        )
        with patches[0], patches[1]:
            chosen = hook._find_mouse_device()

        self.assertIs(chosen, mouse)
        self.assertTrue(keyboard_pointer.close.called)

    def test_hid_connect_does_not_mark_device_connected_when_evdev_is_missing(self):
        module = self._reload_for_linux()
        hook = module.MouseHook()
        hook._hid_gesture = SimpleNamespace(connected_device={"name": "MX Master 3S"})
        hook._evdev_device = SimpleNamespace(info=SimpleNamespace(vendor=0x1234))

        hook._on_hid_connect()

        self.assertFalse(hook.device_connected)

    def test_hid_disconnect_keeps_evdev_driven_connected_state(self):
        module = self._reload_for_linux()
        hook = module.MouseHook()
        hook._hid_gesture = SimpleNamespace(connected_device={"name": "MX Master 3S"})
        hook._evdev_device = SimpleNamespace(info=SimpleNamespace(vendor=module._LOGI_VENDOR))
        hook._evdev_connected_device = {"name": "MX Master 3S"}
        hook._set_evdev_ready(True)
        hook._hid_ready = True
        hook._connected_device = {"name": "MX Master 3S"}

        hook._on_hid_disconnect()

        self.assertTrue(hook.device_connected)
        self.assertEqual(hook.connected_device, {"name": "MX Master 3S"})
        self.assertEqual(
            hook.hid_runtime_state,
            HidRuntimeState(
                input_ready=True,
                hid_ready=False,
                connected_device={"name": "MX Master 3S"},
            ),
        )

    def test_setup_evdev_marks_connected_and_populates_fallback_device_info(self):
        module = self._reload_for_linux()
        hook = module.MouseHook()
        logi = _FakeEvdevDevice(
            name="MX Master 3S",
            path="/dev/input/event1",
            vendor=module._LOGI_VENDOR,
            capabilities=self._fake_caps(module),
        )

        with (
            patch.object(hook, "_find_mouse_device", return_value=logi),
        ):
            self.assertTrue(hook._setup_evdev())

        self.assertTrue(hook.device_connected)
        self.assertEqual(getattr(hook.connected_device, "display_name", None), "MX Master 3S")
        self.assertEqual(getattr(hook.connected_device, "source", None), "evdev")
        self.assertEqual(hook.hid_runtime_state.input_ready, True)
        self.assertEqual(hook.hid_runtime_state.hid_ready, False)
        self.assertEqual(
            getattr(hook.hid_runtime_state.connected_device, "source", None),
            "evdev",
        )
        self.assertTrue(hook.evdev_remap_ready)

    def test_setup_evdev_in_passthrough_detects_without_uinput_or_grab(self):
        module = self._reload_for_linux()
        hook = module.MouseHook()
        hook.set_ui_passthrough(True)
        logi = _FakeEvdevDevice(
            name="MX Master 3S",
            path="/dev/input/event1",
            vendor=module._LOGI_VENDOR,
            capabilities=self._fake_caps(module),
        )

        with (
            patch.object(hook, "_find_mouse_device", return_value=logi),
            patch.object(module, "_UInput", side_effect=AssertionError("no uinput")),
        ):
            self.assertTrue(hook._setup_evdev())

        self.assertTrue(hook.device_connected)
        self.assertTrue(hook.evdev_ready)
        self.assertFalse(hook.evdev_remap_ready)
        logi.grab.assert_not_called()
        self.assertIsNone(hook._uinput)

    def test_setup_evdev_uinput_failure_keeps_detection_without_remap(self):
        module = self._reload_for_linux()
        hook = module.MouseHook()
        messages = []
        hook.set_status_callback(messages.append)
        logi = _FakeEvdevDevice(
            name="MX Master 3S",
            path="/dev/input/event1",
            vendor=module._LOGI_VENDOR,
            capabilities=self._fake_caps(module),
        )

        with (
            patch.object(hook, "_find_mouse_device", return_value=logi),
            patch.object(module, "_UInput", side_effect=PermissionError("denied")),
        ):
            self.assertTrue(hook._setup_evdev())

        self.assertTrue(hook.device_connected)
        self.assertTrue(hook.evdev_ready)
        self.assertFalse(hook.evdev_remap_ready)
        logi.grab.assert_not_called()
        self.assertEqual(len(messages), 1)
        self.assertIn("virtual input device could not be created", messages[0])

    def test_setup_evdev_grab_failure_keeps_detection_without_remap(self):
        module = self._reload_for_linux()
        hook = module.MouseHook()
        messages = []
        hook.set_status_callback(messages.append)
        hook._dispatch = Mock()
        logi = _FakeEvdevDevice(
            name="MX Master 3S",
            path="/dev/input/event1",
            vendor=module._LOGI_VENDOR,
            capabilities=self._fake_caps(module),
        )
        logi.grab.side_effect = OSError("busy")

        with patch.object(hook, "_find_mouse_device", return_value=logi):
            self.assertTrue(hook._setup_evdev())

        self.assertTrue(hook.device_connected)
        self.assertFalse(hook.evdev_remap_ready)
        self.assertIsNone(hook._uinput)
        self.assertEqual(len(messages), 1)
        self.assertIn("mouse could not be grabbed", messages[0])

        hook._handle_button(
            SimpleNamespace(
                type=module._ecodes.EV_KEY,
                code=module._ecodes.BTN_MIDDLE,
                value=1,
            )
        )
        hook._handle_rel(
            SimpleNamespace(
                type=module._ecodes.EV_REL,
                code=module._ecodes.REL_HWHEEL,
                value=1,
            )
        )

        hook._dispatch.assert_not_called()

    def test_filtered_uinput_events_drop_absolute_axes(self):
        """With absinfo=False an axis has no range, so uinput creates it with
        min == max == 0 and libinput rejects the whole virtual mouse (#331)."""
        module = self._reload_for_linux()
        hook = module.MouseHook()
        abs_volume = 0x20
        dev = _FakeEvdevDevice(
            name="Logitech MX Vertical",
            path="/dev/input/event6",
            vendor=module._LOGI_VENDOR,
            capabilities={
                **self._fake_caps(module),
                module._ecodes.EV_ABS: [abs_volume],
            },
        )

        events = hook._filtered_uinput_events(dev)

        self.assertNotIn(module._ecodes.EV_ABS, events)
        self.assertIn(module._ecodes.REL_X, events[module._ecodes.EV_REL])
        self.assertIn(module._ecodes.BTN_LEFT, events[module._ecodes.EV_KEY])

    def test_filtered_uinput_events_drop_hi_res_wheel_codes(self):
        module = self._reload_for_linux()
        hook = module.MouseHook()
        module._ecodes.EV_FF = 0x15
        module._ecodes.REL_WHEEL_HI_RES = 0x0B
        module._ecodes.REL_HWHEEL_HI_RES = 0x0C
        dev = _FakeEvdevDevice(
            name="MX Master 3S",
            path="/dev/input/event1",
            vendor=module._LOGI_VENDOR,
            capabilities={
                module._ecodes.EV_SYN: [0, 1, 2],
                module._ecodes.EV_REL: [
                    module._ecodes.REL_X,
                    module._ecodes.REL_Y,
                    module._ecodes.REL_WHEEL,
                    module._ecodes.REL_HWHEEL,
                    module._ecodes.REL_WHEEL_HI_RES,
                    module._ecodes.REL_HWHEEL_HI_RES,
                ],
                module._ecodes.EV_KEY: [
                    module._ecodes.BTN_LEFT,
                    module._ecodes.BTN_RIGHT,
                    module._ecodes.BTN_MIDDLE,
                ],
                module._ecodes.EV_FF: [80],
            },
        )

        events = hook._filtered_uinput_events(dev)

        self.assertNotIn(module._ecodes.EV_SYN, events)
        self.assertNotIn(module._ecodes.EV_FF, events)
        self.assertEqual(
            events[module._ecodes.EV_REL],
            [
                module._ecodes.REL_X,
                module._ecodes.REL_Y,
                module._ecodes.REL_WHEEL,
                module._ecodes.REL_HWHEEL,
            ],
        )

    def test_listen_loop_exits_when_rescan_is_requested(self):
        module = self._reload_for_linux()
        hook = module.MouseHook()
        hook._running = True
        hook._set_evdev_remap_ready(True)
        hook._evdev_device = SimpleNamespace(fd=11, read=Mock(return_value=[]))
        select_calls = []

        def fake_select(readable, writable, exceptional, timeout):
            select_calls.append(timeout)
            hook._rescan_requested.set()
            return ([11], [], [])

        with patch.object(module, "_select_mod", SimpleNamespace(select=fake_select)):
            hook._listen_loop()

        self.assertEqual(select_calls, [0.5])
        self.assertEqual(hook._evdev_device.read.call_count, 1)

    def test_listen_loop_waits_without_polling_when_remap_is_not_ready(self):
        module = self._reload_for_linux()
        hook = module.MouseHook()
        hook._running = True
        hook._evdev_device = SimpleNamespace(fd=11, read=Mock(return_value=[]))
        select_mock = Mock()

        def stop_wait(timeout):
            hook._running = False

        with (
            patch.object(module, "_select_mod", SimpleNamespace(select=select_mock)),
            patch.object(hook, "_wait_for_evdev_wakeup", side_effect=stop_wait) as wait_mock,
        ):
            hook._listen_loop()

        wait_mock.assert_called_once_with(None)
        select_mock.assert_not_called()
        hook._evdev_device.read.assert_not_called()

    def test_evdev_loop_clears_rescan_and_retries_after_listen_returns(self):
        module = self._reload_for_linux()
        hook = module.MouseHook()
        hook._running = True
        setup_calls = []
        seen_rescan_state = []
        cleanup_calls = []

        def fake_setup():
            setup_calls.append(len(setup_calls))
            if len(setup_calls) == 1:
                hook._set_evdev_remap_ready(True)
                return True
            seen_rescan_state.append(hook._rescan_requested.is_set())
            hook._running = False
            return False

        def fake_listen():
            hook._rescan_requested.set()

        def fake_cleanup():
            cleanup_calls.append(True)

        with (
            patch.object(hook, "_setup_evdev", side_effect=fake_setup),
            patch.object(hook, "_listen_loop", side_effect=fake_listen),
            patch.object(hook, "_cleanup_evdev", side_effect=fake_cleanup),
        ):
            hook._evdev_loop()

        self.assertEqual(len(setup_calls), 2)
        self.assertEqual(seen_rescan_state, [False])
        self.assertEqual(len(cleanup_calls), 1)

    def test_evdev_loop_detection_only_waits_without_reopening(self):
        module = self._reload_for_linux()
        hook = module.MouseHook()
        hook._running = True
        setup_calls = []
        cleanup_calls = []
        wait_timeouts = []

        def fake_setup():
            setup_calls.append(True)
            hook._evdev_device = SimpleNamespace(close=Mock())
            hook._set_evdev_ready(True)
            hook._set_evdev_remap_ready(False)
            return True

        def fake_wait(timeout):
            wait_timeouts.append(timeout)
            self.assertIsNotNone(hook._evdev_device)
            hook._running = False

        def fake_cleanup():
            cleanup_calls.append(True)
            hook._evdev_device = None

        with (
            patch.object(hook, "_setup_evdev", side_effect=fake_setup),
            patch.object(hook, "_wait_for_evdev_wakeup", side_effect=fake_wait),
            patch.object(hook, "_cleanup_evdev", side_effect=fake_cleanup),
        ):
            hook._evdev_loop()

        self.assertEqual(len(setup_calls), 1)
        self.assertEqual(wait_timeouts, [None])
        self.assertEqual(len(cleanup_calls), 1)

    def test_evdev_remap_status_dedupes_by_ready_reason_tuple(self):
        module = self._reload_for_linux()
        hook = module.MouseHook()
        messages = []
        hook.set_status_callback(messages.append)

        hook._set_evdev_remap_ready(False, "uinput_failed")
        hook._set_evdev_remap_ready(False, "uinput_failed")
        hook._set_evdev_remap_ready(False, "grab_failed")
        hook._set_evdev_remap_ready(True)
        hook._disable_evdev_remapping()
        hook._set_evdev_remap_ready(True)

        self.assertEqual(len(messages), 3)
        self.assertIn("virtual input device could not be created", messages[0])
        self.assertIn("mouse could not be grabbed", messages[1])
        self.assertEqual(messages[2], "Linux evdev remapping restored.")

    def test_evdev_remap_helpers_are_idempotent(self):
        module = self._reload_for_linux()
        hook = module.MouseHook()

        self.assertFalse(hook._acquire_evdev_grab())
        hook._disable_evdev_remapping()

        dev = _FakeEvdevDevice(
            name="MX Master 3S",
            path="/dev/input/event1",
            vendor=module._LOGI_VENDOR,
            capabilities=self._fake_caps(module),
        )
        hook._evdev_device = dev

        self.assertTrue(hook._enable_evdev_remapping())
        self.assertTrue(hook._enable_evdev_remapping())

        dev.grab.assert_called_once()
        self.assertTrue(hook.evdev_remap_ready)

    def test_hid_mode_shift_dispatches_when_evdev_remap_is_unavailable(self):
        module = self._reload_for_linux()
        hook = module.MouseHook()
        hook._ui_passthrough = False
        hook._set_evdev_remap_ready(False, "grab_failed")
        hook._dispatch = Mock()

        hook._on_hid_mode_shift_down()

        hook._dispatch.assert_called_once()

    def test_gesture_click_callback_fires_again_after_reconnect(self):
        module = self._reload_for_linux()
        seen = []

        with (
            patch.object(module, "HidGestureListener", _CapturingListener),
            patch.object(module, "_EVDEV_OK", False),
        ):
            hook = module.MouseHook()
            hook.register(module.MouseEvent.GESTURE_CLICK, lambda event: seen.append(event.event_type))
            hook.start()
            listener = hook._hid_gesture

            listener.on_down()
            listener.on_up()
            hook._on_hid_disconnect()
            hook._on_hid_connect()
            listener.on_down()
            listener.on_up()

        self.assertEqual(
            seen,
            [module.MouseEvent.GESTURE_CLICK, module.MouseEvent.GESTURE_CLICK],
        )

    def test_ui_passthrough_does_not_mirror_ungrabbed_events(self):
        module = self._reload_for_linux()
        hook = module.MouseHook()
        forwarded = Mock()
        uinput = SimpleNamespace(write_event=forwarded, write=Mock())
        hook._uinput = uinput
        hook._dispatch = Mock()
        hook.invert_vscroll = True
        hook.set_ui_passthrough(True)

        event = SimpleNamespace(
            type=module._ecodes.EV_REL,
            code=module._ecodes.REL_WHEEL,
            value=1,
        )

        hook._handle_rel(event)

        forwarded.assert_not_called()
        uinput.write.assert_not_called()
        hook._dispatch.assert_not_called()

    def test_ui_passthrough_releases_grab_and_wakes_evdev_loop(self):
        module = self._reload_for_linux()
        hook = module.MouseHook()
        messages = []
        hook.set_status_callback(messages.append)
        dev = _FakeEvdevDevice(
            name="MX Master 3S",
            path="/dev/input/event1",
            vendor=module._LOGI_VENDOR,
            capabilities=self._fake_caps(module),
        )
        hook._evdev_device = dev
        hook._evdev_grabbed = True

        hook.set_ui_passthrough(True)
        hook.set_ui_passthrough(False)

        dev.ungrab.assert_called_once()
        dev.grab.assert_called_once()
        self.assertFalse(hook._rescan_requested.is_set())
        self.assertTrue(hook.evdev_remap_ready)
        self.assertEqual(
            messages,
            [
                "Linux input passthrough enabled; evdev remapping paused",
                "Linux input passthrough disabled; evdev remapping restored",
            ],
        )

    def test_mode_shift_callbacks_fire_again_after_reconnect(self):
        module = self._reload_for_linux()
        seen = []

        with (
            patch.object(module, "HidGestureListener", _CapturingListener),
            patch.object(module, "_EVDEV_OK", False),
        ):
            hook = module.MouseHook()
            hook.divert_mode_shift = True
            hook.register(module.MouseEvent.MODE_SHIFT_DOWN, lambda event: seen.append(event.event_type))
            hook.register(module.MouseEvent.MODE_SHIFT_UP, lambda event: seen.append(event.event_type))
            hook.start()
            listener = hook._hid_gesture

            listener.extra_diverts[0x00C4]["on_down"]()
            listener.extra_diverts[0x00C4]["on_up"]()
            hook._on_hid_disconnect()
            hook._on_hid_connect()
            listener.extra_diverts[0x00C4]["on_down"]()
            listener.extra_diverts[0x00C4]["on_up"]()

        self.assertEqual(
            seen,
            [
                module.MouseEvent.MODE_SHIFT_DOWN,
                module.MouseEvent.MODE_SHIFT_UP,
                module.MouseEvent.MODE_SHIFT_DOWN,
                module.MouseEvent.MODE_SHIFT_UP,
            ],
        )


@unittest.skipUnless(sys.platform == "darwin", "macOS-only tests")
class MacOSEventTapDisabledTests(unittest.TestCase):
    """Verify CGEventTap is re-enabled when macOS disables it."""

    def setUp(self):
        self.mock_quartz = MagicMock(name="Quartz")
        mouse_hook.Quartz = self.mock_quartz

    def tearDown(self):
        if hasattr(mouse_hook, "Quartz") and isinstance(
                mouse_hook.Quartz, MagicMock):
            del mouse_hook.Quartz

    def _make_hook(self):
        hook = mouse_hook.MouseHook()
        hook._running = True
        hook._tap = MagicMock(name="tap")
        return hook

    def test_reenable_on_timeout(self):
        hook = self._make_hook()
        dummy = MagicMock(name="cg_event")

        hook._event_tap_callback(
            None, mouse_hook._kCGEventTapDisabledByTimeout, dummy, None)

        self.mock_quartz.CGEventTapEnable.assert_called_once_with(
            hook._tap, True)

    def test_reenable_on_user_input(self):
        hook = self._make_hook()
        dummy = MagicMock(name="cg_event")

        hook._event_tap_callback(
            None, mouse_hook._kCGEventTapDisabledByUserInput, dummy, None)

        self.mock_quartz.CGEventTapEnable.assert_called_once_with(
            hook._tap, True)

    def test_normal_event_does_not_reenable(self):
        hook = self._make_hook()
        dummy = MagicMock(name="cg_event")
        self.mock_quartz.CGEventGetIntegerValueField.return_value = 0

        hook._event_tap_callback(None, 1, dummy, None)  # kCGEventLeftMouseDown

        self.mock_quartz.CGEventTapEnable.assert_not_called()


@unittest.skipUnless(sys.platform == "darwin", "macOS-only tests")
class MacOSTrackpadScrollFilterTests(unittest.TestCase):
    """Verify CGEventTap callback passes through trackpad events untouched."""

    _kCGEventScrollWheel = 22  # Quartz.kCGEventScrollWheel

    def setUp(self):
        self.mock_quartz = MagicMock(name="Quartz")
        self.mock_quartz.kCGEventScrollWheel = self._kCGEventScrollWheel
        mouse_hook.Quartz = self.mock_quartz

    def tearDown(self):
        if hasattr(mouse_hook, "Quartz") and isinstance(
                mouse_hook.Quartz, MagicMock):
            del mouse_hook.Quartz

    def _make_hook(self):
        hook = mouse_hook.MouseHook()
        hook._running = True
        hook._tap = MagicMock(name="tap")
        hook.invert_vscroll = True
        hook.block(mouse_hook.MouseEvent.HSCROLL_LEFT)
        hook.block(mouse_hook.MouseEvent.HSCROLL_RIGHT)
        hook._connected_device = SimpleNamespace(
            key="mx_master_3s",
            thumb_button_via_hid=False,
            gesture_via_sense_panel=False,
        )
        return hook

    def _mock_get_field(self, scroll_phase, source_user_data=0):
        """side_effect: returns scroll_phase for kCGScrollWheelEventScrollPhase,
        source_user_data for kCGEventSourceUserData, and 0 for everything else."""
        def _get(event, field):
            if field == self.mock_quartz.kCGScrollWheelEventScrollPhase:
                return scroll_phase
            if field == self.mock_quartz.kCGEventSourceUserData:
                return source_user_data
            return 0
        return _get

    def test_trackpad_scroll_passes_through_callback(self):
        """Trackpad continuous scroll should be returned as-is, not blocked."""
        hook = self._make_hook()
        cg_event = MagicMock(name="cg_event")
        self.mock_quartz.CGEventGetIntegerValueField.side_effect = \
            self._mock_get_field(scroll_phase=1)

        result = hook._event_tap_callback(
            None, self._kCGEventScrollWheel, cg_event, None)

        self.assertIs(result, cg_event)
        # Verify no HSCROLL events were dispatched
        self.assertTrue(hook._dispatch_queue.empty())

    def test_trackpad_hscroll_not_blocked(self):
        """Trackpad horizontal scroll must NOT trigger hscroll action."""
        hook = self._make_hook()
        cg_event = MagicMock(name="cg_event")

        def _get(event, field):
            if field == self.mock_quartz.kCGScrollWheelEventScrollPhase:
                return 1  # trackpad
            if field == self.mock_quartz.kCGScrollWheelEventFixedPtDeltaAxis2:
                return 5 * 65536  # non-zero horizontal delta
            if field == self.mock_quartz.kCGEventSourceUserData:
                return 0
            return 0
        self.mock_quartz.CGEventGetIntegerValueField.side_effect = _get

        result = hook._event_tap_callback(
            None, self._kCGEventScrollWheel, cg_event, None)

        self.assertIs(result, cg_event)  # passed through, not blocked
        self.assertTrue(hook._dispatch_queue.empty())

    def test_trackpad_filter_can_be_disabled(self):
        """Continuous scroll should be handled when ignore_trackpad is off."""
        hook = self._make_hook()
        hook.ignore_trackpad = False
        cg_event = MagicMock(name="cg_event")

        def _get(event, field):
            if field == self.mock_quartz.kCGScrollWheelEventScrollPhase:
                return 1  # trackpad / Magic Mouse
            if field == self.mock_quartz.kCGScrollWheelEventFixedPtDeltaAxis2:
                return 3 * 65536  # positive = HSCROLL_RIGHT
            if field == self.mock_quartz.kCGEventSourceUserData:
                return 0
            return 0
        self.mock_quartz.CGEventGetIntegerValueField.side_effect = _get

        result = hook._event_tap_callback(
            None, self._kCGEventScrollWheel, cg_event, None)

        self.assertIsNone(result)
        self.assertFalse(hook._dispatch_queue.empty())
        event = hook._dispatch_queue.get_nowait()
        self.assertEqual(event.event_type, mouse_hook.MouseEvent.HSCROLL_RIGHT)

    def test_mouse_wheel_hscroll_dispatched_and_blocked(self):
        """Discrete mouse wheel horizontal scroll SHOULD dispatch and block."""
        hook = self._make_hook()
        cg_event = MagicMock(name="cg_event")

        def _get(event, field):
            if field == self.mock_quartz.kCGScrollWheelEventScrollPhase:
                return 0  # mouse wheel (no phase)
            if field == self.mock_quartz.kCGScrollWheelEventFixedPtDeltaAxis2:
                return 3 * 65536  # positive = HSCROLL_RIGHT
            if field == self.mock_quartz.kCGEventSourceUserData:
                return 0
            return 0
        self.mock_quartz.CGEventGetIntegerValueField.side_effect = _get

        result = hook._event_tap_callback(
            None, self._kCGEventScrollWheel, cg_event, None)

        self.assertIsNone(result)  # blocked
        self.assertFalse(hook._dispatch_queue.empty())
        event = hook._dispatch_queue.get_nowait()
        self.assertEqual(event.event_type, mouse_hook.MouseEvent.HSCROLL_RIGHT)


@unittest.skipUnless(sys.platform == "darwin", "macOS-only tests")
class MacOSPassthroughWhenNoDeviceTests(unittest.TestCase):
    """End-to-end pin of the KVM pass-through contract on the macOS event
    tap. The CGEventTap is global -- it sees events from every input
    device the OS knows about -- so any failure here is a user-visible
    regression: trackpad swipes get inverted, generic-mouse xbuttons
    get swallowed, and so on."""

    _kCGEventScrollWheel = 22
    _kCGEventOtherMouseDown = 25

    def setUp(self):
        self.mock_quartz = MagicMock(name="Quartz")
        self.mock_quartz.kCGEventScrollWheel = self._kCGEventScrollWheel
        self.mock_quartz.kCGEventOtherMouseDown = self._kCGEventOtherMouseDown
        mouse_hook.Quartz = self.mock_quartz

    def tearDown(self):
        if hasattr(mouse_hook, "Quartz") and isinstance(
                mouse_hook.Quartz, MagicMock):
            del mouse_hook.Quartz

    def _bare_hook(self):
        hook = mouse_hook.MouseHook()
        hook._running = True
        hook._tap = MagicMock(name="tap")
        hook.invert_vscroll = True
        hook.invert_hscroll = True
        hook.block(mouse_hook.MouseEvent.XBUTTON1_DOWN)
        hook.block(mouse_hook.MouseEvent.HSCROLL_RIGHT)
        return hook

    def test_scroll_passes_through_when_no_logitech_connected(self):
        hook = self._bare_hook()
        cg_event = MagicMock(name="cg_event")
        self.mock_quartz.CGEventGetIntegerValueField.return_value = 0

        result = hook._event_tap_callback(
            None, self._kCGEventScrollWheel, cg_event, None)

        self.assertIs(result, cg_event)
        self.assertTrue(hook._dispatch_queue.empty())

    def test_xbutton_passes_through_when_no_logitech_connected(self):
        hook = self._bare_hook()
        cg_event = MagicMock(name="cg_event")
        self.mock_quartz.CGEventGetIntegerValueField.return_value = 0

        result = hook._event_tap_callback(
            None, self._kCGEventOtherMouseDown, cg_event, None)

        self.assertIs(result, cg_event)
        self.assertTrue(hook._dispatch_queue.empty())


@unittest.skipUnless(sys.platform == "darwin", "macOS-only tests")
class MacOSTapReturnBoxTests(unittest.TestCase):
    """PyObjC never releases the event-tap callback's return value, so the
    tap entry returns one shared box instead of each event (leak fix)."""

    def test_entry_returns_shared_box_wrapping_the_event(self):
        hook = mouse_hook.MouseHook()
        first, second = object(), object()

        with patch.object(hook, "_event_tap_callback", side_effect=[first, second]):
            box1 = hook._tap_callback_entry(None, 22, first, None)
            self.assertIs(box1.__pyobjc_object__, first)
            box2 = hook._tap_callback_entry(None, 22, second, None)

        self.assertIs(box1, box2)
        self.assertIs(box2.__pyobjc_object__, second)

    def test_entry_returns_none_for_suppressed_event(self):
        hook = mouse_hook.MouseHook()

        with patch.object(hook, "_event_tap_callback", return_value=None):
            self.assertIsNone(hook._tap_callback_entry(None, 25, object(), None))

    def test_pyobjc_unwraps_the_box_into_the_event(self):
        try:
            import Quartz
        except ImportError:
            self.skipTest("PyObjC Quartz not available")
        event = Quartz.CGEventCreateScrollWheelEvent(
            None, Quartz.kCGScrollEventUnitLine, 1, 1)
        box = mouse_hook._TapReturnBox()
        box.__pyobjc_object__ = event

        self.assertEqual(Quartz.CGEventGetType(box), Quartz.kCGEventScrollWheel)


@unittest.skipUnless(sys.platform == "darwin", "macOS-only tests")
class MacOSWakeReconnectOnInputTests(unittest.TestCase):
    """When disconnected, passing-through mouse events nudge the HID reconnect
    backoff loop so a newly woken mouse reconnects immediately."""

    def setUp(self):
        self._orig_quartz = getattr(mouse_hook, "Quartz", None)
        self.mock_quartz = MagicMock(name="Quartz")
        self.mock_quartz.kCGEventMouseMoved = 5
        self.mock_quartz.kCGEventSourceUserData = 42
        self.mock_quartz.CGEventGetIntegerValueField.return_value = 0
        mouse_hook.Quartz = self.mock_quartz

    def tearDown(self):
        if self._orig_quartz is not None:
            mouse_hook.Quartz = self._orig_quartz
        elif hasattr(mouse_hook, "Quartz") and isinstance(
                mouse_hook.Quartz, MagicMock):
            del mouse_hook.Quartz

    def test_disconnected_event_nudges_hid_wake_connect_and_passes_through(self):
        hook = mouse_hook.MouseHook()
        hook._running = True
        hook._connected_device = None
        hook._hid_gesture = MagicMock(name="hid_gesture")
        cg_event = MagicMock(name="cg_event")

        result = hook._event_tap_callback(
            None, self.mock_quartz.kCGEventMouseMoved, cg_event, None)

        self.assertIs(result, cg_event)
        hook._hid_gesture.wake_connect.assert_called_once_with()


class LinuxShiftWheelHScrollTests(unittest.TestCase):
    """Verify Linux REL_WHEEL is translated to REL_HWHEEL when Shift is held."""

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

    def _install_hook(self, module, *, keyboards, mouse_hi_res=False):
        ecodes = module._ecodes
        rel_caps = [ecodes.REL_X, ecodes.REL_Y, ecodes.REL_WHEEL, ecodes.REL_HWHEEL]
        if mouse_hi_res:
            rel_caps.extend([ecodes.REL_WHEEL_HI_RES, ecodes.REL_HWHEEL_HI_RES])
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

    def test_keyboard_devices_with_shift_are_opened(self):
        module = self._reload_for_linux()
        ecodes = module._ecodes
        keyboard = self._make_keyboard()
        non_keyboard = _FakeEvdevDevice(
            name="Random Sensor",
            path="/dev/input/event9",
            vendor=0x0000,
            capabilities={ecodes.EV_KEY: [ecodes.BTN_LEFT]},
        )
        hook, _ = self._install_hook(module, keyboards=[keyboard])
        # Add the non-keyboard candidate alongside the keyboard.
        fake_paths = {
            "/dev/input/event5": keyboard,
            "/dev/input/event9": non_keyboard,
            "/dev/input/event1": hook._evdev_device,
        }
        with (
            patch.object(
                module, "_evdev_mod",
                SimpleNamespace(list_devices=lambda: list(fake_paths)),
            ),
            patch.object(
                module, "_InputDevice", side_effect=lambda p: fake_paths[p],
            ),
        ):
            hook._ensure_keyboard_devices()

        self.assertIn(keyboard, hook._keyboard_devices)
        self.assertNotIn(non_keyboard, hook._keyboard_devices)
        self.assertTrue(non_keyboard.close.called)

    def test_shift_held_reflects_active_keys(self):
        module = self._reload_for_linux()
        ecodes = module._ecodes
        keyboard = self._make_keyboard(active_keys=[ecodes.KEY_LEFTSHIFT])
        hook, _ = self._install_hook(module, keyboards=[keyboard])
        hook._ensure_keyboard_devices()

        self.assertTrue(hook._shift_held())

        keyboard.set_active_keys([])
        self.assertFalse(hook._shift_held())

        keyboard.set_active_keys([ecodes.KEY_RIGHTSHIFT])
        self.assertTrue(hook._shift_held())

    def test_rel_wheel_with_shift_translates_to_hwheel(self):
        module = self._reload_for_linux()
        ecodes = module._ecodes
        keyboard = self._make_keyboard(active_keys=[ecodes.KEY_LEFTSHIFT])
        hook, _ = self._install_hook(module, keyboards=[keyboard])
        hook._ensure_keyboard_devices()

        event = self._make_rel_event(ecodes.REL_WHEEL, 1)
        hook._handle_rel(event)

        hook._uinput.write.assert_called_once_with(
            ecodes.EV_REL, ecodes.REL_HWHEEL, 1
        )
        hook._uinput.write_event.assert_not_called()

    def test_shift_wheel_translation_can_be_turned_off(self):
        module = self._reload_for_linux()
        ecodes = module._ecodes
        keyboard = self._make_keyboard(active_keys=[ecodes.KEY_LEFTSHIFT])
        hook, _ = self._install_hook(module, keyboards=[keyboard])
        hook._ensure_keyboard_devices()
        hook.shift_wheel_hscroll = False

        event = self._make_rel_event(ecodes.REL_WHEEL, 1)
        hook._handle_rel(event)

        hook._uinput.write_event.assert_called_once_with(event)
        hook._uinput.write.assert_not_called()

    def test_side_wheel_speed(self):
        """#130: horizontal scrolling can be made faster or slower."""
        module = self._reload_for_linux()
        ecodes = module._ecodes
        hook, _ = self._install_hook(module, keyboards=[])
        hook.hscroll_speed = 0.5
        for code, value in ((ecodes.REL_HWHEEL, 1), (ecodes.REL_HWHEEL_HI_RES, 120)) * 2:
            hook._handle_rel(self._make_rel_event(code, value))

        # Half speed: every other step, while the fine deltas halve.
        self.assertEqual([c.args[1:] for c in hook._uinput.write.call_args_list], [
            (ecodes.REL_HWHEEL_HI_RES, 60),
            (ecodes.REL_HWHEEL, 1),
            (ecodes.REL_HWHEEL_HI_RES, 60),
        ])
        hook._uinput.write_event.assert_not_called()

    def test_rel_wheel_without_shift_passes_through(self):
        module = self._reload_for_linux()
        ecodes = module._ecodes
        keyboard = self._make_keyboard(active_keys=[])
        hook, _ = self._install_hook(module, keyboards=[keyboard])
        hook._ensure_keyboard_devices()

        event = self._make_rel_event(ecodes.REL_WHEEL, 1)
        hook._handle_rel(event)

        hook._uinput.write_event.assert_called_once_with(event)
        hook._uinput.write.assert_not_called()

    def test_invert_hscroll_flips_translated_direction(self):
        module = self._reload_for_linux()
        ecodes = module._ecodes
        keyboard = self._make_keyboard(active_keys=[ecodes.KEY_LEFTSHIFT])
        hook, _ = self._install_hook(module, keyboards=[keyboard])
        hook.invert_hscroll = True
        hook._ensure_keyboard_devices()

        event = self._make_rel_event(ecodes.REL_WHEEL, 2)
        hook._handle_rel(event)

        hook._uinput.write.assert_called_once_with(
            ecodes.EV_REL, ecodes.REL_HWHEEL, -2
        )

    def test_rel_wheel_hi_res_with_shift_is_suppressed(self):
        module = self._reload_for_linux()
        ecodes = module._ecodes
        keyboard = self._make_keyboard(active_keys=[ecodes.KEY_LEFTSHIFT])
        hook, _ = self._install_hook(module, keyboards=[keyboard], mouse_hi_res=True)
        hook._ensure_keyboard_devices()

        event = self._make_rel_event(ecodes.REL_WHEEL_HI_RES, 60)
        hook._handle_rel(event)

        hook._uinput.write.assert_not_called()
        hook._uinput.write_event.assert_not_called()

    def test_filtered_uinput_events_always_adds_rel_hwheel(self):
        module = self._reload_for_linux()
        ecodes = module._ecodes
        hook = module.MouseHook()
        dev_no_tilt = _FakeEvdevDevice(
            name="Basic Mouse",
            path="/dev/input/event2",
            vendor=module._LOGI_VENDOR,
            capabilities={
                ecodes.EV_REL: [ecodes.REL_X, ecodes.REL_Y, ecodes.REL_WHEEL],
                ecodes.EV_KEY: [ecodes.BTN_LEFT, ecodes.BTN_RIGHT, ecodes.BTN_MIDDLE],
            },
        )

        events = hook._filtered_uinput_events(dev_no_tilt)

        self.assertIn(ecodes.REL_HWHEEL, events[ecodes.EV_REL])


@unittest.skipUnless(sys.platform == "darwin", "macOS-only tests")
class MacOSShiftWheelHScrollTests(unittest.TestCase):
    """Verify Shift+wheel translates into a horizontal scroll event."""

    _kCGScrollWheelEventIsContinuous = 88
    _kCGEventScrollWheel = 22
    _kCGEventFlagMaskShift = 0x00020000
    _kCGScrollEventUnitLine = 0
    _kCGScrollEventUnitPixel = 1
    _AXIS1_DELTA = "kCGScrollWheelEventDeltaAxis1"
    _AXIS1_FIXED = "kCGScrollWheelEventFixedPtDeltaAxis1"
    _AXIS1_POINT = "kCGScrollWheelEventPointDeltaAxis1"
    _AXIS2_DELTA = "kCGScrollWheelEventDeltaAxis2"
    _AXIS2_FIXED = "kCGScrollWheelEventFixedPtDeltaAxis2"
    _AXIS2_POINT = "kCGScrollWheelEventPointDeltaAxis2"

    def setUp(self):
        self.mock_quartz = MagicMock(name="Quartz")
        self.mock_quartz.kCGEventScrollWheel = self._kCGEventScrollWheel
        self.mock_quartz.kCGEventFlagMaskShift = self._kCGEventFlagMaskShift
        self.mock_quartz.kCGScrollEventUnitLine = self._kCGScrollEventUnitLine
        self.mock_quartz.kCGScrollEventUnitPixel = self._kCGScrollEventUnitPixel
        for axis_attr in (
            self._AXIS1_DELTA, self._AXIS1_FIXED, self._AXIS1_POINT,
            self._AXIS2_DELTA, self._AXIS2_FIXED, self._AXIS2_POINT,
        ):
            setattr(self.mock_quartz, axis_attr, axis_attr)
        mouse_hook.Quartz = self.mock_quartz

    def tearDown(self):
        if hasattr(mouse_hook, "Quartz") and isinstance(
                mouse_hook.Quartz, MagicMock):
            del mouse_hook.Quartz

    def _make_hook(self, *, block_hscroll=True):
        hook = mouse_hook.MouseHook()
        hook._running = True
        hook._tap = MagicMock(name="tap")
        hook._connected_device = SimpleNamespace(
            key="mx_master_3s",
            thumb_button_via_hid=False,
            gesture_via_sense_panel=False,
        )
        if block_hscroll:
            hook.block(mouse_hook.MouseEvent.HSCROLL_LEFT)
            hook.block(mouse_hook.MouseEvent.HSCROLL_RIGHT)
        return hook

    def _field_getter(self, *, shift=False, h_fixed=0, v_line=0, v_fixed=0,
                      v_point=0, is_continuous=0, source_user_data=0):
        def _get(event, field):
            if field == self._kCGScrollWheelEventIsContinuous:
                return is_continuous
            if field == self.mock_quartz.kCGEventSourceUserData:
                return source_user_data
            if field == self.mock_quartz.kCGScrollWheelEventFixedPtDeltaAxis2:
                return h_fixed
            if field == self._AXIS1_DELTA:
                return v_line
            if field == self._AXIS1_FIXED:
                return v_fixed
            if field == self._AXIS1_POINT:
                return v_point
            return 0
        return _get

    def test_shift_wheel_up_translates_to_horizontal_scroll(self):
        """Shift held + vertical wheel scroll posts a horizontal-scroll event."""
        hook = self._make_hook()
        cg_event = MagicMock(name="cg_event")
        self.mock_quartz.CGEventGetIntegerValueField.side_effect = \
            self._field_getter(v_line=1, v_fixed=65536, v_point=10)
        self.mock_quartz.CGEventGetFlags.return_value = (
            self._kCGEventFlagMaskShift)
        new_event = MagicMock(name="translated_event")
        self.mock_quartz.CGEventCreateScrollWheelEvent.return_value = new_event

        result = hook._event_tap_callback(
            None, self._kCGEventScrollWheel, cg_event, None)

        self.assertIsNone(result, "original vertical scroll must be blocked")
        self.mock_quartz.CGEventCreateScrollWheelEvent.assert_called_once()
        create_args = self.mock_quartz.CGEventCreateScrollWheelEvent.call_args
        # (source, unit, wheelCount, delta1, delta2)
        self.assertEqual(create_args.args[2], 2,
                         "must create a two-axis scroll event")
        self.assertEqual(create_args.args[3], 0,
                         "vertical delta on translated event must be 0")
        self.assertNotEqual(create_args.args[4], 0,
                            "horizontal delta on translated event must be set")
        self.mock_quartz.CGEventPost.assert_called_once()

    def test_shift_wheel_translation_can_be_turned_off(self):
        hook = self._make_hook()
        hook.shift_wheel_hscroll = False
        cg_event = MagicMock(name="cg_event")
        self.mock_quartz.CGEventGetIntegerValueField.side_effect = \
            self._field_getter(v_line=1, v_fixed=65536, v_point=10)
        self.mock_quartz.CGEventGetFlags.return_value = (
            self._kCGEventFlagMaskShift)

        result = hook._event_tap_callback(
            None, self._kCGEventScrollWheel, cg_event, None)

        self.assertIs(result, cg_event)
        self.mock_quartz.CGEventPost.assert_not_called()

    def test_shift_wheel_strips_shift_modifier_from_translated_event(self):
        """Translated event must clear Shift so apps don't double-translate."""
        hook = self._make_hook()
        cg_event = MagicMock(name="cg_event")
        self.mock_quartz.CGEventGetIntegerValueField.side_effect = \
            self._field_getter(v_line=1, v_fixed=65536, v_point=10)
        self.mock_quartz.CGEventGetFlags.return_value = (
            self._kCGEventFlagMaskShift | 0x00010000)  # Shift + something else
        new_event = MagicMock(name="translated_event")
        self.mock_quartz.CGEventCreateScrollWheelEvent.return_value = new_event

        hook._event_tap_callback(
            None, self._kCGEventScrollWheel, cg_event, None)

        # Find the CGEventSetFlags call on the translated event
        set_flags_calls = [
            c for c in self.mock_quartz.CGEventSetFlags.call_args_list
            if c.args[0] is new_event
        ]
        self.assertEqual(len(set_flags_calls), 1)
        applied_flags = set_flags_calls[0].args[1]
        self.assertEqual(applied_flags & self._kCGEventFlagMaskShift, 0,
                         "Shift mask must be stripped from translated event")
        self.assertEqual(applied_flags & 0x00010000, 0x00010000,
                         "other modifier flags must be preserved")

    def test_translated_event_passes_through_tap_on_reentry(self):
        """The marker on the translated event makes the tap pass it through."""
        hook = self._make_hook()
        cg_event = MagicMock(name="re_entered_event")
        # Source user data set to the shift-wheel marker
        marker = mouse_hook._SHIFT_WHEEL_HSCROLL_MARKER
        self.mock_quartz.CGEventGetIntegerValueField.side_effect = \
            self._field_getter(source_user_data=marker)

        result = hook._event_tap_callback(
            None, self._kCGEventScrollWheel, cg_event, None)

        self.assertIs(result, cg_event)
        # No new event should be created for a re-entered marker event
        self.mock_quartz.CGEventCreateScrollWheelEvent.assert_not_called()

    def test_no_shift_means_no_translation(self):
        """A plain vertical scroll without Shift must not be translated."""
        hook = self._make_hook()
        cg_event = MagicMock(name="cg_event")
        self.mock_quartz.CGEventGetIntegerValueField.side_effect = \
            self._field_getter(v_line=1, v_fixed=65536, v_point=10)
        self.mock_quartz.CGEventGetFlags.return_value = 0  # no modifiers

        result = hook._event_tap_callback(
            None, self._kCGEventScrollWheel, cg_event, None)

        self.assertIs(result, cg_event, "event must pass through unchanged")
        self.mock_quartz.CGEventCreateScrollWheelEvent.assert_not_called()

    def test_shift_with_zero_vertical_delta_is_noop(self):
        """Shift held but no vertical delta (e.g. axis-2 only) does not translate."""
        hook = self._make_hook()
        cg_event = MagicMock(name="cg_event")
        # h_fixed != 0 means the existing hscroll path takes over, not our shift path.
        self.mock_quartz.CGEventGetIntegerValueField.side_effect = \
            self._field_getter(h_fixed=3 * 65536)
        self.mock_quartz.CGEventGetFlags.return_value = (
            self._kCGEventFlagMaskShift)

        hook._event_tap_callback(
            None, self._kCGEventScrollWheel, cg_event, None)

        # Existing hscroll path: blocked + dispatched, but NOT translated.
        self.mock_quartz.CGEventCreateScrollWheelEvent.assert_not_called()

    def test_invert_hscroll_flips_translated_direction(self):
        """`invert_hscroll` must flip the sign of the translated horizontal delta."""
        hook = self._make_hook()
        hook.invert_hscroll = True
        cg_event = MagicMock(name="cg_event")
        self.mock_quartz.CGEventGetIntegerValueField.side_effect = \
            self._field_getter(v_line=1, v_fixed=65536, v_point=10)
        self.mock_quartz.CGEventGetFlags.return_value = (
            self._kCGEventFlagMaskShift)
        new_event = MagicMock(name="translated_event")
        self.mock_quartz.CGEventCreateScrollWheelEvent.return_value = new_event

        result = hook._event_tap_callback(
            None, self._kCGEventScrollWheel, cg_event, None)

        self.assertIsNone(result)
        create_args = self.mock_quartz.CGEventCreateScrollWheelEvent.call_args
        # delta2 passed to CGEventCreateScrollWheelEvent should be negated (-1 line)
        self.assertEqual(create_args.args[4], -1)
        # And the explicit axis-2 set calls should also use negated values.
        axis2_fixed_calls = [
            c for c in self.mock_quartz.CGEventSetIntegerValueField.call_args_list
            if c.args[0] is new_event
            and c.args[1] == self._AXIS2_FIXED
        ]
        self.assertEqual(len(axis2_fixed_calls), 1)
        self.assertEqual(axis2_fixed_calls[0].args[2], -65536)

    def test_invert_hscroll_off_preserves_translated_direction(self):
        """Default (invert_hscroll=False) keeps the original sign on translation."""
        hook = self._make_hook()
        hook.invert_hscroll = False
        cg_event = MagicMock(name="cg_event")
        self.mock_quartz.CGEventGetIntegerValueField.side_effect = \
            self._field_getter(v_line=1, v_fixed=65536, v_point=10)
        self.mock_quartz.CGEventGetFlags.return_value = (
            self._kCGEventFlagMaskShift)
        new_event = MagicMock(name="translated_event")
        self.mock_quartz.CGEventCreateScrollWheelEvent.return_value = new_event

        hook._event_tap_callback(
            None, self._kCGEventScrollWheel, cg_event, None)

        create_args = self.mock_quartz.CGEventCreateScrollWheelEvent.call_args
        self.assertEqual(create_args.args[4], 1)


class GestureEventFamilyTests(unittest.TestCase):
    def test_gesture_button_event_constants_exist(self):
        # The Gesture button (thumb) uses the gesture_* family on every device.
        self.assertEqual(mouse_hook.MouseEvent.GESTURE_CLICK, "gesture_click")
        self.assertEqual(mouse_hook.MouseEvent.GESTURE_BUTTON_DOWN, "gesture_button_down")
        self.assertEqual(mouse_hook.MouseEvent.GESTURE_BUTTON_UP, "gesture_button_up")

    def test_sense_panel_event_constants_exist(self):
        # The MX Master 4 Sense Panel ("Actions Ring") uses the sense_* family.
        self.assertEqual(mouse_hook.MouseEvent.SENSE_CLICK, "sense_click")
        self.assertEqual(mouse_hook.MouseEvent.SENSE_BUTTON_DOWN, "sense_button_down")
        self.assertEqual(mouse_hook.MouseEvent.SENSE_BUTTON_UP, "sense_button_up")
        self.assertEqual(mouse_hook.MouseEvent.SENSE_SWIPE_LEFT, "sense_swipe_left")


if __name__ == "__main__":
    unittest.main()
