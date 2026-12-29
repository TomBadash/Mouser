"""A Logitech mouse in software, for tests that need more than one stubbed call.

``SimulatedMouse`` answers HID++ requests like the firmware does and, like the
real thing, keeps DPI, Smart Shift, wheel inversion and button diverts in RAM
only: a power cycle or a long idle wipes them. ``MouserRig`` runs the real
Engine, mouse hook base class and HID listener against it, on a clock that runs
faster than real time. Only the USB layer, the app detector and the final
"press this key" call are replaced.

    with MouserRig(SimulatedMouse.mx_master_3s(), dpi=1600) as rig:
        rig.wait_for(lambda: rig.mouse.dpi == 1600)
        rig.mouse.power_cycle()
        rig.wait_for(lambda: rig.mouse.dpi == 1600)

Reply formats follow the Device info dumps and captures attached to issues
#249, #292, #340 and #356. Timing inside the OS and radio is not modelled.
"""

from collections import deque
import copy
import threading
import time as _time
from unittest.mock import patch

from core import hid_gesture
from core.config import DEFAULT_CONFIG
from core.mouse_hook_base import BaseMouseHook

LOGITECH = 0x046D
BOLT, UNIFYING = 0xC548, 0xC52B
DIRECT = 0xFF

GESTURE, MODE_SHIFT, DPI_SWITCH = 0x00C3, 0x00C4, 0x00FD
PRECISION = 0x00ED
VIRTUAL_GESTURE, M720_GESTURE = 0x00D7, 0x00D0

ROOT, NAME, REPROG = 0x0000, 0x0005, 0x1B04
BATTERY, UNIFIED_BATTERY = 0x1000, 0x1004
RELINK, DPI = 0x1D4B, 0x2201
SMART_SHIFT, SMART_SHIFT_ENHANCED = 0x2110, 0x2111
HIRES_WHEEL, THUMB_WHEEL = 0x2121, 0x2150

SPEEDUP = 10


class SimulatedMouse:
    def __init__(self, name, features, controls, *, pid, slot, default_dpi=1000):
        self.name = name
        self.features = {ROOT: 0, **{f: i for i, f in enumerate(features, 1)}}
        self.controls = list(controls)      # (cid, flags)
        self.pid = pid
        self.slot = slot                    # receiver slot, or DIRECT
        self.default_dpi = default_dpi
        self.awake = True                   # answers requests
        self.present = True                 # the OS lists the interface
        self.path_number = 0
        self.battery = 80
        self.handles = []
        self.native_presses = []            # presses the OS saw as usual
        self.writes = []                    # (feature, function, params)
        self._down = []
        self.lock = threading.RLock()
        self._forget()

    # ── models ────────────────────────────────────────────────────
    @classmethod
    def mx_master_3s(cls, *, pid=BOLT, slot=2):
        return cls(
            "MX Master 3S",
            [0x0001, NAME, 0x0003, RELINK, UNIFIED_BATTERY, REPROG, DPI,
             SMART_SHIFT_ENHANCED, HIRES_WHEEL, THUMB_WHEEL],
            [(0x0050, 0x0001), (0x0051, 0x0001), (0x0052, 0x0131),
             (0x0053, 0x0131), (0x0056, 0x0131), (GESTURE, 0x0131),
             (MODE_SHIFT, 0x0131), (VIRTUAL_GESTURE, 0x03A0)],
            pid=pid, slot=slot)

    @classmethod
    def mx_master_2s(cls, *, pid=UNIFYING, slot=1):
        """No re-link broadcast and no thumb wheel feature, as in #356."""
        return cls(
            "Wireless Mouse MX Master 2S",
            [0x0001, NAME, 0x0003, BATTERY, REPROG, DPI, SMART_SHIFT,
             HIRES_WHEEL],
            [(0x0050, 0x0001), (0x0051, 0x0001), (0x0052, 0x0131),
             (0x0053, 0x0131), (0x0056, 0x0131), (GESTURE, 0x0131),
             (MODE_SHIFT, 0x0131), (VIRTUAL_GESTURE, 0x03A0)],
            pid=pid, slot=slot)

    @classmethod
    def mx_vertical(cls, *, pid=0xB020, slot=DIRECT):
        return cls(
            "MX Vertical Advanced Ergonomic Mouse",
            [0x0001, NAME, 0x0003, RELINK, BATTERY, REPROG, DPI],
            [(0x0050, 0x0001), (0x0051, 0x0001), (0x0052, 0x0131),
             (0x0053, 0x0131), (0x0056, 0x0131), (DPI_SWITCH, 0x0571),
             (VIRTUAL_GESTURE, 0x03A0)],
            pid=pid, slot=slot)

    @classmethod
    def mx_anywhere_3(cls, *, pid=0xB025, slot=DIRECT):
        """One button on top, and only a virtual gesture control (#142)."""
        return cls(
            "MX Anywhere 3",
            [0x0001, NAME, 0x0003, RELINK, UNIFIED_BATTERY, REPROG, DPI,
             SMART_SHIFT, HIRES_WHEEL],
            [(0x0050, 0x0001), (0x0051, 0x0001), (0x0052, 0x0131),
             (0x0053, 0x0131), (0x0056, 0x0131), (MODE_SHIFT, 0x0131),
             (VIRTUAL_GESTURE, 0x03A0)],
            pid=pid, slot=slot)

    @classmethod
    def m720(cls, *, pid=UNIFYING, slot=1):
        """Its gesture button has a control id of its own (#156)."""
        return cls(
            "M720 Triathlon Multi-Device Mouse",
            [0x0001, NAME, 0x0003, BATTERY, REPROG, HIRES_WHEEL],
            [(0x0050, 0x0011), (0x0051, 0x0011), (0x0052, 0x0171),
             (0x0053, 0x0171), (0x0056, 0x0171), (0x005B, 0x0171),
             (0x005D, 0x0171), (M720_GESTURE, 0x0171),
             (VIRTUAL_GESTURE, 0x03A0)],
            pid=pid, slot=slot)

    @classmethod
    def lift(cls, *, pid=0xB031, slot=DIRECT):
        """#34, #217."""
        return cls(
            "LIFT VERTICAL ERGONOMIC MOUSE",
            [0x0001, NAME, 0x0003, RELINK, UNIFIED_BATTERY, REPROG, DPI],
            [(0x0050, 0x0011), (0x0051, 0x0011), (0x0052, 0x0531),
             (0x0053, 0x0531), (0x0056, 0x0531), (DPI_SWITCH, 0x0531),
             (VIRTUAL_GESTURE, 0x03A0)],
            pid=pid, slot=slot)

    @classmethod
    def ergo_m575(cls, *, name="ERGO M575 Trackball", pid=UNIFYING, slot=1):
        """#95, #197, #290, #306."""
        return cls(
            name,
            [0x0001, NAME, 0x0003, RELINK, UNIFIED_BATTERY, REPROG, DPI],
            [(0x0050, 0x0011), (0x0051, 0x0011), (0x0052, 0x0571),
             (0x0053, 0x0571), (0x0056, 0x0571), (VIRTUAL_GESTURE, 0x03A0)],
            pid=pid, slot=slot)

    @classmethod
    def mx_ergo(cls, *, pid=UNIFYING, slot=1):
        """No adjustable DPI, and a precision button (#22, #200)."""
        return cls(
            "MX Ergo Multi-Device Trackball",
            [0x0001, NAME, 0x0003, BATTERY, REPROG],
            [(0x0050, 0x0011), (0x0051, 0x0011), (0x0052, 0x0171),
             (0x0053, 0x0171), (0x0056, 0x0171), (PRECISION, 0x0171),
             (0x005B, 0x0171), (0x005D, 0x0171), (VIRTUAL_GESTURE, 0x03A0)],
            pid=pid, slot=slot)

    @classmethod
    def g502(cls, *, name="G502 HERO Gaming Mouse", pid=0xC08B, slot=DIRECT):
        """A gaming mouse without REPROG_V4 (#231)."""
        return cls(
            name, [0x0001, NAME, 0x0003, RELINK, UNIFIED_BATTERY, DPI,
                   HIRES_WHEEL, 0x8100, 0x8110], [], pid=pid, slot=slot)

    # ── what a person does to the mouse ───────────────────────────
    def _forget(self):
        self.dpi = self.default_dpi
        self.smart_shift = None
        self.wheel_mode = 0
        self.thumb_invert = 0
        self.reporting = {}                 # cid -> 0x01 diverted | 0x10 raw XY

    def sleep(self):
        """Radio off and RAM lost. The receiver keeps the handle open."""
        with self.lock:
            self.awake = False
            self._forget()

    def wake(self):
        """Back on the link, announcing it if the firmware can."""
        with self.lock:
            self.awake = True
            if RELINK in self.features:
                self._send(RELINK, 0, [0x01, 0x01, 0x01])
            battery = UNIFIED_BATTERY if UNIFIED_BATTERY in self.features else BATTERY
            self._send(battery, 0, [self.battery, 8, 0])

    def power_cycle(self):
        self.sleep()
        self.wake()

    def disconnect(self):
        """The interface goes away: Easy-Switch over Bluetooth, unplugging."""
        with self.lock:
            self.sleep()
            self.present = False
            for handle in self.handles:
                handle.fail()

    def reconnect(self):
        """Back as a new device path, the way the OS re-enumerates it."""
        with self.lock:
            self.path_number += 1
            self.present = self.awake = True

    def orphan_handles(self):
        """After an OS resume: open handles go quiet without an error."""
        with self.lock:
            for handle in self.handles:
                handle.orphaned = True

    def press(self, cid):
        with self.lock:
            if self.reporting.get(cid, 0) & 0x01:
                self._down.append(cid)
                self._send_buttons()
            else:
                self.native_presses.append(cid)

    def release(self, cid):
        with self.lock:
            if cid in self._down:
                self._down.remove(cid)
                self._send_buttons()

    def click(self, cid):
        self.press(cid)
        self.release(cid)

    def move(self, dx, dy):
        with self.lock:
            if any(self.reporting.get(c, 0) & 0x10 for c in self._down):
                self._send(REPROG, 1, [*(dx & 0xFFFF).to_bytes(2, "big"),
                                       *(dy & 0xFFFF).to_bytes(2, "big")])

    # ── firmware ──────────────────────────────────────────────────
    def _send_buttons(self):
        self._send(REPROG, 0, [b for c in self._down for b in (c >> 8, c & 0xFF)])

    def _send(self, feature, function, params, software_id=0):
        self._emit(self.slot, self.features[feature],
                   (function << 4) | software_id, params)

    def _emit(self, slot, index, address, params):
        report = bytes([0x11, slot, index, address, *params]).ljust(20, b"\0")
        for handle in self.handles:
            handle.deliver(report)

    def receive(self, report):
        _report_id, slot, index, address, *params = report
        with self.lock:
            if slot != self.slot:
                # A receiver rejects an empty slot; a direct device is silent.
                if self.slot != DIRECT:
                    self._emit(slot, 0x8F, index, [address, 0x09])
                return
            if not self.awake:
                return
            feature = next(
                (f for f, i in self.features.items() if i == index), None)
            function = address >> 4
            self.writes.append((feature, function, tuple(params)))
            answer = self._answer(feature, function, params)
            if answer is None:
                self._emit(slot, 0xFF, index, [address, 0x02])
            else:
                self._emit(slot, index, address, answer)

    def _answer(self, feature, function, p):
        if feature == ROOT:
            return [self.features.get((p[0] << 8) | p[1], 0), 0, 0]
        if feature == NAME:
            name = self.name.encode()
            return [len(name)] if function == 0 else list(name[p[0]:p[0] + 16])
        if feature == REPROG:
            return self._answer_reprog(function, p)
        if feature == DPI:
            if function == 3:
                self.dpi = (p[1] << 8) | p[2]
            return [0, self.dpi >> 8, self.dpi & 0xFF]
        if feature in (SMART_SHIFT, SMART_SHIFT_ENHANCED):
            write = 2 if feature == SMART_SHIFT_ENHANCED else 1
            if function == write:
                self.smart_shift = tuple(p[:3])
            return list(self.smart_shift or (1, 16, 50))
        if feature == HIRES_WHEEL:
            if function == 2:
                self.wheel_mode = p[0]
            return [15] if function == 0 else [self.wheel_mode]
        if feature == THUMB_WHEEL:
            if function == 2:
                self.thumb_invert = p[1]
            return [0, 18, 0, 120]
        if feature in (BATTERY, UNIFIED_BATTERY):
            return [self.battery, 8, 0]
        return []

    def _answer_reprog(self, function, p):
        if function == 0:
            return [len(self.controls)]
        if function == 1:
            cid, flags = self.controls[p[0]]
            return [cid >> 8, cid & 0xFF, 0, 0, flags & 0xFF, 0, 0, 0, flags >> 8]
        cid = (p[0] << 8) | p[1]
        flags = dict(self.controls).get(cid)
        if flags is None or (function == 3 and not flags & 0x20):
            return None
        if function == 3:
            state = self.reporting.get(cid, 0)
            for bit, valid in ((0x01, 0x02), (0x10, 0x20)):
                if p[2] & valid:
                    state = (state & ~bit) | (p[2] & bit)
            self.reporting[cid] = state
            return p[:5]
        return [p[0], p[1], self.reporting.get(cid, 0), p[0], p[1]]


class _Handle:
    """Stands in for ``hid.device()``."""

    def __init__(self, bus):
        self._bus = bus
        self._mouse = None
        self._reports = deque()
        self._ready = threading.Condition()
        self._failed = False
        self.orphaned = False

    def open_path(self, path):
        self._mouse = self._bus.find(path)
        if self._mouse is None:
            raise OSError("open failed")
        self._mouse.handles.append(self)

    def set_nonblocking(self, _enabled):
        pass

    def write(self, data):
        if self._failed:
            raise OSError("device gone")
        if not self.orphaned:
            self._mouse.receive(bytes(data))
        return len(data)

    def read(self, _size, timeout_ms=0):
        with self._ready:
            if not self._reports and not self._failed:
                self._ready.wait(timeout_ms / 1000 / SPEEDUP)
            if self._reports:
                return list(self._reports.popleft())
            if self._failed:
                raise OSError("read error")
            return []

    def close(self):
        if self._mouse and self in self._mouse.handles:
            self._mouse.handles.remove(self)

    def deliver(self, report):
        if self.orphaned:
            return
        with self._ready:
            self._reports.append(report)
            self._ready.notify()

    def fail(self):
        with self._ready:
            self._failed = True
            self._ready.notify()


class _Bus:
    """Stands in for the ``hid`` module."""

    def __init__(self, *mice):
        self._mice = mice

    @staticmethod
    def _path(mouse):
        return f"sim-{mouse.pid:04x}-{mouse.path_number}".encode()

    def find(self, path):
        for mouse in self._mice:
            if mouse.present and path == self._path(mouse):
                return mouse
        return None

    def enumerate(self, _vendor=0, _product=0):
        return [{
            "path": self._path(mouse), "vendor_id": LOGITECH, "product_id": mouse.pid,
            "usage_page": 0xFF00 if mouse.slot != DIRECT else 0xFF43,
            "usage": 2,
            "product_string": mouse.name if mouse.slot == DIRECT else "USB Receiver",
            "transport": "Bluetooth" if mouse.slot == DIRECT else None,
        } for mouse in self._mice if mouse.present]

    def device(self):
        return _Handle(self)


class _FastTime:
    """``time`` for the modules under test, SPEEDUP times faster."""

    def __init__(self):
        self._offset = _time.time() - _time.monotonic() * SPEEDUP

    def monotonic(self):
        return _time.monotonic() * SPEEDUP

    perf_counter = monotonic

    def time(self):
        return self.monotonic() + self._offset

    @staticmethod
    def sleep(seconds):
        _time.sleep(max(0.0, seconds) / SPEEDUP)

    def __getattr__(self, name):
        return getattr(_time, name)


class _FastEvent(threading.Event):
    def wait(self, timeout=None):
        return super().wait(None if timeout is None else timeout / SPEEDUP)


class _FastThreading:
    Event = _FastEvent

    def __getattr__(self, name):
        return getattr(threading, name)


class SimulatedHook(BaseMouseHook):
    """The shared hook logic, without an OS event tap underneath."""

    def start(self):
        self._running = True
        self._start_hid_listener()
        return True

    def stop(self):
        self._running = False
        self._stop_hid_listener()


class _NoAppDetector:
    def __init__(self, callback):
        self.callback = callback

    def start(self):
        pass

    def stop(self):
        pass


class MouserRig:
    """Mouser running against a simulated mouse. Use as a context manager."""

    def __init__(self, mouse, *, others=(), mappings=None, **settings):
        self.mouse = mouse
        self.others = others                # more mice on the same computer
        self.cfg = copy.deepcopy(DEFAULT_CONFIG)
        self.cfg["settings"].update(settings)
        self.cfg["profiles"]["default"]["mappings"].update(mappings or {})
        self.actions = []                   # what Mouser would have performed
        self.cache = None                   # contents of last_device.json
        self._patches = []

    def __enter__(self):
        import core.engine as engine_module
        fast = _FastTime()

        def save_cache(*, candidate, device):
            self.cache = {"candidate": candidate, "device": device}

        replacements = [
            (hid_gesture, "_hid", _Bus(self.mouse, *self.others)),
            (hid_gesture, "HIDAPI_OK", True),
            (hid_gesture, "_HID_API_STYLE", "hidapi"),
            (hid_gesture, "_BACKEND_PREFERENCE", "hidapi"),
            (hid_gesture, "_load_last_device_cache", lambda: self.cache),
            (hid_gesture, "_save_last_device_cache", save_cache),
            (hid_gesture, "time", fast),
            (hid_gesture, "threading", _FastThreading()),
            (engine_module, "time", fast),
            (engine_module, "MouseHook", SimulatedHook),
            (engine_module, "AppDetector", _NoAppDetector),
            (engine_module, "load_config", lambda: copy.deepcopy(self.cfg)),
            (engine_module, "save_config", lambda cfg: None),
            (engine_module, "execute_action", self.actions.append),
        ]
        for module, name, value in replacements:
            patcher = patch.object(module, name, value, create=True)
            patcher.start()
            self._patches.append(patcher)
        try:
            self.start_mouser()
        except BaseException:
            self._unpatch()
            raise
        return self

    def __exit__(self, *_exc):
        try:
            self.engine.stop()
        finally:
            self._unpatch()

    def _unpatch(self):
        while self._patches:
            self._patches.pop().stop()

    def start_mouser(self):
        from core.engine import Engine
        self.engine = Engine()
        self.engine.start()

    def restart_mouser(self):
        self.engine.stop()
        self.start_mouser()

    @property
    def listener(self):
        return self.engine.hook._hid_gesture

    @property
    def connected(self):
        return bool(self.engine.device_connected)

    def map_button(self, button, action):
        """Save a mapping the way the settings window does."""
        self.cfg["profiles"]["default"]["mappings"][button] = action
        self.engine.reload_mappings()

    def wait_for(self, condition, timeout=6.0):
        """True once ``condition()`` holds; ``timeout`` is in real seconds."""
        deadline = _time.monotonic() + timeout
        while _time.monotonic() < deadline:
            if condition():
                return True
            _time.sleep(0.005)
        return bool(condition())

    def settle(self):
        """Connected, and the settings replay that follows a connect is done."""
        engine = self.engine
        return self.wait_for(lambda: self.connected) and self.wait_for(
            lambda: engine._hid_replay_requested_this_launch
            and not engine._replay_inflight)


