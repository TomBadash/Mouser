"""Tests for the HID++ native wheel-invert path.

Native invert = Mouser writes the firmware invert bit on `0x2121` /
`0x2150` *without* diverting the wheel through HID++ notifications. The OS
receives native HID scroll with the direction already flipped at the
device, so KVM forwarders see inverted scroll and the native scroll
cadence / momentum is preserved end-to-end.
"""

from __future__ import annotations

import copy
import sys
import threading
import unittest
from types import SimpleNamespace
from unittest.mock import MagicMock, Mock, patch

from core import hid_gesture as hg_mod
from core.config import DEFAULT_CONFIG, _migrate
from core.hid_gesture import (
    FEAT_HIRES_WHEEL_ENHANCED,
    FEAT_THUMB_WHEEL,
    FEAT_WIRELESS_DEVICE_STATUS,
    HidGestureListener,
)
from core.logi_devices import resolve_device
from core.mouse_hook_base import BaseMouseHook
from core.mouse_hook_contract import MouseHookLike


# ──────────────────────────────────────────────────────────────────────────────
# Helpers
# ──────────────────────────────────────────────────────────────────────────────


def _make_listener() -> HidGestureListener:
    return HidGestureListener()


def _resp(params):
    return (0xFF, 0x12, 0x0, 0x0, list(params))


# ──────────────────────────────────────────────────────────────────────────────
# Signed-int helper
# ──────────────────────────────────────────────────────────────────────────────


class DecodeS16BETests(unittest.TestCase):
    def test_decode_s16_be(self):
        decode = HidGestureListener._decode_s16
        self.assertEqual(decode(0x80, 0x00), -32768)
        self.assertEqual(decode(0x7F, 0xFF), 32767)
        self.assertEqual(decode(0x00, 0x01), 1)
        self.assertEqual(decode(0xFF, 0xFF), -1)
        self.assertEqual(decode(0x00, 0x00), 0)

    def test_decode_s16_be_full_range(self):
        decode = HidGestureListener._decode_s16
        for hi in range(256):
            for lo in range(256):
                v = decode(hi, lo)
                self.assertGreaterEqual(v, -32768)
                self.assertLessEqual(v, 32767)


# ──────────────────────────────────────────────────────────────────────────────
# Capability discovery
# ──────────────────────────────────────────────────────────────────────────────


class CapabilityDiscoveryTests(unittest.TestCase):
    def test_capability_discovery(self):
        listener = _make_listener()
        feature_map = {FEAT_HIRES_WHEEL_ENHANCED: 0x07, FEAT_THUMB_WHEEL: 0x08}
        request_responses = {
            (0x07, 0): _resp([8, 0x00, 0x10, 0x00]),     # multiplier=8
            (0x08, 0): _resp([0x00, 0x10, 0x00, 0x78]),  # divertedRes=120
        }

        def fake_find(feat_id):
            return feature_map.get(feat_id)

        def fake_request(feat, func, params, timeout_ms=2000):
            return request_responses.get((feat, func))

        with (
            patch.object(listener, "_find_feature", side_effect=fake_find),
            patch.object(listener, "_request", side_effect=fake_request),
        ):
            hw_fi = listener._find_feature(FEAT_HIRES_WHEEL_ENHANCED)
            if hw_fi:
                listener._hires_wheel_idx = hw_fi
                cap = listener._request(hw_fi, 0, [])
                if cap:
                    _, _, _, _, p = cap
                    listener._hires_wheel_multiplier = p[0] or None
            tw_fi = listener._find_feature(FEAT_THUMB_WHEEL)
            if tw_fi:
                listener._thumbwheel_idx = tw_fi
                info = listener._request(tw_fi, 0, [])
                if info:
                    _, _, _, _, p = info
                    listener._thumbwheel_multiplier = ((p[2] << 8) | p[3]) or None

        self.assertEqual(listener._hires_wheel_idx, 0x07)
        self.assertEqual(listener._hires_wheel_multiplier, 8)
        self.assertEqual(listener._thumbwheel_idx, 0x08)
        self.assertEqual(listener._thumbwheel_multiplier, 120)
        self.assertTrue(listener.hires_wheel_supported)
        self.assertTrue(listener.thumbwheel_supported)

    def test_capability_discovery_negative(self):
        listener = _make_listener()
        with (
            patch.object(listener, "_find_feature", return_value=None),
            patch.object(listener, "_request", return_value=None),
        ):
            self.assertIsNone(listener._find_feature(FEAT_HIRES_WHEEL_ENHANCED))
        self.assertFalse(listener.hires_wheel_supported)
        self.assertFalse(listener.thumbwheel_supported)


# ──────────────────────────────────────────────────────────────────────────────
# Native-invert apply
# ──────────────────────────────────────────────────────────────────────────────


class _FakeDevice:
    def write(self, *args, **kwargs):
        return len(args[0]) if args else 0

    def read(self, *args, **kwargs):
        return None

    def close(self):
        pass


class NativeInvertApplyTests(unittest.TestCase):
    def _setup_capable_listener(self):
        listener = _make_listener()
        listener._dev = _FakeDevice()
        listener._hires_wheel_idx = 0x07
        listener._thumbwheel_idx = 0x08
        listener._hires_wheel_multiplier = 8
        listener._thumbwheel_multiplier = 120
        return listener

    @staticmethod
    def _request_router(get_mode_response, write_response=None):
        """Build a side_effect function for _request that returns a
        getWheelMode response on fn=1 and a generic ack on fn=2 (or
        whatever the test passes as write_response). Mirrors the
        read-modify-write protocol the helper now uses."""
        if write_response is None:
            write_response = _resp([0])

        def _route(feat, func, params, timeout_ms=2000):
            if feat == 0x07 and func == 1:
                return get_mode_response
            return write_response

        return _route

    def test_apply_invert_on_writes_invert_keeping_low_res(self):
        # Device is already low-res, so preserving bit 1 leaves it low-res.
        # Mouser only adds the invert bit.
        listener = self._setup_capable_listener()
        get_mode = _resp([0x00])
        with patch.object(
            listener, "_request",
            side_effect=self._request_router(get_mode),
        ) as req:
            with listener._wheel_divert_lock:
                listener._pending_wheel_divert = (True, True)
            listener._apply_pending_native_wheel_invert()
            self.assertTrue(listener._wheel_divert_state)
            req.assert_any_call(0x07, 1, [])               # read current mode
            req.assert_any_call(0x07, 2, [0x04])           # low-res kept + invert
            req.assert_any_call(0x08, 2, [0x00, 0x01])

    def test_apply_invert_on_preserves_existing_hires_bit(self):
        # The resolution bit is not ours. On Linux the kernel's
        # hid-logitech-hidpp enables hi-res at probe and then divides wheel
        # deltas by a latched multiplier; clearing it here made the device
        # emit 1 unit/detent while the kernel still divided, so scrolling
        # crawled and survived process exit (issue #244).
        listener = self._setup_capable_listener()
        get_mode = _resp([0x02])  # hi-res, native, no invert
        with patch.object(
            listener, "_request",
            side_effect=self._request_router(get_mode),
        ) as req:
            with listener._wheel_divert_lock:
                listener._pending_wheel_divert = (True, False)
            listener._apply_pending_native_wheel_invert()
            req.assert_any_call(0x07, 2, [0x06])           # hi-res KEPT, invert set
            req.assert_any_call(0x08, 2, [0x00, 0x00])

    def test_apply_invert_off_preserves_hires_bit(self):
        listener = self._setup_capable_listener()
        listener._wheel_divert_state = True
        get_mode = _resp([0x06])  # hi-res + invert active
        with patch.object(
            listener, "_request",
            side_effect=self._request_router(get_mode),
        ) as req:
            with listener._wheel_divert_lock:
                listener._pending_wheel_divert = (False, False)
            listener._apply_pending_native_wheel_invert()
            self.assertTrue(listener._wheel_divert_state)
            req.assert_any_call(0x07, 2, [0x02])           # invert dropped, hi-res kept
            req.assert_any_call(0x08, 2, [0x00, 0x00])

    def test_apply_invert_clears_divert_bit_but_keeps_hires(self):
        # Pathological case: device left in divert state from a crashed
        # Mouser session. We must still clear bit 0 (target) to recover it,
        # but bit 1 (hi-res) is not ours to clear -- see #244.
        listener = self._setup_capable_listener()
        get_mode = _resp([0x07])  # target + hi-res + invert
        with patch.object(
            listener, "_request",
            side_effect=self._request_router(get_mode),
        ) as req:
            with listener._wheel_divert_lock:
                listener._pending_wheel_divert = (True, False)
            listener._apply_pending_native_wheel_invert()
            req.assert_any_call(0x07, 2, [0x06])           # divert cleared, hi-res kept

    def test_kernel_hires_survives_connect_with_invert_off(self):
        # Regression for #244. The reported case: a Linux user with hi-res
        # enabled by the kernel who never turned on scroll inversion. The
        # engine still calls request_wheel_native_invert(False, False) for
        # any hi-res-capable device, which used to blind-write 0x00 and
        # clobber the kernel's hi-res, leaving scroll ~8-15x too slow until
        # the mouse was physically power-cycled. Nothing needs changing
        # here, so the correct behaviour is to issue no write at all.
        listener = self._setup_capable_listener()
        get_mode = _resp([0x02])  # kernel enabled hi-res at probe
        with patch.object(
            listener, "_request",
            side_effect=self._request_router(get_mode),
        ) as req:
            with listener._wheel_divert_lock:
                listener._pending_wheel_divert = (False, False)
            listener._apply_pending_native_wheel_invert()
            self.assertEqual(
                [c for c in req.call_args_list if c.args[:2] == (0x07, 2)],
                [],
                "Connect with invert off must not touch the wheel mode (#244)",
            )

    def test_stop_restores_wheel_mode_captured_at_connect(self):
        # stop() used to "revert" by writing 0x00, the same value that broke
        # #244, so even a graceful exit left the device degraded. It must
        # restore the byte we actually found at connect.
        listener = self._setup_capable_listener()
        listener._dev = MagicMock()
        listener._wheel_divert_state = True
        listener._hires_wheel_mode_initial = 0x02  # hi-res as found
        with patch.object(
            listener, "_request", side_effect=self._request_router(_resp([0x06])),
        ) as req:
            listener.stop()
        self.assertIn(
            ((0x07, 2, [0x02]), {}),
            [(c.args, c.kwargs) for c in req.call_args_list],
            "stop() must restore the wheel mode captured at connect (#244)",
        )

    def test_apply_invert_skips_redundant_write(self):
        # Device already exactly in target state → no setWheelMode call.
        listener = self._setup_capable_listener()
        get_mode = _resp([0x04])  # native low-res + invert
        with patch.object(
            listener, "_request",
            side_effect=self._request_router(get_mode),
        ) as req:
            with listener._wheel_divert_lock:
                listener._pending_wheel_divert = (True, True)
            listener._apply_pending_native_wheel_invert()
            self.assertEqual(
                [c for c in req.call_args_list
                 if c.args[:2] == (0x07, 2)],
                [],
                "Vertical setWheelMode must not write when current == target",
            )

    def test_apply_invert_fails_when_hscroll_requested_without_thumbwheel(self):
        # Device exposes 0x2121 but not 0x2150 (e.g. MX Anywhere). Claiming
        # success for invert_h would suppress the OS-layer fallback and the
        # user would get no horizontal inversion at all.
        listener = self._setup_capable_listener()
        listener._thumbwheel_idx = None
        get_mode = _resp([0x00])
        with patch.object(
            listener, "_request",
            side_effect=self._request_router(get_mode),
        ):
            with listener._wheel_divert_lock:
                listener._pending_wheel_divert = (True, True)
            listener._apply_pending_native_wheel_invert()
            self.assertFalse(listener._wheel_divert_state)

    def test_apply_invert_succeeds_vertical_only_without_thumbwheel(self):
        # Same device, but no horizontal inversion requested: the absent
        # thumbwheel feature must still count as a no-op success.
        listener = self._setup_capable_listener()
        listener._thumbwheel_idx = None
        get_mode = _resp([0x00])
        with patch.object(
            listener, "_request",
            side_effect=self._request_router(get_mode),
        ) as req:
            with listener._wheel_divert_lock:
                listener._pending_wheel_divert = (True, False)
            listener._apply_pending_native_wheel_invert()
            self.assertTrue(listener._wheel_divert_state)
            req.assert_any_call(0x07, 2, [0x04])

    def test_apply_invert_rolls_back_vertical_when_horizontal_write_fails(self):
        # Vertical write acks, thumbwheel write fails: the vertical invert
        # must be reverted before reporting failure, otherwise the OS-layer
        # fallback double-inverts vertical scrolling.
        listener = self._setup_capable_listener()
        wheel_mode = [0x00]  # stateful: reads reflect the last write

        def _route(feat, func, params, timeout_ms=2000):
            if feat == 0x07 and func == 1:
                return _resp([wheel_mode[0]])
            if feat == 0x07 and func == 2:
                wheel_mode[0] = params[0]
                return _resp([0])
            if feat == 0x08:
                return None  # thumbwheel write fails
            return _resp([0])

        with patch.object(listener, "_request", side_effect=_route) as req:
            with listener._wheel_divert_lock:
                listener._pending_wheel_divert = (True, True)
            listener._apply_pending_native_wheel_invert()
            self.assertFalse(listener._wheel_divert_state)
            vertical_writes = [
                c.args[2] for c in req.call_args_list if c.args[:2] == (0x07, 2)
            ]
            self.assertIn([0x04], vertical_writes, "invert applied first")
            self.assertEqual(
                vertical_writes[-1], [0x00],
                "vertical invert must be rolled back after horizontal failure",
            )

    def test_request_native_invert_idempotent(self):
        """Two consecutive request_wheel_native_invert calls each issue
        fresh device reads/writes (firmware can forget after sleep)."""
        listener = self._setup_capable_listener()

        def drain_apply():
            listener._apply_pending_native_wheel_invert()

        with patch.object(
            listener, "_request",
            side_effect=self._request_router(_resp([0x00])),
        ) as req:
            def fake_wait(timeout=None):
                drain_apply()
                listener._wheel_divert_event.set()
                return True

            with patch.object(listener._wheel_divert_event, "wait", side_effect=fake_wait):
                ok1 = listener.request_wheel_native_invert(True, False)
                ok2 = listener.request_wheel_native_invert(True, False)

            self.assertTrue(ok1)
            self.assertTrue(ok2)
            # Each call: 1 read + 1 write (vertical) + 1 write (thumb) = 3 calls
            self.assertGreaterEqual(req.call_count, 6)

    def test_undivert_on_stop(self):
        """stop() restores the device to native non-inverted state when the
        listener was holding firmware invert active. The read-modify-write
        helper inspects the current mode first, so we simulate a device
        currently inverted (bit 2 set) to force the revert write to fire."""
        listener = self._setup_capable_listener()
        listener._wheel_divert_state = True
        listener._connected_device_info = SimpleNamespace(key="mx_master_3s")
        listener._thread = None

        with patch.object(
            listener, "_request",
            side_effect=self._request_router(_resp([0x04])),
        ) as req:
            listener.stop()

        targets = {(c.args[0], c.args[1]) for c in req.call_args_list}
        self.assertIn((0x07, 2), targets)   # write reverted mode
        self.assertIn((0x08, 2), targets)   # thumbwheel revert
        self.assertFalse(listener._wheel_divert_state)


# ──────────────────────────────────────────────────────────────────────────────
# Catalog flags
# ──────────────────────────────────────────────────────────────────────────────


class CatalogFlagsTests(unittest.TestCase):
    def test_catalog_flags(self):
        for name in ("MX Master 3S", "MX Master 3", "MX Master 4", "MX Master 2S", "MX Master"):
            spec = resolve_device(product_name=name)
            self.assertIsNotNone(spec, name)
            self.assertTrue(spec.has_hires_wheel, name)
            self.assertTrue(spec.has_thumbwheel, name)

        spec = resolve_device(product_name="MX Vertical")
        self.assertIsNotNone(spec)
        self.assertFalse(spec.has_hires_wheel)
        self.assertFalse(spec.has_thumbwheel)


# ──────────────────────────────────────────────────────────────────────────────
# Base hook native-invert flag
# ──────────────────────────────────────────────────────────────────────────────


class BaseHookFlagTests(unittest.TestCase):
    def test_default_state(self):
        hook = BaseMouseHook()
        self.assertFalse(hook.wheel_native_invert_active)

    def test_configure_wheel_multipliers_is_noop(self):
        # Native-invert mode does no scroll injection, so multipliers are
        # unused. The method is retained only for shape compatibility.
        hook = BaseMouseHook()
        hook.configure_wheel_multipliers(8, 120)
        # No exception, no state change beyond not having the old fields.
        self.assertFalse(hasattr(hook, "_wheel_residual_v"))

    def test_wake_callback_forwarded_to_subscriber(self):
        hook = BaseMouseHook()
        seen = []
        hook.set_device_wake_callback(lambda: seen.append(True))
        hook._on_hid_wake()
        self.assertEqual(seen, [True])

    def test_wake_callback_absent_is_harmless(self):
        BaseMouseHook()._on_hid_wake()   # must not raise

    def test_listener_is_started_with_the_wake_hook(self):
        # The listener is the only thing that can observe a re-link, so the
        # hook must hand it a way back in.
        hook = BaseMouseHook()
        listener_cls = MagicMock()
        listener_cls.return_value.start.return_value = True
        with patch("core.mouse_hook_base.HidGestureListener", listener_cls):
            hook._start_hid_listener()
        self.assertEqual(
            listener_cls.call_args.kwargs["on_wake"], hook._on_hid_wake
        )


# ──────────────────────────────────────────────────────────────────────────────
# macOS event-tap suppression of OS-layer inversion
# ──────────────────────────────────────────────────────────────────────────────


class MacOSSuppressionTests(unittest.TestCase):
    """When `wheel_native_invert_active=True`, the macOS event-tap callback
    must skip the OS-layer inversion path (`_negate_scroll_axis`) so the
    firmware-level flip doesn't get double-applied. When inactive, in-place
    negation runs against the original event (no block-and-reinject)."""

    _kCGScrollWheelEventIsContinuous = 88
    _kCGEventScrollWheel = 22

    def setUp(self):
        try:
            from core import mouse_hook_macos
        except Exception:
            self.skipTest("macOS hook unavailable in this environment")
        self._mouse_hook_macos = mouse_hook_macos
        self._prev_quartz = getattr(mouse_hook_macos, "Quartz", None)
        self.mock_quartz = MagicMock(name="Quartz")
        self.mock_quartz.kCGEventScrollWheel = self._kCGEventScrollWheel
        mouse_hook_macos.Quartz = self.mock_quartz

    def tearDown(self):
        if self._prev_quartz is None:
            if hasattr(self._mouse_hook_macos, "Quartz"):
                delattr(self._mouse_hook_macos, "Quartz")
        else:
            self._mouse_hook_macos.Quartz = self._prev_quartz

    def _mock_get_field(self, *, is_continuous=0, source_user_data=0):
        def _get(_event, field):
            if field == self._kCGScrollWheelEventIsContinuous:
                return is_continuous
            if field == self.mock_quartz.kCGEventSourceUserData:
                return source_user_data
            return 0
        return _get

    def test_os_inversion_skipped_when_native_active(self):
        hook = self._mouse_hook_macos.MouseHook()
        hook._running = True
        hook._tap = MagicMock(name="tap")
        hook.invert_vscroll = True
        hook.wheel_native_invert_active = True
        cg_event = MagicMock(name="cg_event")
        self.mock_quartz.CGEventGetIntegerValueField.side_effect = (
            self._mock_get_field(is_continuous=0)
        )
        with patch.object(hook, "_negate_scroll_axis") as negate:
            result = hook._event_tap_callback(
                None, self._kCGEventScrollWheel, cg_event, None
            )
        negate.assert_not_called()
        # Original event flows through untouched -- no block, no reinject.
        self.assertIs(result, cg_event)

    def _logitech_stub(self):
        """Minimal stand-in for a connected Logitech ``ConnectedDeviceInfo``.

        The OS-fallback inversion path requires ``_connected_device is not
        None`` as proof that scroll events are coming from a Logitech the
        user's invert toggle is meant to apply to. Tests that exercise the
        fallback path must pin this state explicitly.
        """
        return SimpleNamespace(
            key="mx_master_3s",
            display_name="MX Master 3S",
            thumb_button_via_hid=False,
            gesture_via_sense_panel=False,
        )

    def test_os_inversion_runs_when_native_inactive(self):
        hook = self._mouse_hook_macos.MouseHook()
        hook._running = True
        hook._tap = MagicMock(name="tap")
        hook.invert_vscroll = True
        hook.wheel_native_invert_active = False
        hook._connected_device = self._logitech_stub()
        cg_event = MagicMock(name="cg_event")
        self.mock_quartz.CGEventGetIntegerValueField.side_effect = (
            self._mock_get_field(is_continuous=0)
        )
        with patch.object(hook, "_negate_scroll_axis") as negate:
            result = hook._event_tap_callback(
                None, self._kCGEventScrollWheel, cg_event, None
            )
        # Vertical inversion negates axis 1 in place; the SAME event is
        # returned (not None), so the caller passes it through untouched
        # apart from the sign flip.
        negate.assert_called_once_with(cg_event, 1)
        self.assertIs(result, cg_event)

    def test_horizontal_inversion_negates_axis_2_in_place(self):
        hook = self._mouse_hook_macos.MouseHook()
        hook._running = True
        hook._tap = MagicMock(name="tap")
        hook.invert_hscroll = True
        hook.wheel_native_invert_active = False
        hook._connected_device = self._logitech_stub()
        cg_event = MagicMock(name="cg_event")
        self.mock_quartz.CGEventGetIntegerValueField.side_effect = (
            self._mock_get_field(is_continuous=0)
        )
        with patch.object(hook, "_negate_scroll_axis") as negate:
            result = hook._event_tap_callback(
                None, self._kCGEventScrollWheel, cg_event, None
            )
        negate.assert_called_once_with(cg_event, 2)
        self.assertIs(result, cg_event)

    def test_both_axes_inverted_in_single_pass(self):
        hook = self._mouse_hook_macos.MouseHook()
        hook._running = True
        hook._tap = MagicMock(name="tap")
        hook.invert_vscroll = True
        hook.invert_hscroll = True
        hook.wheel_native_invert_active = False
        hook._connected_device = self._logitech_stub()
        cg_event = MagicMock(name="cg_event")
        self.mock_quartz.CGEventGetIntegerValueField.side_effect = (
            self._mock_get_field(is_continuous=0)
        )
        with patch.object(hook, "_negate_scroll_axis") as negate:
            result = hook._event_tap_callback(
                None, self._kCGEventScrollWheel, cg_event, None
            )
        negate.assert_any_call(cg_event, 1)
        negate.assert_any_call(cg_event, 2)
        self.assertEqual(negate.call_count, 2)
        self.assertIs(result, cg_event)

    def test_os_inversion_skipped_when_no_logitech_connected(self):
        """The wheel-invert toggle is meant for Logitech scroll. When no
        Logitech is connected we have no source-of-truth that a scroll event
        came from a device the toggle applies to, so the OS-layer fallback
        must stand down rather than invert every trackpad / generic mouse
        scroll the OS forwards through us.
        """
        hook = self._mouse_hook_macos.MouseHook()
        hook._running = True
        hook._tap = MagicMock(name="tap")
        hook.invert_vscroll = True
        hook.invert_hscroll = True
        hook.wheel_native_invert_active = False
        hook._connected_device = None  # no Logitech detected
        cg_event = MagicMock(name="cg_event")
        self.mock_quartz.CGEventGetIntegerValueField.side_effect = (
            self._mock_get_field(is_continuous=0)
        )
        with patch.object(hook, "_negate_scroll_axis") as negate:
            result = hook._event_tap_callback(
                None, self._kCGEventScrollWheel, cg_event, None
            )
        negate.assert_not_called()
        self.assertIs(result, cg_event)

    def test_os_inversion_resumes_when_logitech_reconnects(self):
        """Disconnect/reconnect transitions must not require Mouser restart:
        the very next event after ``_connected_device`` flips back to a
        ``ConnectedDeviceInfo`` is the one we start inverting again.
        """
        hook = self._mouse_hook_macos.MouseHook()
        hook._running = True
        hook._tap = MagicMock(name="tap")
        hook.invert_vscroll = True
        hook.wheel_native_invert_active = False
        self.mock_quartz.CGEventGetIntegerValueField.side_effect = (
            self._mock_get_field(is_continuous=0)
        )

        hook._connected_device = None
        with patch.object(hook, "_negate_scroll_axis") as negate_off:
            hook._event_tap_callback(
                None, self._kCGEventScrollWheel, MagicMock(name="evt-off"), None
            )
        negate_off.assert_not_called()

        hook._connected_device = self._logitech_stub()
        with patch.object(hook, "_negate_scroll_axis") as negate_on:
            hook._event_tap_callback(
                None, self._kCGEventScrollWheel, MagicMock(name="evt-on"), None
            )
        negate_on.assert_called_once()

    def test_negate_scroll_axis_flips_all_three_delta_fields_in_place(self):
        """Direct unit test: negate flips Delta, FixedPtDelta, and
        PointDelta for the requested axis. Apps read different fields,
        so all three must be consistent."""
        from unittest.mock import call
        hook = self._mouse_hook_macos.MouseHook()
        # Mock Quartz field-name attributes the negate loop reads.
        self.mock_quartz.kCGScrollWheelEventDeltaAxis1 = 0xA
        self.mock_quartz.kCGScrollWheelEventFixedPtDeltaAxis1 = 0xB
        self.mock_quartz.kCGScrollWheelEventPointDeltaAxis1 = 0xC
        cg_event = MagicMock(name="cg_event")
        # Field-id → mocked current value lookup.
        values = {0xA: 5, 0xB: 50_000, 0xC: 8}

        def _get_field(_event, field):
            return values.get(field, 0)
        self.mock_quartz.CGEventGetIntegerValueField.side_effect = _get_field
        sets = []

        def _set_field(_event, field, value):
            sets.append((field, value))
        self.mock_quartz.CGEventSetIntegerValueField.side_effect = _set_field

        hook._negate_scroll_axis(cg_event, 1)

        self.assertIn((0xA, -5), sets)
        self.assertIn((0xB, -50_000), sets)
        self.assertIn((0xC, -8), sets)


# ──────────────────────────────────────────────────────────────────────────────
# Protocol conformance
# ──────────────────────────────────────────────────────────────────────────────


class ProtocolConformanceTests(unittest.TestCase):
    def test_protocol_conformance(self):
        modules = []
        for name in ("mouse_hook_macos", "mouse_hook_windows", "mouse_hook_linux"):
            try:
                mod = __import__(f"core.{name}", fromlist=["MouseHook"])
                modules.append(mod.MouseHook)
            except Exception:
                continue
        if not modules:
            self.skipTest("No platform mouse hook importable")

        for cls in modules:
            try:
                inst = cls()
            except Exception:
                inst = cls.__new__(cls)
                BaseMouseHook.__init__(inst)
            for attr in (
                "wheel_native_invert_active",
                "invert_vscroll",
                "invert_hscroll",
            ):
                self.assertTrue(
                    hasattr(inst, attr),
                    f"{cls.__name__} missing {attr}",
                )


# ──────────────────────────────────────────────────────────────────────────────
# Engine driver
# ──────────────────────────────────────────────────────────────────────────────


class _FakeHook:
    def __init__(self):
        self.invert_vscroll = False
        self.invert_hscroll = False
        self.debug_mode = False
        self.connected_device = None
        self.device_connected = False
        self.divert_mode_shift = False
        self.divert_dpi_switch = False
        self.wheel_native_invert_active = False
        self.wheel_divert_active = False  # back-compat alias
        self._hid_gesture = None
        self._blocked_events = set()
        self.device_wake_cb = None

    def set_debug_callback(self, cb): pass
    def set_gesture_callback(self, cb): pass
    def set_status_callback(self, cb): pass
    def set_connection_change_callback(self, cb): pass
    def set_device_wake_callback(self, cb): self.device_wake_cb = cb
    def set_battery_notify_callback(self, cb): pass
    def configure_gestures(self, **kwargs): pass
    def configure_wheel_multipliers(self, v, h): return None
    def block(self, event_type): pass
    def register(self, event_type, callback): pass
    def reset_bindings(self): pass
    def start(self): pass
    def stop(self): pass


class _FakeAppDetector:
    def __init__(self, callback):
        self.callback = callback
    def start(self): pass
    def stop(self): pass


class _FakeHidGesture:
    def __init__(self, *, ack=True, has_wheel=True, has_thumb=True):
        self.ack = ack
        self.requests = []
        self._hires_wheel_idx = 0x07 if has_wheel else None
        self._thumbwheel_idx = 0x08 if has_thumb else None
        self._hires_wheel_multiplier = 8 if has_wheel else None
        self._thumbwheel_multiplier = 120 if has_thumb else None
        self.connected_device = SimpleNamespace(
            has_hires_wheel=has_wheel, has_thumbwheel=has_thumb,
        )
        self.smart_shift_supported = False
        self.flags_set_to = None

    def request_wheel_native_invert(self, invert_v, invert_h, timeout_s=3.0):
        self.requests.append((bool(invert_v), bool(invert_h)))
        return bool(self.ack)

    def set_wheel_divert_active_flags(self, vertical, thumb):
        self.flags_set_to = (vertical, thumb)


def _make_native_invert_engine(*, wheel_divert="auto", invert_v=False,
                               invert_h=False, ack=True, has_wheel=True,
                               has_thumb=True, capable=True):
        from core.engine import Engine

        cfg = copy.deepcopy(DEFAULT_CONFIG)
        cfg["settings"]["wheel_divert"] = wheel_divert
        cfg["settings"]["invert_vscroll"] = invert_v
        cfg["settings"]["invert_hscroll"] = invert_h

        with (
            patch("core.engine.MouseHook", _FakeHook),
            patch("core.engine.AppDetector", _FakeAppDetector),
            patch("core.engine.load_config", return_value=cfg),
        ):
            engine = Engine()
        if capable:
            engine.hook._hid_gesture = _FakeHidGesture(
                ack=ack, has_wheel=has_wheel, has_thumb=has_thumb,
            )
            engine.hook.connected_device = SimpleNamespace(
                has_hires_wheel=has_wheel,
                has_thumbwheel=has_thumb,
            )
        return engine


def _join_wheel_invert_workers(timeout=5):
    for thread in threading.enumerate():
        if thread.name == "WheelInvertApply":
            thread.join(timeout=timeout)


class _EngineNativeInvertMixin:
    _make_engine = staticmethod(_make_native_invert_engine)


class EngineNativeInvertTests(_EngineNativeInvertMixin, unittest.TestCase):
    def test_capable_device_drives_native_invert(self):
        engine = self._make_engine(invert_v=True, invert_h=False)
        engine._apply_wheel_invert_setting()
        hg = engine.hook._hid_gesture
        self.assertEqual(hg.requests, [(True, False)])
        self.assertTrue(engine.wheel_native_invert_active)
        self.assertTrue(engine.hook.wheel_native_invert_active)

    def test_capable_device_resets_to_native_when_invert_off(self):
        # Even with both flags False, the engine still owns the wheel-mode
        # write so a stale invert lease from a prior crashed Mouser session
        # gets reset to non-inverted on connect.
        engine = self._make_engine(invert_v=False, invert_h=False)
        engine._apply_wheel_invert_setting()
        hg = engine.hook._hid_gesture
        self.assertEqual(hg.requests, [(False, False)])
        self.assertTrue(engine.wheel_native_invert_active)

    def test_kill_switch_skips_firmware_invert(self):
        engine = self._make_engine(wheel_divert="off", invert_v=True)
        engine._apply_wheel_invert_setting()
        hg = engine.hook._hid_gesture
        # No request issued when kill-switch is on.
        self.assertEqual(hg.requests, [])
        self.assertFalse(engine.wheel_native_invert_active)

    def test_incapable_device_skips_firmware_invert(self):
        engine = self._make_engine(invert_v=True, has_wheel=False, has_thumb=False)
        engine.hook.connected_device = SimpleNamespace(
            has_hires_wheel=False, has_thumbwheel=False,
        )
        engine._apply_wheel_invert_setting()
        hg = engine.hook._hid_gesture
        self.assertEqual(hg.requests, [])
        self.assertFalse(engine.wheel_native_invert_active)

    def test_failed_ack_falls_back_to_os_layer(self):
        engine = self._make_engine(invert_v=True, ack=False)
        engine._apply_wheel_invert_setting()
        hg = engine.hook._hid_gesture
        self.assertEqual(hg.requests, [(True, False)])
        self.assertFalse(engine.wheel_native_invert_active)

    def test_fast_path_skips_redundant_apply(self):
        engine = self._make_engine(invert_v=True)
        engine._apply_wheel_invert_setting()
        hg = engine.hook._hid_gesture
        hg.requests.clear()
        for _ in range(5):
            engine._apply_wheel_invert_setting()
        self.assertEqual(hg.requests, [])

    def test_force_replays_writes(self):
        engine = self._make_engine(invert_v=True)
        engine._apply_wheel_invert_setting()
        hg = engine.hook._hid_gesture
        hg.requests.clear()
        engine._apply_wheel_invert_setting(force=True)
        self.assertEqual(hg.requests, [(True, False)])

    def test_toggle_invert_writes_new_state(self):
        engine = self._make_engine(invert_v=False)
        engine._apply_wheel_invert_setting()
        hg = engine.hook._hid_gesture
        hg.requests.clear()
        engine.cfg["settings"]["invert_vscroll"] = True
        engine._apply_wheel_invert_setting()
        self.assertEqual(hg.requests, [(True, False)])

    def test_change_callback_fires_on_transition(self):
        engine = self._make_engine(invert_v=True)
        seen = []
        engine.set_wheel_divert_change_callback(seen.append)
        self.assertEqual(seen, [False])
        engine._apply_wheel_invert_setting()
        self.assertEqual(seen, [False, True])
        engine.cfg["settings"]["wheel_divert"] = "off"
        engine._apply_wheel_invert_setting()
        self.assertEqual(seen, [False, True, False])


# ──────────────────────────────────────────────────────────────────────────────
# Wake after power-saving sleep
#
# An MX Master parks itself after a long idle. The 0x2150 thumbwheel invert
# (and the 0x2121 wheel-mode bit) are volatile, so the device comes back with
# them cleared while Mouser's own state -- config, UI toggle, and the cached
# `_wheel_divert_active_local` -- still says "inverted". Nothing here changed,
# so the fast path in `_apply_wheel_invert_setting` used to short-circuit and
# the inversion silently stopped working until the setting was toggled.
# ──────────────────────────────────────────────────────────────────────────────


class DeviceWakeNotificationTests(unittest.TestCase):
    """0x1D4B statusBroadcastEvent handling.

    The reference payload is the one an MX Master 4 on a Bolt receiver
    actually emits when its power switch is cycled:
        11 02 04 00 | 01 01 01
    """

    WDS_IDX = 0x04

    def _listener(self):
        listener = _make_listener()
        listener._dev_idx = 0x02
        listener._feat_idx = 0x0D
        listener._battery_idx = 0x09
        listener._wireless_status_idx = self.WDS_IDX
        listener._dev = Mock()
        listener._set_cid_reporting = Mock(return_value=object())
        return listener

    def _deliver_event(self, listener, event):
        listener._on_report(event)
        listener._consume_wake_reconfiguration()

    def _event(self, status, request, reason=0x00, feat=None, fsw=0x00,
               dev=0x02):
        # [report-id, device-index, feature-index, func<<4|sw, params...]
        return [0x11, dev, self.WDS_IDX if feat is None else feat, fsw,
                status, request, reason] + [0x00] * 13

    def test_captured_power_cycle_payload_fires_wake(self):
        listener = self._listener()
        woke = []
        listener._on_wake = lambda: woke.append(True)

        self._deliver_event(listener, self._event(0x01, 0x01, 0x01))

        self.assertEqual(woke, [True])

    def test_reconfigure_request_alone_fires_wake(self):
        listener = self._listener()
        woke = []
        listener._on_wake = lambda: woke.append(True)

        self._deliver_event(listener, self._event(0x00, 0x01))

        self.assertEqual(woke, [True])

    def test_reason_byte_is_not_a_filter(self):
        # Hardware reports reason=0x01 ("power switch") for a natural idle
        # wake too, so the byte cannot discriminate. Any value must still
        # wake -- filtering on it would drop the case users actually hit.
        listener = self._listener()
        woke = []
        listener._on_wake = lambda: woke.append(True)

        self._deliver_event(listener, self._event(0x01, 0x01, reason=0x00))

        self.assertEqual(woke, [True])

    def test_event_with_neither_flag_is_ignored(self):
        listener = self._listener()
        woke = []
        listener._on_wake = lambda: woke.append(True)

        self._deliver_event(listener, self._event(0x00, 0x00))

        self.assertEqual(woke, [])

    def test_our_own_polled_response_is_not_a_wake(self):
        # Responses to our own requests carry MY_SW in the low nibble.
        listener = self._listener()
        woke = []
        listener._on_wake = lambda: woke.append(True)

        self._deliver_event(listener, self._event(0x01, 0x01, fsw=hg_mod.MY_SW))

        self.assertEqual(woke, [])

    def test_wake_broadcast_from_another_receiver_slot_is_ignored(self):
        # A receiver carries every paired device on one handle, and
        # `_request` forwards other slots' reports to `_on_report` on purpose.
        # A keyboard sharing the dongle announces its own re-link with the
        # same report shape, and feature indexes are per device, so only the
        # slot we are bound to may count as our mouse waking.
        listener = self._listener()
        woke = []
        listener._on_wake = lambda: woke.append(True)

        self._deliver_event(listener, self._event(0x01, 0x01, dev=0x03))

        self.assertEqual(woke, [])
        self.assertFalse(listener._wake_reconfigure_pending)
        listener._set_cid_reporting.assert_not_called()

    def test_direct_device_wake_accepts_both_index_spellings(self):
        # A direct (Bluetooth) device is addressed 0xFF but may answer 0x00,
        # the same rule `_request` applies to replies.
        for reported in (hg_mod.BT_DEV_IDX, 0x00):
            with self.subTest(reported=reported):
                listener = self._listener()
                listener._dev_idx = hg_mod.BT_DEV_IDX
                woke = []
                listener._on_wake = lambda: woke.append(True)

                self._deliver_event(
                    listener, self._event(0x01, 0x01, dev=reported)
                )

                self.assertEqual(woke, [True])

    def test_receiver_slot_does_not_accept_the_direct_device_alias(self):
        # 0x00 only stands in for 0xFF; behind a receiver it is not slot 2.
        listener = self._listener()
        woke = []
        listener._on_wake = lambda: woke.append(True)

        self._deliver_event(listener, self._event(0x01, 0x01, dev=0x00))

        self.assertEqual(woke, [])

    def test_no_wake_before_the_feature_is_resolved(self):
        # Until connect resolves 0x1D4B, index 4 means nothing -- another
        # feature could legitimately be sitting there.
        listener = self._listener()
        listener._wireless_status_idx = None
        woke = []
        listener._on_wake = lambda: woke.append(True)

        self._deliver_event(listener, self._event(0x01, 0x01))

        self.assertEqual(woke, [])

    def test_wake_callback_errors_do_not_escape_listener(self):
        listener = self._listener()

        def _boom():
            raise RuntimeError("ui gone")

        listener._on_wake = _boom
        self._deliver_event(listener, self._event(0x01, 0x01))   # must not raise

    def test_status_event_does_not_nest_firmware_requests(self):
        listener = self._listener()
        listener._on_wake = Mock()
        listener._on_report(self._event(0x01, 0x01))
        listener._set_cid_reporting.assert_not_called()
        listener._on_wake.assert_not_called()

        listener._consume_wake_reconfiguration()
        listener._set_cid_reporting.assert_called_once()
        listener._on_wake.assert_called_once_with()

    def test_reconfigure_preserves_negotiated_controls_and_acknowledges_extras(self):
        listener = self._listener()
        listener._gesture_cid = 0x01A0
        listener._rawxy_enabled = True
        listener._extra_diverts = {0x00C3: {"held": False}, 0x00C4: {"held": False}}
        listener._on_wake = Mock()

        self._deliver_event(listener, self._event(0x01, 0x01))

        self.assertEqual(listener._gesture_cid, 0x01A0)
        self.assertEqual(listener._extra_divert_acks, {0x00C3, 0x00C4})
        self.assertEqual(listener._set_cid_reporting.call_args_list, [
            unittest.mock.call(0x01A0, hg_mod._DIVERT_RAW_XY),
            unittest.mock.call(0x00C3, hg_mod._DIVERT_BUTTON_ONLY),
            unittest.mock.call(0x00C4, hg_mod._DIVERT_BUTTON_ONLY),
        ])
        listener._on_wake.assert_called_once_with()

    def test_failed_reconfigure_keeps_bindings_and_requests_reconnect(self):
        for responses in ([None], [object(), None]):
            with self.subTest(responses=responses):
                listener = self._listener()
                listener._extra_diverts = {0x00C3: {"held": False}}
                listener._set_cid_reporting.side_effect = responses
                listener.force_reconnect = Mock()
                listener._on_wake = Mock()

                self._deliver_event(listener, self._event(0x01, 0x01))

                self.assertIn(0x00C3, listener._extra_diverts)
                listener.force_reconnect.assert_called_once_with()
                listener._on_wake.assert_not_called()

    def test_reconfigure_waits_for_primary_or_extra_release(self):
        for primary_held in (True, False):
            with self.subTest(primary_held=primary_held):
                listener = self._listener()
                listener._held = primary_held
                listener._extra_diverts = {0x00C3: {"held": not primary_held}}
                listener._on_report(self._event(0x01, 0x01))
                self.assertFalse(listener._consume_wake_reconfiguration())
                listener._set_cid_reporting.assert_not_called()
                listener._held = False
                listener._extra_diverts[0x00C3]["held"] = False
                self.assertTrue(listener._consume_wake_reconfiguration())

    def test_new_wake_during_reconfiguration_is_not_dropped(self):
        listener = self._listener()
        def acknowledge(cid, flags):
            listener._on_report(self._event(0x01, 0x01))
            return object()
        listener._set_cid_reporting.side_effect = acknowledge
        self._deliver_event(listener, self._event(0x01, 0x01))
        self.assertTrue(listener._wake_reconfigure_pending)

    def test_main_loop_consumes_wake_before_next_read(self):
        listener = self._listener()
        listener._running = True
        listener._on_report(self._event(0x01, 0x01))
        listener._on_wake = lambda: setattr(listener, "_running", False)
        with (
            patch.object(listener, "_try_connect", return_value=True),
            patch.object(listener, "_rx") as receive,
            patch.object(listener, "_undivert"),
        ):
            listener._main_loop()
        listener._set_cid_reporting.assert_called_once()
        receive.assert_not_called()

    def test_native_hold_from_os_fallback_defers_reconfiguration(self):
        # #323 introduces this state for a press delivered through the OS
        # fallback while diversion is down. Honour it when present.
        listener = self._listener()
        listener._native_hold = True
        listener._on_report(self._event(0x01, 0x01))
        self.assertFalse(listener._consume_wake_reconfiguration())
        listener._set_cid_reporting.assert_not_called()
        listener._native_hold = False
        self.assertTrue(listener._consume_wake_reconfiguration())

    def test_listener_accepts_on_wake_kwarg(self):
        seen = []
        listener = HidGestureListener(on_wake=lambda: seen.append(True))
        listener._notify_wake()
        self.assertEqual(seen, [True])

    def test_feature_id_constant(self):
        self.assertEqual(FEAT_WIRELESS_DEVICE_STATUS, 0x1D4B)


class EngineWakeReplayTests(_EngineNativeInvertMixin, unittest.TestCase):
    def test_wake_replays_invert_despite_unchanged_state(self):
        engine = self._make_engine(invert_h=True)
        engine._apply_wheel_invert_setting()
        hg = engine.hook._hid_gesture
        self.assertEqual(hg.requests, [(False, True)])
        hg.requests.clear()

        # The mouse slept and came back: everything Mouser tracks is
        # unchanged, only the firmware forgot. The plain apply must no-op
        # (that is the bug) and the wake path must write anyway.
        engine._apply_wheel_invert_setting()
        self.assertEqual(hg.requests, [])

        engine._on_device_wake()
        _join_wheel_invert_workers()
        self.assertEqual(hg.requests, [(False, True)])

    def test_hook_wake_callback_is_wired_to_engine(self):
        engine = self._make_engine(invert_h=True)
        self.assertEqual(engine.hook.device_wake_cb, engine._on_device_wake)

    def test_apply_failure_does_not_wedge_later_wakes(self):
        # The in-flight flag guards a shared worker. If a raising apply left
        # it set, every later wake AND every reconnect replay would be
        # dropped silently for the life of the process.
        engine = self._make_engine(invert_h=True)
        hg = engine.hook._hid_gesture
        boom = [True]

        original = engine._apply_wheel_invert_setting

        def _maybe_raise(*, force=False):
            if boom[0]:
                boom[0] = False
                raise RuntimeError("device vanished mid-apply")
            return original(force=force)

        engine._apply_wheel_invert_setting = _maybe_raise
        engine._on_device_wake()
        _join_wheel_invert_workers()
        self.assertFalse(engine._wheel_invert_apply_inflight)

        engine._on_device_wake()
        _join_wheel_invert_workers()
        self.assertEqual(hg.requests, [(False, True)])

    @staticmethod
    def _thread_that_cannot_start():
        def _factory(*args, **kwargs):
            thread = MagicMock()
            thread.start.side_effect = RuntimeError("can't start new thread")
            return thread

        return _factory

    def test_worker_that_fails_to_start_does_not_wedge(self):
        engine = self._make_engine(invert_h=True)
        hg = engine.hook._hid_gesture
        with patch(
            "core.engine.threading.Thread",
            side_effect=self._thread_that_cannot_start(),
        ):
            engine._on_device_wake()
        self.assertFalse(engine._wheel_invert_apply_inflight)

        engine._on_device_wake()
        _join_wheel_invert_workers()
        self.assertEqual(hg.requests, [(False, True)])

    def test_failed_start_keeps_a_request_coalesced_by_another_caller(self):
        # A caller that coalesced into a worker was told its wake would run.
        # If that worker then fails to start, clearing _pending would eat the
        # wake -- the precise loss this whole path exists to prevent.
        engine = self._make_engine(invert_h=True)
        hg = engine.hook._hid_gesture
        with patch(
            "core.engine.threading.Thread",
            side_effect=self._thread_that_cannot_start(),
        ):
            engine._on_device_wake()          # claims the slot, start() fails
            # Second caller lands while the claim is still held. Simulated by
            # re-claiming, since the real race window is a few instructions.
            with engine._wheel_invert_apply_lock:
                engine._wheel_invert_apply_inflight = True
            engine._on_device_wake()          # coalesces into the dead worker
            engine._release_wheel_invert_apply_slot()

        self.assertTrue(engine._wheel_invert_apply_pending)
        self.assertFalse(engine._wheel_invert_apply_inflight)

        # The next scheduler call must service the preserved request.
        engine._on_device_wake()
        _join_wheel_invert_workers()
        self.assertEqual(hg.requests, [(False, True), (False, True)])
        self.assertFalse(engine._wheel_invert_apply_pending)

    def test_wake_during_inflight_apply_is_coalesced_not_dropped(self):
        # A wake means the firmware forgot its state. If one arrives while an
        # apply is in flight, the in-flight write may already have landed
        # before the device power-cycled again -- so it must re-run, not be
        # discarded.
        engine = self._make_engine(invert_h=True)
        hg = engine.hook._hid_gesture
        entered = threading.Event()
        release = threading.Event()
        original = hg.request_wheel_native_invert

        def _slow(invert_v, invert_h, timeout_s=3.0):
            entered.set()
            release.wait(5)
            return original(invert_v, invert_h, timeout_s)

        hg.request_wheel_native_invert = _slow
        try:
            engine._on_device_wake()
            self.assertTrue(entered.wait(5))
            engine._on_device_wake()          # lands mid-flight
            self.assertTrue(engine._wheel_invert_apply_pending)
        finally:
            release.set()
        _join_wheel_invert_workers()
        self.assertEqual(hg.requests, [(False, True), (False, True)])
        self.assertFalse(engine._wheel_invert_apply_inflight)
        self.assertFalse(engine._wheel_invert_apply_pending)

    def test_burst_of_wakes_collapses_to_one_rerun(self):
        # Five wakes during one in-flight apply must not spawn five workers
        # that each sit on _wheel_divert_call_lock for the full timeout --
        # but they must not vanish either. They collapse to a single re-run.
        engine = self._make_engine(invert_h=True)
        hg = engine.hook._hid_gesture
        release = threading.Event()
        entered = threading.Event()
        original = hg.request_wheel_native_invert
        workers = []

        def _slow(invert_v, invert_h, timeout_s=3.0):
            entered.set()
            release.wait(5)
            return original(invert_v, invert_h, timeout_s)

        hg.request_wheel_native_invert = _slow
        real_thread = threading.Thread

        def _tracking_thread(*args, **kwargs):
            t = real_thread(*args, **kwargs)
            if kwargs.get("name") == "WheelInvertApply":
                workers.append(t)
            return t

        with patch("core.engine.threading.Thread", side_effect=_tracking_thread):
            try:
                engine._on_device_wake()
                self.assertTrue(entered.wait(5))
                for _ in range(5):
                    engine._on_device_wake()
            finally:
                release.set()
            _join_wheel_invert_workers()

        self.assertEqual(len(workers), 1)                      # no stacking
        self.assertEqual(hg.requests, [(False, True)] * 2)     # no lost wake
        self.assertFalse(engine._wheel_invert_apply_inflight)


# ──────────────────────────────────────────────────────────────────────────────
# Config migration
# ──────────────────────────────────────────────────────────────────────────────


class ConfigMigrationTests(unittest.TestCase):
    def test_migration_adds_wheel_divert_default_auto(self):
        legacy = {
            "version": 1,
            "settings": {"invert_vscroll": False},
            "profiles": {
                "default": {"label": "Default", "apps": [], "mappings": {}},
            },
        }
        migrated = _migrate(legacy)
        self.assertEqual(migrated["settings"]["wheel_divert"], "auto")

    def test_migration_preserves_off_value(self):
        legacy = {
            "version": 9,
            "settings": {"wheel_divert": "off"},
            "profiles": {},
        }
        migrated = _migrate(legacy)
        self.assertEqual(migrated["settings"]["wheel_divert"], "off")

    def test_thumb_button_migration_preserves_user_mapping(self):
        # A pre-v10 config with a user-mapped thumb_button must NOT be
        # clobbered when the MX4 schema migration runs.
        pre_v10 = {
            "version": 9,
            "settings": {"wheel_divert": "auto"},
            "profiles": {
                "default": {
                    "label": "Default",
                    "apps": [],
                    "mappings": {"thumb_button": "alt_tab"},
                },
            },
        }
        migrated = _migrate(pre_v10)
        self.assertEqual(
            migrated["profiles"]["default"]["mappings"]["thumb_button"],
            "alt_tab",
        )

    def test_thumb_button_migration_adds_default_when_missing(self):
        # Cold-start: a pre-v10 config should be populated with the
        # "none" default, not have an existing mapping overwritten.
        pre_v10 = {
            "version": 9,
            "settings": {"wheel_divert": "auto"},
            "profiles": {
                "gaming": {
                    "label": "Gaming",
                    "apps": [],
                    "mappings": {"xbutton1": "browser_back"},
                },
            },
        }
        migrated = _migrate(pre_v10)
        self.assertEqual(
            migrated["profiles"]["gaming"]["mappings"]["thumb_button"],
            "none",
        )
        self.assertEqual(
            migrated["profiles"]["gaming"]["mappings"]["xbutton1"],
            "browser_back",
        )


if __name__ == "__main__":
    unittest.main()
