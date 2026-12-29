# Generic non-HID++ device support (Tecknet as the first profile)

Branch: `feature/teknet` (rebased onto upstream master `525569e`).
Archived earlier attempt: tag `archive/teknet-e471934` (two WIP commits on the
old base; only used as a source of details, not code to replay).

Goal of this work is **not** "add a Tecknet mouse". It is: make Mouser able to
remap buttons on mice that do not speak HID++, through a vendor-agnostic device
profile registry, with Tecknet 6-button mice as the first shipped profile and
a generic fallback layout for anything else. Upstream's Logitech/HID++ path
must stay bit-for-bit behaviourally unchanged.

## Why the old attempt cannot be replayed

Upstream (404 commits ahead of the old fork base) now has:

| old teknet code | upstream today |
|---|---|
| `SUPPORTED_MICE` dict in `core/config.py` | `core/logi_devices.py` (`LogiDeviceSpec`, `KNOWN_LOGI_DEVICES`, `resolve_device`), `core/logi_device_catalog.py`, `core/device_layouts.py` |
| `mouse_model` config key + config v3 | config v12, `settings.device_layout_overrides`, per-device layout keys |
| `detect_mouse_type()` on `HidGestureListener` | `HidGestureListener._vendor_hid_infos()` (Logitech VID only), `ConnectedDeviceInfo` |
| `zoom_in` / `zoom_out` actions | already in `core/key_simulator.py` |
| `actionCategories` / `allActions` notify fix | already `notify=deviceLayoutChanged` |
| `core/mouse_hook.py` | split into `mouse_hook_base.py` / `_contract.py` / `_types.py` / `_windows.py` / `_macos.py` / `_linux.py` |

So the port is: reuse upstream's device model, extend it so it is not
Logitech-only.

## Where the Logitech-only assumptions live (anchors)

1. `core/hid_gesture.py` — `_vendor_hid_infos()` enumerates `_hid.enumerate(LOGI_VID, 0)`; `_try_connect` rejects `vid != LOGI_VID`. Device presence *is* HID++ connect.
2. `core/logi_devices.py` — `KNOWN_LOGI_DEVICES`, `resolve_device(product_id, product_name)`; `build_connected_device_info()` builds `ConnectedDeviceInfo` only from HID++ discovery data.
3. `core/mouse_hook_base.py:471` `hid_runtime_state()`, `:480` `_should_intercept_events()` → `self._connected_device is not None`; `:637` `_on_hid_connect()` sets `_connected_device` from the HID++ listener only.
4. `core/mouse_hook_linux.py:502` drops every evdev device whose `vendor != 0x046D` ("Ignoring non-Logitech evdev candidate"); `:551` device pick is Logitech-only.
5. `core/mouse_hook_macos.py:42` `_BTN_MIDDLE/_BTN_BACK/_BTN_FORWARD` only (buttons 2/3/4); `OtherMouseDown` for any other button number is dropped.
6. `core/device_layouts.py:90` `GENERIC_MOUSE_LAYOUT` is `interactive: False`, `manual_selectable: False`, no hotspots.
7. `ui/backend.py:1055` `mouseConnected` comes from the engine's `input_ready`, i.e. HID++ connected; `:2584` `_apply_device_layout(None)` on disconnect.
8. `core/config.py:181` `BUTTON_TO_EVENTS` — `dpi_switch` already exists with `dpi_switch_down/up` events (used by HID++ divert today). No new button key is needed for a DPI button.

## Design

### 1. `core/device_profiles.py` (new) — vendor-agnostic device profiles

```python
@dataclass(frozen=True)
class DeviceProfile:
    key: str                      # "tecknet_ms029"
    display_name: str             # "Tecknet MS029 Mouse"
    vendor_ids: tuple[int, ...]   # (0x25A7,)
    product_ids: tuple[int, ...]  # (0xFAA0, 0x2510 .. 0x2580)
    name_patterns: tuple[str, ...]  # ("tecknet", "tk-ms0") — matched against product string
    buttons: tuple[str, ...]      # ("middle", "xbutton1", "xbutton2")
    ui_layout: str                # layout key in core/device_layouts.py
    hidpp: bool = False           # speaks HID++ (Logitech vendor page)
    supports_gesture: bool = False
    supports_dpi: bool = False    # software DPI control (HID++ 0x2201)
    supports_battery: bool = False
    dpi_min: int = 200
    dpi_max: int = 8000
```

* `DEVICE_PROFILES`: starts with `tecknet_ms029`
  (VID `0x25A7` BEKEN, PIDs `0xFAA0`, `0x2510`–`0x2580`, name patterns
  `tecknet`, `tk-ms0`), `hidpp=False`, `supports_dpi=False`,
  `supports_gesture=False`, `supports_battery=False`,
  buttons `middle`/`xbutton1`/`xbutton2`/`hscroll_left`/`hscroll_right`,
  `dpi_max=4800`.

  Verified on a real TK-MS029 (HID report descriptor + live input reports):
  the mouse exposes **five** button bits and one AC Pan usage.

  | control | HID |
  |---|---|
  | left / right | buttons 1 / 2 |
  | wheel click | button 3 |
  | side button, rear (below the side wheel) | button 4 (`xbutton1`) |
  | side button, front (below the side wheel) | button 5 (`xbutton2`) |
  | side scroll wheel | AC Pan → OS horizontal scroll (`hscroll_left`/`hscroll_right`) |

  So there is no sixth button event: the mouse's six DPI levels are changed on
  the device and never reported to the host, which is why `dpi_switch` is **not**
  part of the profile.  The claimed control set is the MX Master 3S one minus
  its gesture button and mode shift (neither exists on this hardware, and
  `mode_shift`'s pill is the on-device DPI button that sends nothing).

  macOS already files the AC Pan usage into the device's *Scroll* element
  group, so the side wheel arrives as an ordinary horizontal scroll event and
  needs no extra HID reader: the existing `kCGEventScrollWheel` path in
  `core/mouse_hook_macos.py` turns it into `hscroll_left`/`hscroll_right`, and
  `core/engine.py` registers/blocks those events for any device that
  advertises them (same code the Logitech thumbwheel uses).
* `GENERIC_MOUSE_PROFILE`: fallback for "any other mouse the user explicitly
  assigned a layout to" — vendor agnostic, `buttons = GENERIC_BUTTONS`
  (`middle`, `xbutton1`, `xbutton2`), `ui_layout = "generic_mouse_buttons"`.
* `resolve_device_profile(vendor_id, product_id, product_name)` → profile or
  `None`. Matching order: exact VID+PID → VID + name pattern → `None`
  (never guess by name alone across vendors).
* `profile_to_device_info(profile, info) -> ConnectedDeviceInfo` — build through
  the existing `build_connected_device_info(..., ghost HID++ data)` so the type
  the engine/UI see is unchanged; `gesture_cids=()`, no discovered features,
  `source="hid-enumerate"`.

Logitech specs stay in `core/logi_devices.py`; `resolve_device()` is not
rewritten. `device_profiles` only answers "do we know this non-HID++ mouse?".

### 2. `core/device_presence.py` (new) — presence without HID++

* `enumerate_mouse_devices()` — `hidapi.enumerate()` over **all** vendors
  (usage page 0x01 usage 0x02 mouse, plus vendor collections when usage
  metadata is missing), returning `HidDeviceRef(vendor_id, product_id,
  product_string, transport, path)`. Degrades to `[]` when hidapi is missing
  (no crash, same as today).
* `match_present_profile(refs)` → `(profile, ref) | None` via
  `resolve_device_profile`.
* `DevicePresenceWatcher(on_present, on_gone, interval=2.0)` — daemon thread
  polling the enumeration; fires only on transitions; `stop()` is idempotent.
* Presence is *only* reported for profiles we know (or the user-selected
  generic layout) — unknown mice and trackpads never become "present", so the
  existing pass-through guarantee is preserved.

### 3. `core/mouse_hook_base.py` — presence alongside HID++

* Start `DevicePresenceWatcher` next to `_start_hid_listener()`.
* Precedence: HID++ connect (`_on_hid_connect`) always wins while it is active.
  When HID++ is absent and the watcher sees a profiled device:
  `_connected_device = profile_to_device_info(...)`, `_set_device_connected(True)`;
  on gone, back to `None`/`False` **unless** HID++ is connected.
* `_should_intercept_events()` stays `self._connected_device is not None` — it
  now also covers profiled non-HID++ mice, which is precisely what makes their
  buttons remappable.
* `hid_runtime_state()` keeps `hid_ready = hid_device is not None` (HID++ only):
  every HID++-only UI surface (SmartShift, DPI, haptics, battery) stays hidden
  for non-HID++ devices without touching those code paths.

### 4. `core/engine.py`

* `_on_connection_change(connected)`: wheel-invert apply, battery poll thread and
  saved-settings replay stay HID++-only. They are already gated on
  `hid_features_ready` / `connected_device` capability flags — audit each one
  and make the non-HID++ case an explicit no-op (`has_hires_wheel`,
  `has_thumbwheel`, `supports_battery` all False).
* `set_dpi()` → no-op returning `False` when `connected_device` reports no
  software DPI; the DPI section is already hidden by `hidFeaturesReady`
  (`ui/qml/ScrollPage.qml:123`).
* `_setup_hooks()` is mapping-driven, not device-driven, so it needs no
  behavioural change; `device_buttons` already gates gesture owners.

### 5. `core/device_layouts.py` — interactive layouts

* `tecknet_ms029` — the Tecknet's own layout: a three-quarter view of the
  mouse (`images/tecknet-mice/ms029/mouse.png`, cut out and cropped to the
  body) that shows the main wheel, the side scroll wheel and both side
  buttons.  Hotspots: wheel click (`middle`), front side button (`xbutton2`),
  rear side button (`xbutton1`) and the side wheel (`hscroll_left`,
  `summaryType: "hscroll"`, `isHScroll: True`) — the same shape the MX Master
  3S layout uses for its thumbwheel.  Coordinates are measured on the
  1200x680 asset.  The optional per-hotspot `dotScale`
  (`ui/qml/HotspotDot.qml`, default `1.0`, so existing layouts render exactly
  as before) stays available for layouts whose dots sit closer together than
  the 16 px dot.
* `generic_mouse_buttons` — the generic fallback (interactive,
  `manual_selectable: True`) with hotspots for `middle`, `xbutton1`, `xbutton2`
  and an optional `dpi_switch` on `icons/mouse-simple.svg`, for any mouse the
  user assigns it to by hand. Existing `generic_mouse` stays as the
  non-interactive fallback.

### 6. Extra OS buttons (`dpi_switch`) — platform hooks

The DPI button of a non-HID++ mouse arrives as a plain OS button number.
(No shipped profile needs this today -- the TK-MS029 side buttons are buttons
4/5 and its DPI is on-device only -- but the machinery stays available for
mice that do report a sixth button.)

* `core/mouse_hook_macos.py`: extend the `OtherMouseDown/Up` dispatch with a
  table `_EXTRA_BTN_EVENTS` for buttons ≥ 5 → `dpi_switch_down/up` when the
  active device profile advertises `dpi_switch`. Unknown buttons keep being
  ignored (no swallow).
* `core/mouse_hook_windows.py`: same idea where a 5th-button event is available;
  if the platform reports only XBUTTON1/2, no change (documented limitation).
* `core/mouse_hook_linux.py`: replace the hard `vendor != _LOGI_VENDOR` filter
  with the profile registry — a profiled non-Logitech evdev device is accepted
  (`BTN_SIDE`/`BTN_EXTRA`/`BTN_TASK` → `xbutton1/2`, `dpi_switch`), unknown
  vendors still ignored with the same log line.

No new config keys, no config version bump: `dpi_switch` already exists in
`BUTTON_NAMES` / `BUTTON_TO_EVENTS`, and per-device overrides already exist via
`settings.device_layout_overrides`.

### 7. `ui/backend.py`

* `mouseConnected` becomes True for a profiled non-HID++ mouse (it comes from
  the engine's `input_ready`, which now includes presence).
* `deviceDisplayName` / layout come from the profile (`_apply_device_layout`
  already handles this once `_connected_device` is populated).
* No launcher changes for SmartShift/DPI/haptics/battery — all remain gated on
  `hidFeaturesReady`.

## Compatibility / regression rules

1. Logitech HID++ behaviour unchanged: same detection, same divert logic, same
   device catalog, same config migrations.
2. Pass-through stays the default when nothing matches: no profile → no
   interception, no swallowing of trackpad or unknown mouse events.
3. `hidFeaturesReady` semantics unchanged (HID++ only).
4. No config schema change (no version bump, no new button keys).
5. Existing 1216-test suite must stay green; new tests added for each unit.

## Test plan

* `tests/test_device_profiles.py` — VID/PID matching, name patterns, unknown
  fallback, generic profile, `profile_to_device_info` shape.
* `tests/test_device_presence.py` — watcher transitions with a fake enumerator,
  no-hidapi degradation, unknown device never reported.
* `tests/test_device_layouts.py` — new `generic_mouse_buttons` layout,
  manual-selectable, hotspot button keys are valid config keys.
* `tests/test_engine.py` — non-HID++ connected → connection callback fires,
  no wheel-invert write, no battery poll, `set_dpi` returns False.
* `tests/test_mouse_hook_macos.py` (or nearest existing hook test) — button 5 →
  `dpi_switch_down/up` only when the profile advertises it.
* `tests/test_backend.py` — `mouseConnected` true, display name from profile,
  layout applied, DPI/SmartShift still hidden.
* Linux evdev selection test extended: profiled non-Logitech vendor accepted,
  unknown vendor still ignored.

## Goal mapping

| goal | scope |
|---|---|
| 1 | fork master synced to upstream `525569e` |
| 2 | old teknet archived (`archive/teknet-e471934`), branch rebased onto new master |
| 3 | dev venv + green baseline (1216 tests) |
| 4 | this spec |
| 5 | `device_profiles.py` + `device_presence.py` + generic layout + Linux/registry wiring, tests |
| 6 | connected-without-HID++ state: hook/engine/backend wiring, tests |
| 7 | extra OS button (`dpi_switch`) mapping on macOS (+ Linux), tests |
| 8 | README docs for generic + Tecknet support, full verification |
