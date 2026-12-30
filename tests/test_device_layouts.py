import math
import unittest
from pathlib import Path

from core.device_layouts import _FAMILY_FALLBACKS, get_device_layout, get_manual_layout_choices
from core.device_profiles import TECKNET_MS029_PROFILE, iter_device_profiles
from core.logi_device_catalog import LOGI_DEVICE_LAYOUTS
from core.logi_devices import KNOWN_LOGI_DEVICES


class DeviceLayoutTests(unittest.TestCase):
    def test_known_devices_have_layouts_and_assets(self):
        image_root = Path(__file__).resolve().parents[1] / "images"
        for device in KNOWN_LOGI_DEVICES:
            with self.subTest(device=device.key, ui_layout=device.ui_layout):
                layout = get_device_layout(device.ui_layout)

                # Layouts with hotspot art must be interactive; placeholder
                # layouts (device cataloged before artwork is contributed,
                # per CONTRIBUTING_DEVICES.md step 3b) must not be.
                if layout["hotspots"]:
                    self.assertTrue(layout["interactive"])
                else:
                    self.assertFalse(layout["interactive"])
                self.assertEqual(layout["key"], device.ui_layout)
                self.assertTrue((image_root / layout["image_asset"]).is_file())

    def test_known_device_hotspots_are_supported_buttons(self):
        for device in KNOWN_LOGI_DEVICES:
            layout = get_device_layout(device.ui_layout)
            supported_buttons = set(device.supported_buttons)
            for hotspot in layout["hotspots"]:
                with self.subTest(device=device.key, button=hotspot["buttonKey"]):
                    self.assertIn(hotspot["buttonKey"], supported_buttons)

    def test_catalog_same_side_label_anchors_do_not_overlap(self):
        min_label_separation_px = 35
        for layout_key, layout in LOGI_DEVICE_LAYOUTS.items():
            labels_by_side = {}
            for hotspot in layout["hotspots"]:
                side = hotspot.get("labelSide", "right")
                label_y = (
                    layout["image_height"] * hotspot["normY"]
                    + hotspot.get("labelOffY", 0)
                )
                labels_by_side.setdefault(side, []).append(
                    (label_y, hotspot["buttonKey"])
                )

            for side, labels in labels_by_side.items():
                labels.sort()
                for (a_y, a_key), (b_y, b_key) in zip(labels, labels[1:]):
                    gap = b_y - a_y
                    with self.subTest(
                        layout=layout_key,
                        side=side,
                        first=a_key,
                        second=b_key,
                    ):
                        self.assertGreaterEqual(
                            gap,
                            min_label_separation_px,
                            f"{layout_key}: {a_key} (Y={a_y:.1f}) and "
                            f"{b_key} (Y={b_y:.1f}) on {side} side are "
                            f"{gap:.1f}px apart",
                        )

    def test_master_layout_is_interactive(self):
        layout = get_device_layout("mx_master")

        self.assertTrue(layout["interactive"])
        self.assertEqual(layout["image_asset"], "mouse.png")
        self.assertGreater(len(layout["hotspots"]), 0)

    def test_unknown_layout_falls_back_to_generic(self):
        layout = get_device_layout("does_not_exist")

        self.assertFalse(layout["interactive"])
        self.assertEqual(layout["key"], "generic_mouse")
        self.assertEqual(layout["image_asset"], "icons/mouse-simple.svg")

    def test_manual_choices_include_auto_and_interactive_layouts(self):
        choices = get_manual_layout_choices()

        self.assertEqual(choices[0], {"key": "", "label": "Auto-detect"})
        self.assertIn({"key": "mx_master", "label": "MX Master family"}, choices)
        self.assertIn({"key": "mx_anywhere", "label": "MX Anywhere family"}, choices)
        self.assertIn({"key": "mx_vertical", "label": "MX Vertical family"}, choices)

    def test_manual_choices_include_gaming_family_layouts(self):
        # G502 has no MX-style family fallback, so its layout must be
        # manually selectable for owners whose device connects with an
        # unrecognized PID/name.
        choices = get_manual_layout_choices()

        self.assertIn({"key": "g502", "label": "G502 family"}, choices)

    def test_manual_choices_do_not_duplicate_layout_keys(self):
        keys = [choice["key"] for choice in get_manual_layout_choices() if choice["key"]]

        self.assertEqual(len(keys), len(set(keys)))

    def test_mx_anywhere_layout_is_interactive(self):
        layout = get_device_layout("mx_anywhere")

        self.assertTrue(layout["interactive"])
        self.assertEqual(layout["image_asset"], "mouse_mx_anywhere_3s.png")
        self.assertGreater(len(layout["hotspots"]), 0)

    def test_mx_anywhere_device_specific_keys_use_catalog_layout(self):
        for layout_key in ("mx_anywhere_3s", "mx_anywhere_3"):
            with self.subTest(layout_key=layout_key):
                layout = get_device_layout(layout_key)

                self.assertEqual(layout["key"], layout_key)
                self.assertTrue(layout["interactive"])
                self.assertEqual(
                    layout["image_asset"],
                    f"logitech-mice/{layout_key}/mouse.png",
                )
                self.assertGreater(len(layout["hotspots"]), 0)

    def test_mx_anywhere_2s_layout_identity_and_wheel_tilt_hotspots(self):
        layout = get_device_layout("mx_anywhere_2s")

        self.assertEqual(layout["key"], "mx_anywhere_2s")
        self.assertEqual(layout["label"], "MX Anywhere 2S")
        self.assertEqual(
            layout["image_asset"],
            "logitech-mice/mx_anywhere_2s/mouse.png",
        )
        self.assertEqual(
            [hotspot["buttonKey"] for hotspot in layout["hotspots"]],
            ["middle", "xbutton1", "xbutton2", "hscroll_left"],
        )
        hotspots = {hotspot["buttonKey"]: hotspot for hotspot in layout["hotspots"]}
        self.assertNotIn("gesture_up", hotspots)
        self.assertNotIn("gesture_down", hotspots)

        self.assertEqual(hotspots["middle"]["label"], "Vertical scroll")
        self.assertEqual(hotspots["middle"]["summaryType"], "vscroll")
        self.assertTrue(hotspots["middle"]["isVScroll"])
        self.assertEqual(hotspots["xbutton1"]["label"], "Back button")
        self.assertEqual(hotspots["xbutton2"]["label"], "Forward button")

        left = hotspots["hscroll_left"]
        self.assertEqual(left["label"], "Horizontal scroll")
        self.assertEqual(left["summaryType"], "hscroll")
        self.assertTrue(left["isHScroll"])
        self.assertNotIn("hscroll_right", hotspots)

    def test_mx_anywhere_2s_has_no_self_fallback(self):
        self.assertEqual(_FAMILY_FALLBACKS.get("mx_anywhere_2s"), "mx_anywhere")

    def test_mx_vertical_layout_is_interactive(self):
        layout = get_device_layout("mx_vertical")

        self.assertTrue(layout["interactive"])
        self.assertEqual(layout["image_asset"], "mx_vertical.png")
        self.assertGreater(len(layout["hotspots"]), 0)

    # ── MX Master 4 layout tests ──────────────────────────────

    def test_mx_master_4_has_actions_ring_hotspot(self):
        layout = get_device_layout("mx_master_4")
        hotspot_keys = [h["buttonKey"] for h in layout["hotspots"]]

        self.assertIn("actions_ring", hotspot_keys)

    def test_mx_master_4_no_longer_falls_back(self):
        layout = get_device_layout("mx_master_4")

        self.assertNotEqual(layout["key"], "mx_master",
                            "mx_master_4 should have its own layout, not fall back")

    def test_mx_master_4_in_manual_choices(self):
        choices = get_manual_layout_choices()
        keys = [c["key"] for c in choices]

        self.assertIn("mx_master_4", keys)

    def test_exact_m585_m590_layout_uses_catalog_asset(self):
        layout = get_device_layout("m585_m590")
        hotspot_keys = {hotspot["buttonKey"] for hotspot in layout["hotspots"]}

        self.assertTrue(layout["interactive"])
        self.assertEqual(layout["key"], "m585_m590")
        self.assertEqual(
            layout["image_asset"],
            "logitech-mice/m585_m590/mouse.png",
        )
        self.assertEqual(
            hotspot_keys,
            {"middle", "xbutton1", "xbutton2", "hscroll_left", "hscroll_right"},
        )
        self.assertNotIn("gesture", hotspot_keys)
        self.assertNotIn("mode_shift", hotspot_keys)

    def test_m720_layout_uses_project_schematic_and_control_anchors(self):
        layout = get_device_layout("m720_triathlon")
        hotspots = {hotspot["buttonKey"]: hotspot for hotspot in layout["hotspots"]}

        self.assertTrue(layout["interactive"])
        self.assertEqual(
            layout["image_asset"],
            "logitech-mice/m720_triathlon/mouse.svg",
        )
        self.assertEqual(
            set(hotspots),
            {
                "middle",
                "gesture",
                "hscroll_left",
                "hscroll_right",
                "xbutton1",
                "xbutton2",
            },
        )
        self.assertEqual(
            (hotspots["middle"]["normX"], hotspots["middle"]["normY"]),
            (0.355, 0.240),
        )
        self.assertEqual(
            (hotspots["hscroll_left"]["normX"], hotspots["hscroll_left"]["normY"]),
            (0.327, 0.235),
        )
        self.assertEqual(
            (hotspots["hscroll_right"]["normX"], hotspots["hscroll_right"]["normY"]),
            (0.385, 0.246),
        )
        self.assertEqual(
            (hotspots["xbutton1"]["normX"], hotspots["xbutton1"]["normY"]),
            (0.248, 0.551),
        )
        self.assertEqual(
            (hotspots["xbutton2"]["normX"], hotspots["xbutton2"]["normY"]),
            (0.364, 0.516),
        )
        self.assertEqual(
            (hotspots["gesture"]["normX"], hotspots["gesture"]["normY"]),
            (0.297, 0.721),
        )
        self.assertTrue(hotspots["hscroll_left"]["isHScroll"])
        self.assertTrue(hotspots["hscroll_right"]["isHScroll"])

    def test_exact_mx_master_3s_layout_uses_catalog_asset(self):
        layout = get_device_layout("mx_master_3s")

        self.assertTrue(layout["interactive"])
        self.assertEqual(layout["key"], "mx_master_3s")
        self.assertEqual(
            layout["image_asset"],
            "logitech-mice/mx_master_3s/mouse.png",
        )
        self.assertGreater(len(layout["hotspots"]), 0)

    def test_exact_mx_master_4_layout_uses_catalog_asset(self):
        layout = get_device_layout("mx_master_4")

        self.assertTrue(layout["interactive"])
        self.assertEqual(layout["key"], "mx_master_4")
        self.assertEqual(
            layout["image_asset"],
            "logitech-mice/mx_master_4/mouse.png",
        )
        self.assertGreater(len(layout["hotspots"]), 0)

    def test_exact_mx_anywhere_2s_layout_uses_catalog_asset(self):
        layout = get_device_layout("mx_anywhere_2s")
        hotspot_keys = {hotspot["buttonKey"] for hotspot in layout["hotspots"]}

        self.assertTrue(layout["interactive"])
        self.assertEqual(layout["key"], "mx_anywhere_2s")
        self.assertEqual(
            layout["image_asset"],
            "logitech-mice/mx_anywhere_2s/mouse.png",
        )
        self.assertIn("hscroll_left", hotspot_keys)
        self.assertNotIn("mode_shift", hotspot_keys)

    def test_exact_mx_anywhere_3_layout_uses_catalog_asset(self):
        layout = get_device_layout("mx_anywhere_3")
        hotspot_keys = {hotspot["buttonKey"] for hotspot in layout["hotspots"]}

        self.assertTrue(layout["interactive"])
        self.assertEqual(layout["key"], "mx_anywhere_3")
        self.assertEqual(
            layout["image_asset"],
            "logitech-mice/mx_anywhere_3/mouse.png",
        )
        self.assertIn("hscroll_left", hotspot_keys)
        self.assertIn("mode_shift", hotspot_keys)

    def test_exact_mx_anywhere_3s_layout_uses_catalog_asset(self):
        layout = get_device_layout("mx_anywhere_3s")
        hotspot_keys = {hotspot["buttonKey"] for hotspot in layout["hotspots"]}

        self.assertTrue(layout["interactive"])
        self.assertEqual(layout["key"], "mx_anywhere_3s")
        self.assertEqual(
            layout["image_asset"],
            "logitech-mice/mx_anywhere_3s/mouse.png",
        )
        self.assertIn("hscroll_left", hotspot_keys)
        self.assertIn("mode_shift", hotspot_keys)

    def test_generic_mouse_buttons_layout_is_interactive_and_selectable(self):
        layout = get_device_layout("generic_mouse_buttons")

        self.assertTrue(layout["interactive"])
        self.assertTrue(layout["manual_selectable"])
        self.assertEqual(layout["key"], "generic_mouse_buttons")
        self.assertEqual(layout["image_asset"], "icons/mouse-simple.svg")
        self.assertIn(
            {"key": "generic_mouse_buttons", "label": layout["label"]},
            get_manual_layout_choices(),
        )

    def test_generic_mouse_buttons_hotspots_are_plain_hid_buttons(self):
        layout = get_device_layout("generic_mouse_buttons")
        hotspot_keys = {hotspot["buttonKey"] for hotspot in layout["hotspots"]}

        self.assertEqual(
            hotspot_keys,
            {"middle", "xbutton1", "xbutton2", "dpi_switch"},
        )
        # No HID++-only controls on a mouse that cannot report them.
        self.assertNotIn("gesture", hotspot_keys)
        self.assertNotIn("mode_shift", hotspot_keys)

    def test_generic_mouse_buttons_layout_matches_profile_buttons(self):
        layout = get_device_layout(TECKNET_MS029_PROFILE.ui_layout)
        hotspot_keys = {hotspot["buttonKey"] for hotspot in layout["hotspots"]}

        # Every hotspot must be a button the profile advertises.  The side wheel
        # has one hotspot (horizontal scroll) that covers both directions, the
        # same way the MX Master 3S layout draws its thumbwheel.
        self.assertTrue(hotspot_keys.issubset(set(TECKNET_MS029_PROFILE.buttons)))
        self.assertEqual(
            hotspot_keys,
            {"middle", "xbutton1", "xbutton2", "hscroll_left"},
        )
        self.assertIn("hscroll_right", TECKNET_MS029_PROFILE.buttons)

    def test_every_profile_layout_has_an_asset_and_only_supported_hotspots(self):
        image_root = Path(__file__).resolve().parents[1] / "images"
        for profile in iter_device_profiles():
            with self.subTest(profile=profile.key):
                layout = get_device_layout(profile.ui_layout)
                self.assertEqual(layout["key"], profile.ui_layout)
                self.assertTrue(layout["interactive"])
                self.assertTrue((image_root / layout["image_asset"]).is_file())
                for hotspot in layout["hotspots"]:
                    self.assertIn(hotspot["buttonKey"], set(profile.buttons))

    def test_tecknet_layout_uses_its_own_photo_not_the_generic_icon(self):
        layout = get_device_layout("tecknet_ms029")

        self.assertEqual(layout["label"], "Tecknet MS029")
        self.assertEqual(layout["image_asset"], "tecknet-mice/ms029/mouse.png")
        self.assertTrue(layout["manual_selectable"])
        # Same control set as the MX Master 3S layout minus its gesture button:
        # wheel click, the two side buttons and the side scroll wheel.
        self.assertEqual(
            {hotspot["buttonKey"] for hotspot in layout["hotspots"]},
            {"middle", "xbutton1", "xbutton2", "hscroll_left"},
        )

    def test_tecknet_side_wheel_hotspot_is_horizontal_scroll(self):
        layout = get_device_layout("tecknet_ms029")
        by_key = {hotspot["buttonKey"]: hotspot for hotspot in layout["hotspots"]}

        self.assertTrue(by_key["hscroll_left"].get("isHScroll"))
        self.assertEqual(by_key["hscroll_left"]["summaryType"], "hscroll")
        for key in ("middle", "xbutton1", "xbutton2"):
            self.assertFalse(by_key[key].get("isHScroll", False))

    def test_tecknet_wheel_hotspots_have_fixed_positions_and_labels(self):
        layout = get_device_layout("tecknet_ms029")
        by_key = {hotspot["buttonKey"]: hotspot for hotspot in layout["hotspots"]}

        main_wheel = by_key["middle"]
        self.assertEqual(main_wheel["label"], "Vertical scroll")
        self.assertEqual(main_wheel["summaryType"], "vscroll")
        self.assertIs(main_wheel["isVScroll"], True)
        self.assertEqual(
            (main_wheel["normX"], main_wheel["normY"]), (0.2458, 0.3897))
        self.assertEqual(
            (main_wheel["labelSide"], main_wheel["labelOffX"], main_wheel["labelOffY"]),
            ("left", -170, -40),
        )

        side_wheel = by_key["hscroll_left"]
        self.assertEqual(side_wheel["label"], "Horizontal scroll")
        self.assertEqual(side_wheel["summaryType"], "hscroll")
        self.assertIs(side_wheel["isHScroll"], True)
        self.assertFalse(side_wheel.get("isVScroll", False))
        self.assertEqual(
            (side_wheel["normX"], side_wheel["normY"]), (0.5833, 0.3353))
        self.assertEqual(
            (side_wheel["labelSide"], side_wheel["labelOffX"], side_wheel["labelOffY"]),
            ("right", 150, -60),
        )

    def test_mx_layouts_expose_vertical_scroll_hotspot_with_middle_key(self):
        mx_keys = (
            "mx_master",
            "mx_anywhere",
            "mx_vertical",
            "mx_master_4",
            "mx_master_3s",
            "mx_master_3",
            "mx_master_2s",
            "mx_master_classic",
            "mx_anywhere_2s",
            "mx_anywhere_3",
            "mx_anywhere_3s",
        )
        for key in mx_keys:
            with self.subTest(layout=key):
                layout = get_device_layout(key)
                vscroll = [
                    h for h in layout["hotspots"] if h.get("isVScroll")
                ]
                self.assertEqual(len(vscroll), 1)
                self.assertEqual(vscroll[0]["buttonKey"], "middle")
                self.assertEqual(vscroll[0]["label"], "Vertical scroll")
                self.assertEqual(vscroll[0]["summaryType"], "vscroll")
                self.assertFalse(vscroll[0].get("isHScroll", False))
                middle = [
                    h for h in layout["hotspots"] if h["buttonKey"] == "middle"
                ]
                self.assertEqual(middle, vscroll)

    def test_non_mx_middle_hotspots_remain_middle_button(self):
        for key in ("m585_m590", "m720_triathlon", "generic_mouse_buttons"):
            with self.subTest(layout=key):
                layout = get_device_layout(key)
                middle = [
                    h for h in layout["hotspots"] if h["buttonKey"] == "middle"
                ]
                self.assertEqual(len(middle), 1)
                self.assertEqual(middle[0]["label"], "Middle button")
                self.assertEqual(middle[0]["summaryType"], "mapping")
                self.assertFalse(middle[0].get("isVScroll", False))

    def test_tecknet_side_button_hotspots_do_not_cover_each_other(self):
        # The two side buttons sit next to each other on the three-quarter view;
        # the dots must stay smaller than their separation so both remain
        # clickable.
        layout = get_device_layout("tecknet_ms029")
        by_key = {hotspot["buttonKey"]: hotspot for hotspot in layout["hotspots"]}
        upper = by_key["xbutton2"]
        lower = by_key["xbutton1"]
        separation_px = math.hypot(
            (upper["normX"] - lower["normX"]) * layout["image_width"],
            (upper["normY"] - lower["normY"]) * layout["image_height"],
        )
        dot_px = 16 * max(upper.get("dotScale", 1.0), lower.get("dotScale", 1.0))

        self.assertGreater(separation_px, dot_px)
        # Front (forward) button sits above/right of the rear (back) one.
        self.assertGreater(upper["normX"], lower["normX"])
        self.assertLess(upper["normY"], lower["normY"])


if __name__ == "__main__":
    unittest.main()
