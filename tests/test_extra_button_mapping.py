"""Extra OS buttons reused as config buttons (docs/teknet-port.md §6).

A mouse that reports more than the three standard buttons as plain OS buttons
has no HID++ control to remap, so its button number/code is mapped onto an
existing config button key (``dpi_switch``). The mapping only applies while the
connected device advertises that button, so the same number on any other mouse
stays a pass-through.

No shipped profile claims ``dpi_switch`` today (the Tecknet TK-MS029 side
buttons are buttons 4/5 and its DPI is on-device only, verified on hardware),
so the tests build a synthetic profile to exercise the machinery.
"""

import importlib
import sys
import types
import unittest
from contextlib import nullcontext
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import core
from core.device_profiles import (
    GENERIC_MOUSE_PROFILE,
    TECKNET_MS029_PROFILE,
    DeviceProfile,
    profile_to_device_info,
)
from core.mouse_hook_base import BaseMouseHook, extra_button_event
from core.mouse_hook_types import MouseEvent

# Synthetic six-button profile: stands in for hardware that really does report
# a sixth OS button (no Tecknet model is known to).
EXTRA_BUTTON_PROFILE = DeviceProfile(
    key="test_extra_button_mouse",
    display_name="Test 6-button mouse",
    vendor_ids=(0x25A7,),
    product_ids=(0xBEEF,),
    buttons=("middle", "xbutton1", "xbutton2", "dpi_switch"),
    ui_layout="generic_mouse_buttons",
)


def _tecknet_device():
    return profile_to_device_info(
        TECKNET_MS029_PROFILE,
        vendor_id=0x25A7,
        product_id=0xFAA0,
        product_name="Tecknet TK-MS029",
    )


def _extra_button_device():
    return profile_to_device_info(
        EXTRA_BUTTON_PROFILE,
        vendor_id=0x25A7,
        product_id=0xBEEF,
        product_name="Test 6-button mouse",
    )


def _generic_device():
    return profile_to_device_info(
        GENERIC_MOUSE_PROFILE, vendor_id=0x1234, product_id=0x0001
    )


class ExtraButtonEventTests(unittest.TestCase):
    def test_press_and_release_map_to_the_button_key_events(self):
        down = extra_button_event("dpi_switch", True)
        up = extra_button_event("dpi_switch", False)

        self.assertEqual(down.event_type, MouseEvent.DPI_SWITCH_DOWN)
        self.assertEqual(up.event_type, MouseEvent.DPI_SWITCH_UP)

    def test_unknown_button_key_has_no_event(self):
        self.assertIsNone(extra_button_event("not_a_button", True))

    def test_each_call_builds_a_fresh_event(self):
        first = extra_button_event("dpi_switch", True)
        second = extra_button_event("dpi_switch", True)

        self.assertIsNot(first, second)


class HookDeviceButtonTests(unittest.TestCase):
    def test_device_supports_button_follows_the_connected_device(self):
        hook = BaseMouseHook()

        self.assertFalse(hook.device_supports_button("dpi_switch"))

        hook._connected_device = _extra_button_device()
        self.assertTrue(hook.device_supports_button("dpi_switch"))

    def test_tecknet_does_not_claim_a_sixth_button(self):
        # The TK-MS029 report descriptor has five button bits only.
        hook = BaseMouseHook()
        hook._connected_device = _tecknet_device()

        self.assertFalse(hook.device_supports_button("dpi_switch"))
        self.assertTrue(hook.device_supports_button("xbutton1"))

    def test_generic_device_does_not_claim_a_dpi_button(self):
        # The generic fallback only claims the three buttons every mouse has.
        hook = BaseMouseHook()
        hook._connected_device = _generic_device()

        self.assertFalse(hook.device_supports_button("dpi_switch"))
        self.assertTrue(hook.device_supports_button("middle"))


class _MacOSModuleMixin:
    """Load core.mouse_hook_macos against stub PyObjC/Quartz modules."""

    def _load_macos_module(self):
        fake_objc = types.ModuleType("objc")
        fake_objc.autorelease_pool = nullcontext
        fake_objc.__version__ = "0.0-test"
        self.quartz = MagicMock(name="Quartz")
        self.addCleanup(
            self._restore_core_attribute, vars(core).get("mouse_hook_macos")
        )
        patcher = patch.dict(
            sys.modules, {"objc": fake_objc, "Quartz": self.quartz}
        )
        patcher.start()
        self.addCleanup(patcher.stop)
        sys.modules.pop("core.mouse_hook_macos", None)
        return importlib.import_module("core.mouse_hook_macos")

    @staticmethod
    def _restore_core_attribute(original):
        if original is None:
            vars(core).pop("mouse_hook_macos", None)
        else:
            core.mouse_hook_macos = original


class MacOSOtherButtonEventTests(_MacOSModuleMixin, unittest.TestCase):
    _OTHER_MOUSE_DOWN = 25

    def setUp(self):
        self.module = self._load_macos_module()
        # Quartz event-type constants the tap compares against.
        self.quartz.kCGEventOtherMouseDown = 25
        self.quartz.kCGEventOtherMouseUp = 26
        self.quartz.kCGEventScrollWheel = 22

    def test_standard_buttons_map_regardless_of_the_device(self):
        for btn, expected in (
            (2, MouseEvent.MIDDLE_DOWN),
            (3, MouseEvent.XBUTTON1_DOWN),
            (4, MouseEvent.XBUTTON2_DOWN),
        ):
            with self.subTest(btn=btn):
                event = self.module.other_button_event(btn, True, ())
                self.assertEqual(event.event_type, expected)

    def test_button_5_maps_to_dpi_switch_when_the_device_claims_it(self):
        event = self.module.other_button_event(5, True, ("dpi_switch",))
        release = self.module.other_button_event(5, False, ("dpi_switch",))

        self.assertEqual(event.event_type, MouseEvent.DPI_SWITCH_DOWN)
        self.assertEqual(release.event_type, MouseEvent.DPI_SWITCH_UP)

    def test_button_5_is_ignored_for_a_device_without_a_dpi_button(self):
        supporting = ("middle", "xbutton1", "xbutton2")

        self.assertIsNone(self.module.other_button_event(5, True, supporting))
        self.assertIsNone(self.module.other_button_event(5, False, supporting))

    def test_unknown_button_number_is_ignored(self):
        self.assertIsNone(self.module.other_button_event(9, True, ("dpi_switch",)))

    def _hooked(self, device, *, block_dpi=False):
        hook = self.module.MouseHook()
        hook._running = True
        hook._init_dispatch_queue()
        hook._connected_device = device
        if block_dpi:
            hook.block(MouseEvent.DPI_SWITCH_DOWN)
        self.quartz.CGEventGetIntegerValueField.return_value = 5
        return hook

    def test_tap_dispatches_button_5_as_dpi_switch_for_a_sixth_button_mouse(self):
        hook = self._hooked(_extra_button_device())
        cg_event = MagicMock(name="cg_event")

        result = hook._event_tap_callback(
            None, self._OTHER_MOUSE_DOWN, cg_event, None
        )

        # Not blocked: the OS still sees the click, the engine also gets it.
        self.assertIs(result, cg_event)
        self.assertFalse(hook._dispatch_queue.empty())
        event = hook._dispatch_queue.get_nowait()
        self.assertEqual(event.event_type, MouseEvent.DPI_SWITCH_DOWN)

    def test_tap_swallows_button_5_when_dpi_switch_is_mapped(self):
        hook = self._hooked(_extra_button_device(), block_dpi=True)
        cg_event = MagicMock(name="cg_event")

        result = hook._event_tap_callback(
            None, self._OTHER_MOUSE_DOWN, cg_event, None
        )

        self.assertIsNone(result)
        self.assertFalse(hook._dispatch_queue.empty())

    def test_tap_leaves_button_5_alone_for_a_device_without_the_button(self):
        hook = self._hooked(_generic_device(), block_dpi=True)
        cg_event = MagicMock(name="cg_event")

        result = hook._event_tap_callback(
            None, self._OTHER_MOUSE_DOWN, cg_event, None
        )

        self.assertIs(result, cg_event)
        self.assertTrue(hook._dispatch_queue.empty())


class LinuxExtraButtonTests(unittest.TestCase):
    """The evdev mapping is keyed by evdev codes, which are unavailable when
    python-evdev is not installed -- drive it with a stand-in code table."""

    _BTN_TASK = 0x117

    def setUp(self):
        from core import mouse_hook_linux

        self.module = mouse_hook_linux
        patcher = patch.object(
            mouse_hook_linux, "_EXTRA_BTN_KEYS", {self._BTN_TASK: "dpi_switch"}
        )
        patcher.start()
        self.addCleanup(patcher.stop)
        self.hook = mouse_hook_linux.MouseHook()

    def test_extra_button_maps_to_dpi_switch_for_a_sixth_button_mouse(self):
        self.hook._connected_device = _extra_button_device()

        down = self.hook._extra_button_event(self._BTN_TASK, 1)
        up = self.hook._extra_button_event(self._BTN_TASK, 0)

        self.assertEqual(down.event_type, MouseEvent.DPI_SWITCH_DOWN)
        self.assertEqual(up.event_type, MouseEvent.DPI_SWITCH_UP)

    def test_extra_button_is_ignored_for_a_device_without_the_button(self):
        self.hook._connected_device = _generic_device()

        self.assertIsNone(self.hook._extra_button_event(self._BTN_TASK, 1))

    def test_key_repeat_and_unmapped_codes_produce_no_event(self):
        self.hook._connected_device = _extra_button_device()

        self.assertIsNone(self.hook._extra_button_event(self._BTN_TASK, 2))
        self.assertIsNone(self.hook._extra_button_event(0x999, 1))

    def test_profiled_evdev_device_describes_itself(self):
        # The Logitech catalog would fall back to a generic device with no DPI
        # button, so the profile registry must win for non-Logitech hardware.
        dev = SimpleNamespace(
            name="Tecknet TK-MS029",
            info=SimpleNamespace(vendor=0x25A7, product=0xFAA0),
        )

        device = self.hook._build_evdev_connected_device(dev)

        self.assertEqual(device.key, "tecknet_ms029")
        self.assertEqual(
            device.supported_buttons,
            ("middle", "xbutton1", "xbutton2", "hscroll_left", "hscroll_right"),
        )
        self.assertEqual(device.source, "evdev")

    def test_logitech_evdev_device_still_uses_the_logitech_catalog(self):
        dev = SimpleNamespace(
            name="Logitech MX Master 3S",
            info=SimpleNamespace(vendor=0x046D, product=0xB034),
        )

        device = self.hook._build_evdev_connected_device(dev)

        self.assertNotEqual(device.key, "tecknet_ms029")


if __name__ == "__main__":
    unittest.main()
