"""Minimal HID report descriptor inspection.

Plain HID mice are identified in ``core/device_profiles.py`` by vendor/product
id or product string.  Some mice hide behind a generic 2.4 GHz receiver whose
vendor/product id and product string (``"2.4G Receiver"``) say nothing about
the mouse itself, so a plain id match would either miss the mouse or claim
every mouse paired to that receiver.  For those cases a profile may declare the
receiver product id in ``dongle_product_ids``; the device is then claimed only
when the HID report descriptor exposes the controls the profile advertises.

This module parses just enough of a report descriptor (short items, global
usages, local usage ranges) to answer two questions:

* how many button usages does the device report (Usage Page 0x09), and
* which other input usages does it expose (e.g. Generic Desktop 0x38 Wheel,
  Consumer 0x0238 AC Pan).

It is not a report parser and never reads input reports.
"""

from __future__ import annotations

from dataclasses import dataclass, field

USAGE_PAGE_GENERIC_DESKTOP = 0x01
USAGE_PAGE_BUTTON = 0x09
USAGE_PAGE_CONSUMER = 0x0C

USAGE_WHEEL = 0x38
USAGE_AC_PAN = 0x0238

_TYPE_MAIN = 0
_TYPE_GLOBAL = 1
_TYPE_LOCAL = 2

_TAG_INPUT = 0x8
_TAG_USAGE = 0x0
_TAG_USAGE_MIN = 0x1
_TAG_USAGE_MAX = 0x2
_TAG_USAGE_PAGE = 0x0
_TAG_REPORT_COUNT = 9

# Usage ranges are only ever used for small contiguous sets in practice; cap
# the expansion so a bogus descriptor cannot blow up into a huge set.
_MAX_RANGE = 256


@dataclass(frozen=True)
class HidDescriptorControls:
    """What a HID report descriptor says the device can report."""

    buttons: int = 0
    usages: frozenset = field(default_factory=frozenset)

    def has_usage(self, usage_page: int, usage: int) -> bool:
        return (usage_page, usage) in self.usages


def parse_descriptor(descriptor) -> HidDescriptorControls:
    """Return the controls described by ``descriptor`` (bytes-like).

    Tolerant by design: malformed or truncated input never raises, it just
    yields what could be parsed.  Feature and output reports are ignored; only
    Input items count, because only those reach the host as events.
    """
    try:
        data = bytes(descriptor or b"")
    except (TypeError, ValueError):
        return HidDescriptorControls()

    buttons = 0
    usages = set()
    usage_page = 0
    report_count = None
    usages_local = []
    usage_min = None
    usage_max = None

    i = 0
    n = len(data)
    while i < n:
        prefix = data[i]
        i += 1
        if prefix == 0xFE:  # long item: size byte, tag byte, data
            if i + 1 > n:
                break
            size = data[i]
            i += 2 + size
            continue
        size = prefix & 0x03
        size = 4 if size == 3 else size
        item_type = (prefix >> 2) & 0x03
        tag = (prefix >> 4) & 0x0F
        if i + size > n:
            break
        value = int.from_bytes(data[i : i + size], "little")
        i += size

        if item_type == _TYPE_GLOBAL:
            if tag == _TAG_USAGE_PAGE:
                usage_page = value
            elif tag == _TAG_REPORT_COUNT:
                report_count = value
        elif item_type == _TYPE_LOCAL:
            if tag == _TAG_USAGE:
                usages_local.append(value)
            elif tag == _TAG_USAGE_MIN:
                usage_min = value
            elif tag == _TAG_USAGE_MAX:
                usage_max = value
        elif item_type == _TYPE_MAIN:
            if tag == _TAG_INPUT:
                if usage_page == USAGE_PAGE_BUTTON:
                    # Count only button usages this Input item actually
                    # reports: receivers often declare Usage Max 5/8 with a
                    # smaller Report Count for a 3-button mouse paired to it.
                    reported = []
                    if usages_local:
                        reported = list(dict.fromkeys(usages_local))
                    elif usage_min is not None and usage_max is not None:
                        last = min(usage_max, usage_min + _MAX_RANGE - 1)
                        reported = list(range(usage_min, last + 1))
                    elif usage_min is not None:
                        reported = [usage_min]
                    if report_count is not None:
                        reported = reported[:report_count]
                    high = max(
                        (u for u in reported if 0 < u <= _MAX_RANGE), default=0
                    )
                    if high > buttons:
                        buttons = high
                else:
                    for usage in usages_local:
                        usages.add((usage_page, usage & 0xFFFF))
                    if usage_min is not None and usage_max is not None:
                        span = min(usage_max, usage_min + _MAX_RANGE)
                        for usage in range(usage_min, span + 1):
                            usages.add((usage_page, usage & 0xFFFF))
            # Local state is cleared after every main item (HID spec 6.2.2.5).
            usages_local = []
            usage_min = None
            usage_max = None

    return HidDescriptorControls(buttons=buttons, usages=frozenset(usages))
