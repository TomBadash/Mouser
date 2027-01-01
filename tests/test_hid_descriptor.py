import unittest

from core.hid_descriptor import (
    USAGE_AC_PAN,
    USAGE_PAGE_CONSUMER,
    USAGE_PAGE_GENERIC_DESKTOP,
    USAGE_WHEEL,
    parse_descriptor,
)

# Report descriptor captured from a real Tecknet TK-MS029 behind its 2.4G
# receiver (VID 0x25A7 / PID 0xFA61, "2.4G Receiver"): report ID 1, five
# buttons, 16-bit X/Y, wheel and Consumer AC Pan.
TECKNET_2_4G_DESCRIPTOR = bytes.fromhex(
    "05 01 09 02 a1 01 09 01 a1 00 85 01 05 09 19 01 29 05 15 00 25 01 75 01"
    " 95 05 81 02 75 03 95 01 81 03 05 01 09 30 09 31 16 00 80 26 ff 7f 75 10"
    " 95 02 81 06 c0 09 00 a1 00 09 38 15 81 25 7f 75 08 95 01 81 06 c0 09 00"
    " a1 00 05 0c 0a 38 02 15 81 25 7f 75 08 95 01 81 06 c0 c0"
)

# Report descriptor captured from a real Tecknet TK-GM011 behind its 2.4 GHz
# receiver (VID 0x32C2 / PID 0x0027, "2.4G Wireless Receiver", manufacturer
# "HS6219"): no report id, eight button bits, 12-bit X/Y, a wheel and a
# Consumer AC Pan usage.  The mouse emits buttons 1-5 only (and never AC Pan),
# which is why the profile claims just the wheel click and the two side pills.
TECKNET_GM011_DESCRIPTOR = bytes.fromhex(
    "05 01 09 02 a1 01 09 01 a1 00 05 09 19 01 29 08 15 00 25 01 95 08 75 01"
    " 81 02 05 01 09 30 09 31 16 01 f8 26 ff 07 75 0c 95 02 81 06 09 38 15 81"
    " 25 7f 75 08 95 01 81 06 05 0c 0a 38 02 95 01 81 06 c0 c0"
)

# Generic three-button office mouse: buttons 1-3, X/Y, wheel, nothing else.
THREE_BUTTON_MOUSE_DESCRIPTOR = bytes.fromhex(
    "05 01 09 02 a1 01 05 09 19 01 29 03 15 00 25 01 75 01 95 03 81 02 75 05"
    " 95 01 81 03 05 01 09 30 09 31 15 80 25 7f 75 08 95 02 81 06 05 01 09 38"
    " 15 81 25 7f 75 08 95 01 81 06 c0"
)


class ParseDescriptorTests(unittest.TestCase):
    def test_tecknet_dongle_descriptor(self):
        controls = parse_descriptor(TECKNET_2_4G_DESCRIPTOR)
        self.assertEqual(controls.buttons, 5)
        self.assertTrue(
            controls.has_usage(USAGE_PAGE_CONSUMER, USAGE_AC_PAN)
        )
        self.assertTrue(
            controls.has_usage(USAGE_PAGE_GENERIC_DESKTOP, USAGE_WHEEL)
        )

    def test_tecknet_gm011_dongle_descriptor(self):
        controls = parse_descriptor(TECKNET_GM011_DESCRIPTOR)
        self.assertEqual(controls.buttons, 8)
        self.assertTrue(
            controls.has_usage(USAGE_PAGE_CONSUMER, USAGE_AC_PAN)
        )
        self.assertTrue(
            controls.has_usage(USAGE_PAGE_GENERIC_DESKTOP, USAGE_WHEEL)
        )

    def test_three_button_mouse_descriptor(self):
        controls = parse_descriptor(THREE_BUTTON_MOUSE_DESCRIPTOR)
        self.assertEqual(controls.buttons, 3)
        self.assertFalse(
            controls.has_usage(USAGE_PAGE_CONSUMER, USAGE_AC_PAN)
        )
        self.assertTrue(
            controls.has_usage(USAGE_PAGE_GENERIC_DESKTOP, USAGE_WHEEL)
        )

    def test_empty_and_garbage_input_never_raise(self):
        self.assertEqual(parse_descriptor(b"").buttons, 0)
        self.assertEqual(parse_descriptor(None).buttons, 0)
        self.assertEqual(parse_descriptor(b"\x05\x01\x09").buttons, 0)
        # 4-byte item value running past the end of the buffer.
        self.assertEqual(parse_descriptor(b"\x0b\x01\x02").buttons, 0)

    def test_only_input_items_count(self):
        # Feature report declaring 8 buttons must not be counted as buttons.
        descriptor = bytes.fromhex(
            "05 09 19 01 29 08 75 01 95 08 b1 02 19 01 29 02 81 02"
        )
        controls = parse_descriptor(descriptor)
        self.assertEqual(controls.buttons, 2)


def build_button_descriptor(report_count, usage_min, usage_max, with_ac_pan=True):
    """Build a minimal button Input report descriptor with optional AC Pan."""
    items = [
        0x05, 0x01,          # Usage Page (Generic Desktop)
        0x09, 0x02,          # Usage (Mouse)
        0xA1, 0x01,          # Collection (Application)
        0x05, 0x09,          # Usage Page (Button)
        0x19, usage_min,     # Usage Minimum
        0x29, usage_max,     # Usage Maximum
        0x15, 0x00,          # Logical Minimum (0)
        0x25, 0x01,          # Logical Maximum (1)
        0x75, 0x01,          # Report Size (1)
        0x95, report_count,  # Report Count
        0x81, 0x02,          # Input (Data, Var, Abs)
    ]
    if with_ac_pan:
        items += [
            0x05, 0x0C,          # Usage Page (Consumer)
            0x0A, 0x38, 0x02,    # Usage (AC Pan, 0x0238)
            0x15, 0x81,          # Logical Minimum (-127)
            0x25, 0x7F,          # Logical Maximum (127)
            0x75, 0x08,          # Report Size (8)
            0x95, 0x01,          # Report Count (1)
            0x81, 0x06,          # Input (Data, Var, Rel)
        ]
    items.append(0xC0)             # End Collection
    return bytes(items)


class ReportCountButtonTests(unittest.TestCase):
    def test_padded_usage_max_does_not_inflate_button_count(self):
        for usage_max in (5, 8):
            with self.subTest(usage_max=usage_max):
                controls = parse_descriptor(
                    build_button_descriptor(3, 1, usage_max)
                )
                self.assertEqual(controls.buttons, 3)

    def test_report_count_larger_than_usage_range_uses_range_size(self):
        controls = parse_descriptor(build_button_descriptor(5, 1, 3))
        self.assertEqual(controls.buttons, 3)

    def test_usage_minimum_offset_counts_highest_reported_button(self):
        controls = parse_descriptor(build_button_descriptor(2, 4, 8))
        self.assertEqual(controls.buttons, 5)

    def test_report_count_is_global_and_persists_across_input_items(self):
        items = [
            0x05, 0x09,  # Usage Page (Button)
            0x15, 0x00,  # Logical Minimum (0)
            0x25, 0x01,  # Logical Maximum (1)
            0x75, 0x01,  # Report Size (1)
            0x95, 0x01,  # Report Count (1)
            0x19, 0x01,  # Usage Minimum (1)
            0x29, 0x03,  # Usage Maximum (3)
            0x81, 0x02,  # Input button 1 (Report Count=1) -> buttons=1
            0x19, 0x04,  # Usage Minimum (4)
            0x29, 0x08,  # Usage Maximum (8)
            0x81, 0x02,  # Input with global Report Count still 1 -> usage 4
        ]
        controls = parse_descriptor(bytes(items))
        self.assertEqual(controls.buttons, 4)


if __name__ == "__main__":
    unittest.main()
