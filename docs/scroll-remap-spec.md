# Scroll & side-wheel remapping spec

Branch: `feature/teknet` (repo `/Users/muaddib/dev/MouseControl`). Do NOT commit `.goa/`.

## Problem

User request: "scroll/side wheel: should allow remap - eg: use side to scroll like middle".

On Tecknet MS029 (`TECKNET_MS029_PROFILE`, buttons `middle`, `xbutton1`, `xbutton2`, `hscroll_left`, `hscroll_right`) the side wheel already surfaces in the UI (`MousePage.qml` `selectHScroll()` chips bound to `backend.allActions`, and hotspot `hscroll_left` with `isHScroll: true`) and the engine already maps `hscroll_left`/`hscroll_right` (`BUTTON_TO_EVENTS` in `core/config.py`, `Engine._make_hscroll_handler` -> `hook.block` + `register` -> `execute_action`). Side buttons `xbutton1`/`xbutton2` also remap to any `backend.allActions` entry.

What is missing:
1. `core/key_simulator.py` `ACTIONS` has **no wheel scroll actions**. Its `"Scroll"` category only contains HID++ hardware actions (`switch_scroll_mode`, `toggle_smart_shift`, `cycle_dpi`), and `toggle_smart_shift`/`switch_scroll_mode` are hidden on devices without `mode_shift`. So users cannot map side wheel (or side buttons) to vertical wheel scrolling like the middle/main wheel, or map buttons to scroll actions.

## Exact contracts

### 1. Scroll actions (`core/key_simulator.py`)

Add these four entries to **all four** `ACTIONS` dicts in `core/key_simulator.py` (win32, darwin, linux, and the `else` stub):

- `"scroll_up"` -> `label: "Scroll Up"`, `keys: []`, `category: "Scroll"`
- `"scroll_down"` -> `label: "Scroll Down"`, `keys: []`, `category: "Scroll"`
- `"scroll_left"` -> `label: "Scroll Left"`, `keys: []`, `category: "Scroll"`
- `"scroll_right"` -> `label: "Scroll Right"`, `keys: []`, `category: "Scroll"`

Important formatting rule: keys inside `ACTIONS` must be indented with **8 spaces** (`        "scroll_up": {`), because `tests/test_config.py` parses `ACTIONS` dicts per platform with `re.match(r'        "([a-z_]+)"\s*:', line)`.

Define at module level (before the platform `if sys.platform == ...` block, so every platform including stub exports them):

```python
MOUSEEVENTF_WHEEL = 0x0800
MOUSEEVENTF_HWHEEL = 0x01000

# Win32 WHEEL_DELTA units (120 = one notch): positive vertical = scroll up,
# positive horizontal = scroll right (matches hscroll_event_type convention).
SCROLL_ACTION_DELTAS = {
    "scroll_up": ("vertical", 120),
    "scroll_down": ("vertical", -120),
    "scroll_left": ("horizontal", -120),
    "scroll_right": ("horizontal", 120),
}


def is_scroll_action(action_id) -> bool:
    """True when action_id simulates a mouse wheel scroll step."""
    return action_id in SCROLL_ACTION_DELTAS
```

`inject_scroll(flags, delta)` already exists per platform taking `MOUSEEVENTF_WHEEL` / `MOUSEEVENTF_HWHEEL` flags:

- **Windows** (`SendInput`): keep existing implementation (`120` = one notch up; `MOUSEEVENTF_HWHEEL` positive = right, matching `hscroll_event_type`). `WH_MOUSE_LL` hook passes `INJECTED_FLAG` events untouched.
- **macOS**: keep `inject_scroll(flags, delta)` injecting `CGEventCreateScrollWheelEvent` and setting `kCGEventSourceUserData` to `_INJECTED_EVENT_MARKER` (already set — `mouse_hook_macos.py` returns injected-marker events untouched before dispatch, so no loop). Set unit to `Quartz.kCGScrollEventUnitLine` (`1`) and convert Win32 delta units (`120` per notch) to lines (e.g. `lines = max(1, round(abs(delta) / 40.0))` with sign of `delta`), passing `delta_y` for `MOUSEEVENTF_WHEEL` (`CGEventCreateScrollWheelEvent(None, unit, 1, lines)`) and `delta_x` for `MOUSEEVENTF_HWHEEL` (`CGEventCreateScrollWheelEvent(None, unit, 2, 0, lines)`).
- **Linux**: `inject_scroll` uses `_get_virtual_kbd()` to write `EV_REL`, `REL_WHEEL`/`REL_HWHEEL`, `detents`. That currently fails because `_get_virtual_kbd()` creates `UInput({ecodes.EV_KEY: ...}, ...)` **without `ecodes.EV_REL` capabilities**. Add `ecodes.EV_REL: [ecodes.REL_WHEEL, ecodes.REL_HWHEEL]` to the capabilities dict in `_get_virtual_kbd()` (check tests mocking `UInput` first). Positive `REL_WHEEL` = scroll up, positive `REL_HWHEEL` = scroll right (Linux `hscroll_event_type(value)` uses same sign convention).

In `execute_action(action_id)` for Windows, macOS and Linux: handle scroll actions alongside `is_mouse_button_action` (before `ACTIONS.get` key lookup so `keys: []` never blocks them):

```python
if is_scroll_action(action_id):
    axis, delta = SCROLL_ACTION_DELTAS[action_id]
    flags = MOUSEEVENTF_WHEEL if axis == "vertical" else MOUSEEVENTF_HWHEEL
    inject_scroll(flags, delta)
    return
```

Leave stub `else:` `execute_action` as `pass` (`is_scroll_action` is module-level so stub imports work).

### 2. Engine cooldown (`core/engine.py`)

`Engine._make_hscroll_handler` currently uses `HSCROLL_VOLUME_COOLDOWN_S` (0.06s) only for `_VOLUME_ACTIONS` and `HSCROLL_ACTION_COOLDOWN_S` (0.35s) otherwise. With 0.35s cooldown side-wheel-to-vertical-scroll feels choppy. Use the fast cooldown for scroll actions too:

```python
cooldown = (
    HSCROLL_VOLUME_COOLDOWN_S
    if action_id in _VOLUME_ACTIONS or is_scroll_action(action_id)
    else HSCROLL_ACTION_COOLDOWN_S
)
```

Import `is_scroll_action` from `core.key_simulator`. Keep `execute_action(action_id)` call in `_make_hscroll_handler` and leave `space_left`/`space_right` cooldown behaviour unchanged (`tests/test_engine.py::test_hscroll_desktop_action_uses_cooldown` must still pass).

### 3. Locale translations (`ui/locale_manager.py`)

Add to `_ACTION_TR["zh_CN"]` and `_ACTION_TR["zh_TW"]` (use `\uXXXX` escapes matching file style):

- `zh_CN`: `"Scroll Up"`: `"向上滚动"`, `"Scroll Down"`: `"向下滚动"`, `"Scroll Left"`: `"向左滚动"`, `"Scroll Right"`: `"向右滚动"`
- `zh_TW`: `"Scroll Up"`: `"向上捲動"`, `"Scroll Down"`: `"向下捲動"`, `"Scroll Left"`: `"向左捲動"`, `"Scroll Right"`: `"向右捲動"`

`"Scroll"` category is already translated (`滚轮` / `滾輪`). `_hidden_actions` in `ui/backend.py` only hides `toggle_smart_shift`/`switch_scroll_mode` (and `win_d`/`task_view` on macOS), so `scroll_up/down/left/right` automatically show in `backend.allActions` (side wheel chips) and `backend.actionCategories` (side buttons `middle`/`xbutton1`/`xbutton2` and all buttons).

### 4. Verification & delivery

- Unit tests:
  - `tests/test_key_simulator.py`: `is_scroll_action`, all four `ACTIONS` entries present with `"Scroll"` category and `keys == []` on macOS AND via `importlib.reload` for win32 (fake `ctypes.windll` `SendInput`, see `WindowsZoomActionTests`) and linux (`LinuxZoomActionTests` pattern, `addCleanup(importlib.reload, key_simulator)`); `execute_action` calls `inject_scroll` with right flags/deltas (mock `inject_scroll` for win32/linux; on macOS mock `key_simulator.inject_scroll` or `Quartz.CGEventPost`); `inject_scroll` macOS calls `CGEventCreateScrollWheelEvent` + `CGEventPost` with `_INJECTED_EVENT_MARKER`; Linux `_get_virtual_kbd` `UInput` receives `EV_REL` caps including `REL_WHEEL`/`REL_HWHEEL`.
  - `tests/test_engine.py`: `scroll_up`/`scroll_down` mapped to `hscroll_left`/`hscroll_right` use fast cooldown (e.g. fires at t=1.00 and t=1.07 but not t=1.03) while non-scroll `space_left` keeps 0.35s cooldown; handler calls `execute_action("scroll_up")`.
  - `tests/test_backend.py`: for Tecknet layout (`effective_supported_buttons` Tecknet set) `allActions` and `actionCategories` contain all four `scroll_*` actions and none are in `_hidden_actions()`; `setProfileMapping("default", "hscroll_left", "scroll_down")` / `"xbutton1"` -> `"scroll_up"` updates mapping and calls `engine.reload_mappings()`.
  - `tests/test_locale_manager.py` (optional or inline check): `LocaleManager("zh_CN").trAction("Scroll Up")` returns Chinese translation.
- Full checks before finishing: `.venv/bin/python -m unittest discover -s tests -p "test_*.py"`, `py_compile` on `git ls-files '*.py'`, PySide6 `qmllint` on `ui/qml/*.qml` (exit 0).
- Live app delivery (final micro-goal): rebuild `MOUSER_SIGN_IDENTITY="Mouser Local Code Signing" ./build_macos_app.sh`, `codesign --verify --deep --strict`, check DR still `identifier "io.github.tombadash.mouser" and certificate leaf = H"c939a19316f04f0b3200df84b3cb84906988ac18"`, stop running Mouser (pid from `ps`), reinstall `/Applications/Mouser.app` via `ditto`, relaunch with `open /Applications/Mouser.app --args --show-window`, verify log shows engine started + CGEventTap created (Accessibility grant persists across rebuild — no new permission dialog), and Tecknet MS029 connected (if BLE asleep, reconnect `TK-MS029 BT1` via Bluetooth pane like before). Push commits to `origin feature/teknet`.
