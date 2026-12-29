"""
Configuration manager — loads/saves button mappings to a JSON file.
Supports per-application profiles (for future use).
"""

import json
import os
import stat
import sys
import tempfile
from urllib.parse import quote
from core import app_catalog
from core.logi_device_catalog import (
    KEYBOARD_KEY_BUTTONS,
    KEYBOARD_KEY_LABELS,
)

if sys.platform == "darwin":
    CONFIG_DIR = os.path.join(os.path.expanduser("~"), "Library", "Application Support", "Mouser")
elif sys.platform == "linux":
    CONFIG_DIR = os.path.join(
        os.environ.get("XDG_CONFIG_HOME", os.path.join(os.path.expanduser("~"), ".config")),
        "Mouser",
    )
else:
    CONFIG_DIR = os.path.join(os.environ.get("APPDATA", os.path.expanduser("~")), "Mouser")
CONFIG_FILE = os.path.join(CONFIG_DIR, "config.json")

# Which mouse events map to which friendly button names
# Order matches the Logi Options+ diagram (top view then side view)
# Config keys are tied to *physical buttons*, not to which control happens to
# be the "primary" gesture surface on a given device:
#   "gesture"      = the physical Gesture button (thumb). It is the primary
#                    gesture control on the MX Master 3/3S/classic, and the
#                    small thumb-area button (CID 0x00C3) on the MX Master 4.
#   "actions_ring" = the MX Master 4 Sense Panel (CID 0x01A0), labeled
#                    "Actions Ring". MX Master 4 only.
# The HID layer emits a device-appropriate event family (gesture_* vs sense_*)
# so the same key means the same physical button everywhere -- see
# BUTTON_TO_EVENTS below and core/mouse_hook_base.py.
BUTTON_NAMES = {
    "middle":        "Middle button",
    "gesture":       "Gesture button",
    "xbutton1":      "Back button",
    "xbutton2":      "Forward button",
    "hscroll_left":  "Horizontal scroll",
    "hscroll_right": "Horizontal scroll right",
    "mode_shift":    "Mode shift button",
    "dpi_switch":    "DPI switch button",
    "actions_ring":  "Actions Ring",
    "thumb_button":  "Thumb button",
}

# Whole-mouse-movement swipe directions for the Gesture button (thumb).
GESTURE_SWIPE_BUTTONS = (
    "gesture_left",
    "gesture_right",
    "gesture_up",
    "gesture_down",
)
# Swipe directions for the Sense Panel ("Actions Ring") -- MX Master 4 only.
ACTIONS_RING_SWIPE_BUTTONS = (
    "actions_ring_left",
    "actions_ring_right",
    "actions_ring_up",
    "actions_ring_down",
)
# Union of both swipe sets (order: Gesture button first, then Sense Panel).
GESTURE_DIRECTION_BUTTONS = GESTURE_SWIPE_BUTTONS + ACTIONS_RING_SWIPE_BUTTONS

# Maps a swipe-set's tap button key -> its four direction keys (HID++ gesture
# and Sense Panel controls).
SWIPE_SET_FOR_TAP = {
    "gesture": GESTURE_SWIPE_BUTTONS,
    "actions_ring": ACTIONS_RING_SWIPE_BUTTONS,
}

# ── Gesture Swipe: any button as a hold-and-slide gesture pad ────────────────
# A button opts in by setting its action to the GESTURE_SWIPE_ACTION sentinel.
# It then has its own tap action ("<btn>_tap", fired on a quick tap) and four
# swipe directions ("<btn>_<direction>", fired on hold + slide). This is offered
# uniformly across every configurable button; capability is device-driven (only
# buttons the connected device advertises are shown).
#
# Two mechanisms sit behind one config model:
#   * OS_MOTION_GESTURE_OWNERS (back/forward/middle/mode_shift) capture the slide
#     from OS pointer motion, armed at the platform hook.
#   * NATIVE_GESTURE_BUTTONS (thumb Gesture button, Sense Panel) use their HID++
#     swipe recognizer; their existing "<btn>_left/right/up/down" direction keys
#     are reused and the click routes to "<btn>_tap".
GESTURE_SWIPE_ACTION = "gesture_swipe"
GESTURE_SWIPE_DIRECTIONS = ("left", "right", "up", "down")
SWIPE_CAPABLE_BUTTONS = (
    "gesture", "actions_ring", "mode_shift", "middle", "xbutton1", "xbutton2",
)
OS_MOTION_GESTURE_OWNERS = ("middle", "xbutton1", "xbutton2", "mode_shift")
NATIVE_GESTURE_BUTTONS = ("gesture", "actions_ring")

# Press-and-hold binding of the thumb Gesture button. Its own action keeps firing
# on a quick tap; holding it past the ring delay opens the Actions Ring instead.
# Only "none" and ACTIONS_RING_ACTION are meaningful values.
GESTURE_HOLD_KEY = "gesture_hold"
ACTIONS_RING_ACTION = "activate_actions_ring"

# Back-compat aliases (older references).
BUTTON_GESTURE_OWNERS = OS_MOTION_GESTURE_OWNERS
BUTTON_GESTURE_DIRECTIONS = GESTURE_SWIPE_DIRECTIONS


def swipe_direction_keys(button):
    """The four "<button>_<direction>" swipe keys for a swipe-capable button."""
    return tuple(f"{button}_{d}" for d in GESTURE_SWIPE_DIRECTIONS)


# All tap-action keys ("<btn>_tap") for every swipe-capable button.
GESTURE_SWIPE_TAP_KEYS = tuple(f"{b}_tap" for b in SWIPE_CAPABLE_BUTTONS)
# Direction keys that don't already exist as GESTURE_SWIPE_BUTTONS /
# ACTIONS_RING_SWIPE_BUTTONS above (mode_shift + the ordinary buttons).
_NEW_DIRECTION_BUTTONS = ("mode_shift", "middle", "xbutton1", "xbutton2")
GESTURE_SWIPE_NEW_DIRECTION_KEYS = tuple(
    key for b in _NEW_DIRECTION_BUTTONS for key in swipe_direction_keys(b)
)
# Every gesture key that must be seeded into each profile's mappings.
GESTURE_SWIPE_SEED_KEYS = GESTURE_SWIPE_TAP_KEYS + GESTURE_SWIPE_NEW_DIRECTION_KEYS
# Back-compat aliases.
BUTTON_GESTURE_DIRECTION_KEYS = tuple(
    key for b in ("middle", "xbutton1", "xbutton2") for key in swipe_direction_keys(b)
)
BUTTON_GESTURE_TAP_KEYS = GESTURE_SWIPE_TAP_KEYS

_SWIPE_BUTTON_LABELS = {
    "gesture": "Gesture", "actions_ring": "Actions Ring", "mode_shift": "Mode shift",
    "middle": "Middle", "xbutton1": "Back", "xbutton2": "Forward",
}
_BUTTON_GESTURE_LABELS = {
    **{
        f"{b}_{d}": f"{_SWIPE_BUTTON_LABELS[b]} swipe {d}"
        for b in _NEW_DIRECTION_BUTTONS for d in GESTURE_SWIPE_DIRECTIONS
    },
    **{f"{b}_tap": f"{_SWIPE_BUTTON_LABELS[b]} tap" for b in SWIPE_CAPABLE_BUTTONS},
}

GESTURE_SENSITIVITY_PX = (18, 25, 33, 44, 56)
GESTURE_DEFAULT_SENSITIVITY_INDEX = 1


def gesture_sensitivity_index_for(threshold_px):
    """Return the sensitivity preset index nearest to a stored px threshold."""
    return min(
        range(len(GESTURE_SENSITIVITY_PX)),
        key=lambda i: abs(GESTURE_SENSITIVITY_PX[i] - int(threshold_px)),
    )


WHEEL_DIVERT_AUTO = "auto"
WHEEL_DIVERT_OFF = "off"
WHEEL_DIVERT_VALID_VALUES: frozenset[str] = frozenset((WHEEL_DIVERT_AUTO, WHEEL_DIVERT_OFF))
WHEEL_DIVERT_DEFAULT = WHEEL_DIVERT_AUTO

_WHEEL_DIVERT_WARNED: set[str] = set()


def coerce_wheel_divert_setting(value: object) -> str:
    """Normalize a stored wheel_divert value to a valid constant."""
    if isinstance(value, str) and value in WHEEL_DIVERT_VALID_VALUES:
        return value
    key = repr(value)
    if key not in _WHEEL_DIVERT_WARNED:
        _WHEEL_DIVERT_WARNED.add(key)
        print(f"[Config] wheel_divert={key!s} is not valid; using {WHEEL_DIVERT_DEFAULT!r}")
    return WHEEL_DIVERT_DEFAULT

PROFILE_BUTTON_NAMES = {
    **BUTTON_NAMES,
    "gesture_left":       "Gesture swipe left",
    "gesture_right":      "Gesture swipe right",
    "gesture_up":         "Gesture swipe up",
    "gesture_down":       "Gesture swipe down",
    GESTURE_HOLD_KEY:     "Gesture hold",
    "actions_ring_left":  "Actions Ring swipe left",
    "actions_ring_right": "Actions Ring swipe right",
    "actions_ring_up":    "Actions Ring swipe up",
    "actions_ring_down":  "Actions Ring swipe down",
    "crown_left":         "Crown rotate left",
    "crown_right":        "Crown rotate right",
    "crown_tap":          "Crown click",
    "crown_touch":        "Crown touch",
    "crown_press_left":   "Crown click + rotate left",
    "crown_press_right":  "Crown click + rotate right",
    **{key: KEYBOARD_KEY_LABELS[key] for key in KEYBOARD_KEY_BUTTONS},
    # Per-button slide-gesture directions (back/forward/middle).
    **_BUTTON_GESTURE_LABELS,
}

# Crown defaults: rotate = volume, click = play/pause, click+rotate = track skip.
# Touch defaults to none (opt-in) to avoid accidental triggers from resting a
# finger on the crown.
CRAFT_CROWN_DEFAULTS = {
    "crown_left":        "volume_down",
    "crown_right":       "volume_up",
    "crown_tap":         "play_pause",
    "crown_touch":       "none",
    "crown_press_left":  "prev_track",
    "crown_press_right": "next_track",
}

# Top-row keys default to "none": Mouser leaves them native until remapped.
KEYBOARD_KEY_DEFAULTS = {key: "none" for key in KEYBOARD_KEY_BUTTONS}

# Maps config button keys to the DeviceEvent types they correspond to.
# The Gesture button (thumb) uses the gesture_* family; the Sense Panel
# ("Actions Ring", MX4 only) uses the sense_* family. See BUTTON_NAMES for
# why the key names differ from the historical "primary gesture" wiring.
BUTTON_TO_EVENTS = {
    "middle":             ("middle_down", "middle_up"),
    # Gesture button (thumb)
    "gesture":            ("gesture_click",),
    "gesture_left":       ("gesture_swipe_left",),
    "gesture_right":      ("gesture_swipe_right",),
    "gesture_up":         ("gesture_swipe_up",),
    "gesture_down":       ("gesture_swipe_down",),
    "xbutton1":           ("xbutton1_down", "xbutton1_up"),
    "xbutton2":           ("xbutton2_down", "xbutton2_up"),
    "hscroll_left":       ("hscroll_left",),
    "hscroll_right":      ("hscroll_right",),
    "mode_shift":         ("mode_shift_down", "mode_shift_up"),
    "dpi_switch":         ("dpi_switch_down", "dpi_switch_up"),
    # Sense Panel ("Actions Ring", MX Master 4)
    "actions_ring":       ("sense_click",),
    "actions_ring_left":  ("sense_swipe_left",),
    "actions_ring_right": ("sense_swipe_right",),
    "actions_ring_up":    ("sense_swipe_up",),
    "actions_ring_down":  ("sense_swipe_down",),
    "thumb_button":       ("thumb_button_down", "thumb_button_up"),
    # Logitech Craft crown
    "crown_left":         ("crown_left",),
    "crown_right":        ("crown_right",),
    "crown_tap":          ("crown_tap",),
    "crown_touch":        ("crown_touch",),
    "crown_press_left":   ("crown_press_left",),
    "crown_press_right":  ("crown_press_right",),
    # Each keyboard top-row key is a single-fire control whose event type equals
    # its button key.
    **{key: (key,) for key in KEYBOARD_KEY_BUTTONS},
}

# Hold (press-and-hold) events, used to drive the Actions Ring overlay when a
# button's tap action is "activate_actions_ring".
BUTTON_HOLD_EVENTS = {
    "gesture":      ("gesture_button_down", "gesture_button_up"),
    "actions_ring": ("sense_button_down", "sense_button_up"),
}

# Several native actions (app_expose, mission_control, show_desktop, launchpad)
# exist only in the macOS ACTIONS table. DEFAULT_CONFIG is shared across all
# platforms, so the platform-varying defaults are built per OS to avoid seeding
# Windows/Linux installs with actions their key simulator cannot execute.
def _default_gesture_action(platform=None):
    platform = platform or sys.platform
    return "app_expose" if platform == "darwin" else "task_view"


def _default_actions_ring_slots(platform=None):
    platform = platform or sys.platform
    if platform == "darwin":
        return ["mission_control", "play_pause", "show_desktop", "launchpad"]
    return ["task_view", "play_pause", "win_d", "screenshot_region_clip"]


DEFAULT_CONFIG = {
    "version": 12,
    "active_profile": "default",
    "profiles": {
        "default": {
            "label": "Default (All Apps)",
            "apps": [],          # empty = all apps (fallback profile)
            "mappings": {
                "middle": "none",
                # Gesture button (thumb) — app overview by default on the MX4
                # (App Exposé on macOS, Task View elsewhere).
                "gesture": _default_gesture_action(),
                "gesture_left": "none",
                "gesture_right": "none",
                "gesture_up": "none",
                "gesture_down": "none",
                "xbutton1": "mouse_back_click",     # Back (Mouse Button 4)
                "xbutton2": "mouse_forward_click",  # Forward (Mouse Button 5)
                "hscroll_left": "none",             # pass-through
                "hscroll_right": "none",            # pass-through
                "mode_shift": "switch_scroll_mode",
                # Sense Panel ("Actions Ring", MX4) — activates the ring.
                "actions_ring": "activate_actions_ring",
                "actions_ring_left": "none",
                "actions_ring_right": "none",
                "actions_ring_up": "none",
                "actions_ring_down": "none",
                # Gesture Swipe: any button is a plain action until set to
                # "gesture_swipe"; these keys hold its per-direction actions and
                # in-gesture tap action when it is. (gesture_*/actions_ring_*
                # direction keys are declared above; here we add mode_shift's
                # and every button's "_tap" key.)
                **{key: "none" for key in GESTURE_SWIPE_SEED_KEYS},
                "thumb_button": "none",
                "actions_ring_slots": _default_actions_ring_slots(),
                # Logitech Craft crown (only used when a Craft is connected).
                **CRAFT_CROWN_DEFAULTS,
                # Keyboard top-row keys: native until the user remaps them.
                **KEYBOARD_KEY_DEFAULTS,
            },
            "button_haptic": {},  # per-button haptic override; absent key = enabled (True)
        }
    },
    "settings": {
        "start_minimized": True,
        "start_at_login": False,
        "hscroll_threshold": 0.1,
        "invert_hscroll": False,  # swap horizontal scroll directions
        "invert_vscroll": False,  # swap vertical scroll directions
        "dpi": 1000,              # pointer speed / DPI setting
        "smart_shift_mode": "ratchet",
        "smart_shift_enabled": False,
        "smart_shift_threshold": 25,
        "scroll_force": 50,     # 1-100, ratchet firmness (enhanced 0x2111 devices only)
        "crown_smooth": False,    # Craft crown feel: False=ratchet, True=smooth (global fallback)
        # Keyboard backlight (Craft/MX Keys, HID++ 0x1982). Brightness isn't
        # software-settable on the Craft, so this only toggles on/off: when on,
        # dark theme = backlight on, light theme = off.
        "backlight_follow_theme": False,
        "gesture_threshold": GESTURE_SENSITIVITY_PX[GESTURE_DEFAULT_SENSITIVITY_INDEX],
        "gesture_commit_window_ms": 400,
        "gesture_settle_ms": 90,
        "gesture_cross_ratio": 0.5,
        "appearance_mode": "system",
        "debug_mode": False,
        "device_layout_overrides": {},
        "language": "en",
        "haptic_level": 2,          # 0=subtle, 1=low, 2=medium, 3=high
        "haptic_enabled": True,     # global haptic on/off
        "action_haptic": [],        # action IDs that fire haptic on press; empty = opt-in
        "button_haptic": [],        # button keys that fire haptic on press; empty = opt-in
        "haptic_dedup": True,       # True = deduplicate pulses within 100ms window
        "ignore_trackpad": True,
        "screenshot_directory": "",
        "wheel_divert": WHEEL_DIVERT_DEFAULT,
        "check_for_updates": True,
        "update_check_state": {},
        "battery_state": {},
        "force_sensitivity": None,
        "actions_ring_hold_ms": 250,
        "actions_ring_hover_haptic": True,
        "actions_ring_use_global": True,
        "actions_ring_slots": _default_actions_ring_slots(),
    },
}

# Known applications for per-app profiles
# Note: Modern UWP apps appear as their package exe (e.g. Microsoft.Media.Player.exe)
# thanks to ApplicationFrameHost child-window resolution in app_detector.py.
# icon values must match filenames in images/ (without extension for png,
# or with extension for non-png like .webp)
KNOWN_APPS = {
    # Windows apps
    "msedge.exe":                {"label": "Microsoft Edge",       "icon": ""},
    "chrome.exe":                {"label": "Google Chrome",        "icon": "chrom"},
    "Microsoft.Media.Player.exe":{"label": "Windows Media Player", "icon": "media.webp"},
    "wmplayer.exe":              {"label": "Windows Media Player (Classic)", "icon": "media.webp"},
    "vlc.exe":                   {"label": "VLC Media Player",     "icon": "VLC"},
    "Code.exe":                  {"label": "Visual Studio Code",   "icon": "VSCODE"},
    # macOS apps (executable names from NSWorkspace)
    "Safari":                    {"label": "Safari",               "icon": ""},
    "Google Chrome":             {"label": "Google Chrome",        "icon": "chrom"},
    "VLC":                       {"label": "VLC Media Player",     "icon": "VLC"},
    "Code":                      {"label": "Visual Studio Code",   "icon": "VSCODE"},
    "Finder":                    {"label": "Finder",               "icon": ""},
}


def get_icon_for_exe(exe_name: str) -> str:
    """Return an image:// URL for the app icon, or '' if unavailable."""
    if not exe_name:
        return ""
    # Full path on disk → extract icon via SystemIconProvider
    if os.path.isabs(exe_name) and os.path.exists(exe_name):
        encoded = quote(exe_name.replace("\\", "/"), safe="/:")
        return f"image://systemicons/{encoded}"
    # Exe name / label → look up installed path via app catalog
    entry = app_catalog.resolve_app_spec(exe_name)
    if entry:
        path = entry.get("path", "")
        if path and os.path.exists(path):
            encoded = quote(path.replace("\\", "/"), safe="/:")
            return f"image://systemicons/{encoded}"
    return ""


def ensure_config_dir():
    os.makedirs(CONFIG_DIR, mode=0o700, exist_ok=True)


def load_config():
    """Load config from disk, or return defaults if none exists."""
    ensure_config_dir()
    if os.path.exists(CONFIG_FILE):
        try:
            with open(CONFIG_FILE, "r", encoding="utf-8") as f:
                cfg = json.load(f)
            # Merge any missing keys from default
            cfg = _migrate(cfg)
            cfg = _merge_defaults(cfg, DEFAULT_CONFIG)
            cfg = _validate_types(cfg, DEFAULT_CONFIG)
            return cfg
        except Exception as e:
            print(f"[Config] Error loading config: {e}")
    return json.loads(json.dumps(DEFAULT_CONFIG))  # deep copy


def _atomic_write_json(path, obj):
    """Write a JSON object to *path* atomically with restrictive permissions."""
    ensure_config_dir()
    target_path = os.path.realpath(path)
    target_dir = os.path.dirname(target_path) or CONFIG_DIR
    fd, tmp_path = tempfile.mkstemp(suffix=".tmp", dir=target_dir)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(obj, f, indent=2)
            f.flush()
            os.fsync(f.fileno())
        if sys.platform != "win32":
            os.chmod(tmp_path, stat.S_IRUSR | stat.S_IWUSR)
        os.replace(tmp_path, target_path)
    except BaseException:
        try:
            os.unlink(tmp_path)
        except OSError:
            pass
        raise


def save_config(cfg):
    """Persist config to disk via atomic write with restrictive permissions."""
    _atomic_write_json(CONFIG_FILE, cfg)



def get_active_mappings(cfg):
    """Return the mappings dict for the currently active profile."""
    profile_name = cfg.get("active_profile", "default")
    profiles = cfg.get("profiles", {})
    profile = profiles.get(profile_name, profiles.get("default", {}))
    return profile.get("mappings", DEFAULT_CONFIG["profiles"]["default"]["mappings"])


def gesture_hold_opens_ring(mappings):
    """True when holding the Gesture button opens the ring while a tap keeps its
    own action. Gesture Swipe already uses the hold to read a direction, and a
    button that is itself the ring trigger needs no second binding."""
    return (
        mappings.get(GESTURE_HOLD_KEY) == ACTIONS_RING_ACTION
        and mappings.get("gesture", "none")
        not in (GESTURE_SWIPE_ACTION, ACTIONS_RING_ACTION)
    )


def ring_trigger_buttons(mappings):
    """Buttons that open the Actions Ring in ``mappings``, by tap or by hold."""
    buttons = [
        key for key, action in mappings.items()
        if key != GESTURE_HOLD_KEY and action == ACTIONS_RING_ACTION
    ]
    if gesture_hold_opens_ring(mappings):
        buttons.append("gesture")
    return buttons


def button_gesture_owners(cfg, device_buttons=None):
    """OS-motion gesture owners: buttons (back/forward/middle/mode_shift) whose
    active-profile action is the GESTURE_SWIPE_ACTION sentinel. These are armed
    at the platform hook (the native gesture/ring controls use their HID
    recognizer instead -- see native_gesture_swipe_active).

    When ``device_buttons`` is given, restrict to buttons the connected device
    actually advertises -- the device-driven capability gate.
    """
    mappings = get_active_mappings(cfg)
    owners = {
        owner for owner in OS_MOTION_GESTURE_OWNERS
        if mappings.get(owner, "none") == GESTURE_SWIPE_ACTION
    }
    if device_buttons is not None:
        owners &= set(device_buttons)
    return owners


def native_gesture_swipe_active(cfg, button):
    """True when a native HID++ control (thumb Gesture button / Sense Panel) is
    in Gesture Swipe mode (its action is the sentinel)."""
    return get_active_mappings(cfg).get(button, "none") == GESTURE_SWIPE_ACTION


def button_gesture_bindings_for(cfg, owner):
    """Return ``{left: action_id, right: ..., up: ..., down: ...}`` for a button."""
    mappings = get_active_mappings(cfg)
    return {
        direction: mappings.get(f"{owner}_{direction}", "none")
        for direction in GESTURE_SWIPE_DIRECTIONS
    }


def button_gesture_tap_action(cfg, owner):
    """Return the action a quick tap fires while ``owner`` is in gesture mode."""
    return get_active_mappings(cfg).get(f"{owner}_tap", "none")


def set_mapping(cfg, button, action_id, profile=None):
    """Set a mapping for a button in the given profile (or active profile)."""
    if profile is None:
        profile = cfg.get("active_profile", "default")
    cfg["profiles"].setdefault(profile, {
        "label": profile,
        "mappings": dict(DEFAULT_CONFIG["profiles"]["default"]["mappings"]),
    })
    cfg["profiles"][profile]["mappings"][button] = action_id
    save_config(cfg)
    return cfg


def create_profile(cfg, name, label=None, copy_from="default", apps=None):
    """Create a new profile, optionally copying from an existing one."""
    if label is None:
        label = name
    source = cfg["profiles"].get(copy_from, cfg["profiles"].get("default", {}))
    cfg["profiles"][name] = {
        "label": label,
        "apps": apps if apps is not None else [],
        "mappings": dict(source.get("mappings", {})),
        "button_haptic": dict(source.get("button_haptic", {})),
    }
    save_config(cfg)
    return cfg


# Curated list of actions that may fire haptic feedback on button press.
# Other actions (text editing, raw scroll, mouse buttons, etc.) never trigger
# haptic regardless of mapping. Order here is the order shown in the picker UI.
HAPTIC_ELIGIBLE_ACTIONS = [
    "switch_scroll_mode",
    "toggle_smart_shift",
    "cycle_dpi",
    "volume_mute",
    "play_pause",
    "next_track",
    "prev_track",
    "task_view",
    "alt_tab",
    "alt_shift_tab",
    "win_d",
]


def action_haptic_enabled(cfg, action_id):
    """True if haptic should fire when action_id executes via a button press."""
    return action_id in cfg.get("settings", {}).get("action_haptic", [])


def set_action_haptic(cfg, action_id, enabled):
    """Add or remove action_id from the global per-action haptic allowlist."""
    lst = cfg.setdefault("settings", {}).setdefault("action_haptic", [])
    if enabled:
        if action_id not in lst:
            lst.append(action_id)
    else:
        if action_id in lst:
            lst.remove(action_id)
    save_config(cfg)
    return cfg


def button_haptic_enabled(cfg, button_key):
    """True if haptic should fire when button_key is pressed."""
    return button_key in cfg.get("settings", {}).get("button_haptic", [])


def set_button_haptic(cfg, button_key, enabled):
    """Add or remove button_key from the global per-button haptic allowlist."""
    lst = cfg.setdefault("settings", {}).setdefault("button_haptic", [])
    if enabled:
        if button_key not in lst:
            lst.append(button_key)
    else:
        if button_key in lst:
            lst.remove(button_key)
    save_config(cfg)
    return cfg


def delete_profile(cfg, name):
    """Delete a profile (cannot delete 'default')."""
    if name == "default":
        return cfg
    cfg["profiles"].pop(name, None)
    if cfg["active_profile"] == name:
        cfg["active_profile"] = "default"
    save_config(cfg)
    return cfg


def resolve_app_for_config(spec: str):
    """Resolve an app identifier/path into a catalog entry with aliases."""
    return app_catalog.resolve_app_spec(spec)


def get_profile_crown_smooth(cfg, profile_name=None):
    """Resolve the crown feel (True=smooth, False=ratchet) for a profile.

    A profile may carry its own ``crown_smooth``; if absent it inherits the
    global ``settings.crown_smooth`` fallback.
    """
    if profile_name is None:
        profile_name = cfg.get("active_profile", "default")
    global_default = bool(cfg.get("settings", {}).get("crown_smooth", False))
    profile = cfg.get("profiles", {}).get(profile_name, {})
    value = profile.get("crown_smooth")
    if value is None:
        return global_default
    return bool(value)


def set_profile_crown_smooth(cfg, smooth, profile_name=None):
    """Persist a per-profile crown feel. For 'default' this also updates the
    global fallback so existing single-profile setups behave unchanged."""
    if profile_name is None:
        profile_name = cfg.get("active_profile", "default")
    profile = cfg.setdefault("profiles", {}).setdefault(profile_name, {
        "label": profile_name,
        "apps": [],
        "mappings": dict(DEFAULT_CONFIG["profiles"]["default"]["mappings"]),
    })
    profile["crown_smooth"] = bool(smooth)
    if profile_name == "default":
        cfg.setdefault("settings", {})["crown_smooth"] = bool(smooth)
    save_config(cfg)
    return cfg


def _dedupe_specs(candidates) -> list[str]:
    result = []
    seen = set()
    for candidate in candidates:
        if not candidate:
            continue
        candidate = str(candidate)
        key = candidate.casefold()
        if key in seen:
            continue
        seen.add(key)
        result.append(candidate)
    return result


def _identity_specs(app_identity: tuple[str, ...] | None) -> list[str]:
    return _dedupe_specs(app_identity or ())


def _configured_app_specs(app_spec: str | None) -> list[str]:
    return _dedupe_specs((app_spec,) if app_spec else ())


def _app_identity_aliases(spec: str) -> set[str]:
    if not spec:
        return set()
    entry = resolve_app_for_config(spec)
    if not entry:
        return {spec.casefold()}
    aliases = [entry.get("id", ""), *entry.get("aliases", [])]
    return {alias.casefold() for alias in aliases if alias}


def get_profile_for_app_identity(cfg, app_identity: tuple[str, ...] | None) -> str:
    """
    Return the profile name that matches an app identity, or 'default'.

    ``app_identity`` is an ordered tuple of identifiers. Identifiers are matched
    most-specific first, allowing a nested app profile to win before falling
    back to its host app profile.
    """
    identities = _identity_specs(app_identity)
    if not identities:
        return "default"

    alias_cache = {}

    def aliases_for(spec: str) -> set[str]:
        key = spec.casefold()
        if key not in alias_cache:
            alias_cache[key] = _app_identity_aliases(spec)
        return alias_cache[key]

    profiles = list(cfg.get("profiles", {}).items())
    for identity in identities:
        aliases = aliases_for(identity)
        for pname, pdata in profiles:
            for app in pdata.get("apps", []):
                for app_spec in _configured_app_specs(app):
                    if aliases & aliases_for(app_spec):
                        return pname
    return "default"


def _migrate(cfg):
    """Migrate config from older versions to current."""
    version = cfg.get("version", 1)
    if version < 2:
        # v1 → v2:  add 'apps' list to each profile, new settings keys
        for pdata in cfg.get("profiles", {}).values():
            pdata.setdefault("apps", [])
        cfg.setdefault("settings", {})
        cfg["settings"].setdefault("invert_hscroll", False)
        cfg["settings"].setdefault("invert_vscroll", False)
        cfg["settings"].setdefault("dpi", 1000)
        cfg["version"] = 2

    if version < 3:
        settings = cfg.setdefault("settings", {})
        settings.setdefault(
            "gesture_threshold",
            GESTURE_SENSITIVITY_PX[GESTURE_DEFAULT_SENSITIVITY_INDEX],
        )
        for pdata in cfg.get("profiles", {}).values():
            mappings = pdata.setdefault("mappings", {})
            mappings.setdefault("gesture", "none")
            for key in GESTURE_DIRECTION_BUTTONS:
                mappings.setdefault(key, "none")
        cfg["version"] = 3

    if version < 4:
        settings = cfg.setdefault("settings", {})
        settings.setdefault("device_layout_overrides", {})
        cfg["version"] = 4

    if version < 5:
        settings = cfg.setdefault("settings", {})
        if "start_at_login" not in settings and "start_with_windows" in settings:
            settings["start_at_login"] = bool(settings["start_with_windows"])
        else:
            settings.setdefault("start_at_login", False)
        settings.pop("start_with_windows", None)
        cfg["version"] = 5

    if version < 6:
        for pdata in cfg.get("profiles", {}).values():
            mappings = pdata.setdefault("mappings", {})
            mappings.setdefault("mode_shift", "none")
        cfg["version"] = 6

    if version < 7:
        # v6 defaulted mode_shift to "none"; remap to "toggle_smart_shift" so the
        # physical SmartShift button behind the scroll wheel works out of the box.
        # Users who explicitly want no action can set it back to "none" in the UI.
        for pdata in cfg.get("profiles", {}).values():
            mappings = pdata.setdefault("mappings", {})
            if mappings.get("mode_shift") == "none":
                mappings["mode_shift"] = "toggle_smart_shift"
        cfg["version"] = 7

    if version < 8:
        # v7 defaulted mode_shift to "toggle_smart_shift" (SmartShift on/off toggle).
        # The better default matches Logi Options+: switch ratchet ↔ free-spin.
        # Upgrade "toggle_smart_shift" → "switch_scroll_mode" for all profiles.
        # Users who prefer the old toggle can reassign it in the UI.
        for pdata in cfg.get("profiles", {}).values():
            mappings = pdata.setdefault("mappings", {})
            if mappings.get("mode_shift") == "toggle_smart_shift":
                mappings["mode_shift"] = "switch_scroll_mode"
        cfg["version"] = 8

    if version < 9:
        # v8 -> v9: add Actions Ring button mapping for MX Master 4,
        # add haptic feedback level setting, and add ignore_trackpad setting.
        for pdata in cfg.get("profiles", {}).values():
            mappings = pdata.setdefault("mappings", {})
            mappings.setdefault("actions_ring", "none")
        settings = cfg.setdefault("settings", {})
        settings.setdefault("haptic_level", 2)
        settings.setdefault("ignore_trackpad", True)
        cfg["version"] = 9

    if version < 10:
        # v9 -> v10: MX Master 4 schema.
        #
        # v9 was the last public release. Everything above it was developed on
        # the MX Master 4 branch and never shipped, so the entire pre-release
        # chain (unreleased schema versions 10-20) is squashed into this single
        # step. Anyone running an intermediate pre-release build should reset
        # their config; see the PR notes.
        settings = cfg.setdefault("settings", {})
        # Stroke-aware gesture recognizer params.
        settings.setdefault("gesture_commit_window_ms", 400)
        settings.setdefault("gesture_settle_ms", 90)
        settings.setdefault("gesture_cross_ratio", 0.5)
        # Dual-CID model: firmware wheel divert.
        settings.setdefault("wheel_divert", WHEEL_DIVERT_DEFAULT)
        # Haptic feedback: level, global toggle, allowlists, dedup.
        settings.setdefault("haptic_level", 2)
        settings.setdefault("haptic_enabled", True)
        settings.setdefault("action_haptic", [])
        settings.setdefault("button_haptic", [])
        settings.setdefault("haptic_dedup", True)
        # Force-sensing button sensitivity (None = device default).
        settings.setdefault("force_sensitivity", None)
        # Actions Ring overlay hold threshold.
        settings.setdefault("actions_ring_hold_ms", 250)
        # hscroll_threshold moved from the old integer default (1) to 0.1.
        if settings.get("hscroll_threshold") == 1:
            settings["hscroll_threshold"] = 0.1
        # The Actions Ring overlay lived behind a transient "actions_ring_mode"
        # setting on some pre-release builds; fold it into the actions_ring
        # mapping. Ring activation lives on the Sense Panel (config key
        # "actions_ring"), NOT the thumb Gesture button (config key "gesture").
        old_mode = settings.pop("actions_ring_mode", "ring")
        for pdata in cfg.get("profiles", {}).values():
            mappings = pdata.setdefault("mappings", {})
            mappings.setdefault("thumb_button", "none")
            mappings.setdefault("actions_ring_slots", _default_actions_ring_slots())
            # The v8->v9 step seeds actions_ring="none"; overwrite it so the ring
            # is activated from the Sense Panel by default. "disabled" turns it
            # off; "simple" keeps any real action the user already assigned.
            if old_mode == "disabled":
                mappings["actions_ring"] = "none"
            elif old_mode != "simple":
                mappings["actions_ring"] = "activate_actions_ring"
            pdata.setdefault("button_haptic", {})
        cfg["version"] = 10

    if version < 11:
        # v10 -> v11: scroll force (ratchet firmness) for enhanced
        # SmartShift (0x2111) devices.
        settings = cfg.setdefault("settings", {})
        settings.setdefault("scroll_force", 50)
        cfg["version"] = 11

    if version < 12:
        # v11 -> v12: Logitech keyboard support (Craft crown + top-row keys).
        # Fork builds based on Mouser 3.7.0 shipped this step as v11, the
        # number upstream then used for scroll force. Every write below is a
        # setdefault or a rename, so running it again on such a config is a
        # no-op, and scroll_force is filled in by the defaults at the end.
        for pdata in cfg.get("profiles", {}).values():
            mappings = pdata.setdefault("mappings", {})
            # Crown: rotate = volume, click = play/pause, click+rotate = track
            # skip, touch = opt-in.
            for btn, action in CRAFT_CROWN_DEFAULTS.items():
                mappings.setdefault(btn, action)
            # Pre-release builds named the per-key button ids craft_*; rename
            # them to kbd_* so existing remaps survive.
            for old_key in [k for k in mappings if k.startswith("craft_")]:
                new_key = "kbd_" + old_key[len("craft_"):]
                mappings.setdefault(new_key, mappings.pop(old_key))
            # Top-row keyboard keys: native until the user remaps them.
            for btn, action in KEYBOARD_KEY_DEFAULTS.items():
                mappings.setdefault(btn, action)
        settings = cfg.setdefault("settings", {})
        settings.setdefault("crown_smooth", False)
        settings.setdefault("backlight_follow_theme", False)
        cfg["version"] = 12

    cfg.setdefault("settings", {})
    cfg["settings"].setdefault("appearance_mode", "system")
    cfg["settings"].setdefault("debug_mode", False)
    cfg["settings"].setdefault("device_layout_overrides", {})
    cfg["settings"].setdefault("language", "en")
    cfg["settings"].setdefault("ignore_trackpad", True)
    cfg["settings"].setdefault("scroll_force", 50)
    cfg["settings"].setdefault("screenshot_directory", "")
    cfg["settings"].setdefault("check_for_updates", True)
    cfg["settings"].setdefault("update_check_state", {})
    cfg["settings"].setdefault("crown_smooth", False)
    cfg["settings"].setdefault("backlight_follow_theme", False)
    cfg["settings"]["wheel_divert"] = coerce_wheel_divert_setting(
        cfg["settings"].get("wheel_divert", WHEEL_DIVERT_DEFAULT)
    )

    # Always migrate old wmplayer.exe → Microsoft.Media.Player.exe in profile apps
    for pdata in cfg.get("profiles", {}).values():
        apps = pdata.get("apps", [])
        for i, a in enumerate(apps):
            if a.lower() == "wmplayer.exe":
                apps[i] = "Microsoft.Media.Player.exe"

    # Actions Ring: slot contents can be global (one ring for every app) or
    # per-app.  Seed the global list from the Default profile the first time
    # so existing configs keep their current ring.
    settings = cfg.setdefault("settings", {})
    settings.setdefault("actions_ring_use_global", True)
    if "actions_ring_slots" not in settings:
        default_slots = (
            cfg.get("profiles", {})
            .get("default", {})
            .get("mappings", {})
            .get("actions_ring_slots")
        )
        settings["actions_ring_slots"] = (
            list(default_slots) if default_slots
            else _default_actions_ring_slots()
        )

    # Gesture Swipe unification:
    #  1. Seed every gesture key ("<btn>_tap" and the mode_shift/ordinary-button
    #     direction keys) to "none" so old configs load cleanly.
    #  2. Migrate the pre-unification native gesture/ring model: a thumb Gesture
    #     button or Sense Panel whose tap was "Do Nothing" with a swipe direction
    #     bound used to mean "swipes active". Convert that to the sentinel model
    #     (action = "gesture_swipe", tap moved to "<btn>_tap"="none") so those
    #     swipes keep firing under the unified scheme.
    for pdata in cfg.get("profiles", {}).values():
        mappings = pdata.setdefault("mappings", {})
        for key in GESTURE_SWIPE_SEED_KEYS:
            mappings.setdefault(key, "none")
        for btn in NATIVE_GESTURE_BUTTONS:
            if mappings.get(btn, "none") == "none" and any(
                mappings.get(k, "none") != "none" for k in swipe_direction_keys(btn)
            ):
                mappings[btn] = GESTURE_SWIPE_ACTION
                mappings.setdefault(f"{btn}_tap", "none")

    return cfg


def _merge_defaults(cfg, defaults):
    """Recursively merge missing keys from defaults into cfg."""
    for key, val in defaults.items():
        if key not in cfg:
            cfg[key] = val
        elif isinstance(val, dict) and isinstance(cfg.get(key), dict):
            _merge_defaults(cfg[key], val)
    return cfg



def _is_compatible_type(value, default_val):
    """Return True for values that are safe despite differing exact types."""
    return (
        isinstance(default_val, float)
        and isinstance(value, int)
        and not isinstance(value, bool)
    )


def _validate_types(cfg, defaults, path=""):
    """Reset values whose type doesn't match the defaults template."""
    for key, default_val in defaults.items():
        if key not in cfg:
            continue
        if default_val is None:
            continue
        if isinstance(default_val, dict):
            if isinstance(cfg[key], dict):
                _validate_types(cfg[key], default_val, f"{path}.{key}")
            else:
                print(f"[Config] Type mismatch at {path}.{key}: "
                      f"expected dict, got {type(cfg[key]).__name__}")
                cfg[key] = json.loads(json.dumps(default_val))
        elif _is_compatible_type(cfg[key], default_val):
            continue
        elif not isinstance(cfg[key], type(default_val)):
            print(f"[Config] Type mismatch at {path}.{key}: "
                  f"expected {type(default_val).__name__}, "
                  f"got {type(cfg[key]).__name__}")
            cfg[key] = default_val
    return cfg
