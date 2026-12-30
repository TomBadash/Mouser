"""
Presence detection for non-HID++ mice.

Upstream decides "a mouse is here" from the HID++ listener connecting
(``HidGestureListener``).  Plain HID mice never connect over HID++, so their
presence has to come from a plain HID enumeration instead.  This module polls
``hidapi`` for every vendor and reports a device only when
``core/device_profiles.py`` recognises it -- an unknown mouse or a trackpad
must never be reported, because "present" is what makes the mouse hooks start
intercepting OS events (see ``mouse_hook_base._should_intercept_events``).

The hidapi handle is borrowed from ``core.hid_gesture`` so the module keeps a
single import/fallback path (linux hidraw vs hid, macOS non-exclusive open).
Everything here is testable without hardware: pass ``enumerate_fn``.
"""

from __future__ import annotations

import threading
import time
from dataclasses import dataclass

from core import hid_gesture as _hid_gesture
from core.device_profiles import profile_to_device_info, resolve_device_profile

HIDAPI_OK = bool(getattr(_hid_gesture, "HIDAPI_OK", False))
_hid = getattr(_hid_gesture, "_hid", None)

_USAGE_PAGE_GENERIC_DESKTOP = 0x01
_USAGE_MOUSE = 0x02

# Default poll interval.  Presence only gates interception and the UI's
# connected indicator, so a couple of seconds is plenty and keeps hidapi
# traffic negligible.
DEFAULT_POLL_INTERVAL_S = 2.0


@dataclass(frozen=True)
class HidDeviceRef:
    """One enumerated HID interface."""

    vendor_id: int
    product_id: int
    product_string: str = ""
    transport: str = ""
    path: bytes = b""
    usage_page: int = 0
    usage: int = 0

    @property
    def identity(self) -> tuple[int, int, bytes]:
        return (self.vendor_id, self.product_id, self.path)


def _coerce_int(value, default=0):
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def _coerce_bytes(value) -> bytes:
    if isinstance(value, bytes):
        return value
    if isinstance(value, bytearray):
        return bytes(value)
    if isinstance(value, str):
        return value.encode("utf-8", errors="replace")
    return b""


def _is_mouse_like(ref: HidDeviceRef) -> bool:
    """True for interfaces that can be a mouse.

    ``hidapi`` on some backends reports no usage metadata (0/0); those are kept
    because the profile registry still has to match vendor+product id.  A
    keyboard collection sharing a mouse's vendor id is filtered out here.
    """
    if ref.usage_page == _USAGE_PAGE_GENERIC_DESKTOP and ref.usage == _USAGE_MOUSE:
        return True
    if ref.usage_page == 0 and ref.usage == 0:
        return True
    return False


def enumerate_mouse_devices(enumerate_fn=None) -> list[HidDeviceRef]:
    """Return every mouse-like HID interface hidapi can see (all vendors)."""
    if enumerate_fn is None:
        if not HIDAPI_OK or _hid is None:
            return []
        enumerate_fn = _hid.enumerate
    try:
        raw_infos = list(enumerate_fn())
    except Exception:
        return []
    refs: list[HidDeviceRef] = []
    seen = set()
    for info in raw_infos:
        try:
            ref = HidDeviceRef(
                vendor_id=_coerce_int(info.get("vendor_id")),
                product_id=_coerce_int(info.get("product_id")),
                product_string=info.get("product_string") or "",
                transport=info.get("transport") or "",
                path=_coerce_bytes(info.get("path")),
                usage_page=_coerce_int(info.get("usage_page")),
                usage=_coerce_int(info.get("usage")),
            )
        except AttributeError:
            continue
        if not ref.vendor_id or not ref.product_id:
            continue
        if not _is_mouse_like(ref):
            continue
        if ref.identity in seen:
            continue
        seen.add(ref.identity)
        refs.append(ref)
    return refs


def match_present_profile(refs):
    """Return ``(profile, ref)`` for the first recognised device, else ``None``."""
    for ref in refs or ():
        profile = resolve_device_profile(
            vendor_id=ref.vendor_id,
            product_id=ref.product_id,
            product_name=ref.product_string,
        )
        if profile is not None:
            return profile, ref
    return None


def find_preview_device_info(enumerate_fn=None):
    """Return ``ConnectedDeviceInfo`` for a recognised mouse, else ``None``.

    Descriptive only: lets the UI show a connected mouse, its name and its
    layout before remapping hooks are allowed to start (for example while macOS
    Accessibility permission is still pending). Never starts input hooks.
    """
    matched = match_present_profile(enumerate_mouse_devices(enumerate_fn))
    if not matched:
        return None
    profile, ref = matched
    return profile_to_device_info(
        profile,
        vendor_id=ref.vendor_id,
        product_id=ref.product_id,
        product_name=ref.product_string,
        transport=ref.transport,
        source="hid-preview",
    )


class DevicePresenceWatcher:
    """Polls HID enumeration and fires callbacks on presence transitions."""

    def __init__(
        self,
        on_present=None,
        on_gone=None,
        interval=DEFAULT_POLL_INTERVAL_S,
        enumerate_fn=None,
    ):
        self._on_present = on_present
        self._on_gone = on_gone
        self._interval = max(0.05, float(interval))
        self._enumerate_fn = enumerate_fn
        self._stop_event = threading.Event()
        self._thread = None
        self._profile = None
        self._ref = None
        self._lock = threading.Lock()

    # ── lifecycle ────────────────────────────────────────────────
    def start(self) -> bool:
        with self._lock:
            if self._thread is not None and self._thread.is_alive():
                return True
            if not HIDAPI_OK and self._enumerate_fn is None:
                return False
            self._stop_event.clear()
            self._thread = threading.Thread(
                target=self._run, daemon=True, name="DevicePresence"
            )
            self._thread.start()
            return True

    def stop(self) -> None:
        self._stop_event.set()
        thread = self._thread
        if thread is not None and thread.is_alive():
            thread.join(timeout=2.0)
        self._thread = None

    @property
    def present_profile(self):
        return self._profile

    @property
    def present_ref(self):
        return self._ref

    # ── polling ──────────────────────────────────────────────────
    def poll_once(self):
        """One enumeration pass; returns the matched profile or ``None``."""
        refs = enumerate_mouse_devices(self._enumerate_fn)
        matched = match_present_profile(refs)
        profile, ref = matched if matched else (None, None)
        previous = self._profile
        if profile is not None and (
            previous is None or profile.key != previous.key
        ):
            self._profile = profile
            self._ref = ref
            self._emit(self._on_present, profile, ref)
        elif profile is None and previous is not None:
            self._profile = None
            self._ref = None
            self._emit(self._on_gone, previous, None)
        elif profile is not None:
            # Same device still present: refresh the ref, no transition.
            self._ref = ref
        return profile

    def _run(self):
        while not self._stop_event.is_set():
            try:
                self.poll_once()
            except Exception as exc:  # pragma: no cover - defensive
                print(f"[DevicePresence] poll error: {exc}")
            self._stop_event.wait(self._interval)

    @staticmethod
    def _emit(callback, profile, ref):
        if callback is None:
            return
        try:
            callback(profile, ref)
        except Exception as exc:  # pragma: no cover - defensive
            print(f"[DevicePresence] callback error: {exc}")
