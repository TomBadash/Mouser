"""Presence detection and hidapi serialization tests (core/device_presence.py)."""

import threading
import time
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from core import device_presence as _device_presence
from core import hid_gesture as _hid_gesture
from core.device_presence import (
    DEFAULT_POLL_INTERVAL_S,
    DevicePresenceWatcher,
    enumerate_mouse_devices,
    match_present_profile,
)
from core.device_profiles import TECKNET_MS029_PROFILE
from core.hid_descriptor import parse_descriptor
from core.mouse_hook_base import BaseMouseHook
from tests.test_hid_descriptor import (
    TECKNET_2_4G_DESCRIPTOR,
    THREE_BUTTON_MOUSE_DESCRIPTOR,
)


def _tecknet_info(vendor=0x25A7, product=0xFAA0, product_string="Tecknet TK-MS029",
                  usage_page=0x01, usage=0x02, path=b"usb-1"):
    return {
        "vendor_id": vendor,
        "product_id": product,
        "product_string": product_string,
        "transport": "USB",
        "path": path,
        "usage_page": usage_page,
        "usage": usage,
    }


def _wait_until(predicate, timeout=1.5, step=0.02):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return True
        time.sleep(step)
    return bool(predicate())


class _RecordingPool:
    """Drop-in _AutoreleasePool double recording enter/exit and active depth."""

    instances = []

    def __init__(self):
        self.entered = 0
        self.exited = 0
        self.active = 0
        _RecordingPool.instances.append(self)

    def __enter__(self):
        self.entered += 1
        self.active += 1
        return self

    def __exit__(self, exc_type, exc, tb):
        self.active -= 1
        self.exited += 1
        return False


class EnumerateMouseDevicesTests(unittest.TestCase):
    def test_keeps_mouse_usage_collections(self):
        refs = enumerate_mouse_devices(lambda: [_tecknet_info()])

        self.assertEqual(len(refs), 1)
        self.assertEqual(refs[0].vendor_id, 0x25A7)
        self.assertEqual(refs[0].product_id, 0xFAA0)
        self.assertEqual(refs[0].product_string, "Tecknet TK-MS029")

    def test_drops_keyboard_collections_sharing_the_vendor(self):
        refs = enumerate_mouse_devices(
            lambda: [_tecknet_info(usage_page=0x01, usage=0x06)]
        )

        self.assertEqual(refs, [])

    def test_keeps_interfaces_without_usage_metadata(self):
        # Some platforms report 0/0; matching still happens on vendor+product.
        refs = enumerate_mouse_devices(
            lambda: [_tecknet_info(usage_page=0, usage=0)]
        )

        self.assertEqual(len(refs), 1)

    def test_dedupes_repeated_interfaces(self):
        refs = enumerate_mouse_devices(
            lambda: [_tecknet_info(), _tecknet_info(), _tecknet_info(path=b"usb-2")]
        )

        self.assertEqual(len(refs), 2)

    def test_drops_entries_without_ids(self):
        refs = enumerate_mouse_devices(
            lambda: [{"vendor_id": 0, "product_id": 0, "usage_page": 1, "usage": 2}]
        )

        self.assertEqual(refs, [])

    def test_returns_empty_when_enumeration_raises(self):
        def boom():
            raise RuntimeError("hidapi exploded")

        self.assertEqual(enumerate_mouse_devices(boom), [])


class EnumerationSerializationTests(unittest.TestCase):
    """All device_presence hidapi enumeration runs under the shared lock + pool."""

    def setUp(self):
        self.lock = _hid_gesture.HID_API_SERIAL_LOCK

    def test_shared_lock_is_process_wide_rlock(self):
        from core import hid_gesture, device_presence

        self.assertIs(hid_gesture.HID_API_SERIAL_LOCK, self.lock)
        self.assertIs(device_presence._hid_gesture.HID_API_SERIAL_LOCK, self.lock)
        # RLock is reentrant on the owning thread (must not self-deadlock).
        with self.lock:
            with self.lock:
                self.assertTrue(self.lock._is_owned())

    def test_lock_is_held_during_enumeration_and_released_after(self):
        observed = []

        def fake_enumerate():
            observed.append(self.lock._is_owned())
            return [_tecknet_info()]

        self.assertFalse(self.lock._is_owned())
        refs = enumerate_mouse_devices(fake_enumerate)
        self.assertEqual(observed, [True])
        self.assertEqual(len(refs), 1)
        self.assertFalse(self.lock._is_owned())

    def test_enumeration_mutually_excludes_with_another_lock_holder(self):
        entered_fn = threading.Event()
        results = []

        def fake_enumerate():
            entered_fn.set()
            return [_tecknet_info()]

        def worker():
            results.append(enumerate_mouse_devices(fake_enumerate))

        with self.lock:
            t = threading.Thread(target=worker, daemon=True)
            t.start()
            # Give the worker time to reach the lock acquisition.
            time.sleep(0.15)
            self.assertFalse(
                entered_fn.is_set(),
                "enumerate_fn ran while another thread held HID_API_SERIAL_LOCK",
            )

        t.join(timeout=2.0)
        self.assertFalse(t.is_alive())
        self.assertTrue(entered_fn.is_set())
        self.assertEqual(len(results), 1)
        self.assertEqual(len(results[0]), 1)

    def test_autorelease_pool_wraps_enumerate_call_and_exits_on_error(self):
        _RecordingPool.instances = []
        seen_pool_active = []

        def fake_enumerate():
            seen_pool_active.extend(p.active for p in _RecordingPool.instances)
            return [_tecknet_info()]

        with patch.object(_hid_gesture, "_AutoreleasePool", _RecordingPool):
            refs = enumerate_mouse_devices(fake_enumerate)

        self.assertEqual(len(refs), 1)
        self.assertEqual(len(_RecordingPool.instances), 1)
        pool = _RecordingPool.instances[0]
        self.assertEqual(pool.entered, 1)
        self.assertEqual(pool.exited, 1)
        self.assertEqual(pool.active, 0)
        # Pool was active *while* enumerate_fn ran, not just before/after.
        self.assertEqual(seen_pool_active, [1])

        # Exceptions must not leak pool state or the lock.
        _RecordingPool.instances = []
        with patch.object(_hid_gesture, "_AutoreleasePool", _RecordingPool):
            self.assertEqual(
                enumerate_mouse_devices(lambda: (_ for _ in ()).throw(RuntimeError("x"))),
                [],
            )
        pool = _RecordingPool.instances[0]
        self.assertEqual((pool.entered, pool.exited, pool.active), (1, 1, 0))
        self.assertFalse(self.lock._is_owned())

    def test_match_pipeline_enumerates_under_lock_and_pool(self):
        _RecordingPool.instances = []
        observed = []

        def fake_enumerate():
            observed.append(
                (self.lock._is_owned(), any(p.active for p in _RecordingPool.instances))
            )
            return [_tecknet_info()]

        with patch.object(_hid_gesture, "_AutoreleasePool", _RecordingPool):
            matched = match_present_profile(
                enumerate_mouse_devices(fake_enumerate)
            )

        self.assertIsNotNone(matched)
        self.assertEqual(matched[0].key, "tecknet_ms029")
        self.assertEqual(observed, [(True, True)])
        self.assertFalse(self.lock._is_owned())


class HidGestureHidapiLockTests(unittest.TestCase):
    """HidGestureListener enumerate/open/open_path/close share the same lock."""

    def setUp(self):
        from core.hid_gesture import HidGestureListener

        self.listener_cls = HidGestureListener
        self.lock = _hid_gesture.HID_API_SERIAL_LOCK

    def test_vendor_hid_infos_enumerates_under_shared_lock(self):
        from core import hid_gesture

        observed = []
        raw = [{
            "vendor_id": 0x046D,
            "product_id": 0xB034,
            "usage_page": 0xFF00,
            "usage": 0x02,
            "transport": "USB",
            "path": b"/dev/hid0",
            "product_string": "MX Master 3S",
        }]

        class _FakeHid:
            @staticmethod
            def enumerate(vid, pid):
                observed.append((vid, pid, self.lock._is_owned()))
                return list(raw)

        with (
            patch.object(hid_gesture, "_hid", _FakeHid),
            patch.object(hid_gesture, "HIDAPI_OK", True),
            patch.object(hid_gesture, "_BACKEND_PREFERENCE", "hidapi"),
        ):
            infos = self.listener_cls._vendor_hid_infos()

        self.assertEqual(observed, [(hid_gesture.LOGI_VID, 0, True)])
        self.assertEqual(len(infos), 1)
        self.assertFalse(self.lock._is_owned())

    def test_listener_open_path_and_reconnect_cleanup_close_hold_shared_lock(self):
        from core import hid_gesture

        open_observed = []
        close_observed = []
        nonblock_observed = []

        lock = self.lock

        class _FakeDev:
            def open_path(self, path):
                open_observed.append((bytes(path), lock._is_owned()))

            def set_nonblocking(self, flag):
                nonblock_observed.append(lock._is_owned())

            def close(self):
                close_observed.append(lock._is_owned())

        class _FakeHidModule:
            @staticmethod
            def device():
                return _FakeDev()

        info = {
            "product_id": 0xB034,
            "product_string": "MX Master 3S",
            "usage_page": 0xFF00,
            "usage": 0x02,
            "path": b"hid-path-1",
            "transport": "USB",
        }
        lst = self.listener_cls()
        with (
            patch.object(hid_gesture, "_hid", _FakeHidModule),
            patch.object(hid_gesture, "HIDAPI_OK", True),
            patch.object(hid_gesture, "_HID_API_STYLE", "hidapi"),
            patch.object(hid_gesture, "_BACKEND_PREFERENCE", "hidapi"),
            patch.object(hid_gesture, "_load_last_device_cache", return_value={}),
            patch.object(self.listener_cls, "_vendor_hid_infos", return_value=[info]),
            patch.object(self.listener_cls, "_find_feature", return_value=None),
            patch.object(self.listener_cls, "_connects_without_reprog", return_value=False),
        ):
            result = lst._try_connect()

        self.assertFalse(result)
        # Opened and then closed the unprobed interface -- both under the lock.
        self.assertEqual(open_observed, [(b"hid-path-1", True)])
        self.assertEqual(nonblock_observed, [True])
        self.assertEqual(close_observed, [True])
        self.assertFalse(self.lock._is_owned())

    def test_listener_stop_closes_device_under_shared_lock(self):
        close_observed = []

        lock = self.lock

        class _FakeDev:
            def close(self):
                close_observed.append(lock._is_owned())

        lst = self.listener_cls()
        lst._dev = _FakeDev()
        with patch.object(self.listener_cls, "_undivert", return_value=None):
            lst.stop()

        self.assertEqual(close_observed, [True])
        self.assertIsNone(lst._dev)
        self.assertFalse(self.lock._is_owned())


class MatchPresentProfileTests(unittest.TestCase):
    def test_matches_tecknet_among_other_devices(self):
        other = _tecknet_info(vendor=0x1B1C, product=0x1B3C, product_string="Corsair")
        refs = enumerate_mouse_devices(lambda: [other, _tecknet_info()])

        matched = match_present_profile(refs)

        self.assertIsNotNone(matched)
        profile, ref = matched
        self.assertIs(profile, TECKNET_MS029_PROFILE)
        self.assertEqual(ref.product_id, 0xFAA0)

    def test_unknown_mouse_is_never_reported(self):
        refs = enumerate_mouse_devices(
            lambda: [_tecknet_info(vendor=0x1B1C, product=0x1B3C, product_string="Other")]
        )

        self.assertIsNone(match_present_profile(refs))

    def test_empty_enumeration_reports_nothing(self):
        self.assertIsNone(match_present_profile([]))

    def test_dongle_ref_matches_only_with_matching_descriptor(self):
        refs = enumerate_mouse_devices(
            lambda: [
                _tecknet_info(
                    product=0xFA61,
                    product_string="2.4G Receiver",
                    path=b"usb-dongle",
                )
            ]
        )
        good = parse_descriptor(TECKNET_2_4G_DESCRIPTOR)
        bad = parse_descriptor(THREE_BUTTON_MOUSE_DESCRIPTOR)

        matched = match_present_profile(refs, lambda ref: good)
        self.assertIsNotNone(matched)
        self.assertIs(matched[0], TECKNET_MS029_PROFILE)
        self.assertEqual(matched[1].product_id, 0xFA61)

        self.assertIsNone(match_present_profile(refs, lambda ref: bad))
        self.assertIsNone(match_present_profile(refs, lambda ref: None))

    def test_direct_id_match_wins_over_dongle(self):
        refs = enumerate_mouse_devices(
            lambda: [
                _tecknet_info(product=0xFA61, product_string="2.4G Receiver",
                              path=b"usb-dongle"),
                _tecknet_info(path=b"usb-ble"),
            ]
        )
        calls = []

        matched = match_present_profile(
            refs, lambda ref: calls.append(ref) or parse_descriptor(TECKNET_2_4G_DESCRIPTOR)
        )

        self.assertEqual(matched[1].path, b"usb-ble")
        self.assertEqual(calls, [])

    def test_descriptor_is_not_read_for_non_dongle_refs(self):
        refs = enumerate_mouse_devices(
            lambda: [
                _tecknet_info(vendor=0x1B1C, product=0x1B3C, product_string="Other")
            ]
        )
        calls = []

        self.assertIsNone(
            match_present_profile(
                refs,
                lambda ref: calls.append(ref)
                or parse_descriptor(TECKNET_2_4G_DESCRIPTOR),
            )
        )
        self.assertEqual(calls, [])


class DevicePresenceWatcherTests(unittest.TestCase):
    def _watcher(self, infos, events):
        def present(profile, ref):
            events.append(("present", profile.key))

        def gone(profile, ref):
            events.append(("gone", profile.key))

        return DevicePresenceWatcher(
            on_present=present,
            on_gone=gone,
            interval=0.05,
            enumerate_fn=lambda: list(infos),
        )

    def test_default_poll_interval_is_five_seconds(self):
        self.assertEqual(DEFAULT_POLL_INTERVAL_S, 5.0)
        watcher = DevicePresenceWatcher()
        self.assertEqual(watcher._interval, 5.0)

    def test_present_then_gone_transitions(self):
        infos = [_tecknet_info()]
        events = []
        watcher = self._watcher(infos, events)

        watcher.poll_once()
        self.assertEqual(events, [("present", "tecknet_ms029")])
        self.assertIs(watcher.present_profile, TECKNET_MS029_PROFILE)

        # Still present -> no duplicate callback.
        watcher.poll_once()
        self.assertEqual(events, [("present", "tecknet_ms029")])

        infos.clear()
        watcher.poll_once()
        self.assertEqual(
            events, [("present", "tecknet_ms029"), ("gone", "tecknet_ms029")]
        )
        self.assertIsNone(watcher.present_profile)

    def test_unknown_device_does_not_trigger_callbacks(self):
        events = []
        watcher = self._watcher(
            [_tecknet_info(vendor=0x1B1C, product=0x1B3C, product_string="Other")],
            events,
        )

        watch_result = watcher.poll_once()

        self.assertIsNone(watch_result)
        self.assertEqual(events, [])

    def test_thread_polls_and_stops(self):
        infos = [_tecknet_info()]
        events = []
        watcher = self._watcher(infos, events)

        self.assertTrue(watcher.start())
        try:
            self.assertTrue(_wait_until(lambda: bool(events)))
        finally:
            watcher.stop()

        self.assertEqual(events, [("present", "tecknet_ms029")])
        self.assertTrue(watcher._stop_event.is_set())
        self.assertIs(watcher.present_profile, TECKNET_MS029_PROFILE)

    def test_stop_is_idempotent(self):
        watcher = self._watcher([], [])

        watcher.stop()
        watcher.stop()

    def test_callback_errors_do_not_break_polling(self):
        def boom(profile, ref):
            raise RuntimeError("callback exploded")

        watcher = DevicePresenceWatcher(
            on_present=boom,
            interval=0.05,
            enumerate_fn=lambda: [_tecknet_info()],
        )

        # Must not raise.
        watcher.poll_once()
        self.assertIs(watcher.present_profile, TECKNET_MS029_PROFILE)

    def test_should_poll_false_skips_enumeration_while_logitech_connected(self):
        hook = BaseMouseHook()
        hook._hid_gesture = SimpleNamespace(connected_device=SimpleNamespace(name="MX Master 3S"))
        calls = []
        events = []

        watcher = DevicePresenceWatcher(
            on_present=lambda p, r: events.append(("present", p.key)),
            on_gone=lambda p, r: events.append(("gone", p.key)),
            interval=5.0,
            enumerate_fn=lambda: calls.append(1) or [_tecknet_info()],
            should_poll=lambda: not hook._hid_device_connected(),
        )

        self.assertTrue(watcher.start())
        try:
            time.sleep(0.2)
            # Zero hidapi enumerations while a Logitech HID++ mouse is connected.
            self.assertEqual(calls, [])
            self.assertEqual(events, [])

            # HID++ disconnects: should_poll turns True and wake() triggers a poll
            # immediately (long before the 5 s interval expires).
            t0 = time.monotonic()
            hook._hid_gesture = SimpleNamespace(connected_device=None)
            watcher.wake()
            self.assertTrue(_wait_until(lambda: bool(events), timeout=1.0))
            self.assertLess(time.monotonic() - t0, 1.0)
            self.assertGreaterEqual(len(calls), 1)
            self.assertEqual(events[0], ("present", "tecknet_ms029"))
        finally:
            watcher.stop()

    def test_should_poll_skip_preserves_present_profile_and_fires_no_gone(self):
        allow = {"value": False}
        present_now = {"value": True}
        gone_events = []
        calls = []

        def fake_enumerate():
            calls.append(1)
            return [_tecknet_info()] if present_now["value"] else []

        watcher = DevicePresenceWatcher(
            on_gone=lambda p, r: gone_events.append(p.key),
            interval=0.05,
            enumerate_fn=fake_enumerate,
            should_poll=lambda: allow["value"],
        )
        # Establish a present profile synchronously before starting the loop.
        watcher.poll_once()
        self.assertIs(watcher.present_profile, TECKNET_MS029_PROFILE)
        baseline_calls = len(calls)

        # Device disappears from HID, but polling is paused (e.g. Logitech
        # connected): the cached presence state must not be dropped/spammed.
        present_now["value"] = False
        self.assertTrue(watcher.start())
        try:
            time.sleep(0.2)
            self.assertEqual(len(calls), baseline_calls)
            self.assertEqual(gone_events, [])
            self.assertIs(watcher.present_profile, TECKNET_MS029_PROFILE)
        finally:
            watcher.stop()

    def test_should_poll_exception_is_treated_as_skip(self):
        calls = []

        def bad_should_poll():
            raise RuntimeError("callback failure")

        watcher = DevicePresenceWatcher(
            interval=0.05,
            enumerate_fn=lambda: calls.append(1) or [],
            should_poll=bad_should_poll,
        )
        self.assertTrue(watcher.start())
        try:
            time.sleep(0.15)
            self.assertEqual(calls, [])
        finally:
            watcher.stop()

    def test_wake_triggers_poll_immediately_without_waiting_interval(self):
        present = {"value": True}
        present_event = threading.Event()
        gone_event = threading.Event()

        watcher = DevicePresenceWatcher(
            on_present=lambda p, r: present_event.set(),
            on_gone=lambda p, r: gone_event.set(),
            interval=5.0,
            enumerate_fn=lambda: [_tecknet_info()] if present["value"] else [],
        )
        self.assertTrue(watcher.start())
        try:
            self.assertTrue(present_event.wait(1.0), "initial poll did not run on start")
            self.assertFalse(gone_event.is_set(), "watcher polled without wake within 5s window")
            present["value"] = False
            t0 = time.monotonic()
            watcher.wake()
            self.assertTrue(gone_event.wait(0.5), "wake() did not trigger poll promptly")
            self.assertLess(time.monotonic() - t0, 1.0)
        finally:
            watcher.stop()

    def test_stop_joins_promptly_despite_five_second_interval(self):
        watcher = DevicePresenceWatcher(interval=5.0, enumerate_fn=lambda: [])
        self.assertTrue(watcher.start())
        time.sleep(0.05)

        t0 = time.monotonic()
        watcher.stop()
        elapsed = time.monotonic() - t0

        self.assertLess(elapsed, 1.0)
        self.assertIsNone(watcher._thread)


class PollBackoffTests(unittest.TestCase):
    def test_empty_polls_back_off_up_to_thirty_seconds_and_reset_on_match(self):
        from core.device_presence import MAX_POLL_INTERVAL_S

        present = {"value": False}
        watcher = DevicePresenceWatcher(
            interval=5.0,
            enumerate_fn=lambda: [_tecknet_info()] if present["value"] else [],
        )
        waits = []

        def fake_wait(timeout):
            waits.append(timeout)
            if len(waits) == 5:
                present["value"] = True
            if len(waits) >= 7:
                watcher._stop_event.set()
            return False

        with patch.object(watcher._wake_event, "wait", side_effect=fake_wait):
            watcher._run()

        # 5 s base doubles on each empty poll up to 30 s, then resets on match.
        self.assertEqual(
            waits, [5.0, 10.0, 20.0, MAX_POLL_INTERVAL_S, 30.0, 5.0, 5.0]
        )

    def test_explicit_wake_resets_backoff_immediately(self):
        watcher = DevicePresenceWatcher(
            interval=5.0, enumerate_fn=lambda: []
        )
        waits = []

        def fake_wait(timeout):
            waits.append(timeout)
            if len(waits) == 3:
                watcher.wake()
                return True
            if len(waits) >= 4:
                watcher._stop_event.set()
            return False

        with patch.object(watcher._wake_event, "wait", side_effect=fake_wait):
            watcher._run()

        self.assertEqual(waits, [5.0, 10.0, 20.0, 5.0])

    def test_wake_from_input_resets_backoff_wait(self):
        watcher = DevicePresenceWatcher(
            interval=5.0, enumerate_fn=lambda: []
        )
        waits = []

        def fake_wait(timeout):
            waits.append(timeout)
            if len(waits) == 4:  # backed off to 30 s while mouse slept
                self.assertTrue(watcher.wake_from_input())
                return True
            if len(waits) >= 5:
                watcher._stop_event.set()
            return False

        with patch.object(watcher._wake_event, "wait", side_effect=fake_wait):
            watcher._run()

        self.assertEqual(waits, [5.0, 10.0, 20.0, 30.0, 5.0])

    def test_wake_from_input_wakes_real_sleeping_thread(self):
        calls = []
        watcher = DevicePresenceWatcher(
            interval=5.0,
            enumerate_fn=lambda: calls.append(time.monotonic()) or [],
        )
        self.assertTrue(watcher.start())
        try:
            self.assertTrue(_wait_until(lambda: len(calls) >= 1))
            self.assertTrue(watcher.wake_from_input())
            self.assertTrue(
                _wait_until(lambda: len(calls) >= 2, timeout=0.5),
                "wake_from_input() did not interrupt idle sleep promptly",
            )
        finally:
            watcher.stop()

    def test_wake_from_input_throttles_burst_and_skips_present_or_stopped(self):
        watcher = DevicePresenceWatcher(
            interval=5.0, enumerate_fn=lambda: []
        )
        self.assertTrue(watcher.wake_from_input(now=100.0))
        self.assertFalse(watcher.wake_from_input(now=100.2))
        self.assertFalse(watcher.wake_from_input(now=100.99))
        self.assertTrue(watcher.wake_from_input(now=101.0))

        present_watcher = DevicePresenceWatcher(
            interval=5.0, enumerate_fn=lambda: [_tecknet_info()]
        )
        present_watcher.poll_once()
        generation = present_watcher._wake_generation
        self.assertFalse(present_watcher.wake_from_input(now=200.0))
        self.assertEqual(present_watcher._wake_generation, generation)

        watcher.stop()
        self.assertFalse(watcher.wake_from_input(now=300.0))


class DescriptorCacheTests(unittest.TestCase):
    def setUp(self):
        _device_presence._descriptor_cache.clear()
        self.addCleanup(_device_presence._descriptor_cache.clear)

    def test_transient_open_failure_is_not_cached(self):
        for mode in ("raise", "empty"):
            with self.subTest(mode=mode):
                _device_presence._descriptor_cache.clear()
                calls = []

                def flaky_read(path):
                    calls.append(path)
                    if len(calls) == 1:
                        if mode == "raise":
                            raise OSError("receiver interface still busy")
                        return b""
                    return TECKNET_2_4G_DESCRIPTOR

                key = f"test-transient-{mode}".encode("utf-8")
                self.assertIsNone(
                    _device_presence._descriptor_controls(key, read_fn=flaky_read)
                )
                controls = _device_presence._descriptor_controls(
                    key, read_fn=flaky_read
                )
                self.assertIsNotNone(controls)
                self.assertEqual(controls.buttons, 5)
                self.assertEqual(calls, [key, key])

    def test_successful_descriptor_read_is_cached_within_ttl(self):
        calls = []

        def good_read(path):
            calls.append(path)
            return TECKNET_2_4G_DESCRIPTOR

        key = b"test-cached-success"
        first = _device_presence._descriptor_controls(key, read_fn=good_read)
        second = _device_presence._descriptor_controls(key, read_fn=good_read)
        self.assertIsNotNone(first)
        self.assertIs(first, second)
        self.assertEqual(calls, [key])


if __name__ == "__main__":
    unittest.main()
