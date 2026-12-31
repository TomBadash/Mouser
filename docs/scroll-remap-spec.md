# Scroll actions and vertical scroll wheel remapping

This document describes cross-platform wheel-scroll remapping: assigning wheel
scroll steps to buttons (the **Scroll** action category) and optionally
remapping the mouse's vertical scroll wheel directions themselves
(`vscroll_up` / `vscroll_down`).

Default behavior is unchanged: `vscroll_up` and `vscroll_down` default to
`"none"`, in which case the engine neither blocks nor registers handlers for
them, so normal vertical scrolling, `invert_vscroll`, and `shift_wheel_hscroll`
continue to work exactly as before.

## 1. Scroll actions (`core/key_simulator.py`)

Four actions are registered in every platform `ACTIONS` dict (win32, darwin,
linux, and the fallback stub), under category `"Scroll"` with `keys: []`:

| Action ID | Label | Axis | Delta (Win32 `WHEEL_DELTA` units) |
|---|---|---|---|
| `scroll_up` | Scroll Up | `vertical` | `120` |
| `scroll_down` | Scroll Down | `vertical` | `-120` |
| `scroll_left` | Scroll Left | `horizontal` | `-120` |
| `scroll_right` | Scroll Right | `horizontal` | `120` |

Direction convention matches `mouse_hook_types`: positive vertical delta is
scroll up and positive horizontal delta is scroll right.

Module-level helpers:

- `SCROLL_ACTION_DELTAS`: maps action id to `(axis, delta)`.
- `is_scroll_action(action_id) -> bool`: True for the four scroll actions.

`execute_action` handles `is_scroll_action(action_id)` before key-combo lookup
so `keys: []` never blocks them, calling `inject_scroll(flags, delta)` with
`MOUSEEVENTF_WHEEL` (vertical) or `MOUSEEVENTF_HWHEEL` (horizontal):

- **Windows**: `inject_scroll` uses `SendInput` with `WHEEL_DELTA` units
  (120 = one notch). The `WH_MOUSE_LL` hook ignores events carrying
  `INJECTED_FLAG`, preventing feedback loops.
- **macOS**: `inject_scroll` converts Win32 units (120 per notch) to line
  units (`kCGScrollEventUnitLine`, 3 lines per notch, minimum 1 line with the
  delta's sign for non-zero deltas) via `CGEventCreateScrollWheelEvent`, and
  sets `kCGEventSourceUserData` to `_INJECTED_EVENT_MARKER`. The macOS event
  tap returns marked events untouched before dispatch.
- **Linux**: `inject_scroll` writes `EV_REL` `REL_WHEEL` / `REL_HWHEEL` detents
  on the virtual uinput keyboard. `_get_virtual_kbd()` therefore declares
  `ecodes.EV_REL: [ecodes.REL_WHEEL, ecodes.REL_HWHEEL]` alongside `EV_KEY`.
  Loop safety: evdev mouse selection requires `REL_X`, `REL_Y`, and a mouse
  button capability, none of which the virtual keyboard exposes.

Ring metadata (`ui/actions_ring_overlay.py`): each of the four actions has a
short label in `RING_LABEL_MAP` and an existing scroll/arrow icon in
`RING_ICON_MAP` so the Actions Ring and action pickers can display them.

## 2. Fast cooldown for scroll actions (`core/engine.py`)

`Engine._make_hscroll_handler` normally applies a 0.35 s cooldown
(`HSCROLL_ACTION_COOLDOWN_S`) so desktop/shortcut actions do not fire on every
wheel tick, while volume actions use the fast 0.06 s cooldown
(`HSCROLL_VOLUME_COOLDOWN_S`). Scroll actions (`is_scroll_action(action_id)`)
also use the fast 0.06 s cooldown so mapping the side wheel to vertical
scrolling feels continuous:

```python
cooldown = (
    HSCROLL_VOLUME_COOLDOWN_S
    if action_id in _VOLUME_ACTIONS or is_scroll_action(action_id)
    else HSCROLL_ACTION_COOLDOWN_S
)
```

Non-scroll actions keep the existing 0.35 s cooldown unchanged.

## 3. Vertical scroll wheel events

- `core/mouse_hook_types.py`: `MouseEvent.VSCROLL_UP = "vscroll_up"`,
  `MouseEvent.VSCROLL_DOWN = "vscroll_down"`, and `vscroll_event_type(delta)`
  returning `"vscroll_up"` for `delta > 0`, `"vscroll_down"` for `delta < 0`,
  and `""` for `0`. All platforms report positive vertical deltas for
  scrolling up.
- `core/config.py`: `vscroll_up` / `vscroll_down` are added to
  `PROFILE_BUTTON_NAMES` and `BUTTON_TO_EVENTS`, and to
  `DEFAULT_CONFIG["profiles"]["default"]["mappings"]` with value `"none"`.
  They are deliberately **not** in `BUTTON_NAMES`, so button lists and
  per-button haptic lists are unchanged. `load_config()` merges defaults into
  existing configs without a version bump.
- `ui/backend.py`: `_augment_with_button_gesture_keys` exposes `vscroll_up` and
  `vscroll_down` in `getProfileMappings` for any device with a `middle` button,
  and `_HAPTIC_BUTTON_EXCLUDE` excludes them from haptic lists.
- `core/engine.py` `_setup_hooks`: when an action is mapped (`action_id !=
  "none"`), both `"hscroll"` and `"vscroll"` event types register
  `_make_hscroll_handler(action_id)` and block their event type.

### Platform wheel hooks

Each hook maps vertical wheel events to `vscroll_up`/`vscroll_down` and blocks
the original event only when the corresponding event type is in
`self._blocked_events`:

- **macOS** (`core/mouse_hook_macos.py`): reads fixed-point axis-1 delta
  (`kCGScrollWheelEventFixedPtDeltaAxis1 / 65536.0`) and enqueues the
  `vscroll_*` `MouseEvent`. When blocked, returns `None` (swallowing the
  original wheel event) before invert/speed re-posting so an inverted copy is
  never posted alongside a remapped action. When unmapped, falls through to
  existing pass-through / invert behavior. Injected marker events already
  return early at the top of `_event_tap_callback`.
- **Windows** (`core/mouse_hook_windows.py`): in `WM_MOUSEWHEEL`, sets `event`
  to `MouseEvent(v_event_type, abs(delta))` and computes `should_block`.
  `invert_vscroll` re-posting is guarded with `not should_block`. The shared
  tail enqueues `event` and returns `1` only when `should_block` is True.
  `INJECTED_FLAG` events return early before wheel handling, and Shift+wheel
  horizontal translation keeps precedence when it handles the event.
- **Linux** (`core/mouse_hook_linux.py`): in `_handle_rel` for `REL_WHEEL` /
  `REL_WHEEL_HI_RES` (after the Shift+wheel horizontal translation block),
  dispatches `vscroll_*` once on `REL_WHEEL` (not on `REL_WHEEL_HI_RES`) and
  returns without writing to uinput when `should_block` is True, suppressing
  hi-res pass-through of a mapped notch. Unblocked events keep flowing to
  `invert_vscroll` / uinput unchanged.

## 4. Mouse page UI (`ui/qml/MousePage.qml`)

Logitech wheel hotspots stay `Middle button` with `buttonKey: "middle"` and
`summaryType: "mapping"`. Clicking the wheel hotspot opens the **full middle
button editor** (`selectedButton == "middle"`), so:

- The **Gesture Swipe** toggle row remains offered when the device supports it
  (`gestureOffered`), and an existing `gesture_swipe` mapping on `middle` is
  shown and editable (`middle_tap` and `middle_left/right/up/down`).
- `ActionPanel.targets` lists the button's editable targets:
  - Horizontal wheel (`selectedIsHScroll`): Scroll left and Scroll right (as on
    `master`).
  - Wheel / middle editor (`selectedButton === "middle"`, non-gesture mode):
    Middle click (`middle`), Scroll up (`vscroll_up`), and Scroll down
    (`vscroll_down`). When Gesture Swipe is enabled on `middle`, the five swipe
    targets come first and Scroll up / Scroll down follow them.
  - `editKey` defaults to the first entry (`middle` or `middle_tap`), and
    picking a target row (`pickedKey`) switches which mapping the panel edits
    and displays (via `editActionId` and the panel's current-action highlight).

New strings `mouse.scroll_up`, `mouse.scroll_down`, and `mouse.middle_click`
are translated in English, French, Simplified Chinese, and Traditional Chinese,
alongside `_ACTION_TR` translations for the four Scroll action labels.

## 5. Tests

- `tests/test_key_simulator.py`: scroll action registry entries, classification,
  deltas, ring icon/label metadata, `execute_action` dispatch, macOS line-unit
  injection with marker, Windows reload, Linux reload (including `EV_REL` caps
  and detent output), and stub platform exports.
- `tests/test_engine.py`: `vscroll_up`/`vscroll_down` registration/blocking only
  when mapped, action dispatch through the handler, fast cooldown for scroll
  actions vs desktop cooldown for non-scroll actions.
- `tests/test_config.py`: defaults, `BUTTON_NAMES` exclusion, and config merge
  into an existing profile preserving existing mappings.
- `tests/test_vscroll_hooks.py`: `vscroll_event_type` and macOS, Windows, and
  Linux wheel hook tests covering mapped blocking/dispatch, default
  pass-through, `invert_vscroll` interaction, Shift+wheel precedence, and
  injected-event loop safety.
- `tests/test_backend.py`: MX Master 3S wheel hotspot stays `Middle button`,
  `getProfileMappings` exposes `vscroll_up`/`vscroll_down` without changing
  `buttons` or haptic lists, `scroll_*` appear in `allActions`/`actionCategories`,
  and `setProfileMapping` persists scroll mappings.
- `tests/test_locale_manager.py`: action and UI string translations across all
  locales (plus `en`/`fr` key parity).
- `tests/test_mouse_page_qml.py`: drives the real QML mouse page offscreen on the
  MX Master 3S layout — clicking the wheel hotspot dot opens the full middle
  editor (`selectedButton == "middle"`, `ActionPanel` `gestureOffered` true),
  shows and toggles an existing Gesture Swipe mapping, and edits `middle`,
  `vscroll_up`, and `vscroll_down` independently.
