"""
Shared mouse hook behavior used by platform implementations.
"""

import queue
import threading
import time

try:
    from core.hid_gesture import HidGestureListener
except Exception:
    HidGestureListener = None

from core.device_presence import DevicePresenceWatcher
from core.device_profiles import profile_to_device_info
from core.gesture_recognizer import GestureRecognizer
from core.logi_devices import DPI_SWITCH_CIDS
from core.mouse_hook_types import HidRuntimeState, MouseEvent, format_debug_details

# Swipe direction -> event, per event family. The Gesture button (thumb)
# always uses the gesture_* family; the Sense Panel (MX Master 4 primary
# gesture control) uses the sense_* family.
_GESTURE_SWIPE_EVENTS = {
    "left": MouseEvent.GESTURE_SWIPE_LEFT,
    "right": MouseEvent.GESTURE_SWIPE_RIGHT,
    "up": MouseEvent.GESTURE_SWIPE_UP,
    "down": MouseEvent.GESTURE_SWIPE_DOWN,
}
_SENSE_SWIPE_EVENTS = {
    "left": MouseEvent.SENSE_SWIPE_LEFT,
    "right": MouseEvent.SENSE_SWIPE_RIGHT,
    "up": MouseEvent.SENSE_SWIPE_UP,
    "down": MouseEvent.SENSE_SWIPE_DOWN,
}
# Backwards-compatible alias (primary control default family).
_SWIPE_EVENTS = _GESTURE_SWIPE_EVENTS
# Per-button slide-gesture direction -> event (owner carried in raw_data).
_BUTTON_SWIPE_EVENTS = {
    "left": MouseEvent.BUTTON_SWIPE_LEFT,
    "right": MouseEvent.BUTTON_SWIPE_RIGHT,
    "up": MouseEvent.BUTTON_SWIPE_UP,
    "down": MouseEvent.BUTTON_SWIPE_DOWN,
}

# Extra OS-level buttons (beyond middle/back/forward) reuse an existing config
# button key instead of adding config surface: the key already carries the
# user's mapping, its named action and per-device layout overrides, so a mouse
# whose DPI button shows up as a plain OS button number gains remapping for
# free.  Each platform maps its own button identity (Quartz button number,
# evdev key code) onto these keys -- see ``extra_button_event``.
EXTRA_BUTTON_KEY_EVENTS = {
    "dpi_switch": (MouseEvent.DPI_SWITCH_DOWN, MouseEvent.DPI_SWITCH_UP),
}


def extra_button_event(button_key, pressed):
    """MouseEvent for an extra OS button press/release, or ``None``.

    ``button_key`` is a config button key (``BUTTON_NAMES``); ``None`` means
    the key has no press/release pair to map, so the caller passes the event
    through untouched.
    """
    pair = EXTRA_BUTTON_KEY_EVENTS.get(button_key)
    if pair is None:
        return None
    return MouseEvent(pair[0] if pressed else pair[1])

# Which button of the settings page an event belongs to, and whether it went
# down. A wheel tilt or turn has no release.
_BUTTON_ACTIVITY = {
    f"{event}_{state}": (button, state == "down")
    for event, button in (
        ("xbutton1", "xbutton1"), ("xbutton2", "xbutton2"),
        ("middle", "middle"), ("mode_shift", "mode_shift"),
        ("dpi_switch", "dpi_switch"), ("gesture_button", "gesture"),
        ("sense_button", "actions_ring"),
    )
    for state in ("down", "up")
}
_BUTTON_ACTIVITY.update({
    MouseEvent.HSCROLL_LEFT: ("hscroll_left", True),
    MouseEvent.HSCROLL_RIGHT: ("hscroll_right", True),
})


class BaseMouseHook:
    def _scale_hscroll(self, delta, key="wheel"):
        """Apply `hscroll_speed` to a whole-number wheel delta.

        The fraction that does not fit is carried to the next event of the
        same kind (`key`), and dropped when the direction changes.
        """
        speed = self.hscroll_speed
        if speed == 1.0 or not delta:
            return delta
        carry = self._hscroll_carry.get(key, 0.0)
        if carry * delta < 0:
            carry = 0.0
        # Rounded so that ten steps of 0.1 add up to exactly 1.
        total = round(carry + delta * speed, 6)
        scaled = int(total)
        self._hscroll_carry[key] = total - scaled
        return scaled

    def __init__(self):
        self._callbacks = {}
        self._blocked_events = set()
        self._debug_callback = None
        self._button_activity_callback = None
        self._gesture_callback = None
        self._status_callback = None
        self.debug_mode = False
        self.invert_vscroll = False
        self.invert_hscroll = False
        self.shift_wheel_hscroll = True
        # Side-wheel speed for scrolling that is passed on to the system.
        self.hscroll_speed = 1.0
        self._hscroll_carry = {}
        self._gesture_active = False
        self._hid_gesture = None
        self._device_connected = False
        self._connection_change_cb = None
        self._battery_notify_cb = None
        self._device_wake_cb = None
        self.divert_mode_shift = False
        self.divert_dpi_switch = False
        self.long_holds = False
        self.wheel_native_invert_active = False
        self._gesture_direction_enabled = False
        self._gesture_os_passthrough = False
        self._gesture_move_callback = None
        # Primary gesture control recognizer (thumb on MX3/3S/classic,
        # Sense Panel on the MX Master 4).
        self._gesture_recognizer = GestureRecognizer(
            on_swipe=self._on_recognized_swipe,
            on_debug=self._emit_gesture_event,
        )
        # True when the device's primary gesture control is a Sense Panel
        # (MX Master 4). Set on connect. Governs which event family the
        # primary control emits (sense_* vs gesture_*).
        self._gesture_via_sense_panel = False
        # Secondary Gesture button (thumb) on the MX Master 4 — its own
        # movement-swipe recognizer, independent of the Sense Panel's.
        self._thumb_active = False
        self._thumb_direction_enabled = False
        self._thumb_os_passthrough = False
        self._thumb_move_callback = None
        self._thumb_recognizer = GestureRecognizer(
            on_swipe=self._on_thumb_recognized_swipe,
            on_debug=self._emit_gesture_event,
        )
        # ── Per-button slide gestures (back/forward/middle, all platforms) ──
        # A separate recognizer from the HID ones above: the shared recognizer
        # locks to its first motion source, so button gestures (OS pointer
        # motion) get their own instance. Only one owner button gestures at a
        # time; _button_gesture_active_owner names it while held.
        self._button_gesture_owners = set()
        self._button_gesture_repeat = {}
        self._button_gesture_enabled = False
        self._button_gesture_active_owner = None
        self._button_gesture_armed_at = 0.0
        self._button_gesture_timeout_ms = 3000
        self._button_gesture_origin_needed = False
        self._button_gesture_recognizer = GestureRecognizer(
            on_swipe=self._on_button_recognized_swipe,
            on_debug=self._emit_gesture_event,
        )
        self._connected_device = None
        # Non-HID++ device reported by core/device_presence.py (plain HID
        # mice). Kept apart from ``_connected_device`` so HID++ always wins
        # when both are present, and so disconnect of one never clears the
        # other.
        self._device_presence = None
        self._profile_device = None
        self._device_state_lock = threading.RLock()
        self._dispatch_queue = None
        # ── Liveness watchdog state (see _liveness_watchdog_loop) ─────────
        self._last_os_mouse_activity_at = 0.0
        self._last_liveness_ping_at = 0.0
        self._liveness_thread = None
        self._liveness_stop = None

    # ── Liveness watchdog ─────────────────────────────────────────────
    # Both halves of Mouser can die without saying so: the OS-level hook
    # (Windows silently drops a low-level hook whose proc overruns
    # LowLevelHooksTimeout) and the HID++ handle (a suspend/resume cycle can
    # leave it open against an orphaned device, where reads never fail and
    # never return). Neither failure raises anything, so without an active
    # check the app sits there looking connected until the user restarts it
    # -- issue #263 after sleep, #257 / #246 at random.
    #
    # The check has to be cheap and false-positive-free. Silence alone proves
    # nothing: an idle mouse is silent on every channel. So we only act when
    # the OS event stream shows the mouse is *being used right now* while the
    # channel under test has gone quiet -- and even then the HID side asks the
    # device to answer rather than assuming the worst.
    _LIVENESS_POLL_INTERVAL_S = 5.0
    # How recently OS mouse events must have arrived for the mouse to count
    # as "in use" -- i.e. provably awake, so silence is a real symptom.
    _LIVENESS_OS_ACTIVITY_WINDOW_S = 10.0
    # HID++ silence tolerated from a mouse in active use. Generous: a healthy
    # connection is legitimately quiet while the user only moves and scrolls,
    # since only diverted controls and battery events report.
    _LIVENESS_HID_SILENCE_S = 90.0

    def _note_os_mouse_activity(self, now=None):
        """Record that the OS event stream just carried a mouse event.

        Called from platform hot paths (raw input / event tap / evdev), so it
        stays a single timestamp write with no lock: a torn read costs the
        watchdog one cycle, and locking here would be on every mouse move.
        """
        self._last_os_mouse_activity_at = time.monotonic() if now is None else now

    def _start_liveness_watchdog(self):
        if self._liveness_thread and self._liveness_thread.is_alive():
            return
        self._liveness_stop = threading.Event()
        self._liveness_thread = threading.Thread(
            target=self._liveness_watchdog_loop,
            args=(self._liveness_stop,),
            daemon=True,
            name="MouseHook-liveness",
        )
        self._liveness_thread.start()

    def _stop_liveness_watchdog(self):
        if self._liveness_stop:
            self._liveness_stop.set()
        if self._liveness_thread:
            self._liveness_thread.join(timeout=1)
            self._liveness_thread = None
        self._liveness_stop = None

    def _liveness_watchdog_loop(self, stop_event):
        while not stop_event.wait(self._LIVENESS_POLL_INTERVAL_S):
            try:
                self._platform_liveness_check()
            except Exception as exc:
                print(f"[MouseHook] platform liveness check error: {exc}")
            try:
                self._check_hid_liveness()
            except Exception as exc:
                print(f"[MouseHook] HID liveness check error: {exc}")

    def _platform_liveness_check(self):
        """Hook for platforms that can verify their own OS-level event path.
        Default is a no-op; Windows overrides it to catch a dropped hook."""
        return None

    def _check_hid_liveness(self, now=None):
        """Ask the HID++ listener to prove itself when it has gone quiet while
        the mouse is demonstrably in use. Returns True if a probe was asked
        for (test seam)."""
        hg = self._hid_gesture
        if (
            hg is None
            or not self._device_connected
            or not self._hid_device_connected()
        ):
            return False
        ping = getattr(hg, "request_liveness_ping", None)
        silence_of = getattr(hg, "seconds_since_last_report", None)
        if ping is None or silence_of is None:
            return False
        now = time.monotonic() if now is None else now
        if now - self._last_os_mouse_activity_at > self._LIVENESS_OS_ACTIVITY_WINDOW_S:
            # Mouse idle. Its silence is expected, and probing a device that
            # may have gone to sleep just costs battery to learn nothing.
            return False
        silence = silence_of()
        if silence is None or silence < self._LIVENESS_HID_SILENCE_S:
            return False
        # One probe per silence window, so a genuinely dead handle is not
        # hammered every poll while the reconnect is still in flight.
        if now - self._last_liveness_ping_at < self._LIVENESS_HID_SILENCE_S:
            return False
        self._last_liveness_ping_at = now
        print(
            f"[MouseHook] HID++ silent for {silence:.0f}s while the mouse is "
            "in use — probing the connection"
        )
        ping()
        return True

    def _init_dispatch_queue(self, maxsize=0):
        """Initialize dispatch queue storage for subclasses with event threads."""
        self._dispatch_queue = queue.Queue(maxsize=max(0, int(maxsize)))

    def _enqueue_dispatch_event(self, event):
        """Best-effort enqueue that bounds memory when queue has a max size."""
        q = self._dispatch_queue
        if q is None:
            return
        if q.maxsize <= 0:
            q.put(event)
            return
        try:
            q.put_nowait(event)
            return
        except queue.Full:
            pass
        try:
            q.get_nowait()
        except queue.Empty:
            pass
        try:
            q.put_nowait(event)
        except queue.Full:
            self._emit_debug(f"Dropped event due to full dispatch queue: {event.event_type}")

    def register(self, event_type, callback):
        self._callbacks.setdefault(event_type, []).append(callback)

    def block(self, event_type):
        self._blocked_events.add(event_type)

    def unblock(self, event_type):
        self._blocked_events.discard(event_type)

    def reset_bindings(self):
        self._callbacks.clear()
        self._blocked_events.clear()

    def configure_wheel_multipliers(self, v, h):
        """No-op kept for interface-shape compatibility.

        Native-invert mode does no scroll injection, so wheel multipliers are
        unused here; subclasses that inject scroll may override this."""
        return None

    def configure_gestures(
        self,
        enabled=False,
        threshold=50,
        commit_window_ms=400,
        settle_ms=90,
        cross_ratio=0.5,
        repeat=(),
        press_window_ms=0,
    ):
        self._gesture_direction_enabled = bool(enabled)
        self._gesture_recognizer.set_repeat(repeat)
        self._gesture_recognizer.configure(
            enabled=bool(enabled),
            threshold=threshold,
            commit_window_ms=commit_window_ms,
            settle_ms=settle_ms,
            cross_ratio=cross_ratio,
            press_window_ms=press_window_ms,
        )

    def configure_thumb_gestures(
        self,
        enabled=False,
        threshold=50,
        commit_window_ms=400,
        settle_ms=90,
        cross_ratio=0.5,
        repeat=(),
        press_window_ms=0,
    ):
        """Configure the MX Master 4 thumb Gesture button's swipe recognizer.
        Also tells the HID listener whether to hand rawXY to the thumb on
        press (so holding the thumb + moving the mouse recognizes a swipe)."""
        self._thumb_direction_enabled = bool(enabled)
        self._thumb_recognizer.set_repeat(repeat)
        self._thumb_recognizer.configure(
            enabled=bool(enabled),
            threshold=threshold,
            commit_window_ms=commit_window_ms,
            settle_ms=settle_ms,
            cross_ratio=cross_ratio,
            press_window_ms=press_window_ms,
        )
        hg = self._hid_gesture
        if hg is not None and hasattr(hg, "set_thumb_rawxy_enabled"):
            hg.set_thumb_rawxy_enabled(bool(enabled))

    # ── Per-button slide gestures (back/forward/middle) ───────────────
    # Shared, platform-agnostic arm/sample/release for ordinary buttons that
    # have been set to the "gesture_swipe" action. Each platform hook calls
    # these from its own event path (Windows WH_MOUSE_LL, macOS CGEventTap,
    # Linux evdev): arm on owner-button-down, feed motion while held, release
    # on owner-button-up. All direction math lives in the shared recognizer,
    # so there is one source of truth across platforms.
    def configure_button_gestures(
        self,
        owners=None,
        threshold=50,
        commit_window_ms=400,
        settle_ms=90,
        cross_ratio=0.5,
        timeout_ms=3000,
        repeat=None,
        press_window_ms=0,
    ):
        """Set which buttons (owner names "middle"/"xbutton1"/"xbutton2") are
        armed as slide-gesture pads and configure their shared recognizer.
        ``repeat`` maps an owner to the directions that keep firing."""
        self._button_gesture_owners = set(owners) if owners else set()
        self._button_gesture_repeat = dict(repeat or {})
        self._button_gesture_enabled = bool(self._button_gesture_owners)
        self._button_gesture_timeout_ms = max(250, int(timeout_ms))
        self._button_gesture_recognizer.configure(
            enabled=self._button_gesture_enabled,
            threshold=threshold,
            commit_window_ms=commit_window_ms,
            settle_ms=settle_ms,
            cross_ratio=cross_ratio,
            press_window_ms=press_window_ms,
        )
        if not self._button_gesture_enabled:
            self._button_gesture_active_owner = None

    def is_button_gesture_owner(self, owner):
        """True if ``owner`` is currently armed as a slide-gesture pad."""
        return owner in self._button_gesture_owners

    def arm_button_gesture(self, owner, now=None):
        """Begin a gesture hold for ``owner`` (called on owner-button-down).
        Returns True if the press was consumed (do not emit the normal down).
        First-wins: ignored if another owner is already mid-gesture."""
        if owner not in self._button_gesture_owners:
            return False
        if self._button_gesture_active_owner is not None:
            return False
        self._button_gesture_active_owner = owner
        self._button_gesture_armed_at = (
            time.monotonic() if now is None else now
        )
        # Platforms that derive deltas from an absolute cursor position (Windows)
        # must re-establish their origin on the first move of this hold, since a
        # button may arm without a known start point (e.g. mode shift over HID).
        self._button_gesture_origin_needed = True
        self._button_gesture_recognizer.set_repeat(
            self._button_gesture_repeat.get(owner)
        )
        self._button_gesture_recognizer.begin(now=now)
        self._emit_button_activity(owner, True)
        self._emit_debug(f"Button gesture armed owner={owner}")
        return True

    def sample_button_gesture(self, dx, dy, source="os_motion", now=None):
        """Feed one movement delta while an owner button is held. Returns True
        if consumed (the platform hook should swallow the motion to freeze the
        cursor). Auto-aborts a stuck hold once it outlives the timeout so a
        missed button-up can never wedge the pointer."""
        if self._button_gesture_active_owner is None:
            return False
        t = time.monotonic() if now is None else now
        if (t - self._button_gesture_armed_at) * 1000.0 > self._button_gesture_timeout_ms:
            self.abort_button_gesture("timeout")
            return False
        self._button_gesture_recognizer.sample(dx, dy, source, now=now)
        return True

    def release_button_gesture(self, owner):
        """End a gesture hold on owner-button-up. Returns "gesture" if a swipe
        fired during the hold, "click" if it was a plain tap, or None if this
        owner was not the armed one. On a plain tap, emits a BUTTON_TAP event
        tagged with the owner so the engine can fire the in-gesture tap action."""
        if self._button_gesture_active_owner != owner:
            return None
        was_click = self._button_gesture_recognizer.end()
        self._button_gesture_active_owner = None
        self._emit_button_activity(owner, False)
        result = "click" if was_click else "gesture"
        self._emit_debug(f"Button gesture released owner={owner} -> {result}")
        if was_click:
            self._emit_gesture_swipe(
                MouseEvent(MouseEvent.BUTTON_TAP, {"gesture_owner": owner})
            )
        return result

    def abort_button_gesture(self, reason=""):
        """Give up an armed gesture without firing or replaying anything."""
        owner = self._button_gesture_active_owner
        if owner is None:
            return
        self._button_gesture_recognizer.end()
        self._button_gesture_active_owner = None
        self._emit_button_activity(owner, False)
        self._emit_debug(f"Button gesture aborted owner={owner} reason={reason}")

    def _on_button_recognized_swipe(self, direction):
        """Recognizer callback: emit a BUTTON_SWIPE event tagged with the
        currently-held owner so the engine routes it to <owner>_<direction>."""
        owner = self._button_gesture_active_owner
        if owner is None:
            return
        event_type = _BUTTON_SWIPE_EVENTS.get(direction)
        if event_type is None:
            return
        self._emit_gesture_swipe(
            MouseEvent(event_type, {"gesture_owner": owner, "direction": direction})
        )

    def set_gesture_os_passthrough(self, enabled, move_callback=None):
        """When True, rawXY deltas during a gesture hold are forwarded to
        move_callback instead of being fed to the gesture recognizer.
        Setting both atomically avoids a window where passthrough is
        active but the callback is not yet installed."""
        self._gesture_move_callback = move_callback
        self._gesture_os_passthrough = bool(enabled)

    def set_thumb_os_passthrough(self, enabled, move_callback=None):
        """Thumb-button counterpart of set_gesture_os_passthrough, used when
        the thumb's tap action is the Actions Ring."""
        self._thumb_move_callback = move_callback
        self._thumb_os_passthrough = bool(enabled)

    # ── Primary-control event family ──────────────────────────────────
    # The primary gesture control emits sense_* on a Sense Panel device
    # (MX Master 4) and gesture_* everywhere else.
    def _primary_swipe_events(self):
        return (_SENSE_SWIPE_EVENTS if self._gesture_via_sense_panel
                else _GESTURE_SWIPE_EVENTS)

    def _primary_click_event(self):
        return (MouseEvent.SENSE_CLICK if self._gesture_via_sense_panel
                else MouseEvent.GESTURE_CLICK)

    def _primary_button_down_event(self):
        return (MouseEvent.SENSE_BUTTON_DOWN if self._gesture_via_sense_panel
                else MouseEvent.GESTURE_BUTTON_DOWN)

    def _primary_button_up_event(self):
        return (MouseEvent.SENSE_BUTTON_UP if self._gesture_via_sense_panel
                else MouseEvent.GESTURE_BUTTON_UP)

    def set_connection_change_callback(self, cb):
        self._connection_change_cb = cb

    def set_device_wake_callback(self, cb):
        """Called (on the HID listener thread) when the device re-links after
        power-saving sleep. Distinct from the connection-change callback: the
        HID handle never dropped, so ``device_connected`` never flipped, yet
        the device has power-cycled and lost its volatile firmware settings."""
        self._device_wake_cb = cb

    def set_battery_notify_callback(self, cb):
        """Register ``cb(level, charging)`` for unsolicited battery events."""
        self._battery_notify_cb = cb

    @property
    def device_connected(self):
        return self._device_connected

    @property
    def connected_device(self):
        return self._connected_device

    @property
    def hid_runtime_state(self):
        hg = getattr(self, "_hid_gesture", None)
        hid_device = getattr(hg, "connected_device", None) if hg else None
        return HidRuntimeState(
            input_ready=bool(self._device_connected),
            hid_ready=hid_device is not None,
            connected_device=self._connected_device,
        )

    def device_supports_button(self, button_key) -> bool:
        """True when the connected device advertises this config button key.

        Extra OS buttons (a plain button number, an evdev key code) only mean
        something for hardware that has them.  Checking the connected device's
        advertised buttons keeps the event a pass-through on every other mouse
        -- including the generic fallback device, which claims only the three
        buttons every mouse has.
        """
        return button_key in self._supported_button_keys()

    def _supported_button_keys(self):
        """Config button keys the connected device advertises (() when none)."""
        buttons = getattr(self._connected_device, "supported_buttons", None)
        return tuple(buttons or ())

    def _should_intercept_events(self) -> bool:
        """True only when the platform hook should block, remap, or dispatch
        OS-level mouse events to the engine.

        Mouser exists to remap a Logitech mouse's buttons. The global event
        taps on macOS (CGEventTap) and Windows (WH_MOUSE_LL) see events
        from every input device the OS knows about -- when no Logitech is
        currently bound to this host (KVM switched to another machine,
        the device is mid-reconnect after sleep, or the user simply has
        not plugged one in) those hooks must stay completely out of the
        way, otherwise xbutton clicks and scroll events from a trackpad
        or generic USB mouse get swallowed and routed through Mouser's
        remap pipeline.

        Linux's evdev hook only attaches once a Logitech source device
        has been resolved, so it is naturally gated -- but consult this
        property defensively before dispatching there as well so the
        contract stays platform-uniform.
        """
        return self._connected_device is not None

    def dump_device_info(self):
        """Describe the connected device for the "Copy device info" button.

        The HID++ listener owns the richest report, but a plain HID mouse
        (profiled in ``core/device_profiles.py``) is tracked by the hook
        itself with no listener device behind it, so it falls back to the
        connected-device record.  Returning None here is what surfaces
        "No device connected" in the UI, so the fallback matters.
        """
        hg = getattr(self, "_hid_gesture", None)
        if hg and hasattr(hg, "dump_device_info"):
            info = hg.dump_device_info()
            if info:
                return info
        device = self._connected_device
        dump = getattr(device, "dump_device_info", None)
        if dump is not None:
            return dump()
        return None

    def _set_device_connected(self, connected):
        if connected == self._device_connected:
            return
        self._device_connected = connected
        state = "Connected" if connected else "Disconnected"
        print(f"[MouseHook] Device {state}")
        if self._connection_change_cb:
            try:
                self._connection_change_cb(connected)
            except Exception:
                pass

    def _notify_connected_device_changed(self):
        """Notify engine/UI that the active device changed while still connected.

        Used on HID++ <-> plain-HID handovers where ``_device_connected`` stays
        True: ``_set_device_connected`` deduplicates on the boolean alone, which
        would leave Engine bindings and the UI layout on the old mouse.
        """
        if self._connection_change_cb:
            try:
                self._connection_change_cb(True)
            except Exception:
                pass

    def set_debug_callback(self, callback):
        self._debug_callback = callback

    def set_button_activity_callback(self, callback):
        """``callback(button_key, down)`` for every press, mapped or not, or
        None. Only set while the window shows the mouse."""
        self._button_activity_callback = callback

    def _emit_button_activity(self, button, down):
        callback = self._button_activity_callback
        if callback:
            try:
                callback(button, down)
            except Exception:
                pass

    def set_gesture_callback(self, callback):
        self._gesture_callback = callback

    def set_status_callback(self, callback):
        self._status_callback = callback

    def _emit_debug(self, message):
        if self.debug_mode and self._debug_callback:
            try:
                self._debug_callback(message)
            except Exception:
                pass

    def _emit_status(self, message):
        if self._status_callback:
            try:
                self._status_callback(message)
            except Exception:
                pass

    def _emit_gesture_event(self, event):
        if self.debug_mode and self._gesture_callback:
            try:
                self._gesture_callback(event)
            except Exception:
                pass

    def _dispatch(self, event):
        if self._button_activity_callback:
            activity = _BUTTON_ACTIVITY.get(event.event_type)
            if activity:
                self._emit_button_activity(*activity)
        callbacks = self._callbacks.get(event.event_type, [])
        self._emit_debug(
            f"Dispatch {event.event_type}"
            f"{format_debug_details(event.raw_data)} callbacks={len(callbacks)}"
        )
        if event.event_type.startswith(("gesture_", "sense_")):
            self._emit_gesture_event(
                {
                    "type": "dispatch",
                    "event_name": event.event_type,
                    "callbacks": len(callbacks),
                }
            )
        if not callbacks:
            self._emit_debug(f"No mapped action for {event.event_type}")
            if event.event_type.startswith(("gesture_", "sense_")):
                self._emit_gesture_event(
                    {
                        "type": "unmapped",
                        "event_name": event.event_type,
                    }
                )
        for callback in callbacks:
            try:
                callback(event)
            except Exception as exc:
                print(f"[MouseHook] callback error: {exc}")

    def _hid_gesture_available(self):
        """True only while the HID++ listener actually holds a device.

        Previously this read ``_device_connected``, which used to imply HID++.
        With plain-HID devices connected (no HID++) that no longer holds, so
        ask the listener directly.
        """
        return self._hid_device_connected()

    def _build_extra_diverts(self):
        extra = {}
        if self.divert_mode_shift:
            extra[0x00C4] = {
                "on_down": self._on_hid_mode_shift_down,
                "on_up": self._on_hid_mode_shift_up,
            }
        if self.divert_dpi_switch:
            for cid in DPI_SWITCH_CIDS:
                extra[cid] = {
                    "on_down": self._on_hid_dpi_switch_down,
                    "on_up": self._on_hid_dpi_switch_up,
                }
        return extra

    def apply_extra_diverts(self):
        """Hand changed ``divert_*`` flags to a listener that is already
        running; a new one reads them when it starts."""
        if self._hid_gesture is not None:
            self._hid_gesture.long_holds = self.long_holds
        update = getattr(self._hid_gesture, "set_extra_diverts", None)
        if update is not None:
            update(self._build_extra_diverts())

    def _start_hid_listener(self):
        platform_module = getattr(self.__class__, "_platform_module", None)
        listener_cls = getattr(platform_module, "HidGestureListener", HidGestureListener)
        if listener_cls is None:
            return None
        listener = listener_cls(
            on_down=self._on_hid_gesture_down,
            on_up=self._on_hid_gesture_up,
            on_move=self._on_hid_gesture_move,
            on_connect=self._on_hid_connect,
            on_disconnect=self._on_hid_disconnect,
            extra_diverts=self._build_extra_diverts(),
            on_thumb_button_down=self._on_hid_thumb_button_down,
            on_thumb_button_up=self._on_hid_thumb_button_up,
            on_thumb_button_move=self._on_hid_thumb_button_move,
            on_battery=self._on_hid_battery,
            on_wake=self._on_hid_wake,
        )
        self._hid_gesture = listener
        listener.long_holds = self.long_holds
        if not listener.start():
            self._hid_gesture = None
        elif hasattr(listener, "set_thumb_rawxy_enabled"):
            # Re-apply the last thumb-swipe config to the fresh listener.
            listener.set_thumb_rawxy_enabled(self._thumb_direction_enabled)
        return self._hid_gesture

    def _stop_hid_listener(self):
        self._stop_device_presence()
        if self._hid_gesture:
            self._hid_gesture.stop()
            self._hid_gesture = None

    def _on_hid_connect(self):
        with self._device_state_lock:
            prev = self._connected_device
            new_device = (
                self._hid_gesture.connected_device if self._hid_gesture else None
            )
            self._connected_device = new_device
            self._gesture_via_sense_panel = bool(
                getattr(new_device, "gesture_via_sense_panel", False)
            )
            swapped = self._device_connected and new_device is not prev
        if swapped:
            self._notify_connected_device_changed()
        else:
            self._set_device_connected(True)
        self._wake_device_presence()

    def _on_hid_disconnect(self):
        with self._device_state_lock:
            prev = self._connected_device
            profile_device = self._profile_device
            self._connected_device = profile_device
            swapped = (
                profile_device is not None
                and self._device_connected
                and profile_device is not prev
            )
        if profile_device is not None:
            # A plain HID mouse is still attached: hand the connection over
            # to it instead of reporting the app as disconnected.
            if swapped:
                self._notify_connected_device_changed()
            else:
                self._set_device_connected(True)
        else:
            self._set_device_connected(False)
        self._wake_device_presence()

    # ── Plain HID (non-HID++) device presence ──────────────────────────
    def _start_device_presence(self):
        """Start polling for non-HID++ mice (see core/device_presence.py).

        Runs alongside the HID++ listener rather than replacing it: a Logitech
        mouse always wins, this is the fallback that makes a plain HID mouse
        usable at all.  Polling is paused (``should_poll``) while a Logitech
        HID++ device is connected so Logitech-only machines see zero extra
        hidapi traffic.
        """
        if self._device_presence is not None:
            return
        watcher = DevicePresenceWatcher(
            on_present=self._on_profile_device_present,
            on_gone=self._on_profile_device_gone,
            should_poll=lambda: not self._hid_device_connected(),
        )
        if not watcher.start():
            return
        self._device_presence = watcher

    def _stop_device_presence(self):
        watcher = self._device_presence
        self._device_presence = None
        if watcher is not None:
            watcher.stop()

    def _wake_device_presence(self):
        """Wake the non-HID++ presence poller after a HID++ state change."""
        watcher = self._device_presence
        if watcher is not None:
            wake = getattr(watcher, "wake", None)
            if wake is not None:
                try:
                    wake()
                except Exception:
                    pass

    def _wake_device_presence_from_input(self):
        """Wake plain-HID presence polling from a pass-through input event.

        Counterpart to ``hg.wake_connect()`` on Logitech: while no device is
        connected, OS mouse events pass through the tap/hook; forwarding a
        throttled nudge to ``DevicePresenceWatcher`` keeps a woken plain-HID
        mouse from waiting out the 30 s empty-poll backoff before remapping
        resumes.  Only sets the watcher's wake event -- never enumerates on
        the calling (event-callback) thread.
        """
        watcher = getattr(self, "_device_presence", None)
        if watcher is not None:
            wake_input = getattr(watcher, "wake_from_input", None)
            if wake_input is not None:
                try:
                    wake_input()
                except Exception:
                    pass

    def _hid_device_connected(self):
        hg = self._hid_gesture
        return hg is not None and getattr(hg, "connected_device", None) is not None

    def _on_profile_device_present(self, profile, ref):
        """Presence watcher callback (runs on the watcher thread)."""
        profile_device = profile_to_device_info(
            profile,
            vendor_id=getattr(ref, "vendor_id", None),
            product_id=getattr(ref, "product_id", None),
            product_name=getattr(ref, "product_string", None),
            transport=getattr(ref, "transport", None),
            source="hid-enumerate",
        )
        with self._device_state_lock:
            self._profile_device = profile_device
            if self._hid_device_connected():
                # HID++ device already owns the connection.
                return
            prev = self._connected_device
            self._connected_device = profile_device
            self._gesture_via_sense_panel = False
            swapped = self._device_connected and profile_device is not prev
        vid = getattr(ref, "vendor_id", None)
        pid = getattr(ref, "product_id", None)
        try:
            ids = f"VID {int(vid):#06x} PID {int(pid):#06x}"
        except (TypeError, ValueError):
            ids = ""
        print(
            f"[DevicePresence] Plain HID device connected: "
            f"{profile_device.display_name}"
            + (f" ({ids})" if ids else "")
        )
        if swapped:
            self._notify_connected_device_changed()
        else:
            self._set_device_connected(True)

    def _on_profile_device_gone(self, profile, ref):
        with self._device_state_lock:
            self._profile_device = None
            if self._hid_device_connected():
                return
            self._connected_device = None
        self._set_device_connected(False)

    def _on_hid_wake(self):
        cb = self._device_wake_cb
        if cb is None:
            return
        try:
            cb()
        except Exception:
            pass

    def _on_hid_battery(self, level, charging):
        cb = self._battery_notify_cb
        if cb:
            try:
                cb(level, charging)
            except Exception:
                pass

    def _on_hid_gesture_down(self):
        if getattr(self, "_ui_passthrough", False):
            return
        if self._gesture_active:
            # The previous button-up was lost, or a second path reports the same
            # press. Drop the old movement, but do not press the button twice.
            self._gesture_recognizer.begin()
            return
        self._gesture_recognizer.begin()
        self._gesture_active = True
        self._emit_debug("HID gesture button down")
        self._emit_gesture_event({"type": "button_down"})
        self._dispatch(MouseEvent(self._primary_button_down_event()))

    def _on_hid_gesture_up(self):
        if getattr(self, "_ui_passthrough", False):
            return
        if not self._gesture_active:
            return
        self._gesture_active = False
        was_click = self._gesture_recognizer.end()
        hg = self._hid_gesture
        if was_click and hg and getattr(hg, "extra_held_during_gesture", False):
            was_click = False
        self._log_gesture_summary()
        self._emit_debug(
            f"HID gesture button up click_candidate={str(was_click).lower()}"
        )
        self._emit_gesture_event(
            {"type": "button_up", "click_candidate": was_click}
        )
        self._dispatch(MouseEvent(self._primary_button_up_event()))
        if was_click:
            self._dispatch(MouseEvent(self._primary_click_event()))

    def _on_hid_gesture_move(self, dx, dy):
        if getattr(self, "_ui_passthrough", False):
            return
        self._emit_gesture_event(
            {"type": "move", "source": "hid_rawxy", "dx": dx, "dy": dy}
        )
        if self._gesture_os_passthrough and self._gesture_active:
            cb = self._gesture_move_callback
            if cb:
                try:
                    cb(dx, dy)
                except Exception:
                    pass
            return
        self._gesture_recognizer.sample(dx, dy, "hid_rawxy")

    def _on_recognized_swipe(self, direction):
        event_type = self._primary_swipe_events().get(direction)
        if event_type is not None:
            self._emit_gesture_swipe(MouseEvent(event_type))

    def _on_thumb_recognized_swipe(self, direction):
        # The thumb Gesture button always emits the gesture_* family.
        event_type = _GESTURE_SWIPE_EVENTS.get(direction)
        if event_type is not None:
            self._emit_gesture_swipe(MouseEvent(event_type))

    def _emit_gesture_swipe(self, mouse_event):
        self._dispatch(mouse_event)

    def _log_gesture_summary(self):
        s = self._gesture_recognizer.summary()
        outcome = "+".join(s["fired"]) if s["fired"] else "click"
        print(
            f"[Gesture] hold={s['duration_ms']:.0f}ms samples={s['samples']} "
            f"net=({s['net_x']:+.0f},{s['net_y']:+.0f}) "
            f"peak={s['peak_speed']:.0f}u/s src={s['source'] or '-'} "
            f"-> {outcome}"
        )

    def _on_hid_mode_shift_down(self):
        # Mode shift is HID++ diverted (no OS button event), so when it's armed
        # as a gesture pad we start the hold here on the HID press and let the
        # platform hook feed OS pointer motion -- the same hybrid the macOS
        # gesture button uses. Otherwise it's a normal button press.
        if self.is_button_gesture_owner("mode_shift") and self.arm_button_gesture(
            "mode_shift"
        ):
            return
        self._dispatch(MouseEvent(MouseEvent.MODE_SHIFT_DOWN))

    def _on_hid_mode_shift_up(self):
        if self._button_gesture_active_owner == "mode_shift":
            self.release_button_gesture("mode_shift")
            return
        self._dispatch(MouseEvent(MouseEvent.MODE_SHIFT_UP))

    def _on_hid_dpi_switch_down(self):
        self._dispatch(MouseEvent(MouseEvent.DPI_SWITCH_DOWN))

    def _on_hid_dpi_switch_up(self):
        self._dispatch(MouseEvent(MouseEvent.DPI_SWITCH_UP))

    def _on_hid_thumb_button_down(self):
        # The MX Master 4's small thumb-area button (CID 0x00C3) is the
        # physical "Gesture button" — config key "gesture" — so it emits the
        # gesture_* family (matching how the primary thumb behaves on the
        # MX3/3S/classic). When thumb-swipe is enabled, the HID layer has
        # handed rawXY to this CID so hold+move recognizes a direction.
        if getattr(self, "_ui_passthrough", False):
            return
        if self._thumb_active:
            self._thumb_recognizer.begin()
            return
        self._thumb_recognizer.begin()
        self._thumb_active = True
        self._emit_debug("HID thumb button down")
        self._dispatch(MouseEvent(MouseEvent.GESTURE_BUTTON_DOWN))

    def _on_hid_thumb_button_up(self):
        if getattr(self, "_ui_passthrough", False):
            return
        if not self._thumb_active:
            return
        self._thumb_active = False
        was_click = self._thumb_recognizer.end()
        self._emit_debug(
            f"HID thumb button up click_candidate={str(was_click).lower()}"
        )
        self._dispatch(MouseEvent(MouseEvent.GESTURE_BUTTON_UP))
        if was_click:
            self._dispatch(MouseEvent(MouseEvent.GESTURE_CLICK))

    def _on_hid_thumb_button_move(self, dx, dy):
        if getattr(self, "_ui_passthrough", False):
            return
        self._emit_gesture_event(
            {"type": "move", "source": "hid_rawxy_thumb", "dx": dx, "dy": dy}
        )
        if self._thumb_os_passthrough and self._thumb_active:
            cb = self._thumb_move_callback
            if cb:
                try:
                    cb(dx, dy)
                except Exception:
                    pass
            return
        self._thumb_recognizer.sample(dx, dy, "hid_rawxy")
