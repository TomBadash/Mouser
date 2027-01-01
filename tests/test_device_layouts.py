import math
import unittest
from pathlib import Path

from PIL import Image

from core.device_profiles import (
    GENERIC_MOUSE_PROFILE,
    TECKNET_GM011_PROFILE,
    TECKNET_MS029_PROFILE,
    iter_device_profiles,
)

from core.device_layouts import _FAMILY_FALLBACKS, get_device_layout, get_manual_layout_choices
from core.logi_device_catalog import LOGI_DEVICE_LAYOUTS
from core.logi_devices import KNOWN_LOGI_DEVICES, get_buttons_for_layout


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
            ["middle", "xbutton1", "xbutton2", "hscroll_left", "hscroll_right"],
        )
        hotspots = {hotspot["buttonKey"]: hotspot for hotspot in layout["hotspots"]}
        self.assertNotIn("gesture_up", hotspots)
        self.assertNotIn("gesture_down", hotspots)

        self.assertEqual(hotspots["middle"]["label"], "Middle button")
        self.assertEqual(hotspots["xbutton1"]["label"], "Back button")
        self.assertEqual(hotspots["xbutton2"]["label"], "Forward button")

        left = hotspots["hscroll_left"]
        self.assertEqual(left["label"], "Scroll left")
        self.assertEqual(left["summaryType"], "mapping")
        self.assertFalse(left.get("isHScroll", False))

        right = hotspots["hscroll_right"]
        self.assertEqual(right["label"], "Scroll right")
        self.assertEqual(right["summaryType"], "mapping")
        self.assertFalse(right.get("isHScroll", False))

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

    def test_m720_layout_has_a_dot_for_every_control(self):
        layout = get_device_layout("m720_triathlon")
        hotspots = {hotspot["buttonKey"]: hotspot for hotspot in layout["hotspots"]}

        self.assertTrue(layout["interactive"])
        self.assertEqual(
            layout["image_asset"],
            "logitech-mice/m720_triathlon/mouse.png",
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


class PlainHidLayoutTests(unittest.TestCase):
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
        hotspots = layout["hotspots"]
        hotspot_keys = {h["buttonKey"] for h in hotspots}

        self.assertEqual(
            hotspot_keys,
            {"middle", "xbutton1", "xbutton2"},
        )
        self.assertEqual(hotspot_keys, set(GENERIC_MOUSE_PROFILE.buttons))
        self.assertEqual(
            hotspot_keys, set(get_buttons_for_layout("generic_mouse_buttons"))
        )
        self.assertNotIn("dpi_switch", hotspot_keys)
        self.assertNotIn("gesture", hotspot_keys)
        self.assertNotIn("mode_shift", hotspot_keys)
        for spot in hotspots:
            self.assertNotIn("isVScroll", spot)


    def test_tecknet_layout_matches_profile_buttons(self):
        layout = get_device_layout(TECKNET_MS029_PROFILE.ui_layout)
        hotspot_keys = {h["buttonKey"] for h in layout["hotspots"]}

        self.assertEqual(hotspot_keys, {"middle", "xbutton1", "xbutton2", "hscroll_left"})
        self.assertTrue(hotspot_keys.issubset(set(TECKNET_MS029_PROFILE.buttons)))
        self.assertIn("hscroll_right", TECKNET_MS029_PROFILE.buttons)

    def test_every_profile_layout_has_an_asset_and_supported_hotspots(self):
        image_root = Path(__file__).resolve().parents[1] / "images"
        for profile in iter_device_profiles():
            with self.subTest(profile=profile.key):
                layout = get_device_layout(profile.ui_layout)
                self.assertTrue(layout["interactive"])
                asset_path = image_root / layout["image_asset"]
                self.assertTrue(asset_path.is_file())
                for spot in layout["hotspots"]:
                    self.assertIn(spot["buttonKey"], profile.buttons)
                    self.assertNotIn("isVScroll", spot)


    def test_tecknet_layout_uses_artwork_and_middle_button(self):
        layout = get_device_layout("tecknet_ms029")
        spots = {h["buttonKey"]: h for h in layout["hotspots"]}

        self.assertEqual(layout["label"], "Tecknet MS029")
        self.assertEqual(layout["image_asset"], "tecknet-mice/ms029/mouse.png")
        self.assertTrue(layout["manual_selectable"])
        self.assertEqual(set(spots), {"middle", "xbutton2", "xbutton1", "hscroll_left"})
        self.assertEqual(spots["middle"]["label"], "Middle button")
        self.assertEqual(spots["middle"]["summaryType"], "mapping")
        self.assertEqual(spots["hscroll_left"]["label"], "Horizontal scroll")
        self.assertIs(spots["hscroll_left"]["isHScroll"], True)
        self.assertEqual(spots["hscroll_left"]["summaryType"], "hscroll")
        self.assertEqual(spots["middle"]["labelSide"], "left")
        self.assertEqual(spots["xbutton2"]["labelSide"], "left")
        self.assertEqual(spots["hscroll_left"]["labelSide"], "right")
        self.assertEqual(spots["xbutton1"]["labelSide"], "right")
        for spot in layout["hotspots"]:
            self.assertNotIn("isVScroll", spot)
            self.assertNotIn("dotScale", spot)


    def test_tecknet_artwork_dimensions_match_layout_aspect_ratio(self):
        image_path = (
            Path(__file__).resolve().parents[1]
            / "images" / "tecknet-mice" / "ms029" / "mouse.png"
        )
        layout = get_device_layout("tecknet_ms029")
        self.assertTrue(image_path.is_file())
        with Image.open(image_path) as img:
            self.assertEqual(img.mode, "RGBA")
            w, h = img.size

        aspect_png = w / h
        aspect_layout = layout["image_width"] / layout["image_height"]
        self.assertAlmostEqual(aspect_png, aspect_layout, places=2)
        self.assertLessEqual(layout["image_height"], 420)

    def test_tecknet_hotspot_positions_land_on_measured_controls(self):
        image_path = (
            Path(__file__).resolve().parents[1]
            / "images" / "tecknet-mice" / "ms029" / "mouse.png"
        )
        layout = get_device_layout("tecknet_ms029")
        spots = {h["buttonKey"]: h for h in layout["hotspots"]}
        self.assertEqual(layout["image_width"], 460)
        expected_px = {
            "middle": (376, 392),
            "xbutton1": (1068, 435),
            "xbutton2": (912, 534),
            "hscroll_left": (966, 321),
        }
        with Image.open(image_path) as img:
            img = img.convert("RGBA")
            w, h = img.size
            self.assertGreater(w, h)  # landscape pose matching real mouse
            for key, (ex, ey) in expected_px.items():
                with self.subTest(control=key):
                    spot = spots[key]
                    px = spot["normX"] * w
                    py = spot["normY"] * h
                    self.assertAlmostEqual(px, ex, delta=3.0)
                    self.assertAlmostEqual(py, ey, delta=3.0)
                    r, g, b, alpha = img.getpixel((round(px), round(py)))
                    luma = 0.299 * r + 0.587 * g + 0.114 * b
                    if key in ("middle", "hscroll_left"):
                        self.assertGreater(alpha, 240)
                        self.assertGreater(luma, 150)
                    elif key in ("xbutton1", "xbutton2"):
                        self.assertGreater(alpha, 240)
                        self.assertLess(luma, 95)

        # Hardware-verified on TK-MS029 BT1 (VID 0x25A7 PID 0xFAA0) on macOS:
        # pill at (1068, 435) emits Quartz button 3 = xbutton1 (Back, HID bit
        # 0x08); pill at (912, 534) emits Quartz button 4 = xbutton2 (Forward,
        # HID bit 0x10). Nose points down-left, so (912, 534) is nearer nose.
        self.assertLess(spots["middle"]["normX"], spots["xbutton2"]["normX"])
        self.assertLess(spots["middle"]["normX"], spots["xbutton1"]["normX"])
        self.assertLess(spots["hscroll_left"]["normY"], spots["xbutton2"]["normY"])
        self.assertLess(spots["hscroll_left"]["normY"], spots["xbutton1"]["normY"])
        self.assertLess(spots["xbutton1"]["normY"], spots["xbutton2"]["normY"])
        self.assertLess(spots["xbutton2"]["normX"], spots["xbutton1"]["normX"])

    def test_spot_spacing_and_label_spacing(self):
        layout = get_device_layout("tecknet_ms029")
        spots = layout["hotspots"]
        iw = float(layout["image_width"])
        ih = float(layout["image_height"])
        for i, a in enumerate(spots):
            for b in spots[i + 1:]:
                d = math.hypot((a["normX"] - b["normX"]) * iw, (a["normY"] - b["normY"]) * ih)
                self.assertGreater(d, 20.0)
        sides = {}
        for s in spots:
            side = s.get("labelSide", "right")
            y = ih * s["normY"] + s.get("labelOffY", 0)
            sides.setdefault(side, []).append(y)
        for vals in sides.values():
            vals.sort()
            for a, b in zip(vals, vals[1:]):
                self.assertGreaterEqual(b - a, 35.0)


    def test_tecknet_gm011_layout_matches_profile_buttons(self):
        layout = get_device_layout(TECKNET_GM011_PROFILE.ui_layout)
        hotspot_keys = {h["buttonKey"] for h in layout["hotspots"]}

        self.assertEqual(hotspot_keys, {"middle", "xbutton1", "xbutton2"})
        self.assertEqual(hotspot_keys, set(TECKNET_GM011_PROFILE.buttons))
        self.assertEqual(
            hotspot_keys, set(get_buttons_for_layout("tecknet_gm011"))
        )

    def test_tecknet_gm011_layout_uses_artwork_and_side_pills(self):
        layout = get_device_layout("tecknet_gm011")
        spots = {h["buttonKey"]: h for h in layout["hotspots"]}

        self.assertEqual(layout["label"], "Tecknet GM011")
        self.assertEqual(layout["image_asset"], "tecknet-mice/gm011/mouse.png")
        self.assertTrue(layout["manual_selectable"])
        self.assertEqual(spots["middle"]["label"], "Middle button")
        self.assertEqual(spots["middle"]["summaryType"], "mapping")
        self.assertEqual(spots["xbutton2"]["label"], "Forward button")
        self.assertEqual(spots["xbutton1"]["label"], "Back button")
        self.assertEqual(spots["middle"]["labelSide"], "left")
        self.assertEqual(spots["xbutton2"]["labelSide"], "left")
        self.assertEqual(spots["xbutton1"]["labelSide"], "right")
        for spot in layout["hotspots"]:
            self.assertNotIn("isVScroll", spot)
            self.assertNotIn("isHScroll", spot)
            self.assertNotIn("dotScale", spot)

    def test_tecknet_gm011_artwork_dimensions_match_layout_aspect_ratio(self):
        image_path = (
            Path(__file__).resolve().parents[1]
            / "images" / "tecknet-mice" / "gm011" / "mouse.png"
        )
        layout = get_device_layout("tecknet_gm011")
        self.assertTrue(image_path.is_file())
        with Image.open(image_path) as img:
            self.assertEqual(img.mode, "RGBA")
            w, h = img.size

        aspect_png = w / h
        aspect_layout = layout["image_width"] / layout["image_height"]
        self.assertAlmostEqual(aspect_png, aspect_layout, places=2)
        self.assertLessEqual(layout["image_height"], 420)
        # Transparent background like the other contributed artwork.
        with Image.open(image_path) as img:
            self.assertEqual(img.convert("RGBA").getchannel("A").getextrema()[0], 0)

    def test_tecknet_gm011_hotspot_positions_land_on_measured_controls(self):
        image_path = (
            Path(__file__).resolve().parents[1]
            / "images" / "tecknet-mice" / "gm011" / "mouse.png"
        )
        layout = get_device_layout("tecknet_gm011")
        spots = {h["buttonKey"]: h for h in layout["hotspots"]}
        self.assertEqual(layout["image_width"], 460)
        expected_px = {
            "middle": (480, 415),
            "xbutton2": (980, 595),
            "xbutton1": (1140, 525),
        }
        with Image.open(image_path) as img:
            img = img.convert("RGBA")
            w, h = img.size
            self.assertGreater(w, h)  # landscape pose matching the real mouse
            for key, (ex, ey) in expected_px.items():
                with self.subTest(control=key):
                    spot = spots[key]
                    px = spot["normX"] * w
                    py = spot["normY"] * h
                    self.assertAlmostEqual(px, ex, delta=3.0)
                    self.assertAlmostEqual(py, ey, delta=3.0)
                    r, g, b, alpha = img.getpixel((round(px), round(py)))
                    luma = 0.299 * r + 0.587 * g + 0.114 * b
                    self.assertGreater(alpha, 240)
                    # All three controls on this shell are dark plastic.
                    self.assertLess(luma, 130)

        # Nose points down-left (as on the MS029 art), so the forward pill sits
        # left of and *below* the back pill, and the wheel is left of both.
        # Live reports from the receiver confirmed the pills are HID buttons
        # 4/5 (Back/Forward); the long paddle above them is the Fire button,
        # which the mouse fires as a firmware triple left-click.
        self.assertLess(spots["middle"]["normX"], spots["xbutton2"]["normX"])
        self.assertLess(spots["middle"]["normX"], spots["xbutton1"]["normX"])
        self.assertLess(spots["xbutton2"]["normX"], spots["xbutton1"]["normX"])
        self.assertGreater(spots["xbutton2"]["normY"], spots["xbutton1"]["normY"])

    def test_tecknet_gm011_spot_spacing_and_label_spacing(self):
        layout = get_device_layout("tecknet_gm011")
        spots = layout["hotspots"]
        iw = float(layout["image_width"])
        ih = float(layout["image_height"])
        for i, a in enumerate(spots):
            for b in spots[i + 1:]:
                d = math.hypot(
                    (a["normX"] - b["normX"]) * iw,
                    (a["normY"] - b["normY"]) * ih,
                )
                self.assertGreater(d, 20.0)
        sides = {}
        for s in spots:
            side = s.get("labelSide", "right")
            y = ih * s["normY"] + s.get("labelOffY", 0)
            sides.setdefault(side, []).append(y)
        for vals in sides.values():
            vals.sort()
            for a, b in zip(vals, vals[1:]):
                self.assertGreaterEqual(b - a, 35.0)


if __name__ == "__main__":
    unittest.main()
