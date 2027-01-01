"""
Device-layout registry for Mouser's interactive mouse view.

The goal is to keep device-specific visual layout data out of QML so adding a
new Logitech family becomes a data change instead of a UI rewrite.
"""

from __future__ import annotations

from copy import deepcopy

from core.logi_device_catalog import LOGI_DEVICE_LAYOUTS


MX_MASTER_LAYOUT = {
    "key": "mx_master",
    "label": "MX Master family",
    "image_asset": "mouse.png",
    "image_width": 460,
    "image_height": 360,
    "interactive": True,
    "manual_selectable": True,
    "note": "",
    "hotspots": [
        {
            "buttonKey": "middle",
            "label": "Middle button",
            "summaryType": "mapping",
            "normX": 0.33,
            "normY": 0.45,
            "labelSide": "left",
            "labelOffX": -80,
            "labelOffY": -100,
        },
        {
            "buttonKey": "gesture",
            "label": "Gesture button",
            "summaryType": "gesture",
            "normX": 0.70,
            "normY": 0.63,
            "labelSide": "left",
            "labelOffX": -200,
            "labelOffY": 60,
        },
        {
            "buttonKey": "xbutton2",
            "label": "Forward button",
            "summaryType": "mapping",
            "normX": 0.60,
            "normY": 0.48,
            "labelSide": "left",
            "labelOffX": -300,
            "labelOffY": 0,
        },
        {
            "buttonKey": "xbutton1",
            "label": "Back button",
            "summaryType": "mapping",
            "normX": 0.65,
            "normY": 0.40,
            "labelSide": "right",
            "labelOffX": 200,
            "labelOffY": 50,
        },
        {
            "buttonKey": "hscroll_left",
            "label": "Horizontal scroll",
            "summaryType": "hscroll",
            "isHScroll": True,
            "normX": 0.60,
            "normY": 0.375,
            "labelSide": "right",
            "labelOffX": 200,
            "labelOffY": -50,
        },
        {
            "buttonKey": "mode_shift",
            "label": "Mode shift button",
            "summaryType": "mapping",
            "normX": 0.43,
            "normY": 0.25,
            "labelSide": "right",
            "labelOffX": 150,
            "labelOffY": -80,
        },
    ],
}

GENERIC_MOUSE_LAYOUT = {
    "key": "generic_mouse",
    "label": "Generic mouse",
    "image_asset": "icons/mouse-simple.svg",
    "image_width": 220,
    "image_height": 220,
    "interactive": False,
    "manual_selectable": False,
    "note": (
        "This device is detected and the backend can still probe HID++ features, "
        "but Mouser does not have a dedicated visual overlay for it yet."
    ),
    "hotspots": [],
}

# Interactive layout for plain HID mice (no HID++).  Only the buttons such a
# mouse can actually send get hotspots: middle, back and forward (matching
# GENERIC_BUTTONS and GENERIC_MOUSE_PROFILE).  Positions follow
# images/icons/mouse-simple.svg: the body spans x 0.19-0.81 with the wheel at
# x 0.5, y 0.25-0.44.
GENERIC_MOUSE_BUTTONS_LAYOUT = {
    "key": "generic_mouse_buttons",
    "label": "Generic 5-button mouse",
    "image_asset": "icons/mouse-simple.svg",
    "image_width": 260,
    "image_height": 260,
    "interactive": True,
    "manual_selectable": True,
    "note": (
        "Plain HID mouse: buttons are remapped through the OS mouse hook. "
        "No gesture button, no software DPI, no battery."
    ),
    "hotspots": [
        {
            "buttonKey": "middle",
            "label": "Middle button",
            "summaryType": "mapping",
            "normX": 0.50,
            "normY": 0.34,
            "labelSide": "right",
            "labelOffX": 140,
            "labelOffY": -20,
        },
        {
            "buttonKey": "xbutton1",
            "label": "Back button",
            "summaryType": "mapping",
            "normX": 0.27,
            "normY": 0.48,
            "labelSide": "left",
            "labelOffX": -180,
            "labelOffY": -20,
        },
        {
            "buttonKey": "xbutton2",
            "label": "Forward button",
            "summaryType": "mapping",
            "normX": 0.27,
            "normY": 0.62,
            "labelSide": "left",
            "labelOffX": -180,
            "labelOffY": 30,
        },
    ],
}

# Tecknet TK-MS029: original AI-generated illustration created for Mouser
# with OpenAI image generation (no logos or text, transparent background),
# saved as images/tecknet-mice/ms029/mouse.png (1586x971 RGBA).  Wide landscape
# three-quarter view matching the real TK-MS029 shape and pose (nose on the
# left, main wheel on the left button shelf, large metallic side thumbwheel on
# the thumb hump above the side buttons, palm rest to the right).  Hotspot
# centres were measured on the 1586x971 PNG: main wheel (376, 392), back
# side button (1068, 435), forward side button (912, 534), side thumbwheel
# (966, 321).  Side button identities were verified on real TK-MS029 BT1
# hardware over BLE on macOS: the pill at (1068, 435) sends Quartz button 3
# (xbutton1, Back, HID button 4 / 0x08) and the pill at (912, 534) sends
# Quartz button 4 (xbutton2, Forward, HID button 5 / 0x10).  Nose points
# down-left, so (912, 534) is nearer the nose and (1068, 435) nearer the palm.
#
# Button set covers the four controls remappable on this mouse: wheel click,
# back/forward, and horizontal scroll from the thumbwheel.  The side wheel
# reports AC Pan, which macOS delivers as a plain horizontal scroll event,
# so it is remapped through the same OS hook path as the buttons.  The layout
# box uses image_width=460 like the landscape MX family layout and centres in
# the 420 px tall MousePage image area, with label placement mirroring the MX
# page (Middle/Forward labels on the left, Horizontal scroll/Back on the right).
TECKNET_MS029_LAYOUT = {
    "key": "tecknet_ms029",
    "label": "Tecknet MS029",
    "image_asset": "tecknet-mice/ms029/mouse.png",
    "image_width": 460,
    "image_height": 282,
    "interactive": True,
    "manual_selectable": True,
    "note": (
        "Plain HID mouse: the wheel click, the two side buttons and the side "
        "scroll wheel are remapped through the OS mouse hook. No gesture "
        "button, no software DPI, no battery."
    ),
    "hotspots": [
        {
            "buttonKey": "middle",
            "label": "Middle button",
            "summaryType": "mapping",
            "normX": 0.2371,
            "normY": 0.4037,
            "labelSide": "left",
            "labelOffX": -105,
            "labelOffY": -10,
        },
        {
            "buttonKey": "xbutton2",
            "label": "Forward button",
            "summaryType": "mapping",
            "normX": 0.575,
            "normY": 0.5499,
            "labelSide": "left",
            "labelOffX": -130,
            "labelOffY": 35,
        },
        {
            "buttonKey": "xbutton1",
            "label": "Back button",
            "summaryType": "mapping",
            "normX": 0.6734,
            "normY": 0.448,
            "labelSide": "right",
            "labelOffX": 160,
            "labelOffY": 10,
        },
        {
            "buttonKey": "hscroll_left",
            "label": "Horizontal scroll",
            "summaryType": "hscroll",
            "normX": 0.6091,
            "normY": 0.3306,
            "labelSide": "right",
            "labelOffX": 190,
            "labelOffY": -35,
            "isHScroll": True,
        },
    ],
}

# Tecknet TK-GM011 (VID 0x32C2 / PID 0x0027 "2.4G Wireless Receiver").  Wide
# landscape three-quarter pose matching the real shell (nose at the left, thumb
# rest and side buttons facing the viewer, palm rest to the right), generated
# for Mouser on a transparent background like the MS029 artwork.  Hotspot
# centres were measured on the 1672x941 PNG: main wheel (480, 415), forward
# side button (980, 595), back side button (1140, 525).  Live reports captured
# from the receiver confirmed the side pills are HID buttons 4 and 5 (Back and
# Forward); the longer paddle above them is the Fire button, which the mouse
# fires as a firmware triple left-click, so it has no hotspot of its own.
#
# Button set covers the three controls this mouse lets the host remap: wheel
# click plus the two side buttons.  There is no horizontal wheel (the
# receiver's AC Pan usage is never emitted) and no sixth button event.
TECKNET_GM011_LAYOUT = {
    "key": "tecknet_gm011",
    "label": "Tecknet GM011",
    "image_asset": "tecknet-mice/gm011/mouse.png",
    "image_width": 460,
    "image_height": 259,
    "interactive": True,
    "manual_selectable": True,
    "note": (
        "Plain HID gaming mouse: the wheel click and the two side buttons are "
        "remapped through the OS mouse hook. The Fire button is a firmware "
        "triple left-click, and DPI/lighting are set on the mouse: no software "
        "DPI, no battery."
    ),
    "hotspots": [
        {
            "buttonKey": "middle",
            "label": "Middle button",
            "summaryType": "mapping",
            "normX": 0.2871,
            "normY": 0.4410,
            "labelSide": "left",
            "labelOffX": -105,
            "labelOffY": -10,
        },
        {
            "buttonKey": "xbutton2",
            "label": "Forward button",
            "summaryType": "mapping",
            "normX": 0.5861,
            "normY": 0.6323,
            "labelSide": "left",
            "labelOffX": -130,
            "labelOffY": 35,
        },
        {
            "buttonKey": "xbutton1",
            "label": "Back button",
            "summaryType": "mapping",
            "normX": 0.6818,
            "normY": 0.5579,
            "labelSide": "right",
            "labelOffX": 160,
            "labelOffY": 10,
        },
    ],
}

MX_ANYWHERE_LAYOUT = {
    "key": "mx_anywhere",
    "label": "MX Anywhere family",
    "image_asset": "mouse_mx_anywhere_3s.png",
    "image_width": 400,
    "image_height": 320,
    "interactive": True,
    "manual_selectable": True,
    "note": "",
    "hotspots": [
        {
            "buttonKey": "middle",
            "label": "Middle button",
            "summaryType": "mapping",
            "normX": 0.33,
            "normY": 0.46,
            "labelSide": "left",
            "labelOffX": -200,
            "labelOffY": -60,
        },
        {
            "buttonKey": "gesture",
            "label": "Gesture button",
            "summaryType": "gesture",
            "normX": 0.46,
            "normY": 0.28,
            "labelSide": "right",
            "labelOffX": 150,
            "labelOffY": -70,
        },
        {
            "buttonKey": "xbutton2",
            "label": "Forward button",
            "summaryType": "mapping",
            "normX": 0.69,
            "normY": 0.53,
            "labelSide": "right",
            "labelOffX": 150,
            "labelOffY": 30,
        },
        {
            "buttonKey": "xbutton1",
            "label": "Back button",
            "summaryType": "mapping",
            "normX": 0.75,
            "normY": 0.45,
            "labelSide": "right",
            "labelOffX": 200,
            "labelOffY": -45,
        },
    ],
}

MX_VERTICAL_LAYOUT = {
    "key": "mx_vertical",
    "label": "MX Vertical family",
    "image_asset": "mx_vertical.png",
    "image_width": 380,
    "image_height": 360,
    "interactive": True,
    "manual_selectable": True,
    "note": "",
    "hotspots": [
        {
            "buttonKey": "middle",
            "label": "Middle button",
            "summaryType": "mapping",
            "normX": 0.22,
            "normY": 0.38,
            "labelSide": "left",
            "labelOffX": -200,
            "labelOffY": -30,
        },
        {
            "buttonKey": "xbutton2",
            "label": "Forward button",
            "summaryType": "mapping",
            "normX": 0.55,
            "normY": 0.32,
            "labelSide": "right",
            "labelOffX": 160,
            "labelOffY": 80,
        },
        {
            "buttonKey": "xbutton1",
            "label": "Back button",
            "summaryType": "mapping",
            "normX": 0.63,
            "normY": 0.28,
            "labelSide": "right",
            "labelOffX": 200,
            "labelOffY": 30,
        },
        {
            "buttonKey": "dpi_switch",
            "label": "DPI switch",
            "summaryType": "mapping",
            "normX": 0.61,
            "normY": 0.12,
            "labelSide": "right",
            "labelOffX": 160,
            "labelOffY": -30,
        },
    ],
}


DEVICE_LAYOUTS = {
    "mx_master": MX_MASTER_LAYOUT,
    "mx_anywhere": MX_ANYWHERE_LAYOUT,
    "mx_vertical": MX_VERTICAL_LAYOUT,
    "generic_mouse": GENERIC_MOUSE_LAYOUT,
    "generic_mouse_buttons": GENERIC_MOUSE_BUTTONS_LAYOUT,
    "tecknet_ms029": TECKNET_MS029_LAYOUT,
    "tecknet_gm011": TECKNET_GM011_LAYOUT,
    **LOGI_DEVICE_LAYOUTS,
}

# Maps a device-specific key like "mx_master_3s" to its family layout key.
# Entries here let per-device keys fall back to the family layout until a
# dedicated layout is added.  Extend this dict as new devices are cataloged.
_FAMILY_FALLBACKS = {
    "mx_master_3s": "mx_master",
    "mx_master_3": "mx_master",
    "mx_master_2s": "mx_master",
    "mx_anywhere_2s": "mx_anywhere",
    "mx_anywhere_2": "mx_anywhere",
    "mx_anywhere_3s": "mx_anywhere",
    "mx_anywhere_3": "mx_anywhere",
}


def get_device_layout(layout_key=None):
    """Return the layout dict for *layout_key* with a fallback chain.

    1. Exact match in DEVICE_LAYOUTS  (device-specific, e.g. "mx_master_4")
    2. Family fallback via _FAMILY_FALLBACKS  (e.g. "mx_master_4" -> "mx_master")
    3. generic_mouse
    """
    key = layout_key or ""
    layout = DEVICE_LAYOUTS.get(key)
    if layout is None:
        family = _FAMILY_FALLBACKS.get(key, "")
        layout = DEVICE_LAYOUTS.get(family, DEVICE_LAYOUTS["generic_mouse"])
    return deepcopy(layout)


def get_manual_layout_choices():
    choices = [{"key": "", "label": "Auto-detect"}]
    for layout in DEVICE_LAYOUTS.values():
        if layout.get("manual_selectable"):
            choices.append({
                "key": layout["key"],
                "label": layout.get("label", layout["key"]),
            })
    return choices
