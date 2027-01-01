"""Vendor-agnostic device profiles for non-HID++ mice (core/device_profiles.py)."""

import unittest

from core.config import BUTTON_NAMES, BUTTON_TO_EVENTS
from core.device_profiles import (
    DEVICE_PROFILES,
    GENERIC_MOUSE_PROFILE,
    TECKNET_GM011_PROFILE,
    TECKNET_MS029_PROFILE,
    dongle_profiles,
    iter_device_profiles,
    profile_supports_controls,
    profile_to_device_info,
    resolve_device_profile,
)
from core.hid_descriptor import parse_descriptor
from tests.test_hid_descriptor import (
    TECKNET_2_4G_DESCRIPTOR,
    TECKNET_GM011_DESCRIPTOR,
    THREE_BUTTON_MOUSE_DESCRIPTOR,
    build_button_descriptor,
)


class DeviceProfileRegistryTests(unittest.TestCase):
    def test_tecknet_is_profiled_by_verified_product_id(self):
        self.assertEqual(TECKNET_MS029_PROFILE.vendor_ids, (0x25A7,))
        self.assertEqual(TECKNET_MS029_PROFILE.product_ids, (0xFAA0,))
        for name in ("USB Gaming Mouse", "TK-MS029 BT1", ""):
            with self.subTest(product_id=hex(0xFAA0), product_name=name):
                profile = resolve_device_profile(
                    vendor_id=0x25A7, product_id=0xFAA0, product_name=name
                )
                self.assertIs(profile, TECKNET_MS029_PROFILE)
                self.assertEqual(profile.key, "tecknet_ms029")

    def test_unverified_beken_pids_in_0x2510_0x2580_range_are_rejected(self):
        for pid in range(0x2510, 0x2581):
            with self.subTest(product_id=hex(pid)):
                self.assertIsNone(
                    resolve_device_profile(
                        vendor_id=0x25A7,
                        product_id=pid,
                        product_name="Wireless Mouse",
                    )
                )
        for pid in (0x250F, 0x2581, 0xC52B, 0xFFFF):
            self.assertIsNone(
                resolve_device_profile(
                    vendor_id=0x25A7,
                    product_id=pid,
                    product_name="Wireless Mouse",
                )
            )

    def test_tecknet_is_profiled_by_vendor_and_name_when_pid_unknown(self):
        self.assertEqual(TECKNET_MS029_PROFILE.name_patterns, ("tk-ms029",))
        for name in ("Tecknet TK-MS029", "TK-MS029", "TK-MS029 BT1", "  TECKNET  TK-MS029  "):
            with self.subTest(product_name=name):
                profile = resolve_device_profile(
                    vendor_id=0x25A7, product_id=0x9999, product_name=name
                )
                self.assertIs(profile, TECKNET_MS029_PROFILE)

    def test_broad_tecknet_or_other_model_names_are_rejected(self):
        self.assertEqual(TECKNET_MS029_PROFILE.name_patterns, ("tk-ms029",))
        for name in (
            "tecknet",
            "Tecknet",
            "tecknet optical mouse",
            "Tecknet Wireless Mouse",
            "tk-ms0",
            "TK-MS050",
            "TK-MS030",
            "Wireless Mouse",
            "",
            None,
        ):
            with self.subTest(product_name=name):
                self.assertIsNone(
                    resolve_device_profile(
                        vendor_id=0x25A7, product_id=0x9999, product_name=name
                    )
                )
                self.assertFalse(
                    TECKNET_MS029_PROFILE.matches(
                        vendor_id=0x25A7, product_id=0x9999, product_name=name
                    )
                )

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

    def test_unverified_bekin_pid_and_generic_name_are_rejected(self):
        from core import mouse_hook_linux

        device = self._device(0x25A7, 0x2510, "Wireless Mouse")

        self.assertFalse(mouse_hook_linux._is_supported_evdev_vendor(device))

    def test_device_without_info_is_rejected(self):
        from core import mouse_hook_linux

        class _Device:
            name = "mystery"
            info = None

        self.assertFalse(mouse_hook_linux._is_supported_evdev_vendor(_Device()))


class TecknetDongleMatchTests(unittest.TestCase):
    """The same mouse behind its 2.4G receiver (PID 0xFA61, "2.4G Receiver")."""

    def test_dongle_pid_is_declared(self):
        self.assertEqual(TECKNET_MS029_PROFILE.dongle_product_ids, (0xFA61,))
        self.assertEqual(
            dongle_profiles(0x25A7, 0xFA61), (TECKNET_MS029_PROFILE,)
        )
        self.assertEqual(dongle_profiles(0x25A7, 0xFAA0), ())
        self.assertEqual(dongle_profiles(0x1234, 0xFA61), ())

    def test_dongle_pid_alone_is_not_enough(self):
        self.assertIsNone(
            resolve_device_profile(
                vendor_id=0x25A7,
                product_id=0xFA61,
                product_name="2.4G Receiver",
            )
        )

    def test_dongle_matches_when_descriptor_has_the_advertised_controls(self):
        for descriptor in (
            TECKNET_2_4G_DESCRIPTOR,
            parse_descriptor(TECKNET_2_4G_DESCRIPTOR),
        ):
            with self.subTest(descriptor=type(descriptor).__name__):
                profile = resolve_device_profile(
                    vendor_id=0x25A7,
                    product_id=0xFA61,
                    product_name="2.4G Receiver",
                    descriptor=descriptor,
                )
                self.assertIs(profile, TECKNET_MS029_PROFILE)

    def test_dongle_with_three_button_mouse_is_not_claimed(self):
        self.assertIsNone(
            resolve_device_profile(
                vendor_id=0x25A7,
                product_id=0xFA61,
                product_name="2.4G Receiver",
                descriptor=THREE_BUTTON_MOUSE_DESCRIPTOR,
            )
        )

    def test_dongle_rejects_three_button_mouse_with_padded_usage_max_and_ac_pan(self):
        for usage_max in (5, 8):
            with self.subTest(usage_max=usage_max):
                descriptor = build_button_descriptor(3, 1, usage_max)
                self.assertIsNone(
                    resolve_device_profile(
                        vendor_id=0x25A7,
                        product_id=0xFA61,
                        product_name="2.4G Receiver",
                        descriptor=descriptor,
                    )
                )

    def test_profile_supports_controls(self):
        five_button = parse_descriptor(TECKNET_2_4G_DESCRIPTOR)
        three_button = parse_descriptor(THREE_BUTTON_MOUSE_DESCRIPTOR)
        self.assertTrue(
            profile_supports_controls(TECKNET_MS029_PROFILE, five_button)
        )
        # No AC Pan usage: five buttons alone are not the Tecknet.
        self.assertFalse(
            profile_supports_controls(TECKNET_MS029_PROFILE, three_button)
        )
        self.assertFalse(profile_supports_controls(TECKNET_MS029_PROFILE, None))
        self.assertTrue(
            profile_supports_controls(GENERIC_MOUSE_PROFILE, five_button)
        )
        self.assertFalse(
            profile_supports_controls(GENERIC_MOUSE_PROFILE, three_button)
        )


class TecknetGm011DongleMatchTests(unittest.TestCase):
    """The TK-GM011 behind its own receiver (VID 0x32C2 / PID 0x0027)."""

    def test_gm011_declares_the_receiver_ids(self):
        self.assertEqual(TECKNET_GM011_PROFILE.vendor_ids, (0x32C2,))
        self.assertEqual(TECKNET_GM011_PROFILE.dongle_product_ids, (0x0027,))
        # No direct product id and no name pattern: the receiver string is the
        # generic "2.4G Wireless Receiver", so only the descriptor can prove
        # which mouse is paired to it.
        self.assertEqual(TECKNET_GM011_PROFILE.product_ids, ())
        self.assertEqual(TECKNET_GM011_PROFILE.name_patterns, ())
        self.assertEqual(
            dongle_profiles(0x32C2, 0x0027), (TECKNET_GM011_PROFILE,)
        )
        self.assertEqual(dongle_profiles(0x1234, 0x0027), ())
        self.assertEqual(dongle_profiles(0x32C2, 0xFAA0), ())

    def test_receiver_id_alone_is_not_enough(self):
        self.assertIsNone(
            resolve_device_profile(
                vendor_id=0x32C2,
                product_id=0x0027,
                product_name="2.4G Wireless Receiver",
            )
        )

    def test_receiver_matches_when_descriptor_declares_the_side_buttons(self):
        for descriptor in (
            TECKNET_GM011_DESCRIPTOR,
            parse_descriptor(TECKNET_GM011_DESCRIPTOR),
        ):
            with self.subTest(descriptor=type(descriptor).__name__):
                profile = resolve_device_profile(
                    vendor_id=0x32C2,
                    product_id=0x0027,
                    product_name="2.4G Wireless Receiver",
                    descriptor=descriptor,
                )
                self.assertIs(profile, TECKNET_GM011_PROFILE)

    def test_three_button_mouse_behind_the_receiver_is_not_claimed(self):
        # The receiver's id is shared: only the descriptor may claim the mouse,
        # and a 3-button mouse has no xbutton1/xbutton2 to remap.
        for usage_max in (3, 5, 8):
            with self.subTest(usage_max=usage_max):
                descriptor = build_button_descriptor(3, 1, usage_max)
                self.assertIsNone(
                    resolve_device_profile(
                        vendor_id=0x32C2,
                        product_id=0x0027,
                        product_name="2.4G Wireless Receiver",
                        descriptor=descriptor,
                    )
                )

    def test_gm011_claims_only_the_buttons_the_mouse_actually_sends(self):
        # Live reports from the receiver: buttons 1-3 are left/right/wheel click,
        # 4 is Back, 5 is Forward.  The Fire button is a firmware triple left
        # click, DPI and lighting buttons never reach the host, and the declared
        # AC Pan usage is never emitted (no horizontal wheel).
        self.assertEqual(
            TECKNET_GM011_PROFILE.buttons, ("middle", "xbutton1", "xbutton2")
        )
        for absent in (
            "hscroll_left",
            "hscroll_right",
            "dpi_switch",
            "gesture",
            "mode_shift",
            "smart_shift",
        ):
            self.assertNotIn(absent, TECKNET_GM011_PROFILE.buttons)
        self.assertEqual(TECKNET_GM011_PROFILE.ui_layout, "tecknet_gm011")
        # S203 sensor: six on-device levels from 800, up to 12800 (metadata only).
        self.assertEqual(TECKNET_GM011_PROFILE.dpi_min, 800)
        self.assertEqual(TECKNET_GM011_PROFILE.dpi_max, 12800)
        self.assertFalse(TECKNET_GM011_PROFILE.hidpp)
        self.assertFalse(TECKNET_GM011_PROFILE.supports_dpi)
        self.assertFalse(TECKNET_GM011_PROFILE.supports_battery)
        self.assertFalse(TECKNET_GM011_PROFILE.supports_gesture)

    def test_gm011_is_registered_and_reports_the_expected_device_info(self):
        self.assertIn(TECKNET_GM011_PROFILE, DEVICE_PROFILES)
        info = profile_to_device_info(
            TECKNET_GM011_PROFILE,
            vendor_id=0x32C2,
            product_id=0x0027,
            product_name="2.4G Wireless Receiver",
            transport="USB",
        )
        self.assertEqual(info.key, "tecknet_gm011")
        self.assertEqual(info.display_name, "Tecknet GM011 Mouse")
        self.assertEqual(info.ui_layout, "tecknet_gm011")
        self.assertEqual(
            info.supported_buttons, ("middle", "xbutton1", "xbutton2")
        )
        self.assertEqual(info.gesture_cids, ())
        self.assertFalse(info.has_hires_wheel)
        self.assertFalse(info.has_thumbwheel)

    def test_ms029_dongle_is_still_only_the_ms029(self):
        # The two receivers are different ids: neither profile may claim the
        # other's dongle, even when the descriptor on the wire is the GM011's.
        self.assertEqual(dongle_profiles(0x25A7, 0xFA61), (TECKNET_MS029_PROFILE,))
        self.assertEqual(
            resolve_device_profile(
                vendor_id=0x25A7,
                product_id=0xFA61,
                product_name="2.4G Receiver",
                descriptor=TECKNET_GM011_DESCRIPTOR,
            ),
            TECKNET_MS029_PROFILE,
        )
        # ...and the GM011 receiver is not claimed without its descriptor.
        self.assertIsNone(
            resolve_device_profile(
                vendor_id=0x32C2,
                product_id=0x0027,
                product_name="2.4G Wireless Receiver",
                descriptor=None,
            )
        )


if __name__ == "__main__":
    unittest.main()
