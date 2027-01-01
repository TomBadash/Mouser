"""
Presence detection for non-HID++ mice.

Upstream decides "a mouse is here" from the HID++ listener connecting
(``HidGestureListener``).  Plain HID mice never connect over HID++, so their
presence has to come from a plain HID enumeration instead.  This module polls
``hidapi`` for every vendor and reports a device only when
``core/device_profiles.py`` recognises it -- an unknown mouse or a trackpad
must never be reported, because "present" is what makes the mouse hooks start
intercepting OS events (see ``mouse_hook_base._should_intercept_events``).

All ``hidapi`` enumeration is serialized with the HID++ listener through
``core.hid_gesture.HID_API_SERIAL_LOCK`` and runs inside
``core.hid_gesture._AutoreleasePool`` (per hidapi's threading guidance and
macOS autorelease rules).  The watcher polls on a 5 s interval by default,
skips polling entirely when ``should_poll`` returns False (for example while
a Logitech HID++ mouse is connected), and wakes immediately on ``wake()``.

Everything here is testable without hardware: pass ``enumerate_fn``.
"""

from __future__ import annotations

import threading
import time
from dataclasses import dataclass

from core import hid_gesture as _hid_gesture
from core.device_profiles import dongle_profiles, resolve_device_profile
from core.hid_descriptor import parse_descriptor

HIDAPI_OK = bool(getattr(_hid_gesture, "HIDAPI_OK", False))
_hid = getattr(_hid_gesture, "_hid", None)

_USAGE_PAGE_GENERIC_DESKTOP = 0x01
_USAGE_MOUSE = 0x02

# Default poll interval.  Presence only gates interception and the UI's
# connected indicator; while no Logitech HID++ mouse is connected, 5 s keeps
# hidapi enumeration traffic negligible (and 0 enumerations while HID++ is
# connected via ``should_poll``).
DEFAULT_POLL_INTERVAL_S = 5.0
# Upper bound for empty-poll backoff (doubles 5 s -> 10 s -> 20 s -> 30 s while
# nothing matches, reset on a match or an explicit wake()).
MAX_POLL_INTERVAL_S = 30.0
# Minimum spacing between input-activity wakes from hot OS callbacks. Bounds
# hidapi enumeration to at most one per second during continuous mouse
# movement while a plain-HID mouse is still away.
INPUT_WAKE_MIN_INTERVAL_S = 1.0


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
    """Return every mouse-like HID interface hidapi can see (all vendors).

    ``hidapi`` requires ``hid_enumerate`` to be serialized with other
    ``hid_enumerate`` / ``hid_open`` / ``hid_open_path`` / ``hid_close`` calls,
    so the call (including injected ``enumerate_fn``) runs under
    ``HID_API_SERIAL_LOCK`` and inside an ``_AutoreleasePool``.  Exceptions
    (including backend errors) return an empty list.
    """
    if enumerate_fn is None:
        if not HIDAPI_OK or _hid is None:
            return []
        enumerate_fn = _hid.enumerate
    try:
        with _hid_gesture.HID_API_SERIAL_LOCK, _hid_gesture._AutoreleasePool():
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


def match_present_profile(refs, descriptor_controls_fn=None):
    """Return ``(profile, ref)`` for the first recognised device, else ``None``.

    Devices identified by vendor/product id or product string win outright.
    Only when nothing matched that way are receiver dongles considered: their
    ids identify the receiver, not the mouse paired to it, so the HID report
    descriptor has to prove the mouse behind it exposes every control the
    profile advertises (see ``device_profiles.profile_supports_controls``).
    """
    refs = tuple(refs or ())
    for ref in refs:
        profile = resolve_device_profile(
            vendor_id=ref.vendor_id,
            product_id=ref.product_id,
            product_name=ref.product_string,
        )
        if profile is not None:
            return profile, ref
    for ref in refs:
        if not dongle_profiles(ref.vendor_id, ref.product_id):
            continue
        if descriptor_controls_fn is not None:
            controls = descriptor_controls_fn(ref)
        else:
            controls = _descriptor_controls(ref.path)
        if controls is None:
            continue
        profile = resolve_device_profile(
            vendor_id=ref.vendor_id,
            product_id=ref.product_id,
            product_name=ref.product_string,
            descriptor=controls,
        )
        if profile is not None:
            return profile, ref
    return None


_DESCRIPTOR_CACHE_TTL_S = 30.0
_descriptor_cache = {}
_descriptor_cache_lock = threading.Lock()


def _hidapi_report_descriptor(path) -> bytes:
    """Read the raw HID report descriptor for one interface, else ``b""``."""
    if not HIDAPI_OK or _hid is None or not path:
        return b""
    with _hid_gesture.HID_API_SERIAL_LOCK, _hid_gesture._AutoreleasePool():
        device = _hid.device()
        device.open_path(path)
        try:
            descriptor = device.get_report_descriptor()
        finally:
            device.close()
    return bytes(descriptor or b"")


def _descriptor_controls(path, read_fn=None):
    """Parsed descriptor controls for ``path``, caching successful reads only.

    Only receiver dongles ever get here, so the open is rare; the short TTL
    keeps polling cheap while still noticing a different mouse being paired to
    the same receiver. Failures (transient open errors right after plug-in or
    wake, empty reads) are never cached so the next poll retries them.
    """
    key = _coerce_bytes(path)
    now = time.monotonic()
    with _descriptor_cache_lock:
        cached = _descriptor_cache.get(key)
    if cached is not None and (now - cached[0]) < _DESCRIPTOR_CACHE_TTL_S:
        return cached[1]
    controls = None
    try:
        raw = read_fn(key) if read_fn is not None else _hidapi_report_descriptor(key)
        if raw:
            controls = parse_descriptor(raw)
    except Exception:  # pragma: no cover - defensive, hidapi can raise
        controls = None
    if controls is not None:
        with _descriptor_cache_lock:
            for stale_key in [
                k
                for k, (ts, _) in _descriptor_cache.items()
                if now - ts >= _DESCRIPTOR_CACHE_TTL_S
            ]:
                _descriptor_cache.pop(stale_key, None)
            _descriptor_cache[key] = (now, controls)
    return controls


class DevicePresenceWatcher:
    """Polls HID enumeration and fires callbacks on presence transitions.

    Polls at ``interval`` while a profiled mouse is present and doubles the
    wait on consecutive empty polls up to ``MAX_POLL_INTERVAL_S`` (30 s) to
    keep idle HID discovery (and issue #238-style IOKit churn) low. A match or
    an explicit ``wake()`` resets the wait back to ``interval``.
    """

    def __init__(
        self,
        on_present=None,
        on_gone=None,
        interval=DEFAULT_POLL_INTERVAL_S,
        enumerate_fn=None,
        should_poll=None,
        descriptor_controls_fn=None,
    ):
        self._on_present = on_present
        self._on_gone = on_gone
        self._interval = max(0.05, float(interval))
        self._enumerate_fn = enumerate_fn
        self._should_poll = should_poll
        self._descriptor_controls_fn = descriptor_controls_fn
        self._stop_event = threading.Event()
        self._wake_event = threading.Event()
        self._thread = None
        self._profile = None
        self._ref = None
        self._lock = threading.Lock()
        self._wake_generation = 0
        self._last_input_wake_at = None
        self._poll_interval = self._interval

    # ── lifecycle ────────────────────────────────────────────────
    def start(self) -> bool:
        with self._lock:
            if self._thread is not None and self._thread.is_alive():
                return True
            if not HIDAPI_OK and self._enumerate_fn is None:
                return False
            self._stop_event.clear()
            self._wake_event.clear()
            self._thread = threading.Thread(
                target=self._run, daemon=True, name="DevicePresence"
            )
            self._thread.start()
            return True

    def stop(self) -> None:
        self._stop_event.set()
        self._wake_event.set()
        thread = self._thread
        if thread is not None and thread.is_alive():
            thread.join(timeout=2.0)
        self._thread = None

    def wake(self) -> None:
        """Wake the background loop so the next poll runs immediately."""
        with self._lock:
            self._wake_generation += 1
            self._wake_event.set()

    def wake_from_input(
        self, *, now=None, min_interval_s=INPUT_WAKE_MIN_INTERVAL_S
    ) -> bool:
        """Throttled ``wake()`` for pass-through OS input callbacks.

        A sleeping plain-HID mouse disconnects from the OS; while it is away
        ``_run`` backs its empty polls off up to ``MAX_POLL_INTERVAL_S`` (30 s)
        and CGEventTap/WH_MOUSE_LL pass events through unmapped.  Calling
        ``wake()`` directly from every mouse-move would enumerate hidapi
        continuously, so input-driven wakes are rate-limited to at most one
        per ``min_interval_s`` and skipped entirely once a plain-HID profile
        is present or after ``stop()``.  Returns True when a wake was issued.
        """
        with self._lock:
            if self._stop_event.is_set() or self._profile is not None:
                return False
            ts = time.monotonic() if now is None else float(now)
            last = self._last_input_wake_at
            if last is not None and (ts - last) < min_interval_s:
                return False
            self._last_input_wake_at = ts
            self._wake_generation += 1
            self._wake_event.set()
            return True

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
        matched = match_present_profile(refs, self._descriptor_controls_fn)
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

    def _should_poll_now(self) -> bool:
        callback = self._should_poll
        if callback is None:
            return True
        try:
            return bool(callback())
        except Exception as exc:  # pragma: no cover - defensive
            print(f"[DevicePresence] should_poll error: {exc}")
            return False

    def _run(self):
        poll_interval = self._interval
        self._poll_interval = poll_interval
        while not self._stop_event.is_set():
            with self._lock:
                generation = self._wake_generation
            polled = False
            matched = None
            if self._should_poll_now():
                try:
                    matched = self.poll_once()
                except Exception as exc:  # pragma: no cover - defensive
                    print(f"[DevicePresence] poll error: {exc}")
                    matched = None
                polled = True
            if polled and matched is not None:
                poll_interval = self._interval
            self._poll_interval = poll_interval
            self._wake_event.wait(poll_interval)
            self._wake_event.clear()
            if not polled or matched is not None or self._wake_generation != generation:
                poll_interval = self._interval
            else:
                poll_interval = min(poll_interval * 2, MAX_POLL_INTERVAL_S)
            self._poll_interval = poll_interval

    @staticmethod
    def _emit(callback, profile, ref):
        if callback is None:
            return
        try:
            callback(profile, ref)
        except Exception as exc:  # pragma: no cover - defensive
            print(f"[DevicePresence] callback error: {exc}")
