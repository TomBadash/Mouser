import copy
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

from core.config import DEFAULT_CONFIG
from core.device_hook import DeviceEvent
from core.device_hook_types import HidRuntimeState


class _FakeDeviceHook:
    def __init__(self):
        self.invert_vscroll = False
        self.invert_hscroll = False
        self.debug_mode = False
        self.connected_device = None
        self.device_connected = False
        self._hid_gesture = None
        self.divert_keyboard_keys = {}
        self.start_called = False
        self.stop_called = False
        self.wheel_native_invert_active = False
        # Back-compat alias mirrored on the real BaseDeviceHook for callers
        # from the divert+inject build of the test fixtures.
        self.wheel_divert_active = False

    def refresh_diverts(self):
        pass

    def set_debug_callback(self, cb):
        self._debug_callback = cb

    def set_gesture_callback(self, cb):
        self._gesture_callback = cb

    def set_status_callback(self, cb):
        self._status_callback = cb

    def set_connection_change_callback(self, cb):
        self._connection_change_callback = cb

    def set_battery_notify_callback(self, cb):
        self._battery_notify_callback = cb

    def configure_gestures(self, **kwargs):
        self._gesture_config = kwargs

    def configure_wheel_multipliers(self, vertical, horizontal):
        # Retained for shape compatibility; real BaseDeviceHook accepts but
        # no-ops the call in native-invert mode.
        return None

    def block(self, event_type):
        pass

    def register(self, event_type, callback):
        pass

    def reset_bindings(self):
        pass

    def start(self):
        self.start_called = True

    def stop(self):
        self.stop_called = True


class _FakeAppDetector:
    def __init__(self, callback):
        self.callback = callback
        self.start_called = False
        self.stop_called = False

    def start(self):
        self.start_called = True

    def stop(self):
        self.stop_called = True


class _ImmediateThread:
    def __init__(self, target=None, args=(), kwargs=None, **_):
        self._target = target
        self._args = args
        self._kwargs = kwargs or {}

    def start(self):
        if self._target:
            self._target(*self._args, **self._kwargs)


class _RecordedThread:
    def __init__(self, target=None, args=(), kwargs=None, name=None, **_):
        self._target = target
        self._args = args
        self._kwargs = kwargs or {}
        self.name = name
        self.start_called = False
        self.join = Mock()

    def start(self):
        self.start_called = True

    def run_target(self):
        if self._target:
            return self._target(*self._args, **self._kwargs)
        return None


class EngineHorizontalScrollTests(unittest.TestCase):
    def _make_engine(self, hscroll_threshold=1):
        from core.engine import Engine

        cfg = copy.deepcopy(DEFAULT_CONFIG)
        if hscroll_threshold is not None:
            cfg["settings"]["hscroll_threshold"] = hscroll_threshold

        with (
            patch("core.engine.DeviceHook", _FakeDeviceHook),
            patch("core.engine.AppDetector", _FakeAppDetector),
            patch("core.engine.load_config", return_value=cfg),
        ):
            return Engine()

    def test_hscroll_desktop_action_uses_cooldown(self):
        engine = self._make_engine()
        handler = engine._make_hscroll_handler("space_left")

        with patch("core.engine.execute_action") as execute_action_mock:
            handler(SimpleNamespace(
                event_type=DeviceEvent.HSCROLL_LEFT,
                raw_data=1,
                timestamp=1.00,
            ))
            handler(SimpleNamespace(
                event_type=DeviceEvent.HSCROLL_LEFT,
                raw_data=1,
                timestamp=1.05,
            ))
            handler(SimpleNamespace(
                event_type=DeviceEvent.HSCROLL_LEFT,
                raw_data=1,
                timestamp=1.45,
            ))

        self.assertEqual(execute_action_mock.call_count, 2)

    def test_hscroll_accumulates_fractional_mac_deltas(self):
        engine = self._make_engine()
        handler = engine._make_hscroll_handler("space_right")

        with patch("core.engine.execute_action") as execute_action_mock:
            handler(SimpleNamespace(
                event_type=DeviceEvent.HSCROLL_RIGHT,
                raw_data=0.35,
                timestamp=2.00,
            ))
            handler(SimpleNamespace(
                event_type=DeviceEvent.HSCROLL_RIGHT,
                raw_data=0.40,
                timestamp=2.02,
            ))
            handler(SimpleNamespace(
                event_type=DeviceEvent.HSCROLL_RIGHT,
                raw_data=0.30,
                timestamp=2.04,
            ))

        self.assertEqual(execute_action_mock.call_count, 1)

    def test_default_hscroll_threshold_handles_m720_fractional_delta(self):
        engine = self._make_engine(hscroll_threshold=None)
        handler = engine._make_hscroll_handler("space_right")

        with patch("core.engine.execute_action") as execute_action_mock:
            handler(SimpleNamespace(
                event_type=DeviceEvent.HSCROLL_RIGHT,
                raw_data=0.100006103515625,
                timestamp=3.00,
            ))

        self.assertEqual(execute_action_mock.call_count, 1)

    def test_connection_callback_receives_current_state_immediately(self):
        engine = self._make_engine()
        engine.hook.device_connected = True

        seen = []
        engine.set_connection_change_callback(seen.append)

        self.assertEqual(seen, [True])

    def test_connection_callback_prefers_device_connected_flag_over_stale_identity(self):
        engine = self._make_engine()
        engine.hook.device_connected = False
        engine.hook.connected_device = SimpleNamespace(name="MX Master 3S")

        seen = []
        engine.set_connection_change_callback(seen.append)

        self.assertEqual(seen, [False])

    def test_hid_features_ready_requires_hid_identity(self):
        engine = self._make_engine()

        self.assertFalse(engine.hid_features_ready)

        engine.hook._hid_gesture = SimpleNamespace(connected_device=None)
        self.assertFalse(engine.hid_features_ready)

        engine.hook._hid_gesture = SimpleNamespace(
            connected_device=SimpleNamespace(name="MX Master 3S")
        )
        self.assertTrue(engine.hid_features_ready)

    def test_engine_projection_prefers_hid_runtime_state(self):
        engine = self._make_engine()
        device = SimpleNamespace(name="MX Master 3S")
        engine.hook.device_connected = False
        engine.hook.connected_device = SimpleNamespace(name="stale fallback")
        engine.hook._hid_gesture = None
        engine.hook.hid_runtime_state = HidRuntimeState(
            input_ready=True,
            hid_ready=True,
            connected_device=device,
        )

        seen = []
        engine.set_connection_change_callback(seen.append)

        self.assertTrue(engine.device_connected)
        self.assertIs(engine.connected_device, device)
        self.assertTrue(engine.hid_features_ready)
        self.assertEqual(seen, [True])

    def test_duplicate_connected_refresh_does_not_restart_battery_poller(self):
        engine = self._make_engine()
        seen = []
        engine.set_connection_change_callback(seen.append)
        engine.hook._hid_gesture = SimpleNamespace(connected_device=None)
        thread_instances = []

        def fake_thread(*args, **kwargs):
            thread = _RecordedThread(*args, **kwargs)
            thread_instances.append(thread)
            return thread

        with patch("core.engine.threading.Thread", side_effect=fake_thread):
            engine._on_connection_change(True)
            battery_threads = [
                thread for thread in thread_instances if thread.name == "BatteryPoll"
            ]
            self.assertEqual(len(battery_threads), 1)
            first_thread = battery_threads[0]

            engine.hook._hid_gesture = SimpleNamespace(
                connected_device=SimpleNamespace(name="MX Master 3S")
            )
            engine._on_connection_change(True)

        self.assertEqual(seen, [False, True, True])
        battery_threads = [
            thread for thread in thread_instances if thread.name == "BatteryPoll"
        ]
        self.assertEqual(len(battery_threads), 1)
        first_thread.join.assert_not_called()
        self.assertIs(engine._battery_poll_thread, first_thread)

    def test_start_applies_saved_dpi_without_reading_device_dpi(self):
        engine = self._make_engine()
        engine.hook._hid_gesture = SimpleNamespace(
            connected_device=SimpleNamespace(name="MX Master 3S"),
            set_dpi=Mock(return_value=True),
            read_dpi=Mock(),
            smart_shift_supported=False,
        )
        seen = []
        engine.set_dpi_read_callback(seen.append)

        with (
            patch("core.engine.threading.Thread", _ImmediateThread),
            patch("time.sleep", return_value=None),
        ):
            engine.start()

        expected = engine.cfg["settings"]["dpi"]
        engine.hook._hid_gesture.set_dpi.assert_called_once_with(expected)
        engine.hook._hid_gesture.read_dpi.assert_not_called()
        self.assertEqual(seen, [expected])
        self.assertTrue(engine.hook.start_called)
        self.assertTrue(engine._app_detector.start_called)


class EngineDesktopCycleTests(unittest.TestCase):
    def _make_engine(self):
        from core.engine import Engine

        cfg = copy.deepcopy(DEFAULT_CONFIG)
        with (
            patch("core.engine.DeviceHook", _FakeDeviceHook),
            patch("core.engine.AppDetector", _FakeAppDetector),
            patch("core.engine.load_config", return_value=cfg),
        ):
            return Engine()

    def test_cycle_desktops_refreshes_display_after_cursor_moves(self):
        engine = self._make_engine()
        desktop_info = Mock(side_effect=[(1, 1), (2, 1)])

        with (
            patch("core.engine.sys.platform", "darwin"),
            patch.object(engine, "_get_macos_desktop_info", desktop_info),
            patch("core.engine.execute_action") as execute_action_mock,
        ):
            engine._cycle_desktops()  # Secondary display: one desktop, skip.
            engine._cycle_desktops()  # Main display: refresh and switch.

        self.assertEqual(desktop_info.call_count, 2)
        execute_action_mock.assert_called_once_with("space_right")


class EngineReplayPhaseOneTests(unittest.TestCase):
    def _make_engine(self):
        from core.engine import Engine

        cfg = copy.deepcopy(DEFAULT_CONFIG)

        with (
            patch("core.engine.DeviceHook", _FakeDeviceHook),
            patch("core.engine.AppDetector", _FakeAppDetector),
            patch("core.engine.load_config", return_value=cfg),
        ):
            return Engine()

    @staticmethod
    def _thread_factory(instances):
        def factory(*args, **kwargs):
            thread = _RecordedThread(*args, **kwargs)
            instances.append(thread)
            return thread

        return factory

    @staticmethod
    def _non_battery_threads(instances):
        return [thread for thread in instances if thread.name != "BatteryPoll"]

    def _make_hid(self, *, connected_device=None, dpi_result=True, smart_shift_result=True,
                  dpi_supported=True, smart_shift_supported=True):
        return SimpleNamespace(
            connected_device=connected_device,
            read_battery=Mock(return_value=None),
            read_all_batteries=Mock(return_value={}),
            set_dpi=Mock(return_value=dpi_result),
            set_smart_shift=Mock(return_value=smart_shift_result),
            dpi_supported=dpi_supported,
            smart_shift_supported=smart_shift_supported,
        )

    def test_hid_ready_transition_requests_replay_worker(self):
        engine = self._make_engine()
        engine.hook._hid_gesture = self._make_hid(connected_device=None)
        threads = []

        with patch("core.engine.threading.Thread", side_effect=self._thread_factory(threads)):
            engine._on_connection_change(True)
            self.assertEqual(len(threads), 1)
            self.assertEqual(self._non_battery_threads(threads), [])
            engine.hook._hid_gesture.set_dpi.assert_not_called()
            engine.hook._hid_gesture.set_smart_shift.assert_not_called()

            engine.hook._hid_gesture.connected_device = SimpleNamespace(name="MX Master 3S")
            engine._on_connection_change(True)

        expected_dpi = engine.cfg["settings"]["dpi"]
        expected_ss_mode = engine.cfg["settings"]["smart_shift_mode"]
        expected_ss_enabled = engine.cfg["settings"]["smart_shift_enabled"]
        expected_ss_threshold = engine.cfg["settings"]["smart_shift_threshold"]
        expected_ss_scroll_force = engine.cfg["settings"]["scroll_force"]
        replay_threads = self._non_battery_threads(threads)
        self.assertEqual(len(replay_threads), 1)
        replay_threads[0].run_target()
        engine.hook._hid_gesture.set_dpi.assert_called_once_with(expected_dpi)
        self.assertEqual(engine.hook._hid_gesture.set_smart_shift.call_count, 2)
        engine.hook._hid_gesture.set_smart_shift.assert_called_with(
            expected_ss_mode, expected_ss_enabled, expected_ss_threshold, expected_ss_scroll_force
        )

    def test_live_reconnect_replay_restores_saved_values_through_worker(self):
        engine = self._make_engine()
        engine.hook._hid_gesture = self._make_hid(connected_device=None)
        threads = []
        seen_dpi = []
        seen_smart_shift = []
        engine.set_dpi_read_callback(seen_dpi.append)
        engine.set_smart_shift_read_callback(seen_smart_shift.append)

        with patch("core.engine.threading.Thread", side_effect=self._thread_factory(threads)):
            engine._on_connection_change(True)
            engine.hook._hid_gesture.connected_device = SimpleNamespace(name="MX Master 3S")
            engine._on_connection_change(True)

        replay_threads = self._non_battery_threads(threads)
        self.assertEqual(len(replay_threads), 1)
        replay_threads[0].run_target()

        self.assertEqual(seen_dpi, [engine.cfg["settings"]["dpi"]])
        self.assertGreaterEqual(len(seen_smart_shift), 2)
        self.assertEqual(
            seen_smart_shift[-1],
            {
                "mode": engine.cfg["settings"]["smart_shift_mode"],
                "enabled": engine.cfg["settings"]["smart_shift_enabled"],
                "threshold": engine.cfg["settings"]["smart_shift_threshold"],
                "scroll_force": engine.cfg["settings"]["scroll_force"],
            },
        )

    def test_device_wake_replays_wheel_and_all_saved_settings(self):
        engine = self._make_engine()

        with (
            patch.object(engine, "_schedule_wheel_invert_apply") as wheel_replay,
            patch.object(engine, "_request_saved_settings_replay") as settings_replay,
        ):
            engine._on_device_wake()

        wheel_replay.assert_called_once_with(force=True)
        settings_replay.assert_called_once_with()

    def test_saved_settings_replay_can_retry_after_thread_start_failure(self):
        engine = self._make_engine()
        with patch("core.engine.threading.Thread") as thread:
            thread.return_value.start.side_effect = RuntimeError("cannot start")
            engine._request_saved_settings_replay()
        self.assertFalse(engine._replay_inflight)

        threads = []
        with patch("core.engine.threading.Thread", side_effect=self._thread_factory(threads)):
            engine._request_saved_settings_replay()
        self.assertEqual(len(threads), 1)
        self.assertTrue(engine._replay_inflight)

    def test_evdev_only_connected_true_does_not_request_replay_worker(self):
        engine = self._make_engine()
        engine.hook.connected_device = SimpleNamespace(name="MX Master 3S", source="evdev")
        engine.hook._hid_gesture = self._make_hid(connected_device=None)
        threads = []

        with patch("core.engine.threading.Thread", side_effect=self._thread_factory(threads)):
            engine._on_connection_change(True)
            engine._on_connection_change(True)

        self.assertEqual(len(threads), 1)
        self.assertEqual(self._non_battery_threads(threads), [])
        engine.hook._hid_gesture.set_dpi.assert_not_called()
        engine.hook._hid_gesture.set_smart_shift.assert_not_called()

    def test_duplicate_same_value_refresh_does_not_create_duplicate_replay_workers(self):
        engine = self._make_engine()
        engine.hook._hid_gesture = self._make_hid(connected_device=None)
        threads = []

        with patch("core.engine.threading.Thread", side_effect=self._thread_factory(threads)):
            engine._on_connection_change(True)

            engine.hook._hid_gesture.connected_device = SimpleNamespace(name="MX Master 3S")
            engine._on_connection_change(True)
            first_replay_threads = list(self._non_battery_threads(threads))

            engine._on_connection_change(True)

        self.assertEqual(len(first_replay_threads), 1)
        self.assertEqual(self._non_battery_threads(threads), first_replay_threads)

    def test_hid_disconnect_while_evdev_connected_allows_next_hid_replay(self):
        engine = self._make_engine()
        engine.hook.connected_device = SimpleNamespace(name="MX Master 3S", source="evdev")
        engine.hook._hid_gesture = self._make_hid(
            connected_device=SimpleNamespace(name="MX Master 3S")
        )
        threads = []

        with patch("core.engine.threading.Thread", side_effect=self._thread_factory(threads)):
            engine._on_connection_change(True)
            self.assertEqual(len(self._non_battery_threads(threads)), 1)
            self._non_battery_threads(threads)[0].run_target()

            engine.hook._hid_gesture.connected_device = None
            engine._on_connection_change(True)
            self.assertEqual(len(self._non_battery_threads(threads)), 1)

            engine.hook._hid_gesture.connected_device = SimpleNamespace(name="MX Master 3S")
            engine._on_connection_change(True)

        self.assertEqual(len(self._non_battery_threads(threads)), 2)

    def test_hid_disconnect_updates_last_hid_ready_without_connection_edge(self):
        engine = self._make_engine()
        engine.hook.connected_device = SimpleNamespace(name="MX Master 3S", source="evdev")
        engine.hook._hid_gesture = self._make_hid(
            connected_device=SimpleNamespace(name="MX Master 3S")
        )

        with patch("core.engine.threading.Thread", side_effect=self._thread_factory([])):
            engine._on_connection_change(True)
        self.assertTrue(engine._last_hid_features_ready)

        engine.hook._hid_gesture.connected_device = None
        engine._on_connection_change(True)

        self.assertFalse(engine._last_hid_features_ready)

    def test_reconnect_after_sleep_timeout_replays_saved_settings(self):
        # Asleep path: disconnect is reported while the listener still holds
        # its device info; the sleep-timeout cleanup clears it silently, and
        # the eventual reconnect finds hid-ready unchanged from last seen.
        engine = self._make_engine()
        engine.hook._hid_gesture = self._make_hid(
            connected_device=SimpleNamespace(name="MX Master 4")
        )
        threads = []

        with patch("core.engine.threading.Thread", side_effect=self._thread_factory(threads)):
            engine._on_connection_change(True)
            self.assertEqual(len(self._non_battery_threads(threads)), 1)
            self._non_battery_threads(threads)[0].run_target()

            engine._on_connection_change(False)
            engine.hook._hid_gesture.connected_device = None
            engine.hook._hid_gesture.connected_device = SimpleNamespace(name="MX Master 4")
            engine._on_connection_change(True)

        self.assertEqual(len(self._non_battery_threads(threads)), 2)

    def test_wake_from_asleep_rewrites_saved_dpi_even_though_hid_info_was_kept(self):
        # Issue #249 (3.7.x regression). After three request timeouts the
        # listener reports the mouse asleep -- a *disconnect* callback -- but
        # keeps its device info, so hid-ready never flips. The mouse
        # power-cycles meanwhile and returns on its default DPI; the wake is
        # a plain connect edge. Nothing used to replay on that edge, so the
        # pointer stayed slow until the slider was nudged.
        engine = self._make_engine()
        hid = self._make_hid(connected_device=SimpleNamespace(name="MX Master 3S"))
        engine.hook._hid_gesture = hid
        engine.cfg["settings"]["dpi"] = 1600
        threads = []
        ran = set()

        def run_pending_replays():
            for thread in self._non_battery_threads(threads):
                if id(thread) not in ran:
                    ran.add(id(thread))
                    thread.run_target()

        with (
            patch("core.engine.threading.Thread", side_effect=self._thread_factory(threads)),
            patch("core.engine.time.sleep", return_value=None),
        ):
            engine._on_connection_change(True)
            run_pending_replays()
            self.assertEqual(hid.set_dpi.call_count, 1)

            engine._on_connection_change(False)   # asleep: info is retained
            self.assertIsNotNone(hid.connected_device)
            engine._on_connection_change(True)    # woke: connect edge
            run_pending_replays()

        self.assertEqual(hid.set_dpi.call_count, 2)
        hid.set_dpi.assert_called_with(1600)

    def test_startup_fallback_does_not_queue_replay_after_hid_ready_replay_requested(self):
        engine = self._make_engine()
        engine.hook._hid_gesture = self._make_hid(connected_device=None)
        threads = []

        with (
            patch("core.engine.threading.Thread", side_effect=self._thread_factory(threads)),
            patch("core.engine.time.sleep", return_value=None),
        ):
            engine.start()
            startup_threads = list(self._non_battery_threads(threads))
            self.assertEqual(len(startup_threads), 1)

            engine._on_connection_change(True)
            engine.hook._hid_gesture.connected_device = SimpleNamespace(name="MX Master 3S")
            engine._on_connection_change(True)

        non_battery_before_fallback = list(self._non_battery_threads(threads))
        self.assertEqual(len(non_battery_before_fallback), 2)
        replay_threads = [
            thread for thread in non_battery_before_fallback
            if thread not in startup_threads
        ]
        self.assertEqual(len(replay_threads), 1)
        replay_threads[0].run_target()

        self.assertEqual(engine.hook._hid_gesture.set_dpi.call_count, 1)
        self.assertEqual(engine.hook._hid_gesture.set_smart_shift.call_count, 2)

        startup_threads[0].run_target()

        expected_dpi = engine.cfg["settings"]["dpi"]
        expected_ss_mode = engine.cfg["settings"]["smart_shift_mode"]
        expected_ss_enabled = engine.cfg["settings"]["smart_shift_enabled"]
        expected_ss_threshold = engine.cfg["settings"]["smart_shift_threshold"]
        expected_ss_scroll_force = engine.cfg["settings"]["scroll_force"]
        engine.hook._hid_gesture.set_dpi.assert_called_once_with(expected_dpi)
        self.assertEqual(engine.hook._hid_gesture.set_smart_shift.call_count, 2)
        engine.hook._hid_gesture.set_smart_shift.assert_called_with(
            expected_ss_mode, expected_ss_enabled, expected_ss_threshold, expected_ss_scroll_force
        )

    def test_replay_failure_emits_engine_status_callback(self):
        engine = self._make_engine()
        status_messages = []
        engine.set_status_callback(status_messages.append)
        engine.hook._hid_gesture = self._make_hid(
            connected_device=None,
            dpi_result=False,
            smart_shift_result=True,
        )
        threads = []

        with patch("core.engine.threading.Thread", side_effect=self._thread_factory(threads)):
            engine._on_connection_change(True)
            engine.hook._hid_gesture.connected_device = SimpleNamespace(name="MX Master 3S")
            engine._on_connection_change(True)

        replay_threads = self._non_battery_threads(threads)
        self.assertEqual(len(replay_threads), 1)
        replay_threads[0].run_target()

        self.assertTrue(status_messages)
        self.assertTrue(
            any(
                "could not be restored" in message.lower()
                for message in status_messages
            ),
            status_messages,
        )

    def test_keyboard_only_reconnect_does_not_emit_failure_status(self):
        # A keyboard exposes neither Adjustable DPI nor Smart Shift, so saved
        # mouse settings must be skipped rather than counted as a failed replay
        # (which would surface the misleading "Mouse reconnected…" message).
        engine = self._make_engine()
        status_messages = []
        engine.set_status_callback(status_messages.append)
        engine.hook._hid_gesture = self._make_hid(
            connected_device=None,
            dpi_result=False,
            smart_shift_result=False,
            dpi_supported=False,
            smart_shift_supported=False,
        )
        threads = []

        with patch("core.engine.threading.Thread", side_effect=self._thread_factory(threads)):
            engine._on_connection_change(True)
            engine.hook._hid_gesture.connected_device = SimpleNamespace(name="MX Keys")
            engine._on_connection_change(True)

        replay_threads = self._non_battery_threads(threads)
        self.assertEqual(len(replay_threads), 1)
        replay_threads[0].run_target()

        engine.hook._hid_gesture.set_dpi.assert_not_called()
        engine.hook._hid_gesture.set_smart_shift.assert_not_called()
        self.assertFalse(
            any("could not be restored" in message.lower() for message in status_messages),
            status_messages,
        )

    def test_battery_poll_skips_smart_shift_reads_while_replay_is_inflight(self):
        engine = self._make_engine()
        engine.set_frontend_visible(True)
        stop_event = Mock()
        stop_event.is_set.return_value = False
        stop_event.wait.return_value = True
        engine._replay_inflight = True
        engine.hook._hid_gesture = SimpleNamespace(
            connected_device=SimpleNamespace(name="MX Master 3S"),
            smart_shift_supported=True,
            read_all_batteries=Mock(return_value={}),
            read_smart_shift=Mock(return_value={"mode": "ratchet", "enabled": False, "threshold": 25}),
        )

        # Pin the idle time: the real value on macOS / Windows is the machine's
        # own, and polling is skipped once nobody has touched it for a minute.
        with patch("core.engine._system_idle_seconds", return_value=0.0):
            engine._battery_poll_loop(stop_event)

        engine.hook._hid_gesture.read_all_batteries.assert_called_once_with()
        engine.hook._hid_gesture.read_smart_shift.assert_not_called()

    def test_battery_poll_only_reads_battery_on_connect_while_frontend_hidden(self):
        engine = self._make_engine()
        stop_event = Mock()
        stop_event.is_set.return_value = False
        stop_event.wait.return_value = True
        engine.hook._hid_gesture = SimpleNamespace(
            connected_device=SimpleNamespace(name="MX Master 3S"),
            smart_shift_supported=True,
            read_all_batteries=Mock(return_value={}),
            read_smart_shift=Mock(return_value={
                "mode": "ratchet",
                "enabled": False,
                "threshold": 25,
            }),
        )

        engine._battery_poll_loop(stop_event)

        engine.hook._hid_gesture.read_all_batteries.assert_called_once_with()
        engine.hook._hid_gesture.read_smart_shift.assert_not_called()

    def test_battery_poll_only_reads_battery_on_connect_while_system_idle(self):
        engine = self._make_engine()
        engine.set_frontend_visible(True)
        stop_event = Mock()
        stop_event.is_set.return_value = False
        stop_event.wait.return_value = True
        engine.hook._hid_gesture = SimpleNamespace(
            connected_device=SimpleNamespace(name="MX Master 3S"),
            smart_shift_supported=True,
            read_all_batteries=Mock(return_value={}),
            read_smart_shift=Mock(return_value={
                "mode": "ratchet",
                "enabled": False,
                "threshold": 25,
            }),
        )

        with patch("core.engine._system_idle_seconds", return_value=120.0):
            engine._battery_poll_loop(stop_event)

        engine.hook._hid_gesture.read_all_batteries.assert_called_once_with()
        engine.hook._hid_gesture.read_smart_shift.assert_not_called()

    def test_battery_poll_does_not_repeat_without_user_activity_after_poll(self):
        engine = self._make_engine()
        engine.set_frontend_visible(True)
        stop_event = Mock()
        stop_event.is_set.return_value = False
        stop_event.wait.side_effect = [False, False, True]
        engine.hook._hid_gesture = SimpleNamespace(
            connected_device=SimpleNamespace(name="MX Master 3S"),
            smart_shift_supported=True,
            read_all_batteries=Mock(return_value={"mouse": (50, False)}),
            read_smart_shift=Mock(return_value=None),
        )

        with (
            patch("core.engine.time.time", side_effect=[
                0.0, 0.0, 0.0, 5.0, 300.0, 300.0,
            ]),
            patch("core.engine._system_idle_seconds", side_effect=[
                0.0, 300.0,
            ]),
        ):
            engine._battery_poll_loop(stop_event)

        engine.hook._hid_gesture.read_all_batteries.assert_called_once_with()
        engine.hook._hid_gesture.read_smart_shift.assert_called_once_with()


class EngineBacklightThemeOnOffTests(unittest.TestCase):
    def _make_engine(self, follow=True, up_map="none", down_map="none"):
        from core.engine import Engine
        cfg = copy.deepcopy(DEFAULT_CONFIG)
        cfg["settings"]["backlight_follow_theme"] = follow
        cfg["profiles"]["default"]["mappings"]["kbd_backlight_up"] = up_map
        cfg["profiles"]["default"]["mappings"]["kbd_backlight_down"] = down_map
        with (
            patch("core.engine.DeviceHook", _FakeDeviceHook),
            patch("core.engine.AppDetector", _FakeAppDetector),
            patch("core.engine.load_config", return_value=cfg),
        ):
            return Engine()

    def test_capable_when_following_and_up_unmapped(self):
        self.assertTrue(self._make_engine(follow=True)._backlight_reenable_capable)

    def test_not_capable_when_following_disabled(self):
        self.assertFalse(self._make_engine(follow=False)._backlight_reenable_capable)

    def test_not_capable_when_up_remapped(self):
        self.assertFalse(
            self._make_engine(up_map="volume_up")._backlight_reenable_capable)

    def test_off_arms_up_divert_on_releases_to_passthrough(self):
        from core.logi_device_catalog import KEYBOARD_KEY_CIDS
        up = KEYBOARD_KEY_CIDS["kbd_backlight_up"]
        down = KEYBOARD_KEY_CIDS["kbd_backlight_down"]
        engine = self._make_engine(follow=True)
        engine.hook._hid_gesture = SimpleNamespace(set_backlight=Mock())

        engine.set_backlight(False, 0)            # light theme: off
        self.assertTrue(engine._backlight_reenable_active)
        self.assertIn(up, engine.hook.divert_keyboard_keys)
        self.assertNotIn(down, engine.hook.divert_keyboard_keys)  # DOWN passthrough

        engine.set_backlight(True, 100)           # dark theme: on
        self.assertFalse(engine._backlight_reenable_active)
        self.assertNotIn(up, engine.hook.divert_keyboard_keys)

    def test_reenable_handler_turns_on_and_releases_up(self):
        from core.logi_device_catalog import KEYBOARD_KEY_CIDS
        up = KEYBOARD_KEY_CIDS["kbd_backlight_up"]
        engine = self._make_engine(follow=True)
        engine._enabled = True
        engine.hook._hid_gesture = SimpleNamespace(set_backlight=Mock())
        engine.set_backlight(False, 0)            # arm

        engine._make_backlight_reenable_handler()(SimpleNamespace())

        self.assertEqual(engine._backlight_state, (True, 100))
        self.assertFalse(engine._backlight_reenable_active)
        self.assertNotIn(up, engine.hook.divert_keyboard_keys)
        engine.hook._hid_gesture.set_backlight.assert_called_with(True, 100)

    def test_dark_theme_is_passthrough(self):
        from core.logi_device_catalog import KEYBOARD_KEY_CIDS
        up = KEYBOARD_KEY_CIDS["kbd_backlight_up"]
        engine = self._make_engine(follow=True)
        engine.hook._hid_gesture = SimpleNamespace(set_backlight=Mock())
        engine.set_backlight(True, 100)           # dark theme
        self.assertFalse(engine._backlight_reenable_active)
        self.assertNotIn(up, engine.hook.divert_keyboard_keys)


class WheelInvertConnectThreadingTests(unittest.TestCase):
    """The native wheel-invert write blocks until the HID listener thread
    services the queued request from its own main loop. Because the connect
    callback runs ON that listener thread, doing the write inline deadlocks
    until the request times out. It must be deferred to a worker instead.
    """

    def _make_engine(self):
        from core.engine import Engine

        cfg = copy.deepcopy(DEFAULT_CONFIG)
        with (
            patch("core.engine.DeviceHook", _FakeDeviceHook),
            patch("core.engine.AppDetector", _FakeAppDetector),
            patch("core.engine.load_config", return_value=cfg),
        ):
            return Engine()

    def test_setup_hooks_defers_wheel_invert_when_requested(self):
        engine = self._make_engine()
        with patch.object(engine, "_apply_wheel_invert_setting") as apply_mock:
            engine._setup_hooks(defer_wheel_invert=True)
            apply_mock.assert_not_called()
            engine._setup_hooks()
            apply_mock.assert_called_once_with()

    def test_connect_defers_wheel_invert_off_listener_thread(self):
        engine = self._make_engine()
        engine.cfg["settings"]["invert_vscroll"] = True
        device = SimpleNamespace(
            name="MX Master 4",
            has_hires_wheel=True,
            has_thumbwheel=False,
            gesture_via_sense_panel=False,
            supported_buttons=None,
        )
        engine.hook.connected_device = device
        engine.hook.device_connected = True
        engine.hook._hid_gesture = SimpleNamespace(
            connected_device=device,
            request_wheel_native_invert=Mock(return_value=True),
            set_wheel_divert_active_flags=Mock(),
            read_battery=Mock(return_value=None),
            _hires_wheel_idx=0,
            _thumbwheel_idx=None,
        )
        request = engine.hook._hid_gesture.request_wheel_native_invert

        threads = []

        def factory(*args, **kwargs):
            thread = _RecordedThread(*args, **kwargs)
            threads.append(thread)
            return thread

        with patch("core.engine.threading.Thread", side_effect=factory):
            engine._on_connection_change(True)
            # The blocking write must NOT run on the listener (callback) thread.
            request.assert_not_called()

            worker = next(t for t in threads if t.name == "WheelInvertApply")

            # Once deferred to the worker, the write is applied with the
            # configured invert state.
            worker.run_target()
            request.assert_called_once_with(True, False)


if __name__ == "__main__":
    unittest.main()
