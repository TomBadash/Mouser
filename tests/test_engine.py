import threading
import copy
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

from core.config import DEFAULT_CONFIG
from core.mouse_hook import MouseEvent
from core.mouse_hook_types import HidRuntimeState


class _FakeMouseHook:
    def __init__(self):
        self.invert_vscroll = False
        self.invert_hscroll = False
        self.debug_mode = False
        self.connected_device = None
        self.device_connected = False
        self._hid_gesture = None
        self.start_called = False
        self.stop_called = False
        self.wheel_native_invert_active = False
        # Back-compat alias mirrored on the real BaseMouseHook for callers
        # from the divert+inject build of the test fixtures.
        self.wheel_divert_active = False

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
        # Retained for shape compatibility; real BaseMouseHook accepts but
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
            patch("core.engine.MouseHook", _FakeMouseHook),
            patch("core.engine.AppDetector", _FakeAppDetector),
            patch("core.engine.load_config", return_value=cfg),
        ):
            return Engine()

    def test_mapping_a_button_reaches_the_running_listener(self):
        # Issue #340: the DPI switch stayed native until the next start.
        from core.mouse_hook_base import BaseMouseHook

        engine = self._make_engine()
        listener = Mock()
        engine.hook = BaseMouseHook()
        engine.hook._hid_gesture = listener
        for action, expected in (("copy", {0x00FD, 0x00ED}), ("none", set())):
            cfg = copy.deepcopy(DEFAULT_CONFIG)
            cfg["profiles"]["default"]["mappings"]["mode_shift"] = "none"
            cfg["profiles"]["default"]["mappings"]["dpi_switch"] = action
            with patch("core.engine.load_config", return_value=cfg):
                engine.reload_mappings()
            sent = listener.set_extra_diverts.call_args.args[0]
            self.assertEqual(set(sent), expected)

    def test_vscroll_mappings_register_and_block_only_mapped_direction(self):
        from core.mouse_hook_base import BaseMouseHook

        engine = self._make_engine()
        engine.hook = BaseMouseHook()
        engine.hook._hid_gesture = Mock()
        cfg = copy.deepcopy(DEFAULT_CONFIG)
        cfg["profiles"]["default"]["mappings"]["vscroll_up"] = "scroll_up"
        cfg["profiles"]["default"]["mappings"]["vscroll_down"] = "none"

        with patch("core.engine.load_config", return_value=cfg):
            engine.reload_mappings()

        self.assertIn("vscroll_up", engine.hook._blocked_events)
        self.assertNotIn("vscroll_down", engine.hook._blocked_events)
        callbacks = engine.hook._callbacks.get("vscroll_up", [])
        self.assertTrue(callbacks)
        self.assertFalse(engine.hook._callbacks.get("vscroll_down", []))

        with patch("core.engine.execute_action") as exec_mock:
            callbacks[0](SimpleNamespace(
                event_type="vscroll_up",
                raw_data=1,
                timestamp=10.0,
            ))
        exec_mock.assert_called_once_with("scroll_up")

    def test_hscroll_scroll_actions_use_fast_cooldown(self):
        from core.engine import HSCROLL_ACTION_COOLDOWN_S, HSCROLL_VOLUME_COOLDOWN_S

        self.assertLess(HSCROLL_VOLUME_COOLDOWN_S, 0.07)
        self.assertGreater(HSCROLL_ACTION_COOLDOWN_S, 0.3)

        cases = (
            ("scroll_up", MouseEvent.HSCROLL_LEFT),
            ("scroll_down", MouseEvent.HSCROLL_LEFT),
            ("scroll_left", MouseEvent.HSCROLL_RIGHT),
            ("scroll_right", MouseEvent.HSCROLL_RIGHT),
        )
        for action_id, event_type in cases:
            with self.subTest(action_id=action_id):
                engine = self._make_engine()
                handler = engine._make_hscroll_handler(action_id)

                with patch("core.engine.execute_action") as execute_action_mock:
                    for ts in (1.00, 1.03, 1.07):
                        handler(SimpleNamespace(
                            event_type=event_type,
                            raw_data=1,
                            timestamp=ts,
                        ))

                self.assertEqual(
                    [c.args for c in execute_action_mock.call_args_list],
                    [(action_id,), (action_id,)],
                )

    def test_hscroll_non_scroll_action_keeps_desktop_cooldown(self):
        engine = self._make_engine()
        handler = engine._make_hscroll_handler("space_left")

        with patch("core.engine.execute_action") as execute_action_mock:
            for ts in (1.00, 1.20, 1.30, 1.36):
                handler(SimpleNamespace(
                    event_type=MouseEvent.HSCROLL_LEFT,
                    raw_data=1,
                    timestamp=ts,
                ))

        self.assertEqual(
            [c.args for c in execute_action_mock.call_args_list],
            [("space_left",), ("space_left",)],
        )

    def test_hscroll_desktop_action_uses_cooldown(self):
        engine = self._make_engine()
        handler = engine._make_hscroll_handler("space_left")

        with patch("core.engine.execute_action") as execute_action_mock:
            handler(SimpleNamespace(
                event_type=MouseEvent.HSCROLL_LEFT,
                raw_data=1,
                timestamp=1.00,
            ))
            handler(SimpleNamespace(
                event_type=MouseEvent.HSCROLL_LEFT,
                raw_data=1,
                timestamp=1.05,
            ))
            handler(SimpleNamespace(
                event_type=MouseEvent.HSCROLL_LEFT,
                raw_data=1,
                timestamp=1.45,
            ))

        self.assertEqual(execute_action_mock.call_count, 2)

    def test_side_wheel_speed_scales_volume_only(self):
        """#130: one turn of the side wheel barely moved the volume."""
        engine = self._make_engine()
        for speed, action, expected in (
            (1.0, "volume_up", 10), (3.0, "volume_up", 30),
            (0.5, "volume_up", 5), (0.1 * 7, "volume_up", 7),
            (3.0, "space_left", 10), (0.5, "space_left", 10),
        ):
            with self.subTest(speed=speed, action=action), \
                    patch("core.engine.execute_action") as execute_action_mock:
                engine._hscroll_state.clear()
                engine.cfg["settings"]["hscroll_step_multiplier"] = speed
                handler = engine._make_hscroll_handler(action)
                for i in range(10):
                    handler(SimpleNamespace(event_type=MouseEvent.HSCROLL_LEFT,
                                            raw_data=1, timestamp=1.0 + i))
                self.assertEqual(execute_action_mock.call_count, expected)

    # Real TK-MS029 passive capture with macOS scroll acceleration disabled
    # (HIDMouseScrollAcceleration = 0 on device): 5 slow away (R) clicks, 5 slow
    # toward (L) clicks, then 2 R + 2 L clicks. Follow-up smooth packets arrive
    # within 24-75 ms of a detent with same sign. Tuples: (dt_s, 'L'/'R', |h|).
    _REAL_ACCEL_OFF_TRACE = [
        (0.000000, 'R', 0.100006),
        (0.637300, 'R', 0.100006),
        (1.372400, 'R', 0.100006),
        (1.396400, 'R', 0.918289),
        (2.248500, 'R', 0.100006),
        (3.270000, 'R', 0.100006),
        (6.614000, 'L', 0.100006),
        (6.688900, 'L', 0.461304),
        (7.485500, 'L', 0.100006),
        (9.037700, 'L', 0.100006),
        (9.930200, 'L', 0.100006),
        (10.659500, 'L', 0.100006),
        (16.172600, 'R', 0.100006),
        (17.101900, 'R', 0.100006),
        (18.719500, 'L', 0.100006),
        (18.735900, 'L', 0.994751),
        (19.455500, 'L', 0.100006),
    ]

    def _replay_zoom_trace(self, trace, left_action="zoom_in", right_action="zoom_out"):
        engine = self._make_engine(hscroll_threshold=0.1)
        handlers = {
            MouseEvent.HSCROLL_LEFT: engine._make_hscroll_handler(left_action),
            MouseEvent.HSCROLL_RIGHT: engine._make_hscroll_handler(right_action),
        }
        emitted = []
        with (
            patch("core.engine.execute_action") as execute_action_mock,
            patch("core.engine.execute_hscroll_zoom_step", create=True) as step_mock,
        ):
            step_mock.side_effect = lambda action: emitted.append(action)
            for dt, side, mag in trace:
                event_type = MouseEvent.HSCROLL_LEFT if side == "L" else MouseEvent.HSCROLL_RIGHT
                handlers[event_type](SimpleNamespace(
                    event_type=event_type,
                    raw_data=mag,
                    timestamp=1000.0 + dt,
                ))
        execute_action_mock.assert_not_called()
        return emitted

    # Live TK-MS029 test with HIDMouseScrollAcceleration = 0 (15:36-15:37):
    # 2 tail L clicks, then slow R (zoom_out) clicks interrupted by driver
    # bounce detents (-0.1) each followed 52 ms / 29 ms later by real R-direction
    # smooth travel (+2.16 / +3.35 lines). User reported "last roll where zoom
    # out and trigger some zoom in". Every R-position motion is intended zoom_out.
    _REAL_BOUNCE_RUN_TRACE = [
        (-0.615100, 'L', -0.100006),
        (0.000000, 'L', -0.100006),
        (0.044100, 'L', -0.727798),
        (0.569800, 'R', 0.100006),
        (1.491300, 'L', -0.100006),
        (1.543300, 'R', 2.161789),
        (2.932500, 'R', 0.100006),
        (3.944700, 'R', 0.100006),
        (4.987300, 'L', -0.100006),
        (5.016400, 'R', 3.346375),
        (9.381300, 'R', 0.100006),
        (10.356800, 'R', 0.100006),
        (10.377900, 'R', 0.985703),
        (11.122100, 'R', 0.100006),
    ]

    # Default macOS acceleration (20480) slow away (R) segment from dual capture:
    # 5 intended R clicks; click 2 arrives as -0.1 bounce + +3.957 R smooth packet
    # 14 ms later. Expect pure R (zoom_out), never a bounce-induced zoom_in.
    _REAL_DEFAULT_ACCEL_AWAY_SLOW = [
        (0.000000, 'R', 0.100006),
        (1.165100, 'L', -0.100006),
        (1.179100, 'R', 3.956863),
        (2.166800, 'R', 0.100006),
        (3.238100, 'R', 0.100006),
        (4.205700, 'R', 0.100006),
    ]

    def _make_zoom_sim(self, left_action="zoom_in", right_action="zoom_out",
                       platform="darwin"):
        from contextlib import ExitStack

        engine = self._make_engine(hscroll_threshold=0.1)
        sim = {
            "engine": engine,
            "clock": 1000.0,
            "t0": 1000.0,
            "timers": [],
            "cancel_count": 0,
            "emitted": [],
            "emit_log": [],
        }

        def make_timer(interval, fn):
            timer = {
                "due": sim["clock"] + interval,
                "fn": fn,
                "cancelled": False,
                "started": False,
            }

            class _FakeTimerObj:
                daemon = True

                def start(self_inner):
                    timer["started"] = True

                def cancel(self_inner):
                    if not timer["cancelled"]:
                        timer["cancelled"] = True
                        sim["cancel_count"] += 1

            obj = _FakeTimerObj()
            obj.timer = timer
            sim["timers"].append(obj)
            return obj

        stack = ExitStack()
        stack.enter_context(patch("sys.platform", platform))
        stack.enter_context(patch("core.engine.threading.Timer", side_effect=make_timer))
        exec_action = stack.enter_context(patch("core.engine.execute_action"))
        sim["exec_action"] = exec_action

        def record_step(action):
            sim["emitted"].append(action)
            sim["emit_log"].append((round(sim["clock"] - sim["t0"], 4), action))

        stack.enter_context(patch(
            "core.engine.execute_hscroll_zoom_step", side_effect=record_step))
        sim["handlers"] = {
            MouseEvent.HSCROLL_LEFT: engine._make_hscroll_handler(
                left_action, MouseEvent.HSCROLL_LEFT),
            MouseEvent.HSCROLL_RIGHT: engine._make_hscroll_handler(
                right_action, MouseEvent.HSCROLL_RIGHT),
        }
        sim["stack"] = stack
        return sim

    def _sim_advance_to(self, sim, target_clock):
        # Fire due fake timers in due-time order until none remain <= target_clock.
        for _ in range(500):
            due = [t for t in sim["timers"] if not t.timer["cancelled"]
                   and t.timer["due"] <= target_clock + 1e-9]
            if not due:
                break
            due.sort(key=lambda t: t.timer["due"])
            chosen = due[0].timer
            chosen["cancelled"] = True
            sim["clock"] = chosen["due"]
            with patch("time.time", return_value=sim["clock"]):
                chosen["fn"]()
        else:
            self.fail("fake timer loop did not converge")
        sim["clock"] = max(sim["clock"], target_clock)

    def _sim_send(self, sim, dt, side, mag):
        t = sim["t0"] + dt
        self._sim_advance_to(sim, t)
        event_type = (MouseEvent.HSCROLL_LEFT if side == 'L'
                      else MouseEvent.HSCROLL_RIGHT)
        handler = sim["handlers"][event_type]
        with patch("time.time", return_value=t):
            handler(SimpleNamespace(
                event_type=event_type, raw_data=mag, timestamp=t))

    def _replay_zoom_trace(self, trace, left_action="zoom_in", right_action="zoom_out",
                           tail_s=1.5):
        sim = self._make_zoom_sim(left_action, right_action, platform="darwin")
        try:
            for dt, side, mag in trace:
                self._sim_send(sim, dt, side, mag)
            last_dt = trace[-1][0] if trace else 0.0
            self._sim_advance_to(sim, sim["t0"] + last_dt + tail_s)
            sim["exec_action"].assert_not_called()
            return list(sim["emitted"])
        finally:
            sim["stack"].close()

    def test_hscroll_zoom_replay_real_accel_off_capture_one_step_per_click(self):
        emitted = self._replay_zoom_trace(self._REAL_ACCEL_OFF_TRACE)
        self.assertEqual(
            emitted,
            ["zoom_out"] * 5 + ["zoom_in"] * 5 + ["zoom_out"] * 2 + ["zoom_in"] * 2,
            emitted,
        )

    def test_hscroll_zoom_respects_swapped_mappings(self):
        swapped = self._replay_zoom_trace(
            self._REAL_ACCEL_OFF_TRACE,
            left_action="zoom_out",
            right_action="zoom_in",
        )
        self.assertEqual(
            swapped,
            ["zoom_in"] * 5 + ["zoom_out"] * 5 + ["zoom_in"] * 2 + ["zoom_out"] * 2,
            swapped,
        )

    def test_hscroll_zoom_real_bounce_run_never_triggers_zoom_in(self):
        # Two L clicks close an L run, then pure slow zoom_out roll interrupted
        # by -0.1 bounce ticks. After the initial 2 L clicks there must be ZERO
        # zoom_in steps, and all 8 R positions (including both bounced clicks)
        # must each produce exactly one zoom_out (none swallowed, none doubled).
        emitted = self._replay_zoom_trace(self._REAL_BOUNCE_RUN_TRACE)
        self.assertEqual(emitted, ["zoom_in"] * 2 + ["zoom_out"] * 8, emitted)

    def test_hscroll_zoom_default_accel_bounce_during_slow_roll(self):
        emitted = self._replay_zoom_trace(self._REAL_DEFAULT_ACCEL_AWAY_SLOW)
        self.assertNotIn("zoom_in", emitted, emitted)
        self.assertEqual(emitted, ["zoom_out"] * 5, emitted)

    def test_hscroll_zoom_lone_reverse_click_fires_once_after_hold(self):
        sim = self._make_zoom_sim()
        try:
            self._sim_send(sim, 0.0, 'R', 0.100006)
            self._sim_send(sim, 0.6, 'R', 0.100006)
            self.assertEqual(sim["emitted"], ["zoom_out", "zoom_out"])
            # Single slow reverse click with no follow-up travel:
            self._sim_send(sim, 1.8, 'L', 0.100006)
            # Flush timers well past the short hold window:
            self._sim_advance_to(sim, sim["t0"] + 3.0)
            self.assertEqual(
                sim["emitted"], ["zoom_out", "zoom_out", "zoom_in"], sim["emit_log"])
        finally:
            sim["stack"].close()

    def test_hscroll_zoom_reverse_double_click_both_fire(self):
        sim = self._make_zoom_sim()
        try:
            for dt, side in ((0.0, 'R'), (0.6, 'R'), (1.4, 'L'), (1.6, 'L')):
                self._sim_send(sim, dt, side, 0.100006)
            self._sim_advance_to(sim, sim["t0"] + 3.5)
            self.assertEqual(
                sim["emitted"],
                ["zoom_out", "zoom_out", "zoom_in", "zoom_in"],
                sim["emit_log"],
            )
        finally:
            sim["stack"].close()

    def test_hscroll_zoom_lone_delayed_tail_does_not_double_fire_slow_click(self):
        # Real capture showed one slow -0.1 click followed 155 ms later by a
        # -1.16 line smooth tail packet; old 80 ms cooldown emitted 2 presses.
        trace = [
            (0.000, 'L', 0.100006),
            (0.155, 'L', 1.1619),
        ]
        emitted = self._replay_zoom_trace(trace)
        self.assertEqual(emitted, ["zoom_in"], emitted)

    def test_hscroll_zoom_slow_direction_reversal_switches_cleanly(self):
        trace = [
            (0.0, 'R', 0.100006),
            (0.9, 'R', 0.100006),
            (1.8, 'L', 0.100006),
            (2.7, 'L', 0.100006),
            (3.6, 'R', 0.100006),
        ]
        emitted = self._replay_zoom_trace(trace)
        self.assertEqual(emitted, ["zoom_out", "zoom_out", "zoom_in", "zoom_in", "zoom_out"])

    def test_hscroll_zoom_timer_scheduled_and_stale_callback_ignored_after_reset(self):
        sim = self._make_zoom_sim()
        engine = sim["engine"]
        try:
            self._sim_send(sim, 0.0, 'R', 0.100006)
            self._sim_send(sim, 0.5, 'L', 0.100006)  # opposite -> hold timer scheduled
            active = [t for t in sim["timers"] if not t.timer["cancelled"]]
            self.assertTrue(active, "expected reversal hold timer to be scheduled")
            stale_fns = [t.timer["fn"] for t in sim["timers"]]
            emitted_before = list(sim["emitted"])

            # Rebinding / profile reset must cancel pending zoom timers.
            engine._reset_bindings()
            for fn in stale_fns:
                with patch("time.time", return_value=sim["clock"] + 1.0):
                    fn()
            self.assertEqual(sim["emitted"], emitted_before, sim["emit_log"])
            self.assertGreaterEqual(sim["cancel_count"], 1)
        finally:
            sim["stack"].close()

    def test_hscroll_zoom_emits_at_most_one_press_per_wheel_event(self):
        engine = self._make_engine(hscroll_threshold=0.1)
        left_h = engine._make_hscroll_handler("zoom_in", MouseEvent.HSCROLL_LEFT)
        right_h = engine._make_hscroll_handler("zoom_out", MouseEvent.HSCROLL_RIGHT)
        counts = []
        with (
            patch("sys.platform", "darwin"),
            patch("core.engine.execute_hscroll_zoom_step", create=True) as step_mock,
        ):
            for i in range(40):
                before = step_mock.call_count
                h = left_h if i % 7 < 5 else right_h
                et = MouseEvent.HSCROLL_LEFT if i % 7 < 5 else MouseEvent.HSCROLL_RIGHT
                h(SimpleNamespace(event_type=et, raw_data=6.8, timestamp=100.0 + i * 0.1))
                counts.append(step_mock.call_count - before)
        self.assertTrue(all(c <= 1 for c in counts), counts)

    def test_hscroll_zoom_non_macos_sends_single_step_per_notch(self):
        engine = self._make_engine(hscroll_threshold=0.1)
        left_h = engine._make_hscroll_handler("zoom_in")
        right_h = engine._make_hscroll_handler("zoom_out")
        emitted = []
        with (
            patch("sys.platform", "win32"),
            patch("core.engine.execute_hscroll_zoom_step", create=True) as step_mock,
            patch("core.engine.execute_action") as execute_action_mock,
        ):
            step_mock.side_effect = lambda action: emitted.append(action)
            for i, (event_type, h) in enumerate((
                (MouseEvent.HSCROLL_LEFT, left_h),
                (MouseEvent.HSCROLL_RIGHT, right_h),
                (MouseEvent.HSCROLL_LEFT, left_h),
                (MouseEvent.HSCROLL_RIGHT, right_h),
            )):
                h(SimpleNamespace(event_type=event_type, raw_data=120, timestamp=10.0 + i * 0.12))
        self.assertEqual(emitted, ["zoom_in", "zoom_out", "zoom_in", "zoom_out"])
        execute_action_mock.assert_not_called()

    def test_side_wheel_speed_reaches_the_hook(self):
        engine = self._make_engine()
        self.assertEqual(engine.hook.hscroll_speed, 1.0)
        engine.cfg["settings"]["hscroll_step_multiplier"] = 2.5
        engine._setup_hooks()
        self.assertEqual(engine.hook.hscroll_speed, 2.5)

    def test_hscroll_accumulates_fractional_mac_deltas(self):
        engine = self._make_engine()
        handler = engine._make_hscroll_handler("space_right")

        with patch("core.engine.execute_action") as execute_action_mock:
            handler(SimpleNamespace(
                event_type=MouseEvent.HSCROLL_RIGHT,
                raw_data=0.35,
                timestamp=2.00,
            ))
            handler(SimpleNamespace(
                event_type=MouseEvent.HSCROLL_RIGHT,
                raw_data=0.40,
                timestamp=2.02,
            ))
            handler(SimpleNamespace(
                event_type=MouseEvent.HSCROLL_RIGHT,
                raw_data=0.30,
                timestamp=2.04,
            ))

        self.assertEqual(execute_action_mock.call_count, 1)

    def test_default_hscroll_threshold_handles_m720_fractional_delta(self):
        engine = self._make_engine(hscroll_threshold=None)
        handler = engine._make_hscroll_handler("space_right")

        with patch("core.engine.execute_action") as execute_action_mock:
            handler(SimpleNamespace(
                event_type=MouseEvent.HSCROLL_RIGHT,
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

    def test_closing_while_the_mouse_connects_does_not_raise(self):
        engine = self._make_engine()
        real_start = threading.Thread.start

        def close_before_start(thread):
            if thread.name == "BatteryPoll":
                engine.stop()
            real_start(thread)

        with patch.object(threading.Thread, "start", close_before_start):
            engine._on_connection_change(True)
        self.assertFalse(engine._battery_poll_thread.is_alive()
                         and not engine._battery_poll_stop.is_set())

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


class EngineReloadMappingsConfigIdentityTests(unittest.TestCase):
    def _make_engine(self):
        from core.engine import Engine

        cfg = copy.deepcopy(DEFAULT_CONFIG)
        with (
            patch("core.engine.MouseHook", _FakeMouseHook),
            patch("core.engine.AppDetector", _FakeAppDetector),
            patch("core.engine.load_config", return_value=cfg),
        ):
            return Engine()

    def test_reload_mappings_updates_config_in_place(self):
        # Backend shares the Engine's live config dict; reload_mappings must
        # refresh that dict in place instead of rebinding self.cfg, which
        # would fork the two holders and resurrect the stale-copy overwrite
        # bug (language/start_at_login silently reverted on later saves).
        engine = self._make_engine()
        original_cfg = engine.cfg

        fresh_cfg = copy.deepcopy(DEFAULT_CONFIG)
        fresh_cfg["settings"]["language"] = "zh"
        with patch("core.engine.load_config", return_value=fresh_cfg):
            engine.reload_mappings()

        self.assertIs(engine.cfg, original_cfg)
        self.assertEqual(engine.cfg["settings"]["language"], "zh")


class EngineDesktopCycleTests(unittest.TestCase):
    def _make_engine(self):
        from core.engine import Engine

        cfg = copy.deepcopy(DEFAULT_CONFIG)
        with (
            patch("core.engine.MouseHook", _FakeMouseHook),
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
            patch("core.engine.MouseHook", _FakeMouseHook),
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

    def _make_hid(self, *, connected_device=None, dpi_result=True, smart_shift_result=True):
        return SimpleNamespace(
            connected_device=connected_device,
            read_battery=Mock(return_value=None),
            set_dpi=Mock(return_value=dpi_result),
            set_smart_shift=Mock(return_value=smart_shift_result),
            smart_shift_supported=True,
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
            read_battery=Mock(return_value=None),
            read_smart_shift=Mock(return_value={"mode": "ratchet", "enabled": False, "threshold": 25}),
        )

        # Pin the idle time: the real value on macOS / Windows is the machine's
        # own, and polling is skipped once nobody has touched it for a minute.
        with patch("core.engine._system_idle_seconds", return_value=0.0):
            engine._battery_poll_loop(stop_event)

        engine.hook._hid_gesture.read_battery.assert_called_once_with()
        engine.hook._hid_gesture.read_smart_shift.assert_not_called()

    def test_battery_poll_only_reads_battery_on_connect_while_frontend_hidden(self):
        engine = self._make_engine()
        stop_event = Mock()
        stop_event.is_set.return_value = False
        stop_event.wait.return_value = True
        engine.hook._hid_gesture = SimpleNamespace(
            connected_device=SimpleNamespace(name="MX Master 3S"),
            smart_shift_supported=True,
            read_battery=Mock(return_value=None),
            read_smart_shift=Mock(return_value={
                "mode": "ratchet",
                "enabled": False,
                "threshold": 25,
            }),
        )

        engine._battery_poll_loop(stop_event)

        engine.hook._hid_gesture.read_battery.assert_called_once_with()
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
            read_battery=Mock(return_value=None),
            read_smart_shift=Mock(return_value={
                "mode": "ratchet",
                "enabled": False,
                "threshold": 25,
            }),
        )

        with patch("core.engine._system_idle_seconds", return_value=120.0):
            engine._battery_poll_loop(stop_event)

        engine.hook._hid_gesture.read_battery.assert_called_once_with()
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
            read_battery=Mock(return_value=(50, False)),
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

        engine.hook._hid_gesture.read_battery.assert_called_once_with()
        engine.hook._hid_gesture.read_smart_shift.assert_called_once_with()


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
            patch("core.engine.MouseHook", _FakeMouseHook),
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
