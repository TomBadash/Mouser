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


if __name__ == "__main__":
    unittest.main()
