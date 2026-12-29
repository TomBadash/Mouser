"""Vendor-agnostic device profiles for non-HID++ mice (core/device_profiles.py)."""

import unittest

from core.config import BUTTON_NAMES, BUTTON_TO_EVENTS
from core.device_profiles import (
    DEVICE_PROFILES,
    GENERIC_MOUSE_PROFILE,
    TECKNET_MS029_PROFILE,
    iter_device_profiles,
    profile_to_device_info,
    resolve_device_profile,
)


class DeviceProfileRegistryTests(unittest.TestCase):
    def test_tecknet_is_profiled_by_vendor_and_product_id(self):
        for pid in (0xFAA0, 0x2510, 0x2520, 0x2580):
            with self.subTest(product_id=hex(pid)):
                profile = resolve_device_profile(
                    vendor_id=0x25A7, product_id=pid, product_name="USB Gaming Mouse"
                )
                self.assertIs(profile, TECKNET_MS029_PROFILE)
                self.assertEqual(profile.key, "tecknet_ms029")

    def test_tecknet_is_profiled_by_vendor_and_name_when_pid_unknown(self):
        for name in ("Tecknet TK-MS029", "tecknet optical mouse", "TK-MS029"):
            with self.subTest(product_name=name):
                profile = resolve_device_profile(
                    vendor_id=0x25A7, product_id=0x9999, product_name=name
                )
                self.assertIs(profile, TECKNET_MS029_PROFILE)

    def test_name_alone_never_matches_across_vendors(self):
        # Same product string, different vendor -> not our device.
        self.assertIsNone(
            resolve_device_profile(
                vendor_id=0x1234, product_id=0x0001, product_name="Tecknet TK-MS029"
            )
        )

    def test_logitech_devices_are_not_claimed_by_the_profile_registry(self):
        # The Logitech catalog owns these; the profile registry must stay out.
        self.assertIsNone(
            resolve_device_profile(
                vendor_id=0x046D, product_id=0xB034, product_name="MX Master 3S"
            )
        )

    def test_unknown_device_resolves_to_none(self):
        self.assertIsNone(resolve_device_profile(vendor_id=0x0000))
        self.assertIsNone(
            resolve_device_profile(vendor_id=0x1B1C, product_id=0x1B3C)
        )

    def test_missing_or_malformed_vendor_is_not_matched(self):
        self.assertIsNone(resolve_device_profile(vendor_id=None, product_id=0xFAA0))
        self.assertIsNone(resolve_device_profile(vendor_id="not-a-number"))

    def test_profiles_only_use_known_config_button_keys(self):
        for profile in iter_device_profiles():
            for button in profile.buttons:
                with self.subTest(profile=profile.key, button=button):
                    self.assertIn(button, BUTTON_NAMES)
                    self.assertIn(button, BUTTON_TO_EVENTS)

    def test_tecknet_claims_no_hidpp_only_capability(self):
        self.assertFalse(TECKNET_MS029_PROFILE.hidpp)
        self.assertFalse(TECKNET_MS029_PROFILE.supports_gesture)
        self.assertFalse(TECKNET_MS029_PROFILE.supports_dpi)
        self.assertFalse(TECKNET_MS029_PROFILE.supports_battery)
        self.assertNotIn("gesture", TECKNET_MS029_PROFILE.buttons)

    def test_tecknet_profile_advertises_only_buttons_the_mouse_sends(self):
        # Verified against the TK-MS029 report descriptor: 5 button bits, where
        # buttons 4 and 5 are the two side buttons (xbutton1/2), plus one AC
        # Pan usage for the side scroll wheel (hscroll).  There is no sixth
        # button event, so dpi_switch must not be claimed, and the mouse has no
        # gesture button.
        self.assertEqual(
            TECKNET_MS029_PROFILE.buttons,
            ("middle", "xbutton1", "xbutton2", "hscroll_left", "hscroll_right"),
        )
        self.assertNotIn("dpi_switch", TECKNET_MS029_PROFILE.buttons)
        self.assertNotIn("gesture", TECKNET_MS029_PROFILE.buttons)
        self.assertEqual(TECKNET_MS029_PROFILE.dpi_max, 4800)
        self.assertEqual(TECKNET_MS029_PROFILE.ui_layout, "tecknet_ms029")

    def test_generic_profile_claims_only_universal_buttons(self):
        self.assertEqual(
            set(GENERIC_MOUSE_PROFILE.buttons), {"middle", "xbutton1", "xbutton2"}
        )
        self.assertNotIn(GENERIC_MOUSE_PROFILE, DEVICE_PROFILES)
        self.assertEqual(GENERIC_MOUSE_PROFILE.vendor_ids, ())


class ProfileToDeviceInfoTests(unittest.TestCase):
    def test_device_info_shape_matches_engine_expectations(self):
        info = profile_to_device_info(
            TECKNET_MS029_PROFILE,
            vendor_id=0x25A7,
            product_id=0xFAA0,
            product_name="Tecknet TK-MS029",
            transport="USB",
        )
        self.assertEqual(info.key, "tecknet_ms029")
        self.assertEqual(info.display_name, "Tecknet MS029 Mouse")
        self.assertEqual(info.product_id, 0xFAA0)
        self.assertEqual(info.transport, "USB")
        self.assertEqual(info.ui_layout, "tecknet_ms029")
        self.assertEqual(
            info.supported_buttons,
            ("middle", "xbutton1", "xbutton2", "hscroll_left", "hscroll_right"),
        )

    def test_device_info_has_no_hidpp_capabilities(self):
        info = profile_to_device_info(TECKNET_MS029_PROFILE, product_id=0xFAA0)
        self.assertEqual(info.gesture_cids, ())
        self.assertFalse(info.has_hires_wheel)
        self.assertFalse(info.has_thumbwheel)
        self.assertFalse(info.gesture_via_sense_panel)
        self.assertIsNone(info.active_gesture_cid)
        self.assertFalse(info.capability_inventory.has_reprog_controls)

    def test_device_info_falls_back_to_profile_name_when_product_string_missing(self):
        info = profile_to_device_info(TECKNET_MS029_PROFILE, product_id=0xFAA0)
        self.assertEqual(info.product_name, TECKNET_MS029_PROFILE.display_name)


class LinuxEvdevVendorGateTests(unittest.TestCase):
    """core/mouse_hook_linux.py must accept profiled non-Logitech vendors."""

    @staticmethod
    def _device(vendor, product, name):
        class _Info:
            pass

        class _Device:
            pass

        info = _Info()
        info.vendor = vendor
        info.product = product
        device = _Device()
        device.info = info
        device.name = name
        return device

    def test_profiled_non_logitech_mouse_is_accepted(self):
        from core import mouse_hook_linux

        device = self._device(0x25A7, 0xFAA0, "Tecknet TK-MS029")

        self.assertTrue(mouse_hook_linux._is_supported_evdev_vendor(device))

    def test_logitech_is_still_accepted(self):
        from core import mouse_hook_linux

        device = self._device(0x046D, 0xB034, "MX Master 3S")

        self.assertTrue(mouse_hook_linux._is_supported_evdev_vendor(device))

    def test_unknown_vendor_is_still_rejected(self):
        from core import mouse_hook_linux

        device = self._device(0x1B1C, 0x1B3C, "Corsair Mouse")

        self.assertFalse(mouse_hook_linux._is_supported_evdev_vendor(device))

    def test_device_without_info_is_rejected(self):
        from core import mouse_hook_linux

        class _Device:
            name = "mystery"
            info = None

        self.assertFalse(mouse_hook_linux._is_supported_evdev_vendor(_Device()))


if __name__ == "__main__":
    unittest.main()
