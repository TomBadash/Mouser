"""Portable guard for the macOS event-tap return-value leak workaround.

``tests/test_device_hook.py::MacOSTapReturnBoxTests`` needs a real macOS with
PyObjC and is skipped on the Linux CI runners. These tests load
``core.device_hook_macos`` against stub ``objc`` / ``Quartz`` modules so the
parts that decide whether the leak can come back run everywhere:

* the tap must be registered with ``_tap_callback_entry`` -- registering
  ``_event_tap_callback`` directly would silently reintroduce the leak on
  PyObjC <= 13.0 (issues #233 / #265 / #314);
* the entry must hand PyObjC one shared box, never the event itself, and must
  not keep more than the most recent event alive.
"""

import gc
import importlib
import sys
import types
import unittest
import weakref
from contextlib import nullcontext
from unittest.mock import MagicMock, patch

import core


class _Event:
    """Stand-in for a CGEventRef proxy (weak-referenceable)."""


class MacOSTapReturnBoxPortableTests(unittest.TestCase):
    def setUp(self):
        fake_objc = types.ModuleType("objc")
        fake_objc.autorelease_pool = nullcontext
        fake_objc.__version__ = "0.0-test"
        self.quartz = MagicMock(name="Quartz")
        self.quartz.CGEventTapCreate.return_value = object()

        # On macOS the real module is already loaded and other tests rely on it,
        # so both references to it (the sys.modules entry and the attribute on
        # the ``core`` package) must be back in place afterwards. Dropping the
        # entry inside patch.dict lets patcher.stop restore it.
        self.addCleanup(self._restore_core_attribute, vars(core).get("device_hook_macos"))
        patcher = patch.dict(sys.modules, {"objc": fake_objc, "Quartz": self.quartz})
        patcher.start()
        self.addCleanup(patcher.stop)
        sys.modules.pop("core.device_hook_macos", None)
        self.module = importlib.import_module("core.device_hook_macos")
        self.hook = self.module.DeviceHook()

    @staticmethod
    def _restore_core_attribute(original):
        if original is None:
            vars(core).pop("device_hook_macos", None)
        else:
            core.device_hook_macos = original

    def test_tap_is_registered_with_the_box_returning_entry(self):
        with (
            patch.object(self.hook, "_start_hid_listener"),
            patch.object(self.hook, "_register_wake_observer"),
        ):
            self.assertTrue(self.hook.start())
        try:
            callback = self.quartz.CGEventTapCreate.call_args.args[4]
            self.assertEqual(callback, self.hook._tap_callback_entry)
            self.assertNotEqual(callback, self.hook._event_tap_callback)
        finally:
            self.hook._running = False
            if self.hook._dispatch_thread:
                self.hook._dispatch_thread.join(timeout=2)

    def test_entry_returns_one_shared_box_wrapping_the_event(self):
        first, second = _Event(), _Event()
        with patch.object(self.hook, "_event_tap_callback", side_effect=[first, second]):
            box1 = self.hook._tap_callback_entry(None, 22, first, None)
            self.assertIsNot(box1, first)
            self.assertIs(box1.__pyobjc_object__, first)
            box2 = self.hook._tap_callback_entry(None, 22, second, None)

        self.assertIs(box1, box2)
        self.assertIs(box2.__pyobjc_object__, second)

    def test_suppressed_event_returns_none(self):
        with patch.object(self.hook, "_event_tap_callback", return_value=None):
            self.assertIsNone(self.hook._tap_callback_entry(None, 25, _Event(), None))

    def test_only_the_latest_event_is_kept_alive(self):
        refs = []
        for _ in range(50):
            event = _Event()
            refs.append(weakref.ref(event))
            with patch.object(self.hook, "_event_tap_callback", return_value=event):
                self.hook._tap_callback_entry(None, 22, event, None)
            del event
        gc.collect()

        alive = [ref for ref in refs if ref() is not None]
        self.assertEqual(len(alive), 1)
        self.assertIs(alive[0](), self.hook._tap_return_box.__pyobjc_object__)


if __name__ == "__main__":
    unittest.main()
