# Vertical scroll remap & wheel hotspot labeling spec

Branch: `feature/teknet` in `/Users/muaddib/dev/MouseControl`.
Origin: `origin` (`git@github.com:pijalu/MouseControl.git`).

## Background / user request

User showed the Tecknet MS029 mouse page where the `"middle"` hotspot was labeled
`"Middle button"` on a scroll wheel, said it should be remappable as a scroll and
called `"Vertical scroll"` (likely same on Logitech MX), and gave the MX Master
`"Horizontal scroll"` chip (`hscroll_left`/`hscroll_right`, L/R editor) as the
example to mirror.

Also on `TECKNET_MS029_LAYOUT` (`images/tecknet-mice/ms029/mouse.png`, source
1200x680, layout `image_width: 460`, `image_height: 261`) two hotspots were
swapped by the prior coordinate measurement:
- `(0.5833, 0.3353)` = pixel `(700, 228)` is the **side thumb scroll wheel** (next
  to the two thumb buttons), NOT the main wheel.
- `(0.2458, 0.3897)` = pixel `(295, 265)` is the **main top scroll wheel** (between
  the left/right click paddles, in front of the DPI pill at `(480, 140)`).

## Design invariants

- Default pass-through is unchanged: `vscroll_up` and `vscroll_down` default to
  `"none"`. When `"none"`, engine does not block or register handlers for them,
  so vertical scrolling (and `invert_vscroll`, `shift_wheel_hscroll`) behaves
  exactly as before.
- Only when the user maps `vscroll_up` and/or `vscroll_down` to an action are the
  corresponding vertical wheel events blocked and mapped through
  `Engine._make_hscroll_handler(action_id)` (accumulation, `hscroll_threshold`,
  fast 0.06 s cooldown for `is_scroll_action` / `_VOLUME_ACTIONS`, else 0.35 s).
- Loop safety: injected scroll events must not re-trigger remapping.
  - macOS: `_INJECTED_EVENT_MARKER` returns early in `_event_tap_callback` before
    scroll dispatch (`core/mouse_hook_macos.py` ~line 305).
  - Windows: `_low_level_mouse_proc` returns early on `flags & INJECTED_FLAG`
    before `WM_MOUSEWHEEL` handling (~line 451).
  - Linux: virtual keyboard uinput device (`_get_virtual_kbd`, name
    `"Mouser Virtual Keyboard"`) has no `REL_X`/`REL_Y` caps so evdev mouse
    selection never grabs it.
- `buttonKey` of the vertical-scroll hotspot stays `"middle"` so hotspot key-set
  and `supported_buttons` tests and `get_buttons_for_layout` stay compatible;
  selection uses `isVScroll` / `summaryType: "vscroll"` like `hscroll` uses
  `isHScroll` / `summaryType: "hscroll"`.
- Keep `vscroll_up`/`vscroll_down` OUT of `BUTTON_NAMES` (so `backend.buttons`
  and `hapticAvailableButtons` are unchanged — `tests/test_backend.py:1821`
  asserts exact Tecknet `backend.buttons` key set). Put them in
  `PROFILE_BUTTON_NAMES` and `BUTTON_TO_EVENTS` instead.

## 1. Core / cross-platform remap (micro-goal 1)

1. `core/mouse_hook_types.py`:
   - `MouseEvent.VSCROLL_UP = "vscroll_up"`, `MouseEvent.VSCROLL_DOWN = "vscroll_down"`.
   - `def vscroll_event_type(delta):` -> `"vscroll_up"` if `delta > 0`,
     `"vscroll_down"` if `delta < 0`, `""` if `0`. Docstring noting all platforms
     report positive vertical delta for scroll-up (Quartz axis 1 fixed-point
     delta, Win32 `WM_MOUSEWHEEL` signed `hiword` delta, Linux `REL_WHEEL`).

2. `core/config.py`:
   - `PROFILE_BUTTON_NAMES`: add `"vscroll_up": "Vertical scroll up"`,
     `"vscroll_down": "Vertical scroll down"`. Do NOT add to `BUTTON_NAMES`.
   - `BUTTON_TO_EVENTS`: add `"vscroll_up": ("vscroll_up",)` and
     `"vscroll_down": ("vscroll_down",)`.
   - `DEFAULT_CONFIG["profiles"]["default"]["mappings"]`: add
     `"vscroll_up": "none"`, `"vscroll_down": "none"`. `load_config` runs
     `_merge_defaults(cfg, DEFAULT_CONFIG)` so existing configs are seeded
     automatically without a version bump.

3. `ui/backend.py`:
   - `_augment_with_button_gesture_keys(eff)`: after building `eff_set`, if
     `"middle" in eff_set` also add `"vscroll_up"` and `"vscroll_down"` (so
     `getProfileMappings` returns them on Tecknet, MX and generic mice).
   - `_HAPTIC_BUTTON_EXCLUDE`: include `"vscroll_up"` and `"vscroll_down"`.

4. `core/engine.py` (`_setup_hooks`, ~line 430):
   - Change `if "hscroll" in evt_type:` to
     `if "hscroll" in evt_type or "vscroll" in evt_type:` so vertical scroll
     events use `_make_hscroll_handler(action_id)`.

5. Hooks (import `vscroll_event_type` alongside `hscroll_event_type`):
   - `core/mouse_hook_macos.py` `kCGEventScrollWheel` branch (~lines 431-464):
     compute `v_delta` from `kCGScrollWheelEventFixedPtDeltaAxis1 / 65536.0`
     unconditionally; `v_event_type = vscroll_event_type(v_delta)`; if truthy:
     `self._enqueue_dispatch_event(MouseEvent(v_event_type, abs(v_delta)))` and
     if `v_event_type in self._blocked_events`: `should_block = True`.
     Existing common tail blocks (`return None`) before `invert_vscroll`
     pass-through.
   - `core/mouse_hook_windows.py` `WM_MOUSEWHEEL` branch (~lines 539-575):
     after shift+wheel translation block and before `invert_vscroll` block:
     compute `v_event_type = vscroll_event_type(delta)`; if truthy, enqueue
     `MouseEvent(v_event_type, abs(delta))` with `_enqueue_dispatch_event`
     (or set local `event` used by common tail — check top of function for exact
     variable name `event` vs `mouse_event` and avoid double-enqueue); compute
     `should_block = v_event_type in self._blocked_events`; guard the
     `invert_vscroll` PostMessageW block with `not should_block` (mirror the
     `not should_block` guard on `invert_hscroll` in `WM_MOUSEHWHEEL` ~line 584).
     Common tail at ~line 598 runs `if event: self._enqueue_dispatch_event(event);
     if should_block: return 1`.
   - `core/mouse_hook_linux.py` `REL_WHEEL` / `REL_WHEEL_HI_RES` branch (~lines
     930-946): keep shift+wheel block/return first. After it, mirror `REL_HWHEEL`:
     `event_type = vscroll_event_type(value)`;
     `should_block = bool(event_type) and event_type in self._blocked_events`;
     `if code == _ecodes.REL_WHEEL and event_type: self._dispatch(MouseEvent(event_type, abs(value)))`;
     `if should_block: return` (blocks both low-res and hi-res REL_WHEEL from
     uinput pass-through when mapped; dispatches action once on `REL_WHEEL`).
     When unblocked, fall through to existing `invert_vscroll` / `write_event`.

6. Unit tests (RED first, then GREEN):
   - `tests/test_mouse_hook_types.py` (or nearest existing home / new test file):
     `vscroll_event_type` signs and zero.
   - `tests/test_engine.py`: `vscroll_up`/`vscroll_down` mapping registers and
     blocks mapped direction, leaves `"none"` unregistered/unblocked, handler
     executes action on threshold accumulation.
   - `tests/test_config.py`: defaults contain `vscroll_up`/`vscroll_down` `"none"`;
     `load_config`/`_migrate`/`_merge_defaults` seeds them into an existing
     profile without clobbering existing mappings.
   - `tests/test_backend.py`: `getProfileMappings` contains `vscroll_up` and
     `vscroll_down` for Tecknet (and MX layout override), while `backend.buttons`
     keys are unchanged.
   - `tests/test_mouse_hook.py`: add tests using existing harnesses/patterns:
     - macOS (see `MacOSTrackpadScrollFilterTests.test_mouse_wheel_hscroll_dispatched_and_blocked`
       and `MacOSShiftWheelHScrollTests`): vertical scroll dispatches
       `vscroll_up`/`vscroll_down`, blocks (`callback` returns `None`) when
       blocked, passes through (`cg_event` returned) when unblocked, and
       `invert_vscroll` pass-through still works when unblocked.
     - Windows (`WindowsWheelTests`): `WM_MOUSEWHEEL` dispatches `vscroll_up`/
       `vscroll_down`, blocks when mapped (`return 1`), passes through when
       unmapped, and `invert_vscroll` still posts inverted when unmapped.
     - Linux (`LinuxShiftWheelHScrollTests`): `REL_WHEEL`/`REL_WHEEL_HI_RES`
       dispatch/block on mapped direction without uinput write, pass through
       to uinput when unmapped, and shift+wheel translation still wins.

## 2. UI hotspots, editor panel, locales (micro-goal 2)

1. Hotspot dicts — set `"label": "Vertical scroll"`, `"summaryType": "vscroll"`,
   `"isVScroll": True`, keep `"buttonKey": "middle"` (preserve existing
   `normX`/`normY`/`labelSide`/`labelOffX`/`labelOffY` unless noted):
   - `core/device_layouts.py`: `MX_MASTER_LAYOUT`, `MX_ANYWHERE_LAYOUT`,
     `MX_VERTICAL_LAYOUT`, and `TECKNET_MS029_LAYOUT`.
   - `core/logi_device_catalog.py` MX middle-wheel hotspots in layouts:
     `mx_master_4`, `mx_master_3s`, `mx_master_3`, `mx_master_2s`,
     `mx_master_classic`, `mx_anywhere_2s`, `mx_anywhere_3`, `mx_anywhere_3s`.
   - Leave non-MX layouts (`m585_m590`, `m720_triathlon`, `generic_mouse_buttons`)
     unchanged.
   - Fix `TECKNET_MS029_LAYOUT` swapped wheel positions and label placement:
     - Vertical scroll hotspot (`buttonKey: "middle"`): `normX: 0.2458`,
       `normY: 0.3897`, `labelSide: "left"`, `labelOffX: -170`, `labelOffY: -40`.
     - `hscroll_left` hotspot (`label: "Horizontal scroll"`,
       `summaryType: "hscroll"`, `isHScroll: True`): `normX: 0.5833`,
       `normY: 0.3353`, `labelSide: "right"`, `labelOffX: 150`, `labelOffY: -60`.

2. `ui/qml/HotspotDot.qml`:
   - Add `property bool isVScroll: false`.
   - `isSelected`: `isVScroll ? mousePage.selectedButton === "vscroll_up"`
     `: (isHScroll ? mousePage.selectedButton === "hscroll_left" : mousePage.selectedButton === buttonKey)`.
   - `triggerSelection()`: `if (isVScroll) mousePage.selectVScroll() else if (isHScroll) mousePage.selectHScroll() else mousePage.selectButton(buttonKey)`.

3. `ui/qml/MousePage.qml`:
   - Hotspot `delegate`: pass `isVScroll: hotspot["isVScroll"] === true`.
   - Add readonly properties `vscrollUpActionId`, `vscrollUpActionLabel`,
     `vscrollDownActionId`, `vscrollDownActionLabel` reading
     `selectedProfileMappingState.vscroll_up` / `vscroll_down` (default `"none"`,
     mirror `hscrollLeftActionId`/`hscrollLeftActionLabel` ~lines 335-345).
   - `hotspotSublabel(hotspot)`: for `hotspot.summaryType === "vscroll"` return
     `"U: " + lm.trAction(vscrollUpActionLabel) + " | D: " + lm.trAction(vscrollDownActionLabel)`.
   - Add `selectVScroll()` mirroring `selectHScroll()` (~lines 419-430): toggle
     `selectedButton === "vscroll_up"`; otherwise set `selectedButton = "vscroll_up"`,
     `selectedButtonName = s["mouse.vertical_scroll"] || "Vertical Scroll"`,
     `selectedActionId` from `mappingFor("vscroll_up")`.
   - Action picker (~lines 1320-1410 and 1650-1657):
     - Subtitle text: when `selectedButton === "vscroll_up"` show
       `s["mouse.configure_vscroll_actions"]` (fallback
       `"Configure separate actions for scroll up and down"`).
     - Add a Vertical scroll editor `Column` (width `parent.width`, spacing 14,
       `visible: selectedButton === "vscroll_up"`) with three `Flow` chip groups
       over `backend.allActions` modeled on the hscroll `ActionChip` delegates:
       1. Header `s["mouse.scroll_up"] || "SCROLL UP"` -> picks call
          `backend.setProfileMapping(selectedProfile, "vscroll_up", aid)` with
          `isCurrent` bound to `vscrollUpActionId` (support `"__custom__"` via
          `keyCaptureDialog.open(selectedProfile, "vscroll_up")` and
          `customLabel`/`isCustomAction` just like hscroll rows).
       2. Header `s["mouse.scroll_down"] || "SCROLL DOWN"` -> same for `"vscroll_down"`.
       3. Header `s["mouse.middle_click"] || "MIDDLE CLICK"` -> chips setting
          `"middle"` (for wheel click; `isCurrent` bound to `actionFor_id("middle")`
          or `selectedProfileMappingState.middle.actionId`, no custom-key
          requirement beyond normal chip behavior).
     - Keep `activate_actions_ring` hidden in chips (`visible: modelData.id !== "activate_actions_ring"`).
     - In single-button categorized chips `Column` `visible` (~line 1653) add
       `&& selectedButton !== "vscroll_up"`.

4. `ui/locale_manager.py` (use `\uXXXX` escapes in zh dicts matching file style):
   - `_TRANSLATIONS` en (~line 95 next to `mouse.horizontal_scroll`):
     `"mouse.vertical_scroll": "Vertical Scroll"`,
     `"mouse.configure_vscroll_actions": "Configure separate actions for scroll up and down"`,
     `"mouse.scroll_up": "SCROLL UP"`, `"mouse.scroll_down": "SCROLL DOWN"`,
     `"mouse.middle_click": "MIDDLE CLICK"`.
   - `_TRANSLATIONS` zh_CN (~line 392) and zh_TW (~line 672):
     - `mouse.vertical_scroll`: `"垂直滚动"` (`"\u5782\u76f4\u6eda\u52a8"`) /
       `"垂直捲動"` (`"\u5782\u76f4\u6372\u52d5"`)
     - `mouse.configure_vscroll_actions`: `"为向上和向下滚动分别配置动作"` /
       `"為向上和向下捲動分別設定動作"`
     - `mouse.scroll_up`: `"SCROLL UP"` -> `"向上滚动"` / `"向上捲動"` (header case
       styled by QML `Font.AllUppercase` on Latin; Chinese unaffected)
     - `mouse.scroll_down`: `"向下滚动"` / `"向下捲動"`
     - `mouse.middle_click`: `"中键点击"` / `"中鍵點擊"`
   - `_BUTTON_TR` zh_CN/zh_TW: `"Vertical scroll"` (`"\u5782\u76f4\u6eda\u52a8"` /
     `"\u5782\u76f4\u6372\u52d5"`) and `"Vertical Scroll"` with same values.

5. Tests for micro-goal 2:
   - Update `tests/test_device_layouts.py:140` (`mx_anywhere_2s` `middle` label ->
     `"Vertical scroll"`).
   - Add tests asserting Tecknet `middle` hotspot is `Vertical scroll` at
     `(0.2458, 0.3897)` with `summaryType == "vscroll"` / `isVScroll`, and
     `hscroll_left` is at `(0.5833, 0.3353)` with `summaryType == "hscroll"`.
   - Add tests asserting MX layouts (`mx_master`, `mx_anywhere`, `mx_vertical`,
     `mx_master_3s`, `mx_master_4`) have a `Vertical scroll` `vscroll` hotspot and
     keep `buttonKey == "middle"`.
   - Locale test for `trButton("Vertical scroll")` in zh_CN/zh_TW.

## 3. Verification & delivery (micro-goal 3)

- `.venv/bin/python -m unittest discover -s tests -p "test_*.py"` (all pass)
- `git ls-files '*.py' | xargs .venv/bin/python -m py_compile`
- PySide6 `qmllint` on sorted `ui/qml/*.qml` (CI invocation, exit code 0).
- Rebuild signed app:
  `MOUSER_SIGN_IDENTITY="Mouser Local Code Signing" ./build_macos_app.sh`.
  Note: first cold `codesign` XPC calls can make `sign_nested_code` exceed a
  300s foreground bash timeout; launch with `nohup env MOUSER_SIGN_IDENTITY="Mouser Local Code Signing" ./build_macos_app.sh > /tmp/mouser_vscroll_build.log 2>&1 &`
  and poll the log / child pid until `Build complete: ... dist/Mouser.app` and
  script exit. Verify `codesign --verify --deep --strict dist/Mouser.app` and DR
  `identifier "io.github.tombadash.mouser" and certificate leaf = H"c939a19316f04f0b3200df84b3cb84906988ac18"`.
- Stop running Mouser cleanly (`ps` find `/Applications/Mouser.app` pid,
  `kill -TERM`, confirm exited), clean-replace `/Applications/Mouser.app` via
  `ditto` (move old bundle to `/tmp/Mouser-prev.app` first so ditto does not
  merge into old tree), verify installed `codesign --verify --deep --strict`
  and DR, launch via `open /Applications/Mouser.app --args --show-window`.
- Verify live: `ps` pid with `ppid 1`, fresh lines in
  `~/Library/Logs/Mouser/mouser.log` show `[Mouser] Commit: ...`,
  `Launch path: /Applications/Mouser.app/Contents/MacOS/Mouser`,
  `[Mouser] Engine started -- remapping is active` (no `Accessibility permission
  not granted`), `[MouseHook] CGEventTap created successfully`,
  `[MouseHook] Device Connected`, `hidutil list` shows `0x25a7`/`0xfaa0`
  (`TK-MS029 BT1`) and window title includes `Tecknet MS029 Mouse`.
- Do NOT modify user's saved `config.json` mappings during verification (if
  verifying live mapping round-trip, restore original config and call
  reload/leave original mappings intact).
- Push all commits to `origin feature/teknet`, verify `git rev-parse HEAD` ==
  `git rev-parse origin/feature/teknet` after `git fetch origin`, `.goa/` left
  untracked/uncommitted.
