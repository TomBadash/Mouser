"""
Vendor-agnostic device profiles for mice that do not speak HID++.

Upstream Mouser identifies devices through the Logitech catalog
(``core/logi_devices.py``) plus live HID++ discovery.  That path can only ever
describe Logitech hardware: the HID++ listener enumerates VID 0x046D only and
every capability (gesture CIDs, software DPI, wheel features) comes from HID++
feature reports.

This module adds a second, deliberately small registry for the other half of
the world: plain HID mice.  A profile is pure data -- vendor/product ids,
optional name patterns, the config button keys the mouse physically has, and
the UI layout to draw for it.  Presence detection lives in
``core/device_presence.py``; nothing here talks to hardware.

Design rules (see docs/teknet-port.md):

* The Logitech catalog is *not* rewritten.  ``resolve_device_profile`` only
  answers questions about non-HID++ mice.
* Profiles never claim a button the mouse cannot send.  A profile with
  ``supports_dpi=False`` gets no software DPI control even if the mouse has a
  DPI control on its body (that control then never reaches the host, and the
  buttons the mouse does report -- e.g. its side buttons -- are listed as
  ``xbutton1``/``xbutton2`` and go through the ordinary mouse hook).
* Matching is conservative: exact vendor + product id first, then vendor +
  name pattern.  Name alone never matches across vendors, so an unrelated
  device that happens to share a word is never hijacked.  Both the product
  ids and the name patterns are restricted to hardware-verified models.
"""

from __future__ import annotations

from dataclasses import dataclass

from core.hid_descriptor import (
    USAGE_AC_PAN,
    USAGE_PAGE_CONSUMER,
    parse_descriptor,
)
from core.logi_devices import (
    DEFAULT_DPI_MAX,
    DEFAULT_DPI_MIN,
    GENERIC_BUTTONS,
    ConnectedDeviceInfo,
)


@dataclass(frozen=True)
class DeviceProfile:
    """Static description of a non-HID++ mouse."""

    key: str
    display_name: str
    vendor_ids: tuple[int, ...]
    product_ids: tuple[int, ...] = ()
    # Product ids of USB receivers the mouse hides behind (e.g. a generic
    # "2.4G Receiver" dongle that pairs several different mice).  Never
    # matched on id alone: the device is claimed only when its HID report
    # descriptor exposes every control the profile advertises (see
    # profile_supports_controls).
    dongle_product_ids: tuple[int, ...] = ()
    # Case-insensitive substrings of the HID product string.  Only consulted
    # when the vendor id already matches.
    name_patterns: tuple[str, ...] = ()
    buttons: tuple[str, ...] = GENERIC_BUTTONS
    ui_layout: str = "generic_mouse_buttons"
    # HID++ is Logitech's vendor protocol; a plain HID mouse never has it.
    hidpp: bool = False
    supports_gesture: bool = False
    # Software DPI control needs HID++ feature 0x2201.  A mouse with a DPI
    # button still reports False here: the button is remappable, the sensor
    # resolution is not.
    supports_dpi: bool = False
    supports_battery: bool = False
    dpi_min: int = DEFAULT_DPI_MIN
    dpi_max: int = DEFAULT_DPI_MAX

    def matches(self, vendor_id=None, product_id=None, product_name=None) -> bool:
        if vendor_id is None:
            return False
        try:
            vendor = int(vendor_id)
        except (TypeError, ValueError):
            return False
        if vendor not in self.vendor_ids:
            return False
        if product_id is not None:
            try:
                pid = int(product_id)
            except (TypeError, ValueError):
                pid = None
            if pid is not None and pid in self.product_ids:
                return True
        normalized = _normalize_name(product_name)
        if normalized:
            return any(
                _normalize_name(pattern) in normalized
                for pattern in self.name_patterns
                if pattern
            )
        return False


def _normalize_name(value) -> str:
    if not value:
        return ""
    return " ".join(str(value).strip().lower().replace("_", " ").split())


TECKNET_BUTTONS = ("middle", "xbutton1", "xbutton2", "hscroll_left", "hscroll_right")

# Tecknet TK-MS029 (BEKEN radio, verified on real hardware over BLE as
# "TK-MS029 BT1", VID 0x25A7 / PID 0xFAA0).  Its HID report descriptor exposes
# exactly five button bits and one AC Pan usage:
#
#   button 1 = left, 2 = right, 3 = wheel click,
#   button 4 = rear side button (below the side wheel),
#   button 5 = front side button (below the side wheel),
#   AC Pan   = the side scroll wheel (horizontal scroll, no button).
#
# So the two side buttons are ordinary OS buttons (xbutton1/xbutton2), the
# side wheel drives horizontal scrolling, and there is no sixth button event:
# the mouse's DPI levels are changed on the device, not reported to the host.
# The profile claims exactly those five controls -- the same set the MX Master
# 3S layout uses, minus its gesture button.  Matching is deliberately narrow:
# only PID 0xFAA0 or a vendor-matched name containing "tk-ms029", so other
# BEKEN-based mice and other Tecknet models are never claimed.
TECKNET_MS029_PROFILE = DeviceProfile(
    key="tecknet_ms029",
    display_name="Tecknet MS029 Mouse",
    # 0x25A7 is BEKEN, the OEM radio vendor id seen on the TK-MS029; only the
    # verified TK-MS029 product id 0xFAA0 and "tk-ms029" name are matched.
    vendor_ids=(0x25A7,),
    product_ids=(0xFAA0,),
    # Same mouse over its 2.4 GHz dongle instead of BLE: the receiver reports
    # itself as VID 0x25A7 / PID 0xFA61 "2.4G Receiver", so the id says
    # nothing about which mouse is paired to it.  Claim it only when the
    # descriptor still exposes the 5 buttons and the AC Pan side wheel.
    dongle_product_ids=(0xFA61,),
    name_patterns=("tk-ms029",),
    buttons=TECKNET_BUTTONS,
    ui_layout="tecknet_ms029",
    # Six on-device DPI levels up to 4800; the sensor is set on the mouse, so
    # these values are metadata only (supports_dpi stays False).
    dpi_max=4800,
)

# Tecknet TK-GM011 ("2.4G Wireless Receiver", verified on real hardware on
# macOS as VID 0x32C2 / PID 0x0027, manufacturer "HS6219").  The mouse only
# talks through that receiver, whose id and "2.4G Wireless Receiver" string
# say nothing about the paired mouse, so it is matched as a dongle: the
# receiver's HID report descriptor declares 8 button bits, 12-bit X/Y, a wheel
# and a Consumer AC Pan usage, and the profile is claimed only when at least
# buttons 3/4/5 are declared (profile_supports_controls).
#
# Live input reports captured from the receiver show which buttons actually
# reach the host:
#
#   button 1 = left, 2 = right, 3 = wheel click,
#   button 4 = rear side button (Back, xbutton1),
#   button 5 = front side button (Forward, xbutton2),
#   no AC Pan events ever: the mouse has no horizontal wheel (the descriptor's
#   AC Pan usage is unused), so no hscroll key is claimed.
#
# The remaining controls never reach the host: the Fire button is a firmware
# triple left-click burst (three button-1 presses), and DPI up/down and the
# lighting button are device-local (the vendor's Windows driver reprograms
# them through its own HID protocol, which this profile deliberately does not
# talk).  No sixth button event exists, so dpi_switch is not claimed either.
TECKNET_GM011_BUTTONS = ("middle", "xbutton1", "xbutton2")

TECKNET_GM011_PROFILE = DeviceProfile(
    key="tecknet_gm011",
    display_name="Tecknet GM011 Mouse",
    # 0x32C2 is the receiver's vendor id; the profile is only ever claimed
    # through the descriptor-gated dongle pass below.
    vendor_ids=(0x32C2,),
    dongle_product_ids=(0x0027,),
    buttons=TECKNET_GM011_BUTTONS,
    ui_layout="tecknet_gm011",
    # Six on-device DPI levels (defaults 800/1200/2400/3200/4800/8000 on an
    # S203 sensor that reaches 12800); the sensor is set on the mouse, so these
    # values are metadata only (supports_dpi stays False).
    dpi_min=800,
    dpi_max=12800,
)

# Non-auto-matched template profile for explicit callers and tests only
# (``vendor_ids=()`` keeps it out of ``resolve_device_profile`` matching; it is
# deliberately absent from ``DEVICE_PROFILES``).  Claims only the three buttons
# every mouse has, matching the ``generic_mouse_buttons`` layout hotspots.
GENERIC_MOUSE_PROFILE = DeviceProfile(
    key="generic_hid_mouse",
    display_name="Generic mouse",
    vendor_ids=(),
    product_ids=(),
    name_patterns=(),
    buttons=GENERIC_BUTTONS,
    ui_layout="generic_mouse_buttons",
)

DEVICE_PROFILES = (TECKNET_MS029_PROFILE, TECKNET_GM011_PROFILE)


def iter_device_profiles():
    return DEVICE_PROFILES


# Config button keys backed by ordinary HID button bits, in HID order.
# "middle" is button 3, xbutton1 the rear side button (button 4),
# xbutton2 the front side button (button 5).
_REQUIRED_BUTTON_INDEX = {"middle": 3, "xbutton1": 4, "xbutton2": 5}
_HSCROLL_KEYS = ("hscroll_left", "hscroll_right")


def profile_supports_controls(profile, controls) -> bool:
    """True if a parsed HID descriptor exposes every control ``profile`` claims.

    Used for mice hidden behind a generic receiver: the receiver's ids cannot
    identify the mouse, so the descriptor has to prove the hardware really has
    the buttons and the horizontal wheel the profile advertises.  A control
    this module cannot verify (an unknown button key) is treated as absent.
    """
    if controls is None:
        return False
    needed_buttons = 0
    needs_ac_pan = False
    for key in profile.buttons:
        if key in _HSCROLL_KEYS:
            needs_ac_pan = True
            continue
        index = _REQUIRED_BUTTON_INDEX.get(key)
        if index is None:
            return False
        if index > needed_buttons:
            needed_buttons = index
    if getattr(controls, "buttons", 0) < needed_buttons:
        return False
    if needs_ac_pan and not controls.has_usage(USAGE_PAGE_CONSUMER, USAGE_AC_PAN):
        return False
    return True


def dongle_profiles(vendor_id, product_id):
    """Profiles that could claim this vendor/product as a receiver dongle."""
    try:
        vendor = int(vendor_id)
        pid = int(product_id)
    except (TypeError, ValueError):
        return ()
    return tuple(
        profile
        for profile in DEVICE_PROFILES
        if vendor in profile.vendor_ids and pid in profile.dongle_product_ids
    )


def resolve_device_profile(
    vendor_id=None, product_id=None, product_name=None, descriptor=None
):
    """Return the profile matching this HID device, or ``None``.

    Exact vendor+product id wins over vendor+name, so a catalogued PID is
    never re-routed by a renamed product string.  A receiver-dongle product id
    (``dongle_product_ids``) matches only when ``descriptor`` -- the raw HID
    report descriptor, or an already parsed ``HidDescriptorControls`` -- shows
    the controls the profile advertises.
    """
    if vendor_id is None:
        return None
    try:
        vendor = int(vendor_id)
    except (TypeError, ValueError):
        return None
    if product_id is not None:
        try:
            pid = int(product_id)
        except (TypeError, ValueError):
            pid = None
        if pid is not None:
            for profile in DEVICE_PROFILES:
                if vendor in profile.vendor_ids and pid in profile.product_ids:
                    return profile
    for profile in DEVICE_PROFILES:
        if profile.matches(
            vendor_id=vendor, product_id=None, product_name=product_name
        ):
            return profile
    if descriptor is not None:
        controls = descriptor
        if isinstance(descriptor, (bytes, bytearray, memoryview, str)):
            controls = parse_descriptor(descriptor)
        for profile in dongle_profiles(vendor, product_id):
            if profile_supports_controls(profile, controls):
                return profile
    return None


def profile_to_device_info(
    profile: DeviceProfile,
    *,
    vendor_id=None,
    product_id=None,
    product_name=None,
    transport=None,
    source="hid-enumerate",
) -> ConnectedDeviceInfo:
    """Wrap a profile in the ``ConnectedDeviceInfo`` the engine/UI already use.

    Capability flags stay at their HID++-less defaults: no gesture CIDs, no
    wheel features, no hires/thumb wheel, no software DPI.  That is what keeps
    every HID++-only UI surface hidden for these devices without any special
    casing downstream.
    """
    try:
        pid = int(product_id) if product_id not in (None, "") else None
    except (TypeError, ValueError):
        pid = None
    return ConnectedDeviceInfo(
        key=profile.key,
        display_name=profile.display_name,
        product_id=pid,
        product_name=product_name or profile.display_name,
        transport=transport,
        source=source,
        ui_layout=profile.ui_layout,
        image_asset="icons/mouse-simple.svg",
        supported_buttons=tuple(profile.buttons),
        gesture_cids=(),
        dpi_min=profile.dpi_min,
        dpi_max=profile.dpi_max,
    )
