"""
Keyboard and mouse action simulator.
Supports Windows (SendInput API) and macOS (Quartz CGEvent / NSEvent).
"""

import os
import sys
import threading
import time

from core import key_registry


# ==================================================================
# Custom shortcut helpers (shared across platforms)
# ==================================================================

def custom_action_label(action_id, platform_name=None):
    """Convert 'custom:ctrl+shift+a' → 'Ctrl + Shift + A'."""
    platform_name = platform_name or sys.platform
    if not action_id.startswith("custom:"):
        return action_id
    try:
        parts = key_registry.parse_shortcut_text(
            action_id[7:],
            allow_modifier_only=True,
        )
    except key_registry.ShortcutParseError:
        parts = [part for part in action_id[7:].split("+") if part]
    return " + ".join(
        _pretty_custom_key_name(p, platform_name=platform_name)
        for p in parts
    )


def valid_custom_key_names():
    """Return the sorted list of valid key names for custom shortcuts."""
    return key_registry.valid_key_names(sys.platform)


WINDOWS_FUNCTION_KEY_CODES = {
    f"f{n}": 0x6F + n
    for n in range(1, 25)
}

SCREENSHOT_ACTIONS = frozenset({
    "screenshot_region_clip",
    "screenshot_region_file",
    "screenshot_full_clip",
    "screenshot_full_file",
})

# Wheel scroll actions in Win32 WHEEL_DELTA units (120 = one notch).
# Positive vertical = scroll up, positive horizontal = scroll right
# (same direction convention as mouse_hook_types.hscroll_event_type).
SCROLL_ACTION_DELTAS = {
    "scroll_up": ("vertical", 120),
    "scroll_down": ("vertical", -120),
    "scroll_left": ("horizontal", -120),
    "scroll_right": ("horizontal", 120),
}


def is_scroll_action(action_id) -> bool:
    """Return True if the action simulates a mouse wheel scroll step."""
    return action_id in SCROLL_ACTION_DELTAS

_screenshot_action_handler = None


def is_screenshot_action(action_id):
    return action_id in SCREENSHOT_ACTIONS


def set_screenshot_action_handler(handler):
    """Register a callable that performs screenshot actions off the hook thread."""
    global _screenshot_action_handler
    _screenshot_action_handler = handler


def request_screenshot_action(action_id):
    if not is_screenshot_action(action_id):
        return False
    if _screenshot_action_handler is None:
        print(f"[KeySimulator] screenshot action unavailable: {action_id}")
        return False
    try:
        _screenshot_action_handler(action_id)
    except Exception as exc:
        print(f"[KeySimulator] screenshot action handler failed: {exc}")
        import traceback; traceback.print_exc()
    return True


def execute_screenshot_shortcut(action_id):
    """Run the platform shortcut for a screenshot action when one exists."""
    if not is_screenshot_action(action_id):
        return False
    action = globals().get("ACTIONS", {}).get(action_id)
    keys = action.get("keys") if action else None
    if not keys:
        return False
    sender = globals().get("send_key_combo")
    if sender is None:
        return False
    sender(keys)
    return True


def normalize_captured_shortcut_parts(modifier_names, key_name="", platform_name=None):
    """Normalize captured modifier/key names into stored shortcut syntax."""
    platform_name = platform_name or sys.platform
    try:
        return key_registry.normalize_shortcut_parts(
            modifier_names,
            key_name,
            platform_name=platform_name,
        )
    except key_registry.ShortcutParseError:
        return ""


_CUSTOM_KEY_NAME_ALIASES = {
    **key_registry.MODIFIER_ALIASES,
    **key_registry.KEY_ALIASES,
}


def _build_custom_key_name_map(base_map):
    """Add common aliases to a per-platform key-name map."""
    return key_registry.build_key_name_to_code_map(base_map, sys.platform)


def _pretty_custom_key_name(name, platform_name=None):
    try:
        return key_registry.pretty_key_name(
            name,
            platform_name=platform_name or sys.platform,
        )
    except key_registry.ShortcutParseError:
        return name.strip().capitalize()


def _parse_custom_combo(action_id, key_name_to_code):
    """Parse 'custom:ctrl+a' → list of platform key codes using given mapping."""
    if not action_id.startswith("custom:"):
        return None
    try:
        parts = key_registry.parse_shortcut_text(
            action_id[7:],
            allow_modifier_only=True,
        )
    except key_registry.ShortcutParseError as exc:
        print(f"[KeySimulator] {exc}")
        return None
    codes = []
    for name in parts:
        code = key_name_to_code.get(name)
        if code is None:
            print(f"[KeySimulator] Unknown key name: {name}")
            return None
        codes.append(code)
    return codes


def is_modifier_hold(action_id):
    """True for a shortcut of modifiers alone, such as 'custom:ctrl+shift'.

    Pressing one and letting go at once does nothing useful, so it stays down
    for as long as the button does.
    """
    if not isinstance(action_id, str) or not action_id.startswith("custom:"):
        return False
    try:
        parts = key_registry.parse_shortcut_text(
            action_id[7:], allow_modifier_only=True)
    except key_registry.ShortcutParseError:
        return False
    return bool(parts) and all(part in key_registry.MODIFIER_ORDER for part in parts)


def hold_modifiers(action_id, down):
    """Press or release the modifiers of an is_modifier_hold() action."""
    keys = _parse_custom_combo(action_id, _KEY_NAME_TO_CODE)
    if keys:
        send_key_state(keys if down else keys[::-1], down)


# ==================================================================
# Windows implementation
# ==================================================================

if sys.platform == "win32":
    import ctypes
    import ctypes.wintypes as wintypes
    from ctypes import Structure, Union, c_ulong, c_ushort, c_long, sizeof

    INPUT_MOUSE = 0
    INPUT_KEYBOARD = 1

    KEYEVENTF_EXTENDEDKEY = 0x0001
    KEYEVENTF_KEYUP = 0x0002
    KEYEVENTF_SCANCODE = 0x0008

    # Virtual key codes
    VK_MENU = 0x12
    VK_TAB = 0x09
    VK_LMENU = 0xA4
    VK_SHIFT = 0x10
    VK_CONTROL = 0x11
    VK_LWIN = 0x5B
    VK_ESCAPE = 0x1B
    VK_RETURN = 0x0D
    VK_SPACE = 0x20
    VK_LEFT = 0x25
    VK_UP = 0x26
    VK_RIGHT = 0x27
    VK_DOWN = 0x28
    VK_INSERT = 0x2D
    VK_DELETE = 0x2E
    VK_BACK = 0x08

    VK_BROWSER_BACK = 0xA6
    VK_BROWSER_FORWARD = 0xA7
    VK_BROWSER_REFRESH = 0xA8
    VK_BROWSER_STOP = 0xA9
    VK_BROWSER_HOME = 0xAC

    VK_VOLUME_MUTE = 0xAD
    VK_VOLUME_DOWN = 0xAE
    VK_VOLUME_UP = 0xAF
    VK_MEDIA_NEXT_TRACK = 0xB0
    VK_MEDIA_PREV_TRACK = 0xB1
    VK_MEDIA_STOP = 0xB2
    VK_MEDIA_PLAY_PAUSE = 0xB3

    VK_PRIOR = 0x21   # Page Up
    VK_NEXT  = 0x22   # Page Down
    VK_END   = 0x23   # End
    VK_HOME  = 0x24   # Home

    VK_F1 = 0x70
    VK_F2 = 0x71
    VK_F3 = 0x72
    VK_F4 = 0x73
    VK_F5 = 0x74
    VK_F6 = 0x75
    VK_F7 = 0x76
    VK_F8 = 0x77
    VK_F9 = 0x78
    VK_F10 = 0x79
    VK_F11 = 0x7A
    VK_F12 = 0x7B

    VK_C = 0x43
    VK_V = 0x56
    VK_X = 0x58
    VK_Z = 0x5A
    VK_A = 0x41
    VK_S = 0x53
    VK_W = 0x57
    VK_T = 0x54
    VK_N = 0x4E
    VK_F = 0x46
    VK_D = 0x44
    VK_H = 0x48
    VK_R = 0x52
    VK_Y = 0x59

    VK_OEM_PLUS = 0xBB    # '=/+' main-row key (Ctrl+= zooms in)
    VK_OEM_MINUS = 0xBD   # '-/_' main-row key (Ctrl+- zooms out)
    VK_OEM_PERIOD = 0xBE  # '.' main-row key (Win+. opens the emoji panel)

    class KEYBDINPUT(Structure):
        _fields_ = [
            ("wVk", c_ushort),
            ("wScan", c_ushort),
            ("dwFlags", c_ulong),
            ("time", c_ulong),
            ("dwExtraInfo", ctypes.POINTER(c_ulong)),
        ]

    class MOUSEINPUT(Structure):
        _fields_ = [
            ("dx", c_long),
            ("dy", c_long),
            ("mouseData", c_ulong),
            ("dwFlags", c_ulong),
            ("time", c_ulong),
            ("dwExtraInfo", ctypes.POINTER(c_ulong)),
        ]

    class HARDWAREINPUT(Structure):
        _fields_ = [
            ("uMsg", c_ulong),
            ("wParamL", c_ushort),
            ("wParamH", c_ushort),
        ]

    class _INPUTunion(Union):
        _fields_ = [
            ("mi", MOUSEINPUT),
            ("ki", KEYBDINPUT),
            ("hi", HARDWAREINPUT),
        ]

    class INPUT(Structure):
        _fields_ = [
            ("type", c_ulong),
            ("union", _INPUTunion),
        ]

    SendInput = ctypes.windll.user32.SendInput
    SendInput.argtypes = [c_ulong, ctypes.POINTER(INPUT), ctypes.c_int]
    SendInput.restype = c_ulong

    MOUSEEVENTF_LEFTDOWN   = 0x0002
    MOUSEEVENTF_LEFTUP     = 0x0004
    MOUSEEVENTF_RIGHTDOWN  = 0x0008
    MOUSEEVENTF_RIGHTUP    = 0x0010
    MOUSEEVENTF_MIDDLEDOWN = 0x0020
    MOUSEEVENTF_MIDDLEUP   = 0x0040
    MOUSEEVENTF_XDOWN      = 0x0080
    MOUSEEVENTF_XUP        = 0x0100
    MOUSEEVENTF_WHEEL  = 0x0800
    MOUSEEVENTF_HWHEEL = 0x01000

    XBUTTON1 = 0x0001
    XBUTTON2 = 0x0002

    # Mapping from mouse-button action IDs to (down_flag, up_flag, mouseData)
    _MOUSE_BUTTON_MAP = {
        "mouse_left_click":    (MOUSEEVENTF_LEFTDOWN,   MOUSEEVENTF_LEFTUP,   0),
        "mouse_right_click":   (MOUSEEVENTF_RIGHTDOWN,  MOUSEEVENTF_RIGHTUP,  0),
        "mouse_middle_click":  (MOUSEEVENTF_MIDDLEDOWN, MOUSEEVENTF_MIDDLEUP, 0),
        "mouse_back_click":    (MOUSEEVENTF_XDOWN,      MOUSEEVENTF_XUP,      XBUTTON1),
        "mouse_forward_click": (MOUSEEVENTF_XDOWN,      MOUSEEVENTF_XUP,      XBUTTON2),
    }

    def _make_mouse_input(flags, mouse_data=0):
        inp = INPUT()
        inp.type = INPUT_MOUSE
        inp.union.mi.dwFlags = flags
        inp.union.mi.mouseData = mouse_data
        return inp

    def inject_mouse_down(action_id):
        """Inject a mouse button press for the given mouse-button action."""
        try:
            entry = _MOUSE_BUTTON_MAP.get(action_id)
            if not entry:
                print(f"[KeySimulator] inject_mouse_down: unknown action '{action_id}'")
                return
            down_flag, _, mouse_data = entry
            print(f"[KeySimulator] inject_mouse_down({action_id}) flags=0x{down_flag:04X} mouseData=0x{mouse_data:04X}")
            inp = _make_mouse_input(down_flag, mouse_data)
            arr = (INPUT * 1)(inp)
            result = SendInput(1, arr, sizeof(INPUT))
            if result == 0:
                err = ctypes.get_last_error() if hasattr(ctypes, 'get_last_error') else 'N/A'
                print(f"[KeySimulator] inject_mouse_down: SendInput returned 0! error={err}")
        except Exception as exc:
            print(f"[KeySimulator] inject_mouse_down EXCEPTION: {exc}")
            import traceback; traceback.print_exc()

    def inject_mouse_up(action_id):
        """Inject a mouse button release for the given mouse-button action."""
        try:
            entry = _MOUSE_BUTTON_MAP.get(action_id)
            if not entry:
                print(f"[KeySimulator] inject_mouse_up: unknown action '{action_id}'")
                return
            _, up_flag, mouse_data = entry
            print(f"[KeySimulator] inject_mouse_up({action_id}) flags=0x{up_flag:04X} mouseData=0x{mouse_data:04X}")
            inp = _make_mouse_input(up_flag, mouse_data)
            arr = (INPUT * 1)(inp)
            result = SendInput(1, arr, sizeof(INPUT))
            if result == 0:
                err = ctypes.get_last_error() if hasattr(ctypes, 'get_last_error') else 'N/A'
                print(f"[KeySimulator] inject_mouse_up: SendInput returned 0! error={err}")
        except Exception as exc:
            print(f"[KeySimulator] inject_mouse_up EXCEPTION: {exc}")
            import traceback; traceback.print_exc()

    def is_mouse_button_action(action_id):
        """Return True if the action simulates a mouse button."""
        return action_id in _MOUSE_BUTTON_MAP

    def inject_scroll(flags, delta):
        inp = INPUT()
        inp.type = INPUT_MOUSE
        inp.union.mi.mouseData = delta & 0xFFFFFFFF
        inp.union.mi.dwFlags = flags
        arr = (INPUT * 1)(inp)
        SendInput(1, arr, sizeof(INPUT))

    # VKs that require the KEYEVENTF_EXTENDEDKEY flag in SendInput
    _EXTENDED_VKS = frozenset({
        VK_BROWSER_BACK, VK_BROWSER_FORWARD, VK_BROWSER_REFRESH,
        VK_BROWSER_STOP, VK_BROWSER_HOME,
        VK_VOLUME_MUTE, VK_VOLUME_DOWN, VK_VOLUME_UP,
        VK_MEDIA_NEXT_TRACK, VK_MEDIA_PREV_TRACK,
        VK_MEDIA_STOP, VK_MEDIA_PLAY_PAUSE,
        VK_LEFT, VK_RIGHT, VK_UP, VK_DOWN,
        VK_DELETE, VK_RETURN, VK_TAB,
        VK_PRIOR, VK_NEXT, VK_HOME, VK_END, VK_INSERT,  # navigation cluster
    })

    def _is_extended(vk):
        return vk in _EXTENDED_VKS

    _MapVirtualKeyW = None

    def _vk_to_scan(vk):
        global _MapVirtualKeyW
        if _MapVirtualKeyW is None:
            _MapVirtualKeyW = ctypes.windll.user32.MapVirtualKeyW
            _MapVirtualKeyW.argtypes = [c_ulong, c_ulong]
            _MapVirtualKeyW.restype = c_ulong
        return _MapVirtualKeyW(vk, 0)

    def _make_key_input(vk, flags=0):
        inp = INPUT()
        inp.type = INPUT_KEYBOARD
        inp.union.ki.wVk = vk
        inp.union.ki.wScan = _vk_to_scan(vk)
        inp.union.ki.dwFlags = flags
        inp.union.ki.dwExtraInfo = ctypes.pointer(c_ulong(0))
        return inp

    def send_key_combo(keys, hold_ms=50):
        inputs = []
        for vk in keys:
            flags = KEYEVENTF_EXTENDEDKEY if _is_extended(vk) else 0
            inputs.append(_make_key_input(vk, flags))
        for vk in reversed(keys):
            flags = KEYEVENTF_KEYUP | (KEYEVENTF_EXTENDEDKEY if _is_extended(vk) else 0)
            inputs.append(_make_key_input(vk, flags))
        arr = (INPUT * len(inputs))(*inputs)
        SendInput(len(inputs), arr, sizeof(INPUT))

    def send_key_state(keys, down):
        for vk in keys:
            flags = KEYEVENTF_EXTENDEDKEY if _is_extended(vk) else 0
            if not down:
                flags |= KEYEVENTF_KEYUP
            SendInput(1, (INPUT * 1)(_make_key_input(vk, flags)), sizeof(INPUT))

    def send_key_press(vk):
        send_key_combo([vk])

    def _send_phased_alt_arrow(arrow_vk, hold_ms=50):
        # Some Chromium-based browsers silently drop batched VK-only SendInput chords;
        # phased modifier-down → key-tap → modifier-up with pauses is accepted reliably.
        pause = max(hold_ms, 1) / 1000.0
        ext = KEYEVENTF_EXTENDEDKEY
        alt_down = _make_key_input(VK_LMENU, 0)
        alt_up   = _make_key_input(VK_LMENU, KEYEVENTF_KEYUP)
        arr_down = _make_key_input(arrow_vk, ext)
        arr_up   = _make_key_input(arrow_vk, ext | KEYEVENTF_KEYUP)

        def _send(*events):
            arr = (INPUT * len(events))(*events)
            SendInput(len(events), arr, sizeof(INPUT))

        _send(alt_down)
        time.sleep(pause)
        _send(arr_down, arr_up)
        time.sleep(pause)
        _send(alt_up)

    _BROWSER_NAV_ARROW = {
        "browser_back":    VK_LEFT,
        "browser_forward": VK_RIGHT,
    }

    ACTIONS = {
        "alt_tab": {
            "label": "Alt + Tab (Switch Windows)",
            "keys": [VK_MENU, VK_TAB],
            "category": "Navigation",
        },
        "alt_shift_tab": {
            "label": "Alt + Shift + Tab (Switch Windows Reverse)",
            "keys": [VK_MENU, VK_SHIFT, VK_TAB],
            "category": "Navigation",
        },
        "browser_back": {
            "label": "Browser Back",
            "keys": [VK_MENU, VK_LEFT],
            "category": "Browser",
        },
        "browser_forward": {
            "label": "Browser Forward",
            "keys": [VK_MENU, VK_RIGHT],
            "category": "Browser",
        },
        "copy": {
            "label": "Copy (Ctrl+C)",
            "keys": [VK_CONTROL, VK_C],
            "category": "Editing",
        },
        "paste": {
            "label": "Paste (Ctrl+V)",
            "keys": [VK_CONTROL, VK_V],
            "category": "Editing",
        },
        "cut": {
            "label": "Cut (Ctrl+X)",
            "keys": [VK_CONTROL, VK_X],
            "category": "Editing",
        },
        "undo": {
            "label": "Undo (Ctrl+Z)",
            "keys": [VK_CONTROL, VK_Z],
            "category": "Editing",
        },
        "select_all": {
            "label": "Select All (Ctrl+A)",
            "keys": [VK_CONTROL, VK_A],
            "category": "Editing",
        },
        "save": {
            "label": "Save (Ctrl+S)",
            "keys": [VK_CONTROL, VK_S],
            "category": "Editing",
        },
        "next_tab": {
            "label": "Next Tab (Ctrl+Tab)",
            "keys": [VK_CONTROL, VK_TAB],
            "category": "Browser",
        },
        "prev_tab": {
            "label": "Previous Tab (Ctrl+Shift+Tab)",
            "keys": [VK_CONTROL, VK_SHIFT, VK_TAB],
            "category": "Browser",
        },
        "close_tab": {
            "label": "Close Tab (Ctrl+W)",
            "keys": [VK_CONTROL, VK_W],
            "category": "Browser",
        },
        "new_tab": {
            "label": "New Tab (Ctrl+T)",
            "keys": [VK_CONTROL, VK_T],
            "category": "Browser",
        },
        "find": {
            "label": "Find (Ctrl+F)",
            "keys": [VK_CONTROL, VK_F],
            "category": "Editing",
        },
        "redo": {
            "label": "Redo (Ctrl+Y)",
            "keys": [VK_CONTROL, VK_Y],
            "category": "Editing",
        },
        "emoji_picker": {
            "label": "Emoji Picker (Win+.)",
            "keys": [VK_LWIN, VK_OEM_PERIOD],
            "category": "Editing",
        },
        "clipboard_history": {
            "label": "Clipboard History (Win+V)",
            "keys": [VK_LWIN, VK_V],
            "category": "Editing",
        },
        "voice_typing": {
            "label": "Voice Typing (Win+H)",
            "keys": [VK_LWIN, VK_H],
            "category": "Editing",
        },
        "reopen_tab": {
            "label": "Reopen Closed Tab (Ctrl+Shift+T)",
            "keys": [VK_CONTROL, VK_SHIFT, VK_T],
            "category": "Browser",
        },
        "reload_page": {
            "label": "Reload Page (Ctrl+R)",
            "keys": [VK_CONTROL, VK_R],
            "category": "Browser",
        },
        "system_search": {
            "label": "Search (Win+S)",
            "keys": [VK_LWIN, VK_S],
            "category": "Navigation",
        },
        "lock_screen": {
            "label": "Lock Screen",
            "keys": [],
            "category": "Navigation",
        },
        "win_d": {
            "label": "Show Desktop (Win+D)",
            "keys": [VK_LWIN, VK_D],
            "category": "Navigation",
        },
        "task_view": {
            "label": "Task View (Win+Tab)",
            "keys": [VK_LWIN, VK_TAB],
            "category": "Navigation",
        },
        "space_left": {
            "label": "Previous Desktop",
            "keys": [VK_CONTROL, VK_LWIN, VK_LEFT],
            "category": "Navigation",
        },
        "space_right": {
            "label": "Next Desktop",
            "keys": [VK_CONTROL, VK_LWIN, VK_RIGHT],
            "category": "Navigation",
        },
        "volume_up": {
            "label": "Volume Up",
            "keys": [VK_VOLUME_UP],
            "category": "Media",
        },
        "volume_down": {
            "label": "Volume Down",
            "keys": [VK_VOLUME_DOWN],
            "category": "Media",
        },
        "volume_mute": {
            "label": "Volume Mute",
            "keys": [VK_VOLUME_MUTE],
            "category": "Media",
        },
        "play_pause": {
            "label": "Play / Pause",
            "keys": [VK_MEDIA_PLAY_PAUSE],
            "category": "Media",
        },
        "next_track": {
            "label": "Next Track",
            "keys": [VK_MEDIA_NEXT_TRACK],
            "category": "Media",
        },
        "prev_track": {
            "label": "Previous Track",
            "keys": [VK_MEDIA_PREV_TRACK],
            "category": "Media",
        },
        "page_up": {
            "label": "Page Up",
            "keys": [VK_PRIOR],
            "category": "Navigation",
        },
        "page_down": {
            "label": "Page Down",
            "keys": [VK_NEXT],
            "category": "Navigation",
        },
        "home": {
            "label": "Home",
            "keys": [VK_HOME],
            "category": "Navigation",
        },
        "end": {
            "label": "End",
            "keys": [VK_END],
            "category": "Navigation",
        },
        "zoom_in": {
            "label": "Zoom In",
            "keys": [VK_CONTROL, VK_OEM_PLUS],
            "category": "Navigation",
        },
        "zoom_out": {
            "label": "Zoom Out",
            "keys": [VK_CONTROL, VK_OEM_MINUS],
            "category": "Navigation",
        },
        "scroll_up": {
            "label": "Scroll Up",
            "keys": [],               # handled by inject_scroll, not key combo
            "category": "Scroll",
        },
        "scroll_down": {
            "label": "Scroll Down",
            "keys": [],               # handled by inject_scroll, not key combo
            "category": "Scroll",
        },
        "scroll_left": {
            "label": "Scroll Left",
            "keys": [],               # handled by inject_scroll, not key combo
            "category": "Scroll",
        },
        "scroll_right": {
            "label": "Scroll Right",
            "keys": [],               # handled by inject_scroll, not key combo
            "category": "Scroll",
        },
        "switch_scroll_mode": {
            "label": "Switch Scroll Mode (Ratchet / Free Spin)",
            "keys": [],               # handled by Engine, not key_simulator
            "category": "Scroll",
        },
        "toggle_smart_shift": {
            "label": "Toggle SmartShift",
            "keys": [],               # handled by Engine, not key_simulator
            "category": "Scroll",
        },
        "cycle_dpi": {
            "label": "Cycle DPI Presets",
            "keys": [],               # handled by Engine, not key_simulator
            "category": "Scroll",
        },
        "activate_actions_ring": {
            "label": "Actions Ring",
            "keys": [],               # handled by Engine, not key_simulator
            "category": "Other",
        },
        "mouse_left_click": {
            "label": "Left Click",
            "keys": [],
            "category": "Mouse",
        },
        "mouse_right_click": {
            "label": "Right Click",
            "keys": [],
            "category": "Mouse",
        },
        "mouse_middle_click": {
            "label": "Middle Click",
            "keys": [],
            "category": "Mouse",
        },
        "mouse_back_click": {
            "label": "Back (Mouse Button 4)",
            "keys": [],
            "category": "Mouse",
        },
        "mouse_forward_click": {
            "label": "Forward (Mouse Button 5)",
            "keys": [],
            "category": "Mouse",
        },
        "screenshot_region_clip": {
            "label": "Screenshot Region → Clipboard",
            "keys": [],
            "category": "Screenshot",
        },
        "screenshot_region_file": {
            "label": "Screenshot Region → File",
            "keys": [],
            "category": "Screenshot",
        },
        "screenshot_full_clip": {
            "label": "Screenshot Full Screen → Clipboard",
            "keys": [],
            "category": "Screenshot",
        },
        "screenshot_full_file": {
            "label": "Screenshot Full Screen → File",
            "keys": [],
            "category": "Screenshot",
        },
        "none": {
            "label": "Do Nothing (Pass-through)",
            "keys": [],
            "category": "Other",
        },
    }

    _KEY_NAME_TO_CODE = _build_custom_key_name_map({
        "ctrl": VK_CONTROL, "shift": VK_SHIFT, "alt": VK_MENU,
        "super": VK_LWIN, "tab": VK_TAB, "space": VK_SPACE,
        "enter": VK_RETURN, "esc": VK_ESCAPE, "backspace": VK_BACK,
        "delete": VK_DELETE, "left": VK_LEFT, "right": VK_RIGHT,
        "up": VK_UP, "down": VK_DOWN,
        "pageup": VK_PRIOR, "pagedown": VK_NEXT, "home": VK_HOME, "end": VK_END,
        "0": 0x30, "1": 0x31, "2": 0x32, "3": 0x33, "4": 0x34,
        "5": 0x35, "6": 0x36, "7": 0x37, "8": 0x38, "9": 0x39,
        "a": 0x41, "b": 0x42, "c": 0x43, "d": 0x44, "e": 0x45,
        "f": 0x46, "g": 0x47, "h": 0x48, "i": 0x49, "j": 0x4A,
        "k": 0x4B, "l": 0x4C, "m": 0x4D, "n": 0x4E, "o": 0x4F,
        "p": 0x50, "q": 0x51, "r": 0x52, "s": 0x53, "t": 0x54,
        "u": 0x55, "v": 0x56, "w": 0x57, "x": 0x58, "y": 0x59,
        "z": 0x5A,
        **WINDOWS_FUNCTION_KEY_CODES,
        "volumeup": VK_VOLUME_UP, "volumedown": VK_VOLUME_DOWN,
        "mute": VK_VOLUME_MUTE, "playpause": VK_MEDIA_PLAY_PAUSE,
        "nexttrack": VK_MEDIA_NEXT_TRACK, "prevtrack": VK_MEDIA_PREV_TRACK,
    })

    def execute_action(action_id):
        try:
            print(f"[KeySimulator] execute_action({action_id})")
            if action_id.startswith("custom:"):
                keys = _parse_custom_combo(action_id, _KEY_NAME_TO_CODE)
                if keys:
                    send_key_combo(keys)
                return
            if is_mouse_button_action(action_id):
                print(f"[KeySimulator] execute_action: mouse click for {action_id}")
                inject_mouse_down(action_id)
                inject_mouse_up(action_id)
                return
            if is_scroll_action(action_id):
                axis, delta = SCROLL_ACTION_DELTAS[action_id]
                flags = MOUSEEVENTF_WHEEL if axis == "vertical" else MOUSEEVENTF_HWHEEL
                inject_scroll(flags, delta)
                return
            if request_screenshot_action(action_id):
                return
            if action_id == "lock_screen":
                # Windows ignores Win+L when an app sends it.
                ctypes.windll.user32.LockWorkStation()
                return
            action = ACTIONS.get(action_id)
            if not action or not action["keys"]:
                print(f"[KeySimulator] execute_action: no keys for '{action_id}'")
                return
            arrow_vk = _BROWSER_NAV_ARROW.get(action_id)
            if arrow_vk is not None:
                _send_phased_alt_arrow(arrow_vk)
            else:
                send_key_combo(action["keys"])
        except Exception as exc:
            print(f"[KeySimulator] execute_action EXCEPTION: {exc}")
            import traceback; traceback.print_exc()


# ==================================================================
# macOS implementation
# ==================================================================

elif sys.platform == "darwin":
    _INJECTED_EVENT_MARKER = 0x4D4F5554
    import ctypes
    import functools

    try:
        import Quartz
        _QUARTZ_OK = True
    except ImportError:
        _QUARTZ_OK = False

    try:
        import AppKit as _AppKit
        _APPKIT_OK = True
    except ImportError:
        _AppKit = None
        _APPKIT_OK = False

    try:
        import objc as _objc
    except ImportError:
        _objc = None

    def _autoreleased(fn):
        """Run ``fn`` inside an NSAutoreleasePool.

        Key/mouse injection creates Quartz CGEvent and AppKit NSEvent objects.
        These executors are called from several threads that have no pool of
        their own -- the mouse-hook dispatch worker, the HID gesture thread,
        the Actions Ring, and the safety-release timers. Without a pool the
        autoreleased Foundation temporaries those calls produce never drain
        and accumulate for the process lifetime (issue #233: memory grows with
        every click). Wrapping each entry point guarantees a pool regardless of
        which thread invokes it.
        """
        if _objc is None:
            return fn

        @functools.wraps(fn)
        def wrapper(*args, **kwargs):
            with _objc.autorelease_pool():
                return fn(*args, **kwargs)

        return wrapper

    # CGKeyCode values used on macOS
    kVK_Command = 0x37
    kVK_Shift = 0x38
    kVK_Option = 0x3A
    kVK_Control = 0x3B
    kVK_Tab = 0x30
    kVK_Space = 0x31
    kVK_Return = 0x24
    kVK_Delete = 0x33       # Backspace
    kVK_ForwardDelete = 0x75
    kVK_Escape = 0x35
    kVK_LeftArrow = 0x7B
    kVK_RightArrow = 0x7C
    kVK_DownArrow = 0x7D
    kVK_UpArrow = 0x7E
    kVK_Home = 0x73
    kVK_End = 0x77
    kVK_PageUp = 0x74
    kVK_PageDown = 0x79

    kVK_ANSI_A = 0x00
    kVK_ANSI_S = 0x01
    kVK_ANSI_D = 0x02
    kVK_ANSI_F = 0x03
    kVK_ANSI_1 = 0x12
    kVK_ANSI_2 = 0x13
    kVK_ANSI_3 = 0x14
    kVK_ANSI_4 = 0x15
    kVK_ANSI_6 = 0x16
    kVK_ANSI_5 = 0x17
    kVK_ANSI_9 = 0x19
    kVK_ANSI_7 = 0x1A
    kVK_ANSI_0 = 0x1D
    kVK_ANSI_8 = 0x1C
    kVK_ANSI_N = 0x2D
    kVK_ANSI_T = 0x11
    kVK_ANSI_W = 0x0D
    kVK_ANSI_X = 0x07
    kVK_ANSI_C = 0x08
    kVK_ANSI_V = 0x09
    kVK_ANSI_Z = 0x06
    kVK_ANSI_Equal = 0x18
    kVK_ANSI_Minus = 0x1B

    kVK_F1  = 0x7A
    kVK_F2  = 0x78
    kVK_F3  = 0x63
    kVK_F4  = 0x76
    kVK_F5  = 0x60
    kVK_F6  = 0x61
    kVK_F7  = 0x62
    kVK_F8  = 0x64
    kVK_F9  = 0x65
    kVK_F10 = 0x6D
    kVK_F11 = 0x67
    kVK_F12 = 0x6F

    # Not used by inject_scroll on macOS — stubs for import compatibility
    MOUSEEVENTF_WHEEL  = 0x0800
    MOUSEEVENTF_HWHEEL = 0x01000

    @_autoreleased
    def inject_scroll(flags, delta):
        """Inject a scroll event on macOS using CGEvent (delta in Win32 wheel units)."""
        if not _QUARTZ_OK:
            return
        detents = delta / 120.0
        lines = int(round(detents * 3))
        if lines == 0 and delta != 0:
            lines = 1 if delta > 0 else -1
        if flags == MOUSEEVENTF_WHEEL:
            event = Quartz.CGEventCreateScrollWheelEvent(
                None, Quartz.kCGScrollEventUnitLine, 1, lines
            )
        else:
            event = Quartz.CGEventCreateScrollWheelEvent(
                None, Quartz.kCGScrollEventUnitLine, 2, 0, lines
            )
        if event:
            try:
                # Mark synthetic scroll events so the CGEventTap can ignore them
                Quartz.CGEventSetIntegerValueField(
                    event, Quartz.kCGEventSourceUserData, _INJECTED_EVENT_MARKER
                )
            except Exception:
                pass
            Quartz.CGEventPost(Quartz.kCGHIDEventTap, event)

    # Mouse button simulation
    # CGEvent mouse button constants
    _MAC_MOUSE_ACTIONS = frozenset({
        "mouse_left_click",
        "mouse_right_click",
        "mouse_middle_click",
        "mouse_back_click",
        "mouse_forward_click",
    })

    _MAC_MOUSE_MAP = {
        "mouse_left_click": {
            "down_type": Quartz.kCGEventLeftMouseDown if _QUARTZ_OK else 1,
            "up_type":   Quartz.kCGEventLeftMouseUp   if _QUARTZ_OK else 2,
            "button": 0,
        },
        "mouse_right_click": {
            "down_type": Quartz.kCGEventRightMouseDown if _QUARTZ_OK else 3,
            "up_type":   Quartz.kCGEventRightMouseUp   if _QUARTZ_OK else 4,
            "button": 1,
        },
        "mouse_middle_click": {
            "down_type": Quartz.kCGEventOtherMouseDown if _QUARTZ_OK else 25,
            "up_type":   Quartz.kCGEventOtherMouseUp   if _QUARTZ_OK else 26,
            "button": 2,
        },
        "mouse_back_click": {
            "down_type": Quartz.kCGEventOtherMouseDown if _QUARTZ_OK else 25,
            "up_type":   Quartz.kCGEventOtherMouseUp   if _QUARTZ_OK else 26,
            "button": 3,
        },
        "mouse_forward_click": {
            "down_type": Quartz.kCGEventOtherMouseDown if _QUARTZ_OK else 25,
            "up_type":   Quartz.kCGEventOtherMouseUp   if _QUARTZ_OK else 26,
            "button": 4,
        },
    } if _QUARTZ_OK else {}

    def _inject_mac_mouse(action_id, is_down):
        entry = _MAC_MOUSE_MAP.get(action_id)
        if not entry or not _QUARTZ_OK:
            return
        evt_type = entry["down_type"] if is_down else entry["up_type"]
        loc = Quartz.CGEventGetLocation(Quartz.CGEventCreate(None))
        ev = Quartz.CGEventCreateMouseEvent(None, evt_type, loc, entry["button"])
        if ev:
            try:
                # Mark synthetic mouse events so the CGEventTap can ignore them
                Quartz.CGEventSetIntegerValueField(
                    ev, Quartz.kCGEventSourceUserData, _INJECTED_EVENT_MARKER
                )
            except Exception:
                pass
            Quartz.CGEventPost(Quartz.kCGHIDEventTap, ev)

    @_autoreleased
    def inject_mouse_down(action_id):
        _inject_mac_mouse(action_id, True)

    @_autoreleased
    def inject_mouse_up(action_id):
        _inject_mac_mouse(action_id, False)

    def is_mouse_button_action(action_id):
        return action_id in _MAC_MOUSE_ACTIONS

    # Modifier flag bits for CGEvent
    _MOD_FLAGS = {
        kVK_Command: Quartz.kCGEventFlagMaskCommand if _QUARTZ_OK else 0,
        kVK_Shift: Quartz.kCGEventFlagMaskShift if _QUARTZ_OK else 0,
        kVK_Option: Quartz.kCGEventFlagMaskAlternate if _QUARTZ_OK else 0,
        kVK_Control: Quartz.kCGEventFlagMaskControl if _QUARTZ_OK else 0,
    }

    def _post_key_releases(keys):
        """Release keys in order. An event starts out with the modifiers that
        are down right now, which can still include one released a moment ago
        and would press it again, so take those out."""
        released = 0
        for k in keys:
            ev = Quartz.CGEventCreateKeyboardEvent(None, k, False)
            released |= _MOD_FLAGS.get(k, 0)
            if released:
                Quartz.CGEventSetFlags(ev, Quartz.CGEventGetFlags(ev) & ~released)
            Quartz.CGEventPost(Quartz.kCGHIDEventTap, ev)

    @_autoreleased
    def send_key_combo(keys, hold_ms=50):
        """Press and release a combination of CGKeyCodes."""
        if not _QUARTZ_OK:
            return
        # Compute modifier flags
        flags = 0
        for k in keys:
            flags |= _MOD_FLAGS.get(k, 0)

        # Press all
        for k in keys:
            ev = Quartz.CGEventCreateKeyboardEvent(None, k, True)
            if flags:
                Quartz.CGEventSetFlags(ev, flags)
            Quartz.CGEventPost(Quartz.kCGHIDEventTap, ev)

        if hold_ms:
            time.sleep(hold_ms / 1000.0)

        # Release in reverse
        _post_key_releases(reversed(keys))

    @_autoreleased
    def send_key_state(keys, down):
        if not _QUARTZ_OK:
            return
        if not down:
            _post_key_releases(keys)
            return
        flags = 0
        for k in keys:
            ev = Quartz.CGEventCreateKeyboardEvent(None, k, True)
            flags |= _MOD_FLAGS.get(k, 0)
            Quartz.CGEventSetFlags(ev, Quartz.CGEventGetFlags(ev) | flags)
            Quartz.CGEventPost(Quartz.kCGHIDEventTap, ev)

    def send_key_press(vk):
        send_key_combo([vk])

    def _send_media_key(key_id):
        """Send a media key event via NSEvent (Fn-key based)."""
        try:
            ev_down = _AppKit.NSEvent.otherEventWithType_location_modifierFlags_timestamp_windowNumber_context_subtype_data1_data2_(
                14, (0, 0), 0xa00, 0, 0, None, 8, (key_id << 16) | (0xa << 8), -1
            )
            ev_up = _AppKit.NSEvent.otherEventWithType_location_modifierFlags_timestamp_windowNumber_context_subtype_data1_data2_(
                14, (0, 0), 0xb00, 0, 0, None, 8, (key_id << 16) | (0xb << 8), -1
            )
            cg_down = ev_down.CGEvent()
            cg_up = ev_up.CGEvent()
            Quartz.CGEventPost(Quartz.kCGHIDEventTap, cg_down)
            Quartz.CGEventPost(Quartz.kCGHIDEventTap, cg_up)
        except Exception as e:
            print(f"[KeySimulator] media key error: {e}")

    # NX key IDs (from IOKit/hidsystem)
    _NX_PLAY = 16
    _NX_NEXT = 17
    _NX_PREV = 18
    _NX_MUTE = 7
    _NX_VOL_UP = 0
    _NX_VOL_DOWN = 1

    _KCFSTRING_ENCODING_UTF8 = 0x08000100
    _MAC_ACTION_FALLBACKS = {
        "mission_control": [kVK_Control, kVK_UpArrow],
        "app_expose": [kVK_Control, kVK_DownArrow],
        "space_left": [kVK_Control, kVK_LeftArrow],
        "space_right": [kVK_Control, kVK_RightArrow],
        "show_desktop": [kVK_F11],
        "launchpad": [kVK_F4],
    }
    _SYMBOLIC_HOTKEY_SPACE_LEFT = 79
    _SYMBOLIC_HOTKEY_SPACE_RIGHT = 81

    try:
        _APP_SERVICES = ctypes.CDLL(
            "/System/Library/Frameworks/ApplicationServices.framework/ApplicationServices"
        )
        _CORE_FOUNDATION = ctypes.CDLL(
            "/System/Library/Frameworks/CoreFoundation.framework/CoreFoundation"
        )

        _APP_SERVICES.CoreDockSendNotification.argtypes = [ctypes.c_void_p, ctypes.c_int]
        _APP_SERVICES.CoreDockSendNotification.restype = ctypes.c_int
        _APP_SERVICES.CGSGetSymbolicHotKeyValue.argtypes = [
            ctypes.c_uint32,
            ctypes.POINTER(ctypes.c_uint16),
            ctypes.POINTER(ctypes.c_uint16),
            ctypes.POINTER(ctypes.c_uint32),
        ]
        _APP_SERVICES.CGSGetSymbolicHotKeyValue.restype = ctypes.c_int
        _APP_SERVICES.CGSIsSymbolicHotKeyEnabled.argtypes = [ctypes.c_uint32]
        _APP_SERVICES.CGSIsSymbolicHotKeyEnabled.restype = ctypes.c_bool
        _APP_SERVICES.CGSSetSymbolicHotKeyEnabled.argtypes = [ctypes.c_uint32, ctypes.c_bool]
        _APP_SERVICES.CGSSetSymbolicHotKeyEnabled.restype = ctypes.c_int
        _CORE_FOUNDATION.CFStringCreateWithCString.argtypes = [
            ctypes.c_void_p, ctypes.c_char_p, ctypes.c_uint32,
        ]
        _CORE_FOUNDATION.CFStringCreateWithCString.restype = ctypes.c_void_p
        _CORE_FOUNDATION.CFRelease.argtypes = [ctypes.c_void_p]
        _CORE_FOUNDATION.CFRelease.restype = None
        _PRIVATE_MAC_APIS_OK = True
    except Exception:
        _APP_SERVICES = None
        _CORE_FOUNDATION = None
        _PRIVATE_MAC_APIS_OK = False

    def _dock_notification(notification_name):
        if not _PRIVATE_MAC_APIS_OK:
            return False
        cf_string = _CORE_FOUNDATION.CFStringCreateWithCString(
            None, notification_name.encode("utf-8"), _KCFSTRING_ENCODING_UTF8
        )
        if not cf_string:
            return False
        try:
            return _APP_SERVICES.CoreDockSendNotification(cf_string, 0) == 0
        finally:
            _CORE_FOUNDATION.CFRelease(cf_string)

    def _post_hotkey_events(virtual_key, modifiers):
        """Tap a key with its modifiers pressed and released as real keys.

        Setting the modifier flags on the key alone leaves macOS believing
        the modifier is still down: after a Control+Arrow desktop switch,
        every left click became a Control+click (issue #348).
        """
        steps = []
        flags = 0
        held = [(vk, mask) for vk, mask in _MOD_FLAGS.items() if modifiers & mask]
        for vk, mask in held:
            flags |= mask
            steps.append((vk, True, flags))
        steps.append((virtual_key, True, modifiers))
        steps.append((virtual_key, False, modifiers))
        for vk, mask in reversed(held):
            flags &= ~mask
            steps.append((vk, False, flags))

        # Create every event before posting any, so a failure cannot leave a
        # modifier pressed.
        events = []
        for vk, down, event_flags in steps:
            event = Quartz.CGEventCreateKeyboardEvent(None, vk, down)
            if not event:
                return False
            Quartz.CGEventSetFlags(event, event_flags)
            events.append(event)
        for event in events:
            Quartz.CGEventPost(Quartz.kCGSessionEventTap, event)
        return True

    def _post_symbolic_hotkey(hotkey):
        if not (_PRIVATE_MAC_APIS_OK and _QUARTZ_OK):
            return False
        key_equivalent = ctypes.c_uint16()
        virtual_key = ctypes.c_uint16()
        modifiers = ctypes.c_uint32()
        err = _APP_SERVICES.CGSGetSymbolicHotKeyValue(
            hotkey,
            ctypes.byref(key_equivalent),
            ctypes.byref(virtual_key),
            ctypes.byref(modifiers),
        )
        if err != 0:
            return False

        was_enabled = bool(_APP_SERVICES.CGSIsSymbolicHotKeyEnabled(hotkey))
        if not was_enabled:
            _APP_SERVICES.CGSSetSymbolicHotKeyEnabled(hotkey, True)
        try:
            if not _post_hotkey_events(virtual_key.value, modifiers.value):
                return False
            time.sleep(0.05)
            return True
        finally:
            if not was_enabled:
                _APP_SERVICES.CGSSetSymbolicHotKeyEnabled(hotkey, False)

    _mac_translate_libs = None
    _mac_dispatch_lib = None
    _mac_main_queue = None
    _mac_layout_refresh_cb = None
    _mac_layout_cache_lock = threading.RLock()
    _mac_layout_cache = {"table": None, "ts": 0.0, "pending": False, "last_sched_t": 0.0}
    _MAC_LAYOUT_CACHE_TTL_S = 2.0
    _MAC_LAYOUT_MIN_SCHED_GAP_S = 1.0

    def _compute_mac_layout_char_table():
        """Read active keyboard layout via Carbon TIS. Main thread ONLY.

        ``TISGetInputSourceProperty`` tail-calls ``TSMGetInputSourceProperty``,
        which dispatches to ``islGetInputSourceListWithAdditions`` and asserts
        the main dispatch queue once TSM revalidates its input-source cache
        (EXC_BREAKPOINT in ``_dispatch_assert_queue_fail`` on worker threads).
        """
        global _mac_translate_libs
        if threading.current_thread() is not threading.main_thread():
            return None
        try:
            if _mac_translate_libs is None:
                carbon = ctypes.CDLL(
                    "/System/Library/Frameworks/Carbon.framework/Carbon"
                )
                core_foundation = ctypes.CDLL(
                    "/System/Library/Frameworks/CoreFoundation.framework/CoreFoundation"
                )
                carbon.TISCopyCurrentKeyboardLayoutInputSource.restype = ctypes.c_void_p
                carbon.TISGetInputSourceProperty.argtypes = [
                    ctypes.c_void_p, ctypes.c_void_p,
                ]
                carbon.TISGetInputSourceProperty.restype = ctypes.c_void_p
                carbon.UCKeyTranslate.argtypes = [
                    ctypes.c_void_p, ctypes.c_uint16, ctypes.c_uint16,
                    ctypes.c_uint32, ctypes.c_uint32, ctypes.c_uint32,
                    ctypes.POINTER(ctypes.c_uint32), ctypes.c_ulong,
                    ctypes.POINTER(ctypes.c_ulong), ctypes.POINTER(ctypes.c_ushort),
                ]
                carbon.UCKeyTranslate.restype = ctypes.c_int32
                carbon.LMGetKbdType.restype = ctypes.c_uint32
                core_foundation.CFDataGetBytePtr.argtypes = [ctypes.c_void_p]
                core_foundation.CFDataGetBytePtr.restype = ctypes.c_void_p
                core_foundation.CFRelease.argtypes = [ctypes.c_void_p]
                _mac_translate_libs = (carbon, core_foundation)

            carbon, core_foundation = _mac_translate_libs
            prop = ctypes.c_void_p.in_dll(
                carbon, "kTISPropertyUnicodeKeyLayoutData"
            ).value
            src = carbon.TISCopyCurrentKeyboardLayoutInputSource()
            if not src:
                return None
            try:
                data = carbon.TISGetInputSourceProperty(src, prop)
                layout_ptr = core_foundation.CFDataGetBytePtr(data) if data else None
                if not layout_ptr:
                    return None
                kbd_type = carbon.LMGetKbdType()
                table = {}
                for vk in range(128):
                    pair = []
                    for shift in (False, True):
                        dead = ctypes.c_uint32(0)
                        buf = (ctypes.c_ushort * 8)()
                        n = ctypes.c_ulong(0)
                        status = carbon.UCKeyTranslate(
                            layout_ptr, vk, 0, 0x02 if shift else 0,
                            kbd_type, 0, ctypes.byref(dead), 8,
                            ctypes.byref(n), buf,
                        )
                        pair.append(
                            chr(buf[0]) if status == 0 and n.value == 1 else ""
                        )
                    table[vk] = (pair[0], pair[1])
                return table
            finally:
                core_foundation.CFRelease(ctypes.c_void_p(src))
        except Exception:
            return None

    def _schedule_macos_layout_refresh():
        """Enqueue an async layout refresh on the main dispatch queue.

        ``dispatch_async_f`` is thread-safe; never use ``dispatch_sync_f`` here
        (main thread may be waiting on an engine lock while worker posts events).
        """
        global _mac_dispatch_lib, _mac_main_queue, _mac_layout_refresh_cb
        try:
            if _mac_dispatch_lib is None:
                lib = ctypes.CDLL("/usr/lib/libSystem.B.dylib")
                lib.dispatch_async_f.argtypes = [
                    ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p,
                ]
                lib.dispatch_async_f.restype = None
                _mac_dispatch_lib = lib
            if _mac_main_queue is None:
                # dispatch_get_main_queue() is (&_dispatch_main_q) macro in C.
                _mac_main_queue = ctypes.addressof(
                    ctypes.c_char.in_dll(_mac_dispatch_lib, "_dispatch_main_q")
                )
            if _mac_layout_refresh_cb is None:
                def _refresh_on_main(_ctx):
                    try:
                        _mac_layout_char_table(force_refresh=True)
                    except Exception:
                        pass
                    finally:
                        with _mac_layout_cache_lock:
                            _mac_layout_cache["pending"] = False

                _mac_layout_refresh_cb = ctypes.CFUNCTYPE(
                    None, ctypes.c_void_p
                )(_refresh_on_main)
            _mac_dispatch_lib.dispatch_async_f(
                _mac_main_queue, None, _mac_layout_refresh_cb
            )
            return True
        except Exception:
            with _mac_layout_cache_lock:
                _mac_layout_cache["pending"] = False
            return False

    def _mac_layout_char_table(force_refresh=False):
        """Return ``{vk: (unshift_char, shift_char)}`` for the active keyboard layout.

        Hardcoded US ANSI keycodes type different characters on non-US layouts
        (e.g. kVK_ANSI_Equal is '-' on AZERTY, turning Cmd+= into Cmd+-), so zoom
        resolves '=' and '-' through the active layout. Returns ``None`` when
        no table is cached yet so callers can use US ANSI fallbacks.

        Only the main thread ever runs Carbon TIS/UCKeyTranslate; worker threads
        read the cache and coalesce an async main-queue refresh when stale.
        """
        now = time.monotonic()
        with _mac_layout_cache_lock:
            cached = _mac_layout_cache["table"]
            fresh = (
                cached is not None
                and (now - _mac_layout_cache["ts"]) < _MAC_LAYOUT_CACHE_TTL_S
            )
            if threading.current_thread() is threading.main_thread():
                if force_refresh or not fresh:
                    computed = _compute_mac_layout_char_table()
                    if computed is not None:
                        _mac_layout_cache["table"] = computed
                        _mac_layout_cache["ts"] = time.monotonic()
                        cached = computed
                return cached

            if fresh:
                return cached
            should_schedule = (
                not _mac_layout_cache["pending"]
                and (now - _mac_layout_cache["last_sched_t"])
                >= _MAC_LAYOUT_MIN_SCHED_GAP_S
            )
            if should_schedule:
                _mac_layout_cache["pending"] = True
                _mac_layout_cache["last_sched_t"] = now

        if should_schedule:
            _schedule_macos_layout_refresh()
        return cached

    def refresh_macos_keyboard_layout_cache():
        """Refresh main-thread layout cache; safe to call on a QTimer timeout."""
        return _mac_layout_char_table(force_refresh=True)

    def _layout_key_for_char(table, char, fallback_vk):
        """Resolve ``char`` to ``(vk, needs_shift)``, preferring unshifted keys."""
        if table:
            for vk in sorted(table):
                if table[vk][0] == char:
                    return (vk, False)
            for vk in sorted(table):
                if table[vk][1] == char:
                    return (vk, True)
        return (fallback_vk, False)

    def _zoom_shortcut_keys(char, fallback_vk):
        vk, needs_shift = _layout_key_for_char(
            _mac_layout_char_table(), char, fallback_vk
        )
        keys = [kVK_Command]
        if needs_shift:
            keys.append(kVK_Shift)
        keys.append(vk)
        return keys

    _ZOOM_REPEAT = 3  # key presses per gesture trigger

    def _execute_mac_action(action_id):
        if action_id == "zoom_in":
            keys = _zoom_shortcut_keys("=", kVK_ANSI_Equal)
            for _ in range(_ZOOM_REPEAT):
                send_key_combo(keys, hold_ms=0)
            return True
        if action_id == "zoom_out":
            keys = _zoom_shortcut_keys("-", kVK_ANSI_Minus)
            for _ in range(_ZOOM_REPEAT):
                send_key_combo(keys, hold_ms=0)
            return True
        if action_id == "mission_control":
            return _dock_notification("com.apple.expose.awake")
        if action_id == "app_expose":
            return _dock_notification("com.apple.expose.front.awake")
        if action_id == "show_desktop":
            return _dock_notification("com.apple.showdesktop.awake")
        if action_id == "launchpad":
            return _dock_notification("com.apple.launchpad.toggle")
        if action_id == "space_left":
            return _post_symbolic_hotkey(_SYMBOLIC_HOTKEY_SPACE_LEFT)
        if action_id == "space_right":
            return _post_symbolic_hotkey(_SYMBOLIC_HOTKEY_SPACE_RIGHT)
        return False

    ACTIONS = {
        "alt_tab": {
            "label": "Cmd + Tab (Switch Windows)",
            "keys": [kVK_Command, kVK_Tab],
            "category": "Navigation",
        },
        "alt_shift_tab": {
            "label": "Cmd + Shift + Tab (Switch Windows Reverse)",
            "keys": [kVK_Command, kVK_Shift, kVK_Tab],
            "category": "Navigation",
        },
        "browser_back": {
            "label": "Browser Back (Cmd+[)",
            "keys": [kVK_Command, 0x21],   # kVK_ANSI_LeftBracket
            "category": "Browser",
        },
        "browser_forward": {
            "label": "Browser Forward (Cmd+])",
            "keys": [kVK_Command, 0x1E],   # kVK_ANSI_RightBracket
            "category": "Browser",
        },
        "copy": {
            "label": "Copy (Cmd+C)",
            "keys": [kVK_Command, kVK_ANSI_C],
            "category": "Editing",
        },
        "paste": {
            "label": "Paste (Cmd+V)",
            "keys": [kVK_Command, kVK_ANSI_V],
            "category": "Editing",
        },
        "cut": {
            "label": "Cut (Cmd+X)",
            "keys": [kVK_Command, kVK_ANSI_X],
            "category": "Editing",
        },
        "undo": {
            "label": "Undo (Cmd+Z)",
            "keys": [kVK_Command, kVK_ANSI_Z],
            "category": "Editing",
        },
        "select_all": {
            "label": "Select All (Cmd+A)",
            "keys": [kVK_Command, kVK_ANSI_A],
            "category": "Editing",
        },
        "save": {
            "label": "Save (Cmd+S)",
            "keys": [kVK_Command, kVK_ANSI_S],
            "category": "Editing",
        },
        "next_tab": {
            "label": "Next Tab (Cmd+Shift+])",
            "keys": [kVK_Command, kVK_Shift, 0x1E],  # kVK_ANSI_RightBracket
            "category": "Browser",
        },
        "prev_tab": {
            "label": "Previous Tab (Cmd+Shift+[)",
            "keys": [kVK_Command, kVK_Shift, 0x21],  # kVK_ANSI_LeftBracket
            "category": "Browser",
        },
        "close_tab": {
            "label": "Close Tab (Cmd+W)",
            "keys": [kVK_Command, kVK_ANSI_W],
            "category": "Browser",
        },
        "new_tab": {
            "label": "New Tab (Cmd+T)",
            "keys": [kVK_Command, kVK_ANSI_T],
            "category": "Browser",
        },
        "find": {
            "label": "Find (Cmd+F)",
            "keys": [kVK_Command, kVK_ANSI_F],
            "category": "Editing",
        },
        "redo": {
            "label": "Redo (Cmd+Shift+Z)",
            "keys": [kVK_Command, kVK_Shift, kVK_ANSI_Z],
            "category": "Editing",
        },
        "emoji_picker": {
            "label": "Emoji Picker (Ctrl+Cmd+Space)",
            "keys": [kVK_Control, kVK_Command, kVK_Space],
            "category": "Editing",
        },
        "reopen_tab": {
            "label": "Reopen Closed Tab (Cmd+Shift+T)",
            "keys": [kVK_Command, kVK_Shift, kVK_ANSI_T],
            "category": "Browser",
        },
        "reload_page": {
            "label": "Reload Page (Cmd+R)",
            "keys": [kVK_Command, 0x0F],   # kVK_ANSI_R
            "category": "Browser",
        },
        "system_search": {
            "label": "Spotlight (Cmd+Space)",
            "keys": [kVK_Command, kVK_Space],
            "category": "Navigation",
        },
        "lock_screen": {
            "label": "Lock Screen",
            "keys": [kVK_Control, kVK_Command, 0x0C],   # kVK_ANSI_Q
            "category": "Navigation",
        },
        "win_d": {
            "label": "Mission Control (Ctrl+Up)",
            "keys": [kVK_Control, kVK_UpArrow],
            "category": "Navigation",
        },
        "task_view": {
            "label": "Mission Control (Ctrl+Up)",
            "keys": [kVK_Control, kVK_UpArrow],
            "category": "Navigation",
        },
        "mission_control": {
            "label": "Mission Control",
            "keys": _MAC_ACTION_FALLBACKS["mission_control"],
            "category": "Navigation",
        },
        "app_expose": {
            "label": "App Expose",
            "keys": _MAC_ACTION_FALLBACKS["app_expose"],
            "category": "Navigation",
        },
        "space_left": {
            "label": "Previous Desktop",
            "keys": _MAC_ACTION_FALLBACKS["space_left"],
            "category": "Navigation",
        },
        "space_right": {
            "label": "Next Desktop",
            "keys": _MAC_ACTION_FALLBACKS["space_right"],
            "category": "Navigation",
        },
        "cycle_desktops": {
            "label": "Cycle Desktops",
            "keys": [],               # handled by Engine, not key_simulator
            "category": "Navigation",
        },
        "show_desktop": {
            "label": "Show Desktop",
            "keys": _MAC_ACTION_FALLBACKS["show_desktop"],
            "category": "Navigation",
        },
        "launchpad": {
            "label": "Launchpad",
            "keys": _MAC_ACTION_FALLBACKS["launchpad"],
            "category": "Navigation",
        },
        "volume_up": {
            "label": "Volume Up",
            "keys": [],
            "mac_fn": _NX_VOL_UP,
            "category": "Media",
        },
        "volume_down": {
            "label": "Volume Down",
            "keys": [],
            "mac_fn": _NX_VOL_DOWN,
            "category": "Media",
        },
        "volume_mute": {
            "label": "Volume Mute",
            "keys": [],
            "mac_fn": _NX_MUTE,
            "category": "Media",
        },
        "play_pause": {
            "label": "Play / Pause",
            "keys": [],
            "mac_fn": _NX_PLAY,
            "category": "Media",
        },
        "next_track": {
            "label": "Next Track",
            "keys": [],
            "mac_fn": _NX_NEXT,
            "category": "Media",
        },
        "prev_track": {
            "label": "Previous Track",
            "keys": [],
            "mac_fn": _NX_PREV,
            "category": "Media",
        },
        "zoom_in": {
            "label": "Zoom In",
            "keys": [],
            "category": "Navigation",
        },
        "zoom_out": {
            "label": "Zoom Out",
            "keys": [],
            "category": "Navigation",
        },
        "page_up": {
            "label": "Page Up",
            "keys": [kVK_PageUp],
            "category": "Navigation",
        },
        "page_down": {
            "label": "Page Down",
            "keys": [kVK_PageDown],
            "category": "Navigation",
        },
        "home": {
            "label": "Home",
            "keys": [kVK_Home],
            "category": "Navigation",
        },
        "end": {
            "label": "End",
            "keys": [kVK_End],
            "category": "Navigation",
        },
        "scroll_up": {
            "label": "Scroll Up",
            "keys": [],               # handled by inject_scroll, not key combo
            "category": "Scroll",
        },
        "scroll_down": {
            "label": "Scroll Down",
            "keys": [],               # handled by inject_scroll, not key combo
            "category": "Scroll",
        },
        "scroll_left": {
            "label": "Scroll Left",
            "keys": [],               # handled by inject_scroll, not key combo
            "category": "Scroll",
        },
        "scroll_right": {
            "label": "Scroll Right",
            "keys": [],               # handled by inject_scroll, not key combo
            "category": "Scroll",
        },
        "switch_scroll_mode": {
            "label": "Switch Scroll Mode (Ratchet / Free Spin)",
            "keys": [],               # handled by Engine, not key_simulator
            "category": "Scroll",
        },
        "toggle_smart_shift": {
            "label": "Toggle SmartShift",
            "keys": [],               # handled by Engine, not key_simulator
            "category": "Scroll",
        },
        "cycle_dpi": {
            "label": "Cycle DPI Presets",
            "keys": [],               # handled by Engine, not key_simulator
            "category": "Scroll",
        },
        "activate_actions_ring": {
            "label": "Actions Ring",
            "keys": [],               # handled by Engine, not key_simulator
            "category": "Other",
        },
        "mouse_left_click": {
            "label": "Left Click",
            "keys": [],
            "category": "Mouse",
        },
        "mouse_right_click": {
            "label": "Right Click",
            "keys": [],
            "category": "Mouse",
        },
        "mouse_middle_click": {
            "label": "Middle Click",
            "keys": [],
            "category": "Mouse",
        },
        "mouse_back_click": {
            "label": "Back (Mouse Button 4)",
            "keys": [],
            "category": "Mouse",
        },
        "mouse_forward_click": {
            "label": "Forward (Mouse Button 5)",
            "keys": [],
            "category": "Mouse",
        },
        "screenshot_region_clip": {
            "label": "Screenshot Region → Clipboard",
            "keys": [kVK_Command, kVK_Shift, kVK_Control, kVK_ANSI_4],
            "category": "Screenshot",
        },
        "screenshot_region_file": {
            "label": "Screenshot Region → File",
            "keys": [kVK_Command, kVK_Shift, kVK_ANSI_4],
            "category": "Screenshot",
        },
        "screenshot_full_clip": {
            "label": "Screenshot Full Screen → Clipboard",
            "keys": [kVK_Command, kVK_Shift, kVK_Control, kVK_ANSI_3],
            "category": "Screenshot",
        },
        "screenshot_full_file": {
            "label": "Screenshot Full Screen → File",
            "keys": [kVK_Command, kVK_Shift, kVK_ANSI_3],
            "category": "Screenshot",
        },
        "none": {
            "label": "Do Nothing (Pass-through)",
            "keys": [],
            "category": "Other",
        },
    }

    _KEY_NAME_TO_CODE = _build_custom_key_name_map({
        "ctrl": kVK_Control, "shift": kVK_Shift, "alt": kVK_Option,
        "super": kVK_Command, "tab": kVK_Tab, "space": kVK_Space,
        "enter": kVK_Return, "esc": kVK_Escape, "backspace": kVK_Delete,
        "delete": kVK_ForwardDelete, "left": kVK_LeftArrow,
        "right": kVK_RightArrow, "up": kVK_UpArrow, "down": kVK_DownArrow,
        "pageup": kVK_PageUp, "pagedown": kVK_PageDown,
        "home": kVK_Home, "end": kVK_End,
        "0": kVK_ANSI_0, "1": kVK_ANSI_1, "2": kVK_ANSI_2,
        "3": kVK_ANSI_3, "4": kVK_ANSI_4, "5": kVK_ANSI_5,
        "6": kVK_ANSI_6, "7": kVK_ANSI_7, "8": kVK_ANSI_8,
        "9": kVK_ANSI_9,
        "a": 0x00, "b": 0x0B, "c": 0x08, "d": 0x02, "e": 0x0E,
        "f": 0x03, "g": 0x05, "h": 0x04, "i": 0x22, "j": 0x26,
        "k": 0x28, "l": 0x25, "m": 0x2E, "n": 0x2D, "o": 0x1F,
        "p": 0x23, "q": 0x0C, "r": 0x0F, "s": 0x01, "t": 0x11,
        "u": 0x20, "v": 0x09, "w": 0x0D,
        "x": 0x07, "y": 0x10, "z": 0x06,
        "f1": kVK_F1, "f2": kVK_F2, "f3": kVK_F3, "f4": kVK_F4,
        "f5": kVK_F5, "f6": kVK_F6, "f7": kVK_F7, "f8": kVK_F8,
        "f9": kVK_F9, "f10": kVK_F10, "f11": kVK_F11, "f12": kVK_F12,
    })

    @_autoreleased
    def execute_action(action_id):
        if action_id.startswith("custom:"):
            keys = _parse_custom_combo(action_id, _KEY_NAME_TO_CODE)
            if keys:
                send_key_combo(keys)
            return
        if is_mouse_button_action(action_id):
            inject_mouse_down(action_id)
            inject_mouse_up(action_id)
            return
        if is_scroll_action(action_id):
            axis, delta = SCROLL_ACTION_DELTAS[action_id]
            flags = MOUSEEVENTF_WHEEL if axis == "vertical" else MOUSEEVENTF_HWHEEL
            inject_scroll(flags, delta)
            return
        if request_screenshot_action(action_id):
            return
        action = ACTIONS.get(action_id)
        if not action:
            return
        if _execute_mac_action(action_id):
            return
        if action.get("mac_fn") is not None:
            _send_media_key(action["mac_fn"])
        elif action["keys"]:
            send_key_combo(action["keys"])


# ==================================================================
# Unsupported platform stub
# ==================================================================

elif sys.platform == "linux":
    # Linux input key codes (stable, from linux/input-event-codes.h)
    KEY_LEFTALT = 56
    KEY_LEFTSHIFT = 42
    KEY_LEFTCTRL = 29
    KEY_LEFTMETA = 125
    KEY_TAB = 15
    KEY_SPACE = 57
    KEY_ENTER = 28
    KEY_BACKSPACE = 14
    KEY_DELETE = 111
    KEY_ESC = 1
    KEY_LEFT = 105
    KEY_UP = 103
    KEY_RIGHT = 106
    KEY_DOWN = 108
    KEY_PAGEUP = 104
    KEY_PAGEDOWN = 109
    KEY_HOME = 102
    KEY_END = 107
    KEY_1 = 2
    KEY_2 = 3
    KEY_3 = 4
    KEY_4 = 5
    KEY_5 = 6
    KEY_6 = 7
    KEY_7 = 8
    KEY_8 = 9
    KEY_9 = 10
    KEY_0 = 11
    KEY_MINUS = 12
    KEY_EQUAL = 13
    KEY_DOT = 52
    KEY_A = 30; KEY_B = 48; KEY_C = 46; KEY_D = 32; KEY_E = 18
    KEY_F = 33; KEY_G = 34; KEY_H = 35; KEY_I = 23; KEY_J = 36
    KEY_K = 37; KEY_L = 38; KEY_M = 50; KEY_N = 49; KEY_O = 24
    KEY_P = 25; KEY_Q = 16; KEY_R = 19; KEY_S = 31; KEY_T = 20
    KEY_U = 22; KEY_V = 47; KEY_W = 17; KEY_X = 45; KEY_Y = 21
    KEY_Z = 44
    KEY_BACK = 158
    KEY_FORWARD = 159
    KEY_VOLUMEUP = 115
    KEY_VOLUMEDOWN = 114
    KEY_MUTE = 113
    KEY_PLAYPAUSE = 164
    KEY_NEXTSONG = 163
    KEY_PREVIOUSSONG = 165
    KEY_F1 = 59
    KEY_F2 = 60
    KEY_F3 = 61
    KEY_F4 = 62
    KEY_F5 = 63
    KEY_F6 = 64
    KEY_F7 = 65
    KEY_F8 = 66
    KEY_F9 = 67
    KEY_F10 = 68
    KEY_F11 = 87
    KEY_F12 = 88
    KEY_SYSRQ = 99  # Print Screen

    _ALL_KEY_CODES = [
        KEY_LEFTALT, KEY_LEFTSHIFT, KEY_LEFTCTRL, KEY_LEFTMETA,
        KEY_TAB, KEY_SPACE, KEY_ENTER, KEY_BACKSPACE, KEY_DELETE, KEY_ESC,
        KEY_LEFT, KEY_UP, KEY_RIGHT, KEY_DOWN,
        KEY_PAGEUP, KEY_PAGEDOWN, KEY_HOME, KEY_END,
        KEY_0, KEY_1, KEY_2, KEY_3, KEY_4,
        KEY_5, KEY_6, KEY_7, KEY_8, KEY_9,
        KEY_MINUS, KEY_EQUAL, KEY_DOT,
        KEY_A, KEY_B, KEY_C, KEY_D, KEY_E, KEY_F, KEY_G, KEY_H, KEY_I,
        KEY_J, KEY_K, KEY_L, KEY_M, KEY_N, KEY_O, KEY_P, KEY_Q, KEY_R,
        KEY_S, KEY_T, KEY_U, KEY_V, KEY_W, KEY_X, KEY_Y, KEY_Z,
        KEY_BACK, KEY_FORWARD,
        KEY_VOLUMEUP, KEY_VOLUMEDOWN, KEY_MUTE,
        KEY_PLAYPAUSE, KEY_NEXTSONG, KEY_PREVIOUSSONG,
        KEY_F1, KEY_F2, KEY_F3, KEY_F4, KEY_F5, KEY_F6,
        KEY_F7, KEY_F8, KEY_F9, KEY_F10, KEY_F11, KEY_F12,
    ]

    EV_KEY = 1
    EV_REL = 2
    REL_WHEEL = 8
    REL_HWHEEL = 6

    # Mouse button codes (linux/input-event-codes.h)
    BTN_LEFT   = 0x110
    BTN_RIGHT  = 0x111
    BTN_MIDDLE = 0x112
    BTN_SIDE   = 0x113   # Back / Mouse Button 4
    BTN_EXTRA  = 0x114   # Forward / Mouse Button 5

    _LINUX_MOUSE_BUTTON_MAP = {
        "mouse_left_click":    BTN_LEFT,
        "mouse_right_click":   BTN_RIGHT,
        "mouse_middle_click":  BTN_MIDDLE,
        "mouse_back_click":    BTN_SIDE,
        "mouse_forward_click": BTN_EXTRA,
    }

    MOUSEEVENTF_WHEEL  = 0x0800
    MOUSEEVENTF_HWHEEL = 0x01000

    _virtual_kbd = None
    _virtual_kbd_lock = threading.Lock()

    def _get_virtual_kbd():
        global _virtual_kbd
        if _virtual_kbd is not None:
            return _virtual_kbd
        with _virtual_kbd_lock:
            if _virtual_kbd is not None:
                return _virtual_kbd
            try:
                from evdev import ecodes, UInput
                _virtual_kbd = UInput(
                    {
                        ecodes.EV_KEY: _ALL_KEY_CODES + list(_LINUX_MOUSE_BUTTON_MAP.values()),
                        ecodes.EV_REL: [ecodes.REL_WHEEL, ecodes.REL_HWHEEL],
                    },
                    name="Mouser Virtual Keyboard",
                )
                return _virtual_kbd
            except ImportError:
                print("[KeySimulator] python-evdev not installed — pip install evdev")
            except PermissionError:
                print("[KeySimulator] Permission denied for /dev/uinput — "
                      "add user to 'input' group")
            except Exception as e:
                print(f"[KeySimulator] Failed to create virtual keyboard: {e}")
            return None

    def send_key_combo(keys, hold_ms=50):
        kbd = _get_virtual_kbd()
        if not kbd:
            return
        for key in keys:
            kbd.write(EV_KEY, key, 1)
            kbd.syn()
        if hold_ms:
            time.sleep(hold_ms / 1000.0)
        for key in reversed(keys):
            kbd.write(EV_KEY, key, 0)
            kbd.syn()

    def send_key_state(keys, down):
        kbd = _get_virtual_kbd()
        if not kbd:
            return
        for key in keys:
            kbd.write(EV_KEY, key, 1 if down else 0)
            kbd.syn()

    def send_key_press(vk):
        send_key_combo([vk])

    def inject_scroll(flags, delta):
        kbd = _get_virtual_kbd()
        if not kbd:
            return
        if flags == MOUSEEVENTF_WHEEL:
            detents = delta // 120 if abs(delta) >= 120 else (1 if delta > 0 else -1)
            kbd.write(EV_REL, REL_WHEEL, detents)
        else:
            detents = delta // 120 if abs(delta) >= 120 else (1 if delta > 0 else -1)
            kbd.write(EV_REL, REL_HWHEEL, detents)
        kbd.syn()

    def inject_mouse_down(action_id):
        btn = _LINUX_MOUSE_BUTTON_MAP.get(action_id)
        if btn is None:
            return
        kbd = _get_virtual_kbd()
        if kbd:
            kbd.write(EV_KEY, btn, 1)
            kbd.syn()

    def inject_mouse_up(action_id):
        btn = _LINUX_MOUSE_BUTTON_MAP.get(action_id)
        if btn is None:
            return
        kbd = _get_virtual_kbd()
        if kbd:
            kbd.write(EV_KEY, btn, 0)
            kbd.syn()

    def is_mouse_button_action(action_id):
        return action_id in _LINUX_MOUSE_BUTTON_MAP

    _LINUX_DESKTOP = os.environ.get("XDG_CURRENT_DESKTOP", "").upper()

    def _linux_workspace_keys(direction: str):
        if "GNOME" in _LINUX_DESKTOP:
            return (
                [KEY_LEFTMETA, KEY_PAGEUP]
                if direction == "left"
                else [KEY_LEFTMETA, KEY_PAGEDOWN]
            )
        # KDE/Plasma defaults, and a pragmatic fallback for other desktops.
        return (
            [KEY_LEFTCTRL, KEY_LEFTMETA, KEY_LEFT]
            if direction == "left"
            else [KEY_LEFTCTRL, KEY_LEFTMETA, KEY_RIGHT]
        )

    ACTIONS = {
        "alt_tab": {
            "label": "Alt + Tab (Switch Windows)",
            "keys": [KEY_LEFTALT, KEY_TAB],
            "category": "Navigation",
        },
        "alt_shift_tab": {
            "label": "Alt + Shift + Tab (Switch Windows Reverse)",
            "keys": [KEY_LEFTALT, KEY_LEFTSHIFT, KEY_TAB],
            "category": "Navigation",
        },
        "browser_back": {
            "label": "Browser Back",
            "keys": [KEY_BACK],
            "category": "Browser",
        },
        "browser_forward": {
            "label": "Browser Forward",
            "keys": [KEY_FORWARD],
            "category": "Browser",
        },
        "copy": {
            "label": "Copy (Ctrl+C)",
            "keys": [KEY_LEFTCTRL, KEY_C],
            "category": "Editing",
        },
        "paste": {
            "label": "Paste (Ctrl+V)",
            "keys": [KEY_LEFTCTRL, KEY_V],
            "category": "Editing",
        },
        "cut": {
            "label": "Cut (Ctrl+X)",
            "keys": [KEY_LEFTCTRL, KEY_X],
            "category": "Editing",
        },
        "undo": {
            "label": "Undo (Ctrl+Z)",
            "keys": [KEY_LEFTCTRL, KEY_Z],
            "category": "Editing",
        },
        "select_all": {
            "label": "Select All (Ctrl+A)",
            "keys": [KEY_LEFTCTRL, KEY_A],
            "category": "Editing",
        },
        "save": {
            "label": "Save (Ctrl+S)",
            "keys": [KEY_LEFTCTRL, KEY_S],
            "category": "Editing",
        },
        "close_tab": {
            "label": "Close Tab (Ctrl+W)",
            "keys": [KEY_LEFTCTRL, KEY_W],
            "category": "Browser",
        },
        "new_tab": {
            "label": "New Tab (Ctrl+T)",
            "keys": [KEY_LEFTCTRL, KEY_T],
            "category": "Browser",
        },
        "find": {
            "label": "Find (Ctrl+F)",
            "keys": [KEY_LEFTCTRL, KEY_F],
            "category": "Editing",
        },
        "redo": {
            "label": "Redo (Ctrl+Shift+Z)",
            "keys": [KEY_LEFTCTRL, KEY_LEFTSHIFT, KEY_Z],
            "category": "Editing",
        },
        "emoji_picker": {
            "label": "Emoji Picker (Super+.)",
            "keys": [KEY_LEFTMETA, KEY_DOT],
            "category": "Editing",
        },
        "reopen_tab": {
            "label": "Reopen Closed Tab (Ctrl+Shift+T)",
            "keys": [KEY_LEFTCTRL, KEY_LEFTSHIFT, KEY_T],
            "category": "Browser",
        },
        "reload_page": {
            "label": "Reload Page (Ctrl+R)",
            "keys": [KEY_LEFTCTRL, KEY_R],
            "category": "Browser",
        },
        "lock_screen": {
            "label": "Lock Screen",
            "keys": [KEY_LEFTMETA, KEY_L],
            "category": "Navigation",
        },
        "win_d": {
            "label": "Show Desktop (Super+D)",
            "keys": [KEY_LEFTMETA, KEY_D],
            "category": "Navigation",
        },
        "task_view": {
            "label": "Activities (Super)",
            "keys": [KEY_LEFTMETA],
            "category": "Navigation",
        },
        "space_left": {
            "label": "Previous Desktop",
            "keys": _linux_workspace_keys("left"),
            "category": "Navigation",
        },
        "space_right": {
            "label": "Next Desktop",
            "keys": _linux_workspace_keys("right"),
            "category": "Navigation",
        },
        "volume_up": {
            "label": "Volume Up",
            "keys": [KEY_VOLUMEUP],
            "category": "Media",
        },
        "volume_down": {
            "label": "Volume Down",
            "keys": [KEY_VOLUMEDOWN],
            "category": "Media",
        },
        "volume_mute": {
            "label": "Volume Mute",
            "keys": [KEY_MUTE],
            "category": "Media",
        },
        "play_pause": {
            "label": "Play / Pause",
            "keys": [KEY_PLAYPAUSE],
            "category": "Media",
        },
        "next_track": {
            "label": "Next Track",
            "keys": [KEY_NEXTSONG],
            "category": "Media",
        },
        "prev_track": {
            "label": "Previous Track",
            "keys": [KEY_PREVIOUSSONG],
            "category": "Media",
        },
        "page_up": {
            "label": "Page Up",
            "keys": [KEY_PAGEUP],
            "category": "Navigation",
        },
        "page_down": {
            "label": "Page Down",
            "keys": [KEY_PAGEDOWN],
            "category": "Navigation",
        },
        "home": {
            "label": "Home",
            "keys": [KEY_HOME],
            "category": "Navigation",
        },
        "end": {
            "label": "End",
            "keys": [KEY_END],
            "category": "Navigation",
        },
        "zoom_in": {
            "label": "Zoom In",
            "keys": [KEY_LEFTCTRL, KEY_EQUAL],
            "category": "Navigation",
        },
        "zoom_out": {
            "label": "Zoom Out",
            "keys": [KEY_LEFTCTRL, KEY_MINUS],
            "category": "Navigation",
        },
        "scroll_up": {
            "label": "Scroll Up",
            "keys": [],               # handled by inject_scroll, not key combo
            "category": "Scroll",
        },
        "scroll_down": {
            "label": "Scroll Down",
            "keys": [],               # handled by inject_scroll, not key combo
            "category": "Scroll",
        },
        "scroll_left": {
            "label": "Scroll Left",
            "keys": [],               # handled by inject_scroll, not key combo
            "category": "Scroll",
        },
        "scroll_right": {
            "label": "Scroll Right",
            "keys": [],               # handled by inject_scroll, not key combo
            "category": "Scroll",
        },
        "switch_scroll_mode": {
            "label": "Switch Scroll Mode (Ratchet / Free Spin)",
            "keys": [],               # handled by Engine, not key_simulator
            "category": "Scroll",
        },
        "toggle_smart_shift": {
            "label": "Toggle SmartShift",
            "keys": [],               # handled by Engine, not key_simulator
            "category": "Scroll",
        },
        "cycle_dpi": {
            "label": "Cycle DPI Presets",
            "keys": [],               # handled by Engine, not key_simulator
            "category": "Scroll",
        },
        "activate_actions_ring": {
            "label": "Actions Ring",
            "keys": [],               # handled by Engine, not key_simulator
            "category": "Other",
        },
        "mouse_left_click": {
            "label": "Left Click",
            "keys": [],
            "category": "Mouse",
        },
        "mouse_right_click": {
            "label": "Right Click",
            "keys": [],
            "category": "Mouse",
        },
        "mouse_middle_click": {
            "label": "Middle Click",
            "keys": [],
            "category": "Mouse",
        },
        "mouse_back_click": {
            "label": "Back (Mouse Button 4)",
            "keys": [],
            "category": "Mouse",
        },
        "mouse_forward_click": {
            "label": "Forward (Mouse Button 5)",
            "keys": [],
            "category": "Mouse",
        },
        "screenshot_region_clip": {
            "label": "Screenshot Region → Clipboard",
            "keys": [],
            "category": "Screenshot",
        },
        "screenshot_region_file": {
            "label": "Screenshot Region → File",
            "keys": [],
            "category": "Screenshot",
        },
        "screenshot_full_clip": {
            "label": "Screenshot Full Screen → Clipboard",
            "keys": [],
            "category": "Screenshot",
        },
        "screenshot_full_file": {
            "label": "Screenshot Full Screen → File",
            "keys": [],
            "category": "Screenshot",
        },
        "none": {
            "label": "Do Nothing (Pass-through)",
            "keys": [],
            "category": "Other",
        },
    }

    _KEY_NAME_TO_CODE = _build_custom_key_name_map({
        "ctrl": KEY_LEFTCTRL, "shift": KEY_LEFTSHIFT, "alt": KEY_LEFTALT,
        "super": KEY_LEFTMETA, "tab": KEY_TAB, "space": KEY_SPACE,
        "enter": KEY_ENTER, "esc": KEY_ESC, "backspace": KEY_BACKSPACE,
        "delete": KEY_DELETE, "left": KEY_LEFT, "right": KEY_RIGHT,
        "up": KEY_UP, "down": KEY_DOWN,
        "pageup": KEY_PAGEUP, "pagedown": KEY_PAGEDOWN,
        "home": KEY_HOME, "end": KEY_END,
        "0": KEY_0, "1": KEY_1, "2": KEY_2, "3": KEY_3, "4": KEY_4,
        "5": KEY_5, "6": KEY_6, "7": KEY_7, "8": KEY_8, "9": KEY_9,
        "a": KEY_A, "b": KEY_B, "c": KEY_C, "d": KEY_D, "e": KEY_E,
        "f": KEY_F, "g": KEY_G, "h": KEY_H, "i": KEY_I, "j": KEY_J,
        "k": KEY_K, "l": KEY_L, "m": KEY_M, "n": KEY_N, "o": KEY_O,
        "p": KEY_P, "q": KEY_Q, "r": KEY_R, "s": KEY_S, "t": KEY_T,
        "u": KEY_U, "v": KEY_V, "w": KEY_W, "x": KEY_X, "y": KEY_Y,
        "z": KEY_Z,
        "f1": KEY_F1, "f2": KEY_F2, "f3": KEY_F3, "f4": KEY_F4,
        "f5": KEY_F5, "f6": KEY_F6, "f7": KEY_F7, "f8": KEY_F8,
        "f9": KEY_F9, "f10": KEY_F10, "f11": KEY_F11, "f12": KEY_F12,
        "volumeup": KEY_VOLUMEUP, "volumedown": KEY_VOLUMEDOWN,
        "mute": KEY_MUTE, "playpause": KEY_PLAYPAUSE,
        "nexttrack": KEY_NEXTSONG, "prevtrack": KEY_PREVIOUSSONG,
    })
    _ALL_KEY_CODES = sorted(set(_ALL_KEY_CODES) | set(_KEY_NAME_TO_CODE.values()))

    def execute_action(action_id):
        if action_id.startswith("custom:"):
            keys = _parse_custom_combo(action_id, _KEY_NAME_TO_CODE)
            if keys:
                send_key_combo(keys)
            return
        if is_mouse_button_action(action_id):
            inject_mouse_down(action_id)
            inject_mouse_up(action_id)
            return
        if is_scroll_action(action_id):
            axis, delta = SCROLL_ACTION_DELTAS[action_id]
            flags = MOUSEEVENTF_WHEEL if axis == "vertical" else MOUSEEVENTF_HWHEEL
            inject_scroll(flags, delta)
            return
        if request_screenshot_action(action_id):
            return
        action = ACTIONS.get(action_id)
        if not action or not action["keys"]:
            return
        send_key_combo(action["keys"])


# ==================================================================
# Unsupported platform stub
# ==================================================================

else:
    MOUSEEVENTF_WHEEL  = 0x0800
    MOUSEEVENTF_HWHEEL = 0x01000

    def inject_scroll(flags, delta): pass
    def send_key_combo(keys, hold_ms=50): pass
    def send_key_state(keys, down): pass
    def send_key_press(vk): pass
    def execute_action(action_id): pass
    def inject_mouse_down(action_id): pass
    def inject_mouse_up(action_id): pass
    def is_mouse_button_action(action_id): return False

    ACTIONS = {
        "scroll_up": {
            "label": "Scroll Up",
            "keys": [],               # handled by inject_scroll, not key combo
            "category": "Scroll",
        },
        "scroll_down": {
            "label": "Scroll Down",
            "keys": [],               # handled by inject_scroll, not key combo
            "category": "Scroll",
        },
        "scroll_left": {
            "label": "Scroll Left",
            "keys": [],               # handled by inject_scroll, not key combo
            "category": "Scroll",
        },
        "scroll_right": {
            "label": "Scroll Right",
            "keys": [],               # handled by inject_scroll, not key combo
            "category": "Scroll",
        },
        "switch_scroll_mode": {
            "label": "Switch Scroll Mode (Ratchet / Free Spin)",
            "keys": [],               # handled by Engine, not key_simulator
            "category": "Scroll",
        },
        "toggle_smart_shift": {
            "label": "Toggle SmartShift",
            "keys": [],               # handled by Engine, not key_simulator
            "category": "Scroll",
        },
        "cycle_dpi": {
            "label": "Cycle DPI Presets",
            "keys": [],               # handled by Engine, not key_simulator
            "category": "Scroll",
        },
        "activate_actions_ring": {
            "label": "Actions Ring",
            "keys": [],               # handled by Engine, not key_simulator
            "category": "Other",
        },
        "none": {
            "label": "Do Nothing (Pass-through)",
            "keys": [],
            "category": "Other",
        },
    }


# ==================================================================
# Cross-platform wheel-zoom step helper
# ==================================================================

def execute_hscroll_zoom_step(action_id):
    """Send one layout-aware zoom key step for a wheel-mapped zoom action.

    ``execute_action("zoom_in"/"zoom_out")`` keeps its multi-press behavior on
    macOS for discrete gestures/buttons; wheel hscroll paces steps in the engine.
    """
    if sys.platform == "darwin" and action_id in ("zoom_in", "zoom_out"):
        if action_id == "zoom_in":
            keys = _zoom_shortcut_keys("=", kVK_ANSI_Equal)
        else:
            keys = _zoom_shortcut_keys("-", kVK_ANSI_Minus)
        send_key_combo(keys, hold_ms=0)
        return
    execute_action(action_id)
