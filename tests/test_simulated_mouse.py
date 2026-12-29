"""Reported problems replayed end to end against a simulated mouse.

Each test names the issue it reproduces. They also run against older versions
of ``core``, which is how to tell whether a report still applies.
"""

import contextlib
import io
import os
import sys
import time
import unittest
from unittest.mock import patch

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from simulated_mouse import (  # noqa: E402
    BATTERY, BOLT, DIRECT, DPI_SWITCH, GESTURE, M720_GESTURE, MODE_SHIFT, NAME,
    PRECISION, UNIFYING, MouserRig, SimulatedMouse,
)

# Movement right after a press is ignored for 80 ms (gesture_press_window_ms).
PRESS_SETTLE = 0.12

MODELS = {
    "MX Master 3S on Bolt": SimulatedMouse.mx_master_3s,
    "MX Master 2S on Unifying": SimulatedMouse.mx_master_2s,
    "MX Master 3S on Bluetooth":
        lambda: SimulatedMouse.mx_master_3s(pid=0xB034, slot=DIRECT),
}


class SimulatedMouseTests(unittest.TestCase):
    def setUp(self):
        self.log = io.StringIO()
        redirect = contextlib.redirect_stdout(self.log)
        redirect.__enter__()
        self.addCleanup(redirect.__exit__, None, None, None)

    def rig(self, mouse, **options):
        rig = MouserRig(mouse, **options)
        rig.__enter__()
        self.addCleanup(rig.__exit__, None, None, None)
        self.assertTrue(rig.settle(), self.log.getvalue()[-2000:])
        return rig

    def expect(self, rig, condition, message):
        self.assertTrue(rig.wait_for(condition),
                        f"{message}\n{self.log.getvalue()[-1500:]}")

    def expect_click(self, rig, cid, action):
        """Click until the action arrives, as a person would."""
        def clicked():
            rig.actions.clear()
            rig.mouse.click(cid)
            return rig.wait_for(lambda: action in rig.actions, timeout=0.3)
        self.expect(rig, clicked, f"clicking 0x{cid:04X} never did {action}")

    # ── settings and buttons after the mouse lost its memory ──────
    def test_settings_return_after_a_power_cycle(self):
        """#249, #298, #342, #356: DPI, Smart Shift and scroll inversion."""
        for name, model in MODELS.items():
            with self.subTest(name):
                rig = self.rig(model(), dpi=1600, invert_vscroll=True)
                before = rig.mouse.smart_shift
                rig.mouse.power_cycle()
                self.expect(rig, lambda: rig.mouse.dpi == 1600, "DPI not restored")
                self.expect(rig, lambda: rig.mouse.smart_shift == before,
                            "Smart Shift not restored")
                self.expect(rig, lambda: rig.mouse.wheel_mode & 0x04,
                            "scroll inversion not restored")

    def test_buttons_return_after_a_power_cycle(self):
        """#56, #258: the gesture button and Mode Shift."""
        for name, model in MODELS.items():
            with self.subTest(name):
                rig = self.rig(model(), mappings={
                    "gesture": "copy", "mode_shift": "paste"})
                self.expect_click(rig, GESTURE, "copy")
                rig.mouse.power_cycle()
                self.expect_click(rig, GESTURE, "copy")
                self.expect_click(rig, MODE_SHIFT, "paste")

    def test_settings_return_after_requests_went_unanswered(self):
        """#249: Mouser noticed the sleep first, then the mouse came back."""
        rig = self.rig(SimulatedMouse.mx_master_2s(), dpi=1600)
        rig.mouse.sleep()
        def sleep_noticed():
            rig.listener.read_battery()
            return not rig.connected
        self.expect(rig, sleep_noticed, "sleep not noticed")
        rig.mouse.wake()
        self.expect(rig, lambda: rig.mouse.dpi == 1600, "DPI not restored")

    def test_power_cycle_right_after_connecting(self):
        """#255: at boot the mouse re-links while Mouser is still starting."""
        mouse = SimulatedMouse.mx_master_3s()
        rig = MouserRig(mouse, dpi=8000, mappings={"mode_shift": "paste"})
        rig.__enter__()
        self.addCleanup(rig.__exit__, None, None, None)
        self.expect(rig, lambda: rig.connected, "never connected")
        mouse.power_cycle()
        self.expect(rig, lambda: mouse.dpi == 8000, "DPI not restored")
        self.expect_click(rig, MODE_SHIFT, "paste")

    def test_restart_with_a_remembered_device(self):
        """#255: worked on the first run, not with last_device.json there."""
        rig = self.rig(SimulatedMouse.mx_master_3s(), dpi=8000,
                       mappings={"mode_shift": "paste"})
        for slot in (2, 4):     # same slot, then paired again on another one
            with self.subTest(slot=slot):
                self.assertIsNotNone(rig.cache)
                rig.engine.stop()
                rig.mouse.sleep()
                rig.mouse.slot = slot
                rig.mouse.wake()
                rig.start_mouser()
                self.assertTrue(rig.settle())
                self.expect(rig, lambda: rig.mouse.dpi == 8000, "DPI not set")
                self.expect_click(rig, MODE_SHIFT, "paste")

    # ── the connection itself ─────────────────────────────────────
    def test_switching_to_another_computer_and_back(self):
        """#312: Easy-Switch over Bluetooth."""
        rig = self.rig(SimulatedMouse.mx_master_3s(pid=0xB034, slot=DIRECT),
                       dpi=1600, mappings={"gesture": "copy"})
        rig.mouse.disconnect()
        self.expect(rig, lambda: not rig.connected, "disconnect not noticed")
        rig.mouse.reconnect()
        self.expect(rig, lambda: rig.connected, "never reconnected")
        self.expect(rig, lambda: rig.mouse.dpi == 1600, "DPI not restored")
        self.expect_click(rig, GESTURE, "copy")

    def test_handle_that_went_quiet_is_replaced(self):
        """#257, #263: after an OS resume reads return nothing, no error."""
        rig = self.rig(SimulatedMouse.mx_master_3s(), mappings={"gesture": "copy"})
        rig.mouse.orphan_handles()
        rig.listener.request_liveness_ping()
        self.expect_click(rig, GESTURE, "copy")

    # ── mappings ──────────────────────────────────────────────────
    def test_mapping_a_button_while_connected(self):
        """#340: only took effect after a restart."""
        mouse = SimulatedMouse.mx_vertical()
        rig = self.rig(mouse, mappings={"mode_shift": "none", "dpi_switch": "none"})
        mouse.click(DPI_SWITCH)
        self.assertEqual(mouse.native_presses, [DPI_SWITCH])
        rig.map_button("dpi_switch", "copy")
        self.expect_click(rig, DPI_SWITCH, "copy")
        rig.map_button("dpi_switch", "none")
        self.expect(rig, lambda: not mouse.reporting.get(DPI_SWITCH, 0) & 1,
                    "button not given back")

    def test_lift_m575_and_mx_ergo(self):
        """Recognised on Bluetooth and behind a receiver, DPI button included."""
        three = {"middle", "xbutton1", "xbutton2"}
        for mouse, key, buttons, dpi_button in (
            (SimulatedMouse.lift(), "lift", three | {"dpi_switch"}, DPI_SWITCH),
            (SimulatedMouse.lift(pid=BOLT, slot=2), "lift",
             three | {"dpi_switch"}, DPI_SWITCH),
            (SimulatedMouse.ergo_m575(), "ergo_m575", three, None),
            (SimulatedMouse.ergo_m575(name="ERGO M575S Trackball", pid=BOLT),
             "ergo_m575", three, None),
            (SimulatedMouse.mx_ergo(), "mx_ergo",
             three | {"hscroll_left", "hscroll_right", "dpi_switch"}, PRECISION),
        ):
            with self.subTest(mouse.name, pid=hex(mouse.pid)):
                rig = self.rig(mouse, mappings={"dpi_switch": "none"})
                device = rig.engine.connected_device
                self.assertEqual(device.key, key)
                self.assertEqual(set(device.supported_buttons), buttons)
                if dpi_button is None:
                    continue
                mouse.click(dpi_button)
                self.assertEqual(mouse.native_presses, [dpi_button])
                rig.map_button("dpi_switch", "copy")
                self.expect_click(rig, dpi_button, "copy")

    def test_g502_connects_without_button_control(self):
        """#231: found, but never connected."""
        for mouse in (
            SimulatedMouse.g502(),
            SimulatedMouse.g502(name="G502 X LIGHTSPEED", pid=0xC547, slot=1),
        ):
            with self.subTest(mouse.name):
                rig = self.rig(mouse, dpi=1600)
                device = rig.engine.connected_device
                self.assertEqual(device.ui_layout, "g502")
                self.assertIn("hscroll_left", device.supported_buttons)
                self.expect(rig, lambda: mouse.dpi == 1600, "DPI not applied")
                mouse.sleep()
                mouse.wake()
                self.expect(rig, lambda: mouse.dpi == 1600, "DPI not restored")
                self.assertTrue(rig.connected)

    def test_other_gaming_mice_connect_as_basic_mice(self):
        """#57, #71, #93, #105, #106, #107, #127: no button control either."""
        for name, pid, slot in (
            ("G203 LIGHTSYNC Gaming Mouse", 0xC092, DIRECT),
            ("G703 LIGHTSPEED Wireless Gaming Mouse w/ HERO", 0xC539, 1),
        ):
            with self.subTest(name):
                mouse = SimulatedMouse.g502(name=name, pid=pid, slot=slot)
                rig = self.rig(mouse, dpi=1600)
                device = rig.engine.connected_device
                self.assertEqual(device.display_name, name)
                self.assertEqual(set(device.supported_buttons),
                                 {"middle", "xbutton1", "xbutton2"})
                self.expect(rig, lambda: mouse.dpi == 1600, "DPI not applied")

    def test_quitting_gives_the_buttons_back(self):
        for name, model in MODELS.items():
            with self.subTest(name):
                rig = self.rig(model(), mappings={"mode_shift": "copy"})
                self.assertTrue(any(rig.mouse.reporting.values()))
                rig.engine.stop()
                self.assertFalse(any(rig.mouse.reporting.values()),
                                 rig.mouse.reporting)

    def test_remote_desktop_gives_the_mouse_back_and_returns(self):
        """PR #330: the computer in front of you handles the mouse then."""
        remote = [False]
        patcher = patch("core.engine.is_remote_session", lambda: remote[0])
        patcher.start()
        self.addCleanup(patcher.stop)
        mouse = SimulatedMouse.mx_master_3s()
        rig = self.rig(mouse, dpi=1600, mappings={"gesture": "copy"})
        self.expect_click(rig, GESTURE, "copy")
        for _ in range(3):
            remote[0] = True
            rig.engine.refresh_remote_session()
            self.assertFalse(rig.connected)
            self.assertFalse(any(mouse.reporting.values()), mouse.reporting)
            rig.actions.clear()
            mouse.click(GESTURE)
            self.assertEqual(rig.actions, [])
            remote[0] = False
            rig.engine.refresh_remote_session()
            self.expect(rig, lambda: rig.connected, "not connected again")
            self.expect_click(rig, GESTURE, "copy")

    def test_a_mouse_without_dpi_or_button_control_is_left_alone(self):
        mouse = SimulatedMouse("Basic", [0x0001, NAME, BATTERY], [],
                               pid=UNIFYING, slot=1)
        rig = MouserRig(mouse)
        with rig:
            self.assertFalse(rig.wait_for(lambda: rig.connected, timeout=1))

    def test_g502_does_not_displace_a_mouse_with_button_control(self):
        g502 = SimulatedMouse.g502()
        master = SimulatedMouse.mx_master_3s()
        rig = self.rig(g502, others=(master,))
        self.assertEqual(rig.engine.connected_device.key, "mx_master_3s")
        rig.engine.stop()
        master.sleep()                      # the receiver is still plugged in
        rig.start_mouser()
        self.assertFalse(rig.wait_for(lambda: rig.connected, timeout=1.5))
        master.wake()
        self.expect(rig, lambda: rig.connected, "MX Master not picked up again")
        self.assertEqual(rig.engine.connected_device.key, "mx_master_3s")

    def test_gesture_directions_on_the_mx_master_2s(self):
        """#271: only the click was left on the gesture button."""
        rig = self.rig(SimulatedMouse.mx_master_2s(), mappings={
            "gesture": "gesture_swipe", "gesture_up": "copy",
            "gesture_right": "paste"})
        self.assertIn("gesture_up", rig.engine.connected_device.supported_buttons)
        for (dx, dy), action in (((0, -20), "copy"), ((20, 0), "paste")):
            with self.subTest(action):
                rig.actions.clear()
                rig.mouse.press(GESTURE)
                time.sleep(PRESS_SETTLE)
                for _ in range(5):
                    rig.mouse.move(dx, dy)
                self.expect(rig, lambda: action in rig.actions, "no swipe")
                rig.mouse.release(GESTURE)

    def test_the_jolt_of_pressing_the_button_is_not_a_swipe(self):
        """PR #297: pressing the button nudges the mouse before it settles."""
        rig = self.rig(SimulatedMouse.mx_master_3s(), mappings={
            "gesture": "gesture_swipe", "gesture_left": "copy"})
        rig.mouse.press(GESTURE)
        for _ in range(4):
            rig.mouse.move(-20, 0)
            time.sleep(0.012)
        time.sleep(PRESS_SETTLE)
        rig.mouse.release(GESTURE)
        rig.mouse.press(GESTURE)
        time.sleep(PRESS_SETTLE)
        for _ in range(4):
            rig.mouse.move(-20, 0)
            time.sleep(0.012)
        self.expect(rig, lambda: "copy" in rig.actions, "no swipe")
        rig.mouse.release(GESTURE)
        self.assertEqual(rig.actions, ["copy"])

    def test_volume_swipe_follows_the_distance(self):
        """#327: holding the gesture button and moving gave one step only."""
        rig = self.rig(SimulatedMouse.mx_master_3s(), mappings={
            "gesture": "gesture_swipe", "gesture_up": "volume_up",
            "gesture_down": "volume_down"})
        rig.mouse.press(GESTURE)
        time.sleep(PRESS_SETTLE)
        for _ in range(40):
            rig.mouse.move(0, -20)
        self.expect(rig, lambda: rig.actions.count("volume_up") >= 5,
                    "volume did not follow the mouse")
        rig.mouse.release(GESTURE)
        self.assertNotIn("volume_down", rig.actions)

    def test_modifiers_stay_pressed_while_the_button_is_held(self):
        """#46, #137, #236, #335: hold Ctrl to zoom, Shift to select."""
        for button, cid in (("mode_shift", MODE_SHIFT), ("gesture", GESTURE)):
            keys = []
            with self.subTest(button), patch(
                    "core.engine.hold_modifiers",
                    lambda action, down, keys=keys: keys.append((action, down))):
                rig = self.rig(SimulatedMouse.mx_master_3s(),
                               mappings={button: "custom:ctrl+shift"})

                def pressed(rig=rig, cid=cid, keys=keys):
                    rig.mouse.press(cid)
                    if rig.wait_for(lambda: keys, timeout=0.3):
                        return True
                    rig.mouse.release(cid)
                self.expect(rig, pressed, "the modifiers were never pressed")
                # Eight seconds of the simulated mouse's time, without a report.
                rig.wait_for(lambda: len(keys) > 1, timeout=0.8)
                self.assertEqual(keys, [("custom:ctrl+shift", True)])
                rig.mouse.release(cid)
                self.expect(rig, lambda: len(keys) > 1, "never released")
                self.assertEqual(keys[1:], [("custom:ctrl+shift", False)])

                # Rewiring the buttons mid-hold must not leave them stuck.
                keys.clear()
                rig.mouse.press(cid)
                self.expect(rig, lambda: keys, "not pressed again")
                rig.engine._reset_bindings()
                self.assertEqual(keys[-1], ("custom:ctrl+shift", False))
                rig.engine._setup_hooks()
                rig.mouse.release(cid)
                rig.wait_for(lambda: len(keys) > 2, timeout=0.2)
                self.assertEqual(len(keys), 2)

    def test_m720_gesture_button(self):
        """#156: shown as an MX Master, and its gesture button did nothing."""
        rig = self.rig(SimulatedMouse.m720(), mappings={"gesture": "copy"})
        device = rig.engine.connected_device
        self.assertEqual(device.ui_layout, "m720_triathlon")
        self.assertNotIn("mode_shift", device.supported_buttons)
        self.expect_click(rig, M720_GESTURE, "copy")

    def test_mx_anywhere_3_top_button_and_smart_shift(self):
        """#142, #214: the button did nothing, Smart Shift was missing."""
        rig = self.rig(SimulatedMouse.mx_anywhere_3(),
                       mappings={"mode_shift": "copy"})
        self.assertIn("mode_shift", rig.engine.connected_device.supported_buttons)
        self.assertTrue(rig.engine.smart_shift_supported)
        self.expect_click(rig, MODE_SHIFT, "copy")


if __name__ == "__main__":
    unittest.main()
