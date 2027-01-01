"""Connected state for non-HID++ (plain HID) mice.

Covers the wiring added on top of core/device_profiles.py + core/device_presence.py:
the mouse hook accepts a profiled plain-HID device as the connected device,
the engine reports it connected without touching HID++-only paths, and the UI
reflects name/layout/buttons while keeping HID++-only surfaces hidden.
"""

import copy
import sys
import threading
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

from core.config import DEFAULT_CONFIG
from core.device_presence import HidDeviceRef
from core.device_profiles import (
    GENERIC_MOUSE_PROFILE,
    TECKNET_MS029_PROFILE,
    profile_to_device_info,
)
from core.mouse_hook_base import BaseMouseHook
from core.logi_devices import get_buttons_for_layout

try:
    from PySide6.QtCore import QCoreApplication
    from ui.backend import Backend
except ModuleNotFoundError:
    Backend = None
    QCoreApplication = None


def _ensure_qapp():
    app = QCoreApplication.instance()
    if app is None:
        return QCoreApplication(sys.argv)
    return app


def _tecknet_ref():
    return HidDeviceRef(
        vendor_id=0x25A7,
        product_id=0xFAA0,
        product_string="Tecknet TK-MS029",
        transport="USB",
        path=b"usb-1",
        usage_page=0x01,
        usage=0x02,
    )


class HookPresenceTests(unittest.TestCase):
    def _hook_with_tecknet_present(self):
        hook = BaseMouseHook()
        events = []
        hook.set_connection_change_callback(events.append)
        hook._on_profile_device_present(TECKNET_MS029_PROFILE, _tecknet_ref())
        return hook, events

    def test_profile_device_becomes_the_connected_device(self):
        hook, events = self._hook_with_tecknet_present()

        self.assertEqual(events, [True])
        self.assertIsNotNone(hook.connected_device)
        self.assertEqual(hook.connected_device.key, "tecknet_ms029")
        self.assertEqual(hook.connected_device.display_name, "Tecknet MS029 Mouse")
        self.assertEqual(
            hook.connected_device.supported_buttons,
            ("middle", "xbutton1", "xbutton2", "hscroll_left", "hscroll_right"),
        )

    def test_profile_device_makes_the_hook_intercept_events(self):
        # Interception is what actually enables remapping for these mice.
        hook, _ = self._hook_with_tecknet_present()

        self.assertTrue(hook._should_intercept_events())

    def test_runtime_state_reports_input_ready_but_not_hid_ready(self):
        hook, _ = self._hook_with_tecknet_present()

        state = hook.hid_runtime_state

        self.assertTrue(state.input_ready)
        self.assertFalse(state.hid_ready)
        self.assertIs(state.connected_device, hook.connected_device)

    def test_hidpp_device_takes_precedence_over_profile_device(self):
        hook, events = self._hook_with_tecknet_present()
        hid_device = SimpleNamespace(name="MX Master 3S")
        hook._hid_gesture = SimpleNamespace(connected_device=hid_device)

        hook._on_hid_connect()

        self.assertIs(hook.connected_device, hid_device)
        self.assertEqual(events, [True, True])

    def test_hidpp_disconnect_falls_back_to_still_attached_profile_device(self):
        hook, events = self._hook_with_tecknet_present()
        hook._hid_gesture = SimpleNamespace(
            connected_device=SimpleNamespace(name="MX Master 3S")
        )
        hook._on_hid_connect()

        hook._hid_gesture = SimpleNamespace(connected_device=None)
        hook._on_hid_disconnect()

        # Still attached: a plain HID mouse keeps the app connected and the
        # UI is notified so it swaps back to the Tecknet layout.
        self.assertTrue(hook.device_connected)
        self.assertEqual(hook.connected_device.key, "tecknet_ms029")
        self.assertEqual(events, [True, True, True])

    def test_handover_rewires_engine_hooks_and_notifies_ui_both_ways(self):
        from core.engine import Engine
        from core.logi_devices import ConnectedDeviceInfo

        hook = BaseMouseHook()
        hook._hid_gesture = SimpleNamespace(connected_device=None)
        logi_device = ConnectedDeviceInfo(
            key="mx_master_3s",
            display_name="MX Master 3S",
            product_id=0x4082,
            product_name="MX Master 3S",
            transport="Bluetooth",
            source="hid",
            ui_layout="mx_master",
            image_asset="mx.png",
            supported_buttons=("middle", "xbutton1", "xbutton2", "gesture"),
            gesture_cids=(0xC3,),
        )

        class EngineHarness:
            def __init__(self):
                self.hook = hook
                self._lock = threading.RLock()
                self._last_connection_state = False
                self._last_hid_features_ready = False
                self._battery_poll_stop = threading.Event()
                self._battery_poll_thread = None
                self._connection_change_cb = None
                self.setup_devices = []
                self.wheel_invert_calls = 0
                self.ui_events = []

            @property
            def hid_features_ready(self):
                return hook.hid_runtime_state.hid_ready

            @property
            def connected_device(self):
                return hook.hid_runtime_state.connected_device

            def _reset_bindings(self):
                pass

            def _setup_hooks(self, defer_wheel_invert=False):
                self.setup_devices.append(
                    self.connected_device.key if self.connected_device else None
                )

            def _schedule_wheel_invert_apply(self, force=False):
                self.wheel_invert_calls += 1

            def _battery_poll_loop(self, stop_event):
                pass

            def _request_saved_settings_replay(self):
                pass

            def _on_connection_change(self, connected):
                Engine._on_connection_change(self, connected)

        harness = EngineHarness()
        hook.set_connection_change_callback(harness._on_connection_change)
        harness._connection_change_cb = (
            lambda connected: harness.ui_events.append(
                (connected, harness.connected_device.key if harness.connected_device else None)
            )
        )

        hook._on_profile_device_present(TECKNET_MS029_PROFILE, _tecknet_ref())
        self.assertEqual(harness.setup_devices, ["tecknet_ms029"])
        self.assertEqual(harness.ui_events, [(True, "tecknet_ms029")])

        harness.setup_devices.clear()
        harness.ui_events.clear()
        hook._hid_gesture.connected_device = logi_device
        hook._on_hid_connect()
        self.assertEqual(harness.setup_devices, ["mx_master_3s"])
        self.assertEqual(harness.ui_events, [(True, "mx_master_3s")])

        harness.setup_devices.clear()
        harness.ui_events.clear()
        hook._hid_gesture.connected_device = None
        hook._on_hid_disconnect()
        self.assertEqual(harness.setup_devices, ["tecknet_ms029"])
        self.assertEqual(harness.ui_events, [(True, "tecknet_ms029")])

    def test_profile_device_gone_disconnects_when_no_hidpp_device(self):
        hook, events = self._hook_with_tecknet_present()

        hook._on_profile_device_gone(TECKNET_MS029_PROFILE, _tecknet_ref())

        self.assertEqual(events, [True, False])
        self.assertIsNone(hook.connected_device)
        self.assertFalse(hook._should_intercept_events())

    def test_profile_device_gone_keeps_hidpp_device_connected(self):
        hook, _ = self._hook_with_tecknet_present()
        hid_device = SimpleNamespace(name="MX Master 3S")
        hook._hid_gesture = SimpleNamespace(connected_device=hid_device)
        hook._on_hid_connect()

        hook._on_profile_device_gone(TECKNET_MS029_PROFILE, _tecknet_ref())

        self.assertTrue(hook.device_connected)
        self.assertIs(hook.connected_device, hid_device)

    def test_hid_gesture_available_is_false_for_plain_hid_device(self):
        # HID++ gesture handling must not be assumed just because a device is
        # connected: a plain HID mouse has no HID++ divert.
        hook, _ = self._hook_with_tecknet_present()
        hook._hid_gesture = SimpleNamespace(connected_device=None)

        self.assertFalse(hook._hid_gesture_available())

    def test_hid_gesture_available_is_true_for_hidpp_device(self):
        hook = BaseMouseHook()
        hook._hid_gesture = SimpleNamespace(connected_device=SimpleNamespace())
        hook._on_hid_connect()

        self.assertTrue(hook._hid_gesture_available())

    def test_hidpp_liveness_watchdog_ignores_plain_hid_device(self):
        # Nothing HID++ to probe: a plain HID mouse must not trigger the
        # HID++ watchdog's "prove yourself" ping.
        hook, _ = self._hook_with_tecknet_present()
        listener = Mock()
        listener.connected_device = None
        listener.seconds_since_last_report.return_value = 600.0
        hook._hid_gesture = listener
        hook._note_os_mouse_activity(1000.0)

        self.assertFalse(hook._check_hid_liveness(now=1000.0))
        listener.request_liveness_ping.assert_not_called()

    def test_generic_profile_device_also_connects(self):
        hook = BaseMouseHook()
        events = []
        hook.set_connection_change_callback(events.append)

        hook._on_profile_device_present(GENERIC_MOUSE_PROFILE, _tecknet_ref())

        self.assertEqual(events, [True])
        self.assertEqual(
            hook.connected_device.supported_buttons,
            ("middle", "xbutton1", "xbutton2"),
        )

    def test_dump_device_info_describes_the_plain_hid_device(self):
        # The "Copy device info" button reported "No device connected" for a
        # connected plain HID mouse: the report was only built by the HID++
        # listener, which never sees these devices.
        hook, _ = self._hook_with_tecknet_present()

        dump = hook.dump_device_info()

        self.assertIsNotNone(dump)
        self.assertEqual(dump["device_key"], "tecknet_ms029")
        self.assertEqual(dump["display_name"], "Tecknet MS029 Mouse")
        self.assertEqual(dump["product_id"], "0xFAA0")
        self.assertEqual(dump["product_name"], "Tecknet TK-MS029")
        self.assertEqual(dump["ui_layout"], "tecknet_ms029")
        self.assertIn("hscroll_left", dump["supported_buttons"])
        self.assertIn("capability_inventory", dump)

    def test_dump_device_info_is_none_without_a_device(self):
        hook = BaseMouseHook()

        self.assertIsNone(hook.dump_device_info())

    def test_dump_device_info_prefers_the_hidpp_listener_report(self):
        hook, _ = self._hook_with_tecknet_present()
        listener = SimpleNamespace(
            dump_device_info=lambda: {"device_key": "mx_master_3s"},
        )
        hook._hid_gesture = listener

        self.assertEqual(hook.dump_device_info(), {"device_key": "mx_master_3s"})

    def test_dump_device_info_falls_back_when_listener_has_no_device(self):
        # HID++ listener running but idle (its dump returns None) while a plain
        # HID mouse is attached: the report must still describe that mouse.
        hook, _ = self._hook_with_tecknet_present()
        hook._hid_gesture = SimpleNamespace(dump_device_info=lambda: None)

        dump = hook.dump_device_info()

        self.assertIsNotNone(dump)
        self.assertEqual(dump["device_key"], "tecknet_ms029")

    def test_dump_device_info_clears_after_the_plain_hid_device_leaves(self):
        hook, _ = self._hook_with_tecknet_present()
        hook._on_profile_device_gone(TECKNET_MS029_PROFILE, _tecknet_ref())

        self.assertIsNone(hook.dump_device_info())


class _FakeMouseHook:
    """Minimal hook double for engine-level connected-state tests."""

    def __init__(self):
        self.invert_vscroll = False
        self.invert_hscroll = False
        self.shift_wheel_hscroll = True
        self.debug_mode = False
        self.connected_device = None
        self.device_connected = False
        self._hid_gesture = None
        self.wheel_native_invert_active = False

    def set_debug_callback(self, cb):
        pass

    def set_gesture_callback(self, cb):
        pass

    def set_status_callback(self, cb):
        pass

    def set_connection_change_callback(self, cb):
        self._connection_change_callback = cb

    def set_battery_notify_callback(self, cb):
        pass

    def configure_gestures(self, **kwargs):
        pass

    def configure_button_gestures(self, **kwargs):
        pass

    def block(self, event_type):
        pass

    def register(self, event_type, callback):
        pass

    def reset_bindings(self):
        pass

    def start(self):
        pass

    def stop(self):
        pass


class _FakeAppDetector:
    def __init__(self, callback):
        self.callback = callback

    def start(self):
        pass

    def stop(self):
        pass


class EnginePlainHidDeviceTests(unittest.TestCase):
    def _make_engine(self):
        from core.engine import Engine

        cfg = copy.deepcopy(DEFAULT_CONFIG)
        with (
            patch("core.engine.MouseHook", _FakeMouseHook),
            patch("core.engine.AppDetector", _FakeAppDetector),
            patch("core.engine.load_config", return_value=cfg),
            patch("core.engine.save_config"),
        ):
            return Engine()

    def _connect_plain_hid(self, engine):
        device = profile_to_device_info(
            TECKNET_MS029_PROFILE,
            vendor_id=0x25A7,
            product_id=0xFAA0,
            product_name="Tecknet TK-MS029",
        )
        engine.hook.connected_device = device
        engine.hook.device_connected = True
        engine.hook._hid_gesture = SimpleNamespace(connected_device=None)
        engine._on_connection_change(True)
        return device

    def test_connection_callback_reports_plain_hid_device_connected(self):
        engine = self._make_engine()
        seen = []
        engine.set_connection_change_callback(seen.append)

        self._connect_plain_hid(engine)

        # Registration replays the current state, then the connect edge.
        self.assertEqual(seen, [False, True])
        self.assertEqual(seen[-1], True)
        self.assertTrue(engine.device_connected)
        self.assertFalse(engine.hid_features_ready)
        self.assertEqual(engine.connected_device.key, "tecknet_ms029")

    def test_set_dpi_stores_setting_without_waiting_on_hidpp(self):
        engine = self._make_engine()
        self._connect_plain_hid(engine)
        hg = Mock()
        hg.connected_device = None
        hg.set_dpi.return_value = True
        engine.hook._hid_gesture = hg

        with patch("core.engine.save_config"):
            result = engine.set_dpi(1600)

        self.assertFalse(result)
        self.assertEqual(engine.cfg["settings"]["dpi"], 1600)
        # No HID++ write is attempted for a device without software DPI.
        hg.set_dpi.assert_not_called()

    def test_set_dpi_noop_when_hid_features_not_ready_even_with_listener(self):
        # A listener instance may exist before any HID++ mouse connects.
        engine = self._make_engine()
        hg = Mock()
        hg.connected_device = None
        hg.set_dpi.return_value = True
        engine.hook._hid_gesture = hg
        self.assertFalse(engine.hid_features_ready)

        with patch("core.engine.save_config"):
            result = engine.set_dpi(2400)

        self.assertFalse(result)
        hg.set_dpi.assert_not_called()

    def test_set_dpi_returns_false_when_no_hid_listener_exists(self):
        engine = self._make_engine()
        self._connect_plain_hid(engine)
        engine.hook._hid_gesture = None

        with patch("core.engine.save_config"):
            result = engine.set_dpi(800)

        self.assertFalse(result)
        self.assertEqual(engine.cfg["settings"]["dpi"], 800)

    def test_set_dpi_still_calls_listener_when_hidpp_is_ready(self):
        engine = self._make_engine()
        device = profile_to_device_info(TECKNET_MS029_PROFILE, product_id=0xFAA0)
        self._connect_plain_hid(engine)
        engine.hook.connected_device = device
        hg = Mock()
        hg.connected_device = device
        hg.set_dpi.return_value = True
        engine.hook._hid_gesture = hg

        with patch("core.engine.save_config"):
            result = engine.set_dpi(2000)

        self.assertTrue(result)
        hg.set_dpi.assert_called_once_with(2000)

    def test_no_wheel_native_invert_write_for_plain_hid_device(self):
        engine = self._make_engine()
        hg = Mock()
        hg.connected_device = None
        engine.hook._hid_gesture = hg
        self._connect_plain_hid(engine)

        hg.request_wheel_native_invert.assert_not_called()


@unittest.skipIf(Backend is None, "PySide6 not installed in test environment")
class BackendPlainHidDeviceTests(unittest.TestCase):
    def setUp(self):
        _ensure_qapp()

    def _make_backend(self, device):
        class _FakeEngine:
            def __init__(self):
                self.cfg = copy.deepcopy(DEFAULT_CONFIG)
                self.device_connected = True
                self.connected_device = device
                self.hid_features_ready = False
                self.smart_shift_supported = False
                self.dpi_calls = []

            def set_profile_change_callback(self, cb):
                pass

            def set_dpi_read_callback(self, cb):
                pass

            def set_connection_change_callback(self, cb):
                self.connection_callback = cb

            def set_battery_callback(self, cb):
                pass

            def set_debug_callback(self, cb):
                pass

            def set_gesture_event_callback(self, cb):
                pass

            def set_status_callback(self, cb):
                pass

            def set_debug_enabled(self, enabled):
                pass

            def start(self):
                pass

            def stop(self):
                pass

            def set_dpi(self, value):
                self.dpi_calls.append(value)

        engine = _FakeEngine()
        with (
            patch("ui.backend.load_config", return_value=copy.deepcopy(DEFAULT_CONFIG)),
            patch("ui.backend.save_config"),
            patch("ui.backend.supports_login_startup", return_value=False),
        ):
            backend = Backend(engine=engine)
        engine.connection_callback = None
        backend._engine = engine
        return backend

    def test_plain_hid_device_shows_as_connected_with_its_layout(self):
        device = profile_to_device_info(
            TECKNET_MS029_PROFILE,
            vendor_id=0x25A7,
            product_id=0xFAA0,
            product_name="Tecknet TK-MS029",
        )
        backend = self._make_backend(device)

        backend._handleConnectionChange(True)

        self.assertTrue(backend.mouseConnected)
        self.assertEqual(backend.deviceDisplayName, "Tecknet MS029 Mouse")
        self.assertEqual(backend.connectedDeviceKey, "tecknet_ms029")
        self.assertEqual(backend.effectiveDeviceLayoutKey, "tecknet_ms029")
        buttons = set(backend._effective_supported_buttons or ())
        # The physical buttons the device advertises drive the UI button list.
        for expected in ("middle", "xbutton1", "xbutton2"):
            self.assertIn(expected, buttons)
        # No sixth button event on this hardware: dpi_switch must stay unmapped.
        self.assertNotIn("dpi_switch", buttons)
        # The side scroll wheel (AC Pan) is horizontal scroll.
        for expected in ("hscroll_left", "hscroll_right"):
            self.assertIn(expected, buttons)
        # Logitech-only HID++ controls stay absent.
        for absent in ("gesture", "smart_shift", "thumb_wheel", "mode_shift"):
            self.assertNotIn(absent, buttons)

    def test_tecknet_map_matches_the_mx_master_3s_minus_gesture(self):
        # The point of the port: the Tecknet should offer the same controls the
        # MX Master 3S does, except the gesture button (this mouse has none).
        device = profile_to_device_info(
            TECKNET_MS029_PROFILE,
            vendor_id=0x25A7,
            product_id=0xFAA0,
            product_name="Tecknet TK-MS029",
        )
        backend = self._make_backend(device)

        backend._handleConnectionChange(True)

        mx_buttons = set(get_buttons_for_layout("mx_master_3s") or ())
        # Two MX Master 3S controls have no Tecknet counterpart event: the
        # gesture button (and its swipe owners), and mode shift -- the pill
        # under the Tecknet wheel changes DPI on the device and never reaches
        # the host, so there is nothing to remap.
        mx_buttons = {
            b for b in mx_buttons
            if not b.startswith("gesture") and b != "mode_shift"
        }
        tecknet_buttons = set(backend._effective_supported_buttons or ())
        # The backend adds per-button swipe/tap editor keys on top of the
        # device buttons so those editors can bind them; strip derived
        # editor keys before comparing physical button sets.
        editor_keys = {
            f"{btn}_{suffix}"
            for btn in ("middle", "xbutton1", "xbutton2")
            for suffix in ("tap", "left", "right", "up", "down")
        } | {"vscroll_up", "vscroll_down"}
        base_buttons = tecknet_buttons - editor_keys

        self.assertEqual(mx_buttons, base_buttons)
        self.assertNotIn("gesture", base_buttons)
        self.assertNotIn("mode_shift", base_buttons)

        rows = {row["key"] for row in backend.buttons}
        self.assertIn("hscroll_left", rows)
        self.assertIn("hscroll_right", rows)

    def test_tecknet_layout_exposes_artwork_and_four_hotspots(self):
        device = profile_to_device_info(
            TECKNET_MS029_PROFILE,
            vendor_id=0x25A7,
            product_id=0xFAA0,
            product_name="Tecknet TK-MS029 BT1",
        )
        backend = self._make_backend(device)

        backend._handleConnectionChange(True)

        hotspots = backend.deviceHotspots
        self.assertEqual(
            [h["buttonKey"] for h in hotspots],
            ["middle", "xbutton2", "xbutton1", "hscroll_left"],
        )
        middle = hotspots[0]
        self.assertEqual(middle["label"], "Middle button")
        self.assertEqual(middle["summaryType"], "mapping")
        self.assertFalse(middle.get("isVScroll", False))
        for spot in hotspots:
            self.assertNotIn("isVScroll", spot)
            self.assertNotIn("dotScale", spot)
        self.assertTrue(
            backend.deviceImageSource.endswith("tecknet-mice/ms029/mouse.png")
        )
        self.assertEqual(backend.deviceImageWidth, 460)
        self.assertEqual(backend.deviceImageHeight, 282)

    def test_hidpp_only_surfaces_stay_hidden_for_plain_hid_device(self):
        device = profile_to_device_info(
            TECKNET_MS029_PROFILE,
            vendor_id=0x25A7,
            product_id=0xFAA0,
            product_name="Tecknet TK-MS029",
        )
        backend = self._make_backend(device)

        backend._handleConnectionChange(True)

        self.assertFalse(backend.hidFeaturesReady)
        self.assertFalse(backend.smartShiftSupported)
        self.assertFalse(backend.deviceHasSmartShift)


class DevicePresenceWatcherWiringTests(unittest.TestCase):
    class _FakeWatcher:
        created = []

        def __init__(self, **kwargs):
            self.kwargs = kwargs
            self.started = 0
            self.stopped = 0
            self.woken = 0
            self.input_woken = 0
            self.on_present = kwargs.get("on_present")
            DevicePresenceWatcherWiringTests._FakeWatcher.created.append(self)

        def start(self):
            self.started += 1
            return True

        def stop(self):
            self.stopped += 1

        def wake(self):
            self.woken += 1

        def wake_from_input(self):
            self.input_woken += 1
            return True

    def setUp(self):
        self._FakeWatcher.created = []
        self._patcher = patch(
            "core.mouse_hook_base.DevicePresenceWatcher", self._FakeWatcher
        )
        self._patcher.start()
        self.addCleanup(self._patcher.stop)

    def test_start_device_presence_passes_should_poll_and_is_idempotent(self):
        hook = BaseMouseHook()
        hook._start_device_presence()

        self.assertEqual(len(self._FakeWatcher.created), 1)
        watcher = self._FakeWatcher.created[0]
        self.assertIs(hook._device_presence, watcher)
        self.assertEqual(watcher.started, 1)
        self.assertIsNotNone(watcher.kwargs["should_poll"])

        # No HID++ device: polling is allowed.
        self.assertTrue(watcher.kwargs["should_poll"]())
        # Logitech HID++ connected: polling is skipped.
        hook._hid_gesture = SimpleNamespace(
            connected_device=SimpleNamespace(name="MX Master 3S")
        )
        self.assertFalse(watcher.kwargs["should_poll"]())

        # Starting a second time does not create another watcher.
        hook._start_device_presence()
        self.assertEqual(len(self._FakeWatcher.created), 1)

    def test_hid_connect_and_disconnect_wake_presence_watcher(self):
        hook = BaseMouseHook()
        hook._start_device_presence()
        watcher = hook._device_presence

        hook._on_hid_connect()
        self.assertEqual(watcher.woken, 1)

        hook._on_hid_disconnect()
        self.assertEqual(watcher.woken, 2)

        # Input-activity wake is separate and forwards to wake_from_input().
        hook._wake_device_presence_from_input()
        self.assertEqual(watcher.input_woken, 1)
        self.assertEqual(watcher.woken, 2)

        # Safe no-op when no watcher is running.
        fresh_hook = BaseMouseHook()
        fresh_hook._wake_device_presence_from_input()
        self.assertEqual(watcher.input_woken, 1)

        # Teardown stops the watcher and releases the reference.
        hook._stop_hid_listener()
        self.assertEqual(watcher.stopped, 1)
        self.assertIsNone(hook._device_presence)


if __name__ == "__main__":
    unittest.main()
