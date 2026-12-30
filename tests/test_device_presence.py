"""Presence detection for non-HID++ mice (core/device_presence.py)."""

import time
import unittest

from core.device_presence import (
    DevicePresenceWatcher,
    enumerate_mouse_devices,
    find_preview_device_info,
    match_present_profile,
)
from core.device_profiles import TECKNET_MS029_PROFILE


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
        for _ in range(100):
            if events:
                break
            time.sleep(0.02)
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


class PreviewDeviceInfoTests(unittest.TestCase):
    def test_returns_profile_device_info_for_supported_mouse(self):
        info = find_preview_device_info(
            enumerate_fn=lambda: [_tecknet_info(product_string="TK-MS029 BT1")]
        )

        self.assertIsNotNone(info)
        self.assertEqual(info.key, "tecknet_ms029")
        self.assertEqual(info.display_name, "Tecknet MS029 Mouse")
        self.assertEqual(info.ui_layout, "tecknet_ms029")
        self.assertEqual(
            tuple(info.supported_buttons), TECKNET_MS029_PROFILE.buttons
        )

    def test_returns_none_for_unknown_mouse_or_trackpad(self):
        info = find_preview_device_info(
            enumerate_fn=lambda: [
                _tecknet_info(vendor=0x046D, product=0xC52B, product_string="Trackpad"),
                _tecknet_info(vendor=0x1234, product=0x5678, product_string="Unknown mouse"),
            ]
        )

        self.assertIsNone(info)


if __name__ == "__main__":
    unittest.main()
