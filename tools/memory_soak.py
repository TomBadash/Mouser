#!/usr/bin/env python3
"""Drive Mouser's real long-running paths fast and measure memory growth.

A leak that takes a day to notice in the tray is a few KB per event. Each
scenario here repeats one of those events thousands of times against the real
engine, hook, HID++ listener and QML window, then reports how much memory every
repetition left behind. No mouse is needed: a small fake answers HID++.

    python tools/memory_soak.py                 # every scenario for this OS
    python tools/memory_soak.py reconnect ui_profiles --scale 5
    python tools/memory_soak.py --list

Each scenario runs in its own process with a throwaway home directory, so your
own Mouser settings are not touched. The ones that send real wheel, button or
key events to the desktop only run with ``--allow-input``; on Linux they also
need write access to /dev/uinput.

Exit status is 1 when a scenario grows by more than its limit.
"""

from __future__ import annotations

import argparse
import collections
from concurrent.futures import ThreadPoolExecutor
import contextlib
import gc
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
import time

ROOT = Path(__file__).resolve().parents[1]
BATCHES = 8
WARMUP_BATCHES = 3

SCENARIOS = {}
_KEEP_ALIVE = []  # tearing a live window down mid-exit only adds log noise


def scenario(name, steps, limit_bytes, platforms=None, needs_input=False):
    """Register a scenario. ``steps`` is the repetitions per batch and
    ``limit_bytes`` the growth allowed per repetition."""
    def register(fn):
        SCENARIOS[name] = {
            "fn": fn, "steps": steps, "limit": limit_bytes,
            "platforms": platforms, "needs_input": needs_input,
        }
        return fn
    return register


# ── Fake HID++ mouse ────────────────────────────────────────────────────────

class FakeHidppMouse:
    """Answers enough HID++ 2.0 for a full connect as an MX Master 3S."""

    FEATURES = {0x1B04: 1, 0x2201: 2, 0x2111: 3, 0x2121: 4, 0x2150: 5,
                0x1004: 6, 0x0005: 7, 0x1D4B: 8}
    CONTROLS = (0x0052, 0x0053, 0x0056, 0x00C3, 0x00C4)
    NAME = b"MX Master 3S"
    reads_until_drop = None  # None: stay connected
    live = None

    def __init__(self):
        self._replies = collections.deque()
        self._reads = 0
        type(self).live = self

    def open_path(self, _path):
        pass

    def set_nonblocking(self, _flag):
        pass

    def close(self):
        pass

    def button(self, cid, down):
        pressed = [cid >> 8, cid & 0xFF] if down else [0, 0]
        self._push(1, 0x00, pressed)

    def _push(self, feature, fn_sw, params):
        params = list(params)[:16]
        self._replies.append(
            [0x11, 0xFF, feature, fn_sw] + params + [0] * (16 - len(params))
        )

    def write(self, buf):
        _report, _dev, feature, fn_sw = buf[:4]
        params = list(buf[4:])
        fn = fn_sw >> 4
        if feature == 0:
            index = self.FEATURES.get((params[0] << 8) | params[1], 0)
            reply = [index]
        elif feature == 1 and fn == 0:
            reply = [len(self.CONTROLS)]
        elif feature == 1 and fn == 1:
            cid = self.CONTROLS[params[0] % len(self.CONTROLS)]
            reply = [cid >> 8, cid & 0xFF, 0, 0, 0x71, 0, 1, 1, 0x01]
        elif feature == 7 and fn == 0:
            reply = [len(self.NAME)]
        elif feature == 7 and fn == 1:
            reply = self.NAME[params[0]:params[0] + 16]
        elif feature == 6:
            reply = [77, 8, 0]
        else:
            reply = params
        self._push(feature, fn_sw, reply)
        return len(buf)

    def read(self, _size, _timeout_ms=0):
        if self._replies:
            return self._replies.popleft()
        self._reads += 1
        if self.reads_until_drop is not None and self._reads > self.reads_until_drop:
            raise OSError("simulated link drop")
        time.sleep(0.0005)
        return []


# ── Helpers ─────────────────────────────────────────────────────────────────

def _wait(predicate, timeout, pump=None):
    deadline = time.monotonic() + timeout
    while not predicate():
        if time.monotonic() > deadline:
            raise TimeoutError("scenario did not make progress")
        if pump:
            pump()
        time.sleep(0.001)


def _qt_app():
    from PySide6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication(["memory_soak"])
    app.setQuitOnLastWindowClosed(False)
    return app


def _pump(app):
    from PySide6.QtCore import QCoreApplication, QEvent
    app.processEvents()
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)


def _use_fake_mouse(hid):
    class FakeModule:
        device = FakeHidppMouse
        enumerate = staticmethod(lambda *_: [])

    hid._hid = FakeModule
    hid._HID_API_STYLE = "hidapi"
    hid.HIDAPI_OK = True
    hid.set_backend_preference("hidapi")
    hid.HidGestureListener._vendor_hid_infos = staticmethod(lambda: [{
        "product_id": 0xB034, "usage_page": 0xFF43, "usage": 0x0202,
        "transport": "Bluetooth Low Energy", "path": b"fake",
        "product_string": "MX Master 3S", "source": "soak",
    }])
    hid.HidGestureListener._interruptible_sleep = (
        lambda self, _seconds: time.sleep(0.0005)
    )


def _config(debug=False):
    """Two profiles with different mappings, so switching does real work."""
    from core.config import load_config, save_config, set_mapping, create_profile
    cfg = load_config()
    create_profile(cfg, "soak", label="Soak", copy_from="default")
    set_mapping(cfg, "xbutton1", "copy", "soak")
    set_mapping(cfg, "gesture", "toggle_smart_shift", "default")
    cfg["settings"]["debug_mode"] = debug
    cfg["settings"]["start_at_login"] = False
    cfg["settings"]["check_for_updates"] = False
    save_config(cfg)
    return cfg


class Ui:
    """The real Main.qml with the real backend and engine; hook not started."""

    def __init__(self, debug=False):
        _config(debug)
        self.app = _qt_app()
        import main_qml
        from PySide6.QtCore import QUrl
        from PySide6.QtQml import QQmlApplicationEngine
        from core.engine import Engine
        from ui.backend import Backend
        from ui.locale_manager import LocaleManager

        self.engine = Engine()
        self.backend = Backend(self.engine, root_dir=str(ROOT))
        self.state = main_qml.UiState(self.app)
        self.locale = LocaleManager(language="en")
        self.qml = QQmlApplicationEngine()
        self.qml.addImageProvider("appicons", main_qml.AppIconProvider(str(ROOT)))
        self.qml.addImageProvider("systemicons", main_qml.SystemIconProvider())
        context = self.qml.rootContext()
        for name, value in {
            "backend": self.backend, "uiState": self.state, "lm": self.locale,
            "launchHidden": False, "appVersion": "soak", "appBuildMode": "soak",
            "appCommit": "soak", "appLaunchPath": "soak",
        }.items():
            context.setContextProperty(name, value)
        self.qml.load(QUrl.fromLocalFile(str(ROOT / "ui" / "qml" / "Main.qml")))
        if not self.qml.rootObjects():
            raise RuntimeError("Main.qml did not load")
        self.window = self.qml.rootObjects()[0]
        self.pump()

    def pump(self, seconds=0.0):
        end = time.monotonic() + seconds
        _pump(self.app)
        while time.monotonic() < end:
            _pump(self.app)
            time.sleep(0.002)

    def device(self, pid, name):
        from core.logi_devices import build_connected_device_info
        return build_connected_device_info(
            product_id=pid, product_name=name, transport="Bluetooth", source="soak",
        )


# ── Core scenarios (no window) ──────────────────────────────────────────────

@scenario("reconnect", steps=150, limit_bytes=300)
def reconnect():
    """Link drop and full HID++ reconnect, with the engine reacting."""
    from core import hid_gesture as hid
    _use_fake_mouse(hid)
    FakeHidppMouse.reads_until_drop = 3
    _config()
    from core.engine import Engine
    engine = Engine()
    connects = [0]
    engine.set_connection_change_callback(
        lambda connected: connects.__setitem__(0, connects[0] + bool(connected))
    )
    engine.hook._start_hid_listener()
    if sys.platform.startswith("linux"):
        # Linux derives "connected" from evdev, which has no device here.
        original = engine.hook._on_hid_connect
        hook = engine.hook

        def on_connect():
            hook._evdev_ready = False
            hook._set_evdev_ready(True)
            original()

        def on_disconnect():
            hook._set_evdev_ready(False)

        hook._hid_gesture._on_connect = on_connect
        hook._hid_gesture._on_disconnect = on_disconnect

    def step():
        target = connects[0] + 1
        _wait(lambda: connects[0] >= target, 30)
    return step


@scenario("hid_buttons", steps=3000, limit_bytes=20)
def hid_buttons():
    """Gesture-button presses arriving as HID++ reports."""
    from core import hid_gesture as hid
    _use_fake_mouse(hid)
    _config()
    from core.engine import Engine
    import core.engine as engine_module
    engine_module.execute_action = lambda _action: None
    engine = Engine()
    engine._toggle_smart_shift = lambda *_: None
    engine.hook._start_hid_listener()
    if hasattr(engine.hook, "_init_dispatch_queue") and not engine.hook._dispatch_queue:
        engine.hook._init_dispatch_queue(maxsize=512)
    _wait(lambda: engine.hook._hid_gesture.connected_device is not None, 30)
    presses = [0]
    listener = engine.hook._hid_gesture
    original = listener._on_up

    def on_up():
        presses[0] += 1
        original()
    listener._on_up = on_up

    def step():
        target = presses[0] + 1
        FakeHidppMouse.live.button(0x00C3, True)
        FakeHidppMouse.live.button(0x00C3, False)
        _wait(lambda: presses[0] >= target, 30)
    return step


@scenario("hid_enumerate", steps=150, limit_bytes=200)
def hid_enumerate():
    """The device scan that repeats for as long as no mouse is found."""
    from core import hid_gesture as hid
    return lambda: hid.HidGestureListener._vendor_hid_infos()


@scenario("hid_presence", steps=150, limit_bytes=200)
def hid_presence():
    """Plain-HID presence enumeration plus receiver descriptor open/read/close."""
    from core import hid_gesture as hid
    from core.device_presence import (
        _hidapi_report_descriptor,
        enumerate_mouse_devices,
    )
    from core.device_profiles import dongle_profiles
    from core.hid_descriptor import parse_descriptor

    # Repeat _hidapi_report_descriptor (the real hidapi open_path ->
    # get_report_descriptor -> close path inside _descriptor_controls) directly
    # so the 30 s positive-result cache cannot mask open/close leaks. Target any
    # attached receiver interface from dongle_profiles(); on machines without a
    # receiver attached, exercise the same open/read/close path on one real
    # enumerated HID interface so open/close churn is still measured.
    fallback_path = None
    if hid.HIDAPI_OK and getattr(hid, "_hid", None) is not None:
        with hid.HID_API_SERIAL_LOCK, hid._AutoreleasePool():
            candidates = list(hid._hid.enumerate(0, 0))
        for info in candidates:
            path = info.get("path")
            if not path:
                continue
            try:
                if _hidapi_report_descriptor(path):
                    fallback_path = path
                    break
            except Exception:
                continue

    def step():
        refs = enumerate_mouse_devices()
        dongle_paths = [
            r.path for r in refs
            if dongle_profiles(r.vendor_id, r.product_id)
        ]
        paths = dongle_paths or ([fallback_path] if fallback_path else [])
        for path in paths:
            raw = _hidapi_report_descriptor(path)
            if raw:
                parse_descriptor(raw)

    return step


@scenario("profile_switch", steps=2000, limit_bytes=20)
def profile_switch():
    """Per-app profile switching in the engine."""
    _config()
    from core.engine import Engine
    engine = Engine()
    names = ["soak", "default"]

    def step():
        engine._switch_profile(names[0])
        names.reverse()
    return step


@scenario("foreground_app", steps=300, limit_bytes=100)
def foreground_app():
    """The active-window lookup that runs about three times a second."""
    import core.app_detector as detector
    if sys.platform != "win32":
        return detector.get_foreground_app_identity

    def step():
        detector.get_foreground_app_identity()
        # The expensive Store-app lookup, whatever is in the foreground now.
        detector._find_uwp_app_global()
    return step


@scenario("idle_check", steps=1000, limit_bytes=20)
def idle_check():
    """The time-since-last-input lookup made before each battery poll."""
    from core.engine import _system_idle_seconds
    return _system_idle_seconds


@scenario("memory_log", steps=200, limit_bytes=100)
def memory_log():
    """The [Memory] log line written every 10 minutes."""
    from core.memory_monitor import MemoryMonitor
    return MemoryMonitor(log=lambda _line: None).log_once


# ── Window scenarios ────────────────────────────────────────────────────────

@scenario("ui_profiles", steps=100, limit_bytes=1500)
def ui_profiles():
    """Profile switches while the settings window exists."""
    ui = Ui()
    names = ["soak", "default"]

    def step():
        ui.engine._switch_profile(names[0])
        names.reverse()
        ui.pump()
    return step


@scenario("ui_devices", steps=40, limit_bytes=4000)
def ui_devices():
    """Mouse connecting, reporting, and disconnecting, seen by the window."""
    ui = Ui()
    devices = [ui.device(0xB034, "MX Master 3S"), ui.device(0xB042, "MX Master 4")]
    ui.backend._should_retry_device_info = lambda _device: False
    ui.backend._resolved_connected_device = lambda: devices[0]
    level = [50]

    def step():
        devices.reverse()
        level[0] = 50 + (level[0] + 1) % 10
        ui.backend._onEngineConnectionChange(True)
        ui.backend._onEngineBatteryRead(level[0], False)
        ui.pump()
        ui.backend._onEngineConnectionChange(False)
        ui.pump()
    return step


@scenario("ui_pages", steps=60, limit_bytes=4000)
def ui_pages():
    """Clicking through every page of the settings window."""
    ui = Ui()

    def step():
        for page in (0, 1, 2, 3):
            ui.window.setProperty("currentPage", page)
            ui.pump(0.01)
    return step


@scenario("ui_window", steps=15, limit_bytes=20000)
def ui_window():
    """Closing the window to the tray and opening it again."""
    ui = Ui()

    def step():
        ui.window.hide()
        ui.pump(0.03)
        ui.window.showNormal()
        ui.pump(0.05)
    return step


@scenario("ui_debug_log", steps=1000, limit_bytes=60)
def ui_debug_log():
    """Debug lines and gesture events posted from the hook threads."""
    ui = Ui(debug=True)

    def step():
        ui.engine._emit_debug("WM_MOUSEWHEEL  mouseData=0x00780000")
        ui.engine._emit_gesture_event({"type": "move", "source": "hid_rawxy",
                                       "dx": 3, "dy": 4})
        ui.pump()
    return step


@scenario("ring", steps=15, limit_bytes=8000)
def ring():
    """Opening and closing the Actions Ring overlay."""
    ui = Ui()
    slots = ["copy", "paste", "undo", "save", "find", "next_tab", "new_tab", "none"]

    def step():
        ui.backend._onEngineShowRing(slots, False)
        ui.pump(0.12)
        ui.backend._onEngineRingMove(40, 5)
        ui.pump(0.03)
        ui.backend._onEngineHideRing()
        ui.pump(0.12)
    return step


@scenario("screenshot", steps=10, limit_bytes=20000, platforms=("win32",))
def screenshot():
    """Region selection, cancelled, plus a full capture to the clipboard."""
    app = _qt_app()
    from ui.windows_screenshot import WindowsScreenshotController
    controller = WindowsScreenshotController()

    def step():
        controller._handle_request("screenshot_region_clip")
        if controller._overlay is not None:
            _pump(app)
            controller._cancel_region()
        controller._handle_request("screenshot_full_clip")
        _pump(app)
    return step


# ── Platform event paths ────────────────────────────────────────────────────

@scenario("mac_scroll", steps=5000, limit_bytes=20, platforms=("darwin",))
def mac_scroll():
    """Scroll events through the event-tap callback, inverted and sped up too."""
    import objc
    import Quartz
    from core.mouse_hook_macos import MouseHook
    hook = MouseHook()
    hook._connected_device = object()
    posted = Quartz.CGEventPost
    # Building the translated events is the point; do not scroll the desktop.
    Quartz.CGEventPost = lambda *_: None
    hook._soak_restore = posted

    def one(invert, flags, side=0, speed=1.0):
        with objc.autorelease_pool():
            hook.invert_vscroll = invert
            hook.hscroll_speed = speed
            event = Quartz.CGEventCreateScrollWheelEvent(None, 1, 2, 3, side)
            Quartz.CGEventSetFlags(event, flags)
            hook._tap_callback_entry(None, Quartz.kCGEventScrollWheel, event, None)

    def step():
        one(False, 0)
        one(True, 0)
        one(False, Quartz.kCGEventFlagMaskShift)
        one(False, 0, side=3, speed=2.5)
    return step


@scenario("mac_tap", steps=2000, limit_bytes=60, platforms=("darwin",),
          needs_input=True)
def mac_tap():
    """Real events through a real event tap (needs Accessibility)."""
    import objc
    import Quartz
    from core.mouse_hook_macos import MouseHook
    _qt_app()
    hook = MouseHook()
    seen = [0]
    inner = hook._event_tap_callback

    def counted(*args):
        seen[0] += 1
        return inner(*args)
    hook._event_tap_callback = counted
    hook._connected_device = object()
    hook.hscroll_speed = 2.0
    hook._start_hid_listener = lambda: None
    if not hook.start():
        raise RuntimeError("event tap unavailable: no Accessibility permission")

    def run_loop():
        with objc.autorelease_pool():
            Quartz.CFRunLoopRunInMode(Quartz.kCFRunLoopDefaultMode, 0.01, True)

    def step():
        target = seen[0] + 1
        with objc.autorelease_pool():
            event = Quartz.CGEventCreateScrollWheelEvent(None, 1, 2, 1, 1)
            Quartz.CGEventPost(Quartz.kCGHIDEventTap, event)
        _wait(lambda: seen[0] >= target, 10, pump=run_loop)
    return step


@scenario("mac_hid_open", steps=60, limit_bytes=400, platforms=("darwin",))
def mac_hid_open():
    """Native IOKit open that finds no device: the repeated failure path."""
    from core import hid_gesture as hid

    def step():
        device = hid._MacNativeHidDevice(0xB034, 0xFF43, 0x0202)
        with contextlib.suppress(OSError):
            device.open()
    return step


def _linux_mouse():
    from evdev import UInput, ecodes as e
    return UInput({
        e.EV_KEY: [e.BTN_LEFT, e.BTN_RIGHT, e.BTN_MIDDLE, e.BTN_SIDE, e.BTN_EXTRA],
        e.EV_REL: [e.REL_X, e.REL_Y, e.REL_WHEEL, e.REL_HWHEEL],
    }, name="MX Master 3S", vendor=0x046D, product=0xB034)


def _linux_hook():
    from core.mouse_hook_linux import MouseHook
    hook = MouseHook()
    hook._start_hid_listener = lambda: None
    hook._wait_for_evdev_wakeup = lambda _timeout=None: time.sleep(0.01)
    return hook


@scenario("linux_input", steps=3000, limit_bytes=20, platforms=("linux",),
          needs_input=True)
def linux_input():
    """Real evdev wheel and button events (needs /dev/uinput)."""
    from evdev import ecodes as e
    mouse = _linux_mouse()
    hook = _linux_hook()
    hook.invert_vscroll = True
    hook.hscroll_speed = 2.5
    seen = [0]
    inner = hook._handle_button

    def counted(event):
        inner(event)
        seen[0] += 1
    hook._handle_button = counted
    hook.start()
    _wait(lambda: hook.evdev_remap_ready, 10)

    def step():
        target = seen[0] + 2
        mouse.write(e.EV_REL, e.REL_WHEEL, 1)
        mouse.write(e.EV_REL, e.REL_HWHEEL, 1)
        mouse.write(e.EV_REL, e.REL_X, 1)
        for value in (1, 0):
            mouse.write(e.EV_KEY, e.BTN_SIDE, value)
            mouse.syn()
        _wait(lambda: seen[0] >= target, 10)
    return step


@scenario("linux_replug", steps=8, limit_bytes=4000, platforms=("linux",),
          needs_input=True)
def linux_replug():
    """Mouse node disappearing and coming back (needs /dev/uinput)."""
    mouse = [_linux_mouse()]
    hook = _linux_hook()
    hook.start()
    _wait(lambda: hook.evdev_remap_ready, 10)

    def step():
        mouse[0].close()
        _wait(lambda: not hook.evdev_ready, 10)
        mouse[0] = _linux_mouse()
        _wait(lambda: hook.evdev_remap_ready, 10)
    return step


@scenario("windows_input", steps=3000, limit_bytes=40, platforms=("win32",),
          needs_input=True)
def windows_input():
    """Real wheel events through the low-level hook and raw input."""
    from core.key_simulator import (
        MOUSEEVENTF_HWHEEL, MOUSEEVENTF_WHEEL, inject_scroll)
    import core.mouse_hook_windows as win
    hook = win.MouseHook()
    hook._start_hid_listener = lambda: None
    hook._connected_device = object()
    hook.invert_vscroll = True
    hook.hscroll_speed = 2.5
    # Our own injected events are normally passed straight through; treat them
    # as the mouse's so the remap path runs too. The re-injected ones are not
    # looped because the inversion handler is replaced with a counter.
    win.INJECTED_FLAG = 0
    win._inject_scroll_impl = lambda *_: None
    hook._is_logitech = lambda _device: True
    # The clock is too coarse on Windows to tell two events apart; count them.
    seen = {"hook": 0, "raw": 0}
    inner_hook, inner_raw = hook._low_level_handler_inner, hook._process_raw_input

    def counted_hook(*args):
        seen["hook"] += 1
        return inner_hook(*args)

    def counted_raw(*args):
        seen["raw"] += 1
        return inner_raw(*args)
    hook._low_level_handler_inner = counted_hook
    hook._process_raw_input = counted_raw
    if not hook.start():
        raise RuntimeError("could not install the low-level hook")

    def step():
        for wheel in (MOUSEEVENTF_WHEEL, MOUSEEVENTF_HWHEEL):
            wanted = seen["hook"] + 1, seen["raw"] + 1
            inject_scroll(wheel, 120)
            _wait(lambda: (seen["hook"], seen["raw"]) >= wanted
                  and seen["raw"] >= wanted[1], 10)
    return step


@scenario("windows_rearm", steps=300, limit_bytes=200, platforms=("win32",))
def windows_rearm():
    """Hook and raw-input rebuild after resume or a device change."""
    from core.mouse_hook_windows import MouseHook
    hook = MouseHook()
    hook._start_hid_listener = lambda: None
    if not hook.start():
        raise RuntimeError("could not install the low-level hook")

    def step():
        before = hook._last_rehook_time
        hook._request_rearm("soak")
        _wait(lambda: hook._last_rehook_time != before, 10)
        time.sleep(0.001)
    return step


@scenario("shortcut_dialog", steps=100, limit_bytes=200)
def shortcut_dialog():
    """Opening and closing the custom-shortcut recorder."""
    from core.key_capture import create_super_key_guard
    guard = create_super_key_guard()

    def step():
        guard.start()
        guard.stop()
    return step


@scenario("inject", steps=200, limit_bytes=60, platforms=("win32", "darwin"),
          needs_input=True)
def inject():
    """Mapped actions that press keys."""
    from core.key_simulator import execute_action
    return lambda: execute_action("page_down")


# ── Runner ──────────────────────────────────────────────────────────────────

def _handles():
    """Open handles, descriptors or ports: a leak memory alone can hide."""
    if sys.platform.startswith("linux"):
        return len(os.listdir("/proc/self/fd"))
    import ctypes
    if sys.platform == "darwin":
        return len(os.listdir("/dev/fd")) + _mach_ports(ctypes)
    from ctypes import wintypes
    kernel32 = ctypes.windll.kernel32
    user32 = ctypes.windll.user32
    kernel32.GetCurrentProcess.restype = wintypes.HANDLE
    process = wintypes.HANDLE(kernel32.GetCurrentProcess())
    count = wintypes.DWORD()
    kernel32.GetProcessHandleCount(process, ctypes.byref(count))
    return (count.value + user32.GetGuiResources(process, 0)
            + user32.GetGuiResources(process, 1))


def _mach_ports(ctypes):
    """Mach port rights held; reconnects once leaked them by the thousand."""
    system = ctypes.CDLL("/usr/lib/libSystem.B.dylib")
    system.mach_task_self.restype = ctypes.c_uint32
    system.mach_vm_deallocate.argtypes = [
        ctypes.c_uint32, ctypes.c_uint64, ctypes.c_uint64]
    task = system.mach_task_self()
    names, types = ctypes.c_void_p(), ctypes.c_void_p()
    name_count, type_count = ctypes.c_uint32(), ctypes.c_uint32()
    if system.mach_port_names(
        ctypes.c_uint32(task), ctypes.byref(names), ctypes.byref(name_count),
        ctypes.byref(types), ctypes.byref(type_count),
    ):
        return 0
    for array, count in ((names, name_count), (types, type_count)):
        if array.value:
            system.mach_vm_deallocate(task, array.value, count.value * 4)
    return name_count.value


def _sample():
    from core.memory_monitor import sample_process_memory
    gc.collect()
    if sys.platform.startswith("linux"):
        import ctypes
        with contextlib.suppress(Exception):
            ctypes.CDLL("libc.so.6").malloc_trim(0)
    return {
        "footprint": sample_process_memory().get("footprint", 0),
        "py_blocks": sys.getallocatedblocks(),
        "handles": _handles(),
        "threads": threading.active_count(),
    }


def growth_per_step(values, steps):
    """Growth per step after the warm-up batches: the smaller of the median
    batch-to-batch growth and the overall growth.

    The median ignores the one-off jump of a cache filling or a heap segment
    being mapped; the overall figure ignores memory that swings up and back.
    A real leak shows in both."""
    deltas = sorted(b - a for a, b in zip(values, values[1:]))
    middle = len(deltas) // 2
    median = (deltas[middle] if len(deltas) % 2
              else (deltas[middle - 1] + deltas[middle]) / 2)
    overall = (values[-1] - values[0]) / len(deltas)
    return min(median, overall) / steps


def run_scenario(name, scale):
    spec = SCENARIOS[name]
    steps = max(1, int(spec["steps"] * scale))
    step = spec["fn"]()
    _KEEP_ALIVE.append(step)
    samples = []
    for batch in range(WARMUP_BATCHES + BATCHES + 1):
        for _ in range(steps):
            step()
        if batch >= WARMUP_BATCHES:
            samples.append(_sample())
    result = {"scenario": name, "steps": steps * BATCHES, "limit": spec["limit"]}
    for key in samples[0]:
        values = [sample[key] for sample in samples]
        result[key] = {"first": values[0], "last": values[-1],
                       "per_step": round(growth_per_step(values, steps), 3)}
    result["ok"] = (result["footprint"]["per_step"] <= spec["limit"]
                    and result["handles"]["per_step"] < 0.02)
    return result


def _child(name, scale, output):
    sys.path.insert(0, str(ROOT))
    sys.stdout = open(os.devnull, "w", encoding="utf-8")
    try:
        result = run_scenario(name, scale)
    except Exception as exc:
        import traceback
        traceback.print_exc()
        result = {"scenario": name, "error": f"{type(exc).__name__}: {exc}"}
    Path(output).write_text(json.dumps(result), encoding="utf-8")
    sys.stderr.flush()
    os._exit(0)  # skip teardown: threads and hooks die with the process


def _run_isolated(name, scale):
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as home:
        output = os.path.join(home, "result.json")
        env = dict(os.environ, HOME=home, USERPROFILE=home, APPDATA=home,
                   LOCALAPPDATA=home, XDG_CONFIG_HOME=home, XDG_STATE_HOME=home,
                   XDG_CACHE_HOME=home, XDG_DATA_HOME=home, PYTHONUTF8="1")
        completed = subprocess.run(
            [sys.executable, os.path.abspath(__file__), "--child", name,
             "--scale", str(scale), "--output", output],
            env=env, cwd=ROOT, timeout=1800,
        )
        if not os.path.exists(output):
            return {"scenario": name,
                    "error": f"process exited with {completed.returncode}"}
        return json.loads(Path(output).read_text(encoding="utf-8"))


def _format(result):
    name = result["scenario"]
    if "error" in result:
        return f"ERROR {name:<16} {result['error']}"
    memory = result["footprint"]
    return (
        f"{'ok   ' if result['ok'] else 'LEAK '} {name:<16} "
        f"{memory['first'] / 2**20:7.1f} -> {memory['last'] / 2**20:7.1f} MB  "
        f"{memory['per_step']:9.1f} B/step (limit {result['limit']})  "
        f"py_blocks {result['py_blocks']['per_step']:+.2f}/step  "
        f"handles {result['handles']['first']} -> {result['handles']['last']}  "
        f"threads {result['threads']['last']}  steps {result['steps']}"
    )


def main():
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("names", nargs="*", help="scenarios to run (default: all)")
    parser.add_argument("--scale", type=float, default=1.0,
                        help="multiply the repetitions per batch")
    parser.add_argument("--jobs", type=int, default=1,
                        help="scenarios to run at the same time")
    parser.add_argument("--allow-input", action="store_true",
                        help="also run scenarios that send real input events")
    parser.add_argument("--list", action="store_true", help="list scenarios")
    parser.add_argument("--child", help=argparse.SUPPRESS)
    parser.add_argument("--output", help=argparse.SUPPRESS)
    args = parser.parse_args()

    if args.child:
        _child(args.child, args.scale, args.output)
    if args.list:
        for name, spec in SCENARIOS.items():
            print(f"{name:<16} {spec['fn'].__doc__.splitlines()[0]}")
        return 0
    unknown = set(args.names) - set(SCENARIOS)
    if unknown:
        parser.error(f"unknown scenario: {', '.join(sorted(unknown))}")

    selected, input_driven = [], []
    for name, spec in SCENARIOS.items():
        if args.names and name not in args.names:
            continue
        if spec["platforms"] and sys.platform not in spec["platforms"]:
            continue
        if spec["needs_input"] and not args.allow_input:
            print(f"skip  {name:<16} needs --allow-input")
            continue
        # Real input reaches every process, so those scenarios run alone.
        (input_driven if spec["needs_input"] else selected).append(name)

    failed = False
    for names, jobs in ((selected, max(1, args.jobs)), (input_driven, 1)):
        with ThreadPoolExecutor(jobs) as pool:
            for result in pool.map(lambda n: _run_isolated(n, args.scale), names):
                print(_format(result), flush=True)
                failed |= "error" in result or not result["ok"]
    return int(failed)


if __name__ == "__main__":
    sys.exit(main())
