# Plain HID (non-HID++) mouse support and the Tecknet TK-MS029 profile

## Overview

Mouser's primary device path is Logitech HID++: `core/logi_devices.py`,
`core/logi_device_catalog.py` and `HidGestureListener` discover Logitech
controls through HID++ feature reports. Mice that only speak standard USB HID
(Keyboard/Mouse usage page) never connect to the HID++ listener and used to be
invisible to Mouser.

This change adds a second, small device path for plain HID mice:

* a vendor-agnostic `DeviceProfile` registry (`core/device_profiles.py`);
* a plain-HID presence detector (`core/device_presence.py`);
* profile-aware connection state in `BaseMouseHook` so non-HID++ mice drive
  the normal OS mouse hooks (`core/mouse_hook_{base,macos,windows,linux}.py`);
* interactive layouts (`tecknet_ms029` and `generic_mouse_buttons`) in
  `core/device_layouts.py`, with an original AI-generated illustration for the
  Tecknet MS029 (`images/tecknet-mice/ms029/mouse.png`).

A second Tecknet mouse, the **TK-GM011** (receiver VID `0x32C2` / PID
`0x0027`), uses this same path — see [`tecknet-gm011.md`](tecknet-gm011.md) for
its hardware evidence, layout and the findings from its vendor Windows driver.

HID++ always takes precedence when a Logitech mouse is connected, and unknown
mice or trackpads are never reported as present, so their events are never
intercepted.

## Verified hardware and product matching

Only hardware verified on a real mouse is matched:

* Vendor ID `0x25A7` (BEKEN, the OEM radio vendor on the tested Tecknet
  TK-MS029) and product ID **`0xFAA0` only**.
* Fallback name match: vendor ID `0x25A7` **and** product string containing
  `tk-ms029` (case-insensitive), e.g. `"TK-MS029"` or `"TK-MS029 BT1"`.
* The same mouse behind its **2.4 GHz receiver** reports PID `0xFA61` and the
  product string `"2.4G Receiver"` (verified on Windows hardware), so the
  receiver is listed in `dongle_product_ids` instead of `product_ids`.  A
  receiver id identifies the receiver, not the paired mouse, so it is claimed
  **only** when the HID report descriptor still exposes the profile's
  advertised controls (5 buttons + Consumer AC Pan).  A three-button mouse
  paired to the same receiver is therefore not claimed as a Tecknet.
* Other `0x25A7` product IDs (including unverified `0x2510`–`0x2580` ranges)
  and broader names such as `"tecknet"` or `"tk-ms0"` are **not** matched, so
  other BEKEN-based mice and other Tecknet models are left alone.
* Names alone never match across vendors: `resolve_device_profile` always
  requires a matching `vendor_ids` entry.

### Reported controls

Verified on hardware (`TK-MS029 BT1`, VID `0x25A7` / PID `0xFAA0` over
Bluetooth Low Energy) via `hidutil` and live HID reports. The HID report
descriptor exposes five button bits and one AC Pan usage:

| Control | HID report | Config button key(s) |
|---|---|---|
| Left / right click | buttons 1 / 2 | handled as ordinary left/right clicks |
| Wheel click | button 3 | `middle` |
| Back side button (nearer palm) | button 4 | `xbutton1` |
| Forward side button (nearer nose) | button 5 | `xbutton2` |
| Side thumbwheel | AC Pan | horizontal scroll (`hscroll_left` / `hscroll_right`) |

The thumbwheel sends AC Pan, which macOS delivers as an ordinary horizontal
scroll event (`kCGEventScrollWheel` axis 2). Mouser's existing OS scroll hook
already turns that into `hscroll_left`/`hscroll_right` and dispatches mapped
actions without needing an extra HID reader.

The mouse's DPI levels are changed on the device and are never reported to the
host: `supports_dpi` is `False`, `dpi_switch` is not in `TECKNET_BUTTONS`, and
there is no gesture button, mode-shift control or battery readout. For six
on-device DPI levels up to 4800, `dpi_max=4800` is metadata only (sensor writes
are never attempted — see `set_dpi` below).

`TECKNET_BUTTONS` is `("middle", "xbutton1", "xbutton2", "hscroll_left",
"hscroll_right")`; `GENERIC_MOUSE_PROFILE` claims only `GENERIC_BUTTONS`
(`middle`, `xbutton1`, `xbutton2`).

## Modules and behaviour

### `core/hid_descriptor.py`

Minimal HID report-descriptor inspection (`parse_descriptor(bytes)` →
`HidDescriptorControls(buttons, usages)`: the highest button usage reported by
an Input item on Usage Page `0x09`, plus the other input usages such as
`0x38` wheel and Consumer `0x0238` AC Pan).  Short items only, tolerant of
malformed input, and it never reads input reports — it exists solely so a
generic receiver dongle can be verified against a profile's controls.

### `core/device_profiles.py`

* `DeviceProfile` — immutable dataclass describing a non-HID++ mouse:
  `vendor_ids`, `product_ids`, `dongle_product_ids`, `name_patterns` and
  physical `buttons`, plus `ui_layout` and HID++ capability flags (`hidpp=False`,
  `supports_gesture=False`, `supports_dpi=False`, `supports_battery=False`).
* `resolve_device_profile(vendor_id, product_id, product_name, descriptor=None)`
  — exact vendor+product match first, then vendor+name-pattern fallback, then
  (only with `descriptor`) a `dongle_product_ids` match that requires
  `profile_supports_controls`, else `None`.
* `profile_supports_controls(profile, controls)` — true when the parsed
  descriptor exposes every button and the AC Pan usage the profile advertises.
* `dongle_profiles(vendor_id, product_id)` — profiles listing that receiver id.
* `profile_to_device_info(...)` — wraps a profile in `ConnectedDeviceInfo` so
  the engine and UI see the same type as HID++ devices, with `gesture_cids=()`,
  no wheel features and `source="hid-enumerate"` (or `"evdev"` on Linux).
  `resolve_device()` and the Logitech catalog are not modified.

### `core/device_presence.py`

* `enumerate_mouse_devices(enumerate_fn=None)` — enumerates mouse-like HID
  interfaces across all vendors (generic desktop mouse `usage_page=0x01,
  usage=0x02`, plus interfaces with no usage metadata `0/0`; keyboard
  collections sharing a mouse VID are filtered out, duplicate interfaces
  deduplicated). Returns `[]` on hidapi errors or missing hidapi.
* `match_present_profile(refs, descriptor_controls_fn=None)` — first profile
  match, or `None`.  Direct vendor/product/name matches win; receiver dongles
  are only considered afterwards, and only when the descriptor shows the
  profile's controls (`_descriptor_controls(path)` reads and parses it via
  hidapi, with successful parses cached per path for 30 s — failures are not
  cached so transient open errors retry on the next poll; `descriptor_controls_fn`
  injects a fake in tests).
* `DevicePresenceWatcher(on_present, on_gone, interval=5.0, enumerate_fn=None,
  should_poll=None, descriptor_controls_fn=None)`:
  * `DEFAULT_POLL_INTERVAL_S = 5.0` (minimum clamp 0.05 s for tests),
    `MAX_POLL_INTERVAL_S = 30.0`. While no profile matches, the wait between
    polls doubles on each empty poll (`5 s -> 10 s -> 20 s -> 30 s` cap) to keep
    idle HID discovery churn low (cf. issue #238); a match, explicit `wake()`,
    or throttled `wake_from_input()` resets it to `interval`. `should_poll`
    pauses also reset the wait to the base interval so resumption is prompt.
  * `should_poll` — optional predicate checked before each `poll_once()`.
    When it returns `False`, `_run` skips polling completely: **zero** hidapi
    enumerations happen while a Logitech HID++ mouse is connected. Skipping
    also leaves any previously known profile presence state untouched (no
    spurious `on_gone` while paused).
  * `wake()` — increments `_wake_generation` and signals `_wake_event` to
    interrupt the current wait so the next poll runs immediately and resets
    backoff; `stop()` sets both `_stop_event` and `_wake_event` so thread join
    returns immediately.
  * `wake_from_input()` — throttled counterpart to `wake()` for pass-through
    OS mouse callbacks (`INPUT_WAKE_MIN_INTERVAL_S = 1.0`): fires immediately
    when idle, at most once per second during continuous movement, and returns
    False without signaling when a plain-HID profile is already present or
    after `stop()`. Only sets `_wake_event` (no hidapi call on the caller
    thread). Keeps a mouse waking from sleep from waiting out the 30 s idle
    backoff once its BLE link is back.
  * Callbacks (`on_present`, `on_gone`) fire only on transitions between a
    matched profile and absent/different profile.

### `core/hid_gesture.py` — HID serialization and autorelease pools

`hidapi`'s documentation notes that `hid_enumerate`, `hid_open`,
`hid_open_path` and `hid_close` must not run concurrently with one another.
Two threads can call them in Mouser: `HidGestureListener` and the non-HID++
presence poller.

* `HID_API_SERIAL_LOCK = threading.RLock()` in `core/hid_gesture.py` is the
  single process-wide lock for all hidapi enumerate/open/open_path/close
  calls:
  * `HidGestureListener._vendor_hid_infos()` — `_hid.enumerate(LOGI_VID, 0)`
  * `HidGestureListener._try_connect()` — `d.open()` (native IOKit) and
    `_hid.device()` + `d.open_path(...)` / `_HidDeviceCompat(path)`
  * `HidGestureListener.stop()` and the two reconnect-cleanup paths —
    `d.close()` / `self._dev.close()`
  * `device_presence.enumerate_mouse_devices()` — wraps `list(enumerate_fn())`
  * `device_presence._hidapi_report_descriptor()` — `device()` / `open_path()` /
    `get_report_descriptor()` / `close()` for receiver descriptor reads
  * It is an `RLock` so nested calls on one thread never deadlock, and it never
    acquires other locks while held (no lock-order inversion). `_undivert()`
    and HID++ feature writes keep their existing locking.
* `_AutoreleasePool` wraps every one of those blocks (all open/close sites in
  `hid_gesture.py`, `device_presence` enumeration and descriptor reads), so macOS
  Foundation/IOKit autoreleased objects created by hidapi on plain Python
  threads are drained on each call.

### `core/mouse_hook_base.py` and platform hooks

* `BaseMouseHook` keeps `_profile_device` separate from `_connected_device`.
  `_on_profile_device_present` stores `profile_to_device_info(...)` in
  `_profile_device` and activates it via `_set_device_connected(True)` only
  when no HID++ device is connected (`_hid_device_connected()`).
* `_on_hid_connect` sets `_connected_device` from the HID++ listener (HID++
  wins) and calls `_wake_device_presence()` (which calls `watcher.wake()`).
* `_on_hid_disconnect` clears the HID++ connection and hands over to an
  already-known `_profile_device` if still attached, otherwise disconnects;
  it also calls `_wake_device_presence()` so handover is picked up promptly.
* Handover state updates run under `_device_state_lock`. Whenever the active
  device object changes while `_device_connected` stays True (HID++ taking
  over a plain-HID mouse, or a plain-HID fallback after HID++ disconnect),
  `_notify_connected_device_changed()` still calls `_connection_change_cb(True)`
  so UI refreshes device info/layout. `Engine._on_connection_change` also
  tracks `_last_wired_device` and re-runs `_reset_bindings()` + `_setup_hooks()`
  on that identity change even when `connection_changed` (boolean) is False.
* `_hid_gesture_available()` and `_check_hid_liveness()` now require
  `_hid_device_connected()` so a plain-HID connection never triggers HID++
  liveness pings or divert assumptions.
* `hid_runtime_state` keeps `input_ready = self._device_connected` (True for
  plain-HID mice) and `hid_ready = hid_device is not None` (True only for
  HID++). Consequently `Engine.device_connected` becomes True for a profiled
  plain-HID mouse while `Engine.hid_features_ready` stays False, keeping
  SmartShift, software DPI, haptics and battery surfaces hidden and skipping
  battery polling and wheel-invert writes.
* `DevicePresenceWatcher` is created with
  `should_poll=lambda: not self._hid_device_connected()`, and macOS and
  Windows call `_start_device_presence()` in `start()`. Teardown runs through
  `_stop_hid_listener()` -> `_stop_device_presence()`.
* Wake-up detection for plain-HID mice:
  * macOS `_event_tap_callback` and Windows `_low_level_handler_inner` call
    `_wake_device_presence_from_input()` (→ `watcher.wake_from_input()`) in
    the pass-through branch where `_should_intercept_events()` is False,
    alongside `hg.wake_connect()` on macOS.
  * macOS `NSWorkspace` wake / screens-wake / session-active observers call
    `_wake_device_presence()` immediately and again in the delayed resume
    worker (even while `_device_connected` is False); Windows resume worker
    wakes presence on each rung of its rearm ladder.
* `core/engine.py` changes `set_dpi` (when `hid_features_ready` is
  `False`, it stores the clamped DPI value in `cfg["settings"]["dpi"]`, saves
  config, logs, and returns `False` without calling `hg.set_dpi(...)` (so it
  never waits on a 3 s listener timeout for hardware that has no HID++ DPI) and
  `_on_connection_change` (also re-wires hooks when the active device object
  changes while `connected` stays True — HID++ / plain-HID handover).

### Extra OS buttons (`dpi_switch`) and pass-through

Some plain HID mice report a sixth OS button (e.g. Quartz button 5 on macOS or
evdev `BTN_TASK` on Linux). This change reuses the existing `dpi_switch` config
key (`dpi_switch_down` / `dpi_switch_up` already exist in `core/config.py` and
`core/mouse_hook_types.py`) — no config schema or version change:

* `core/mouse_hook_base.py` provides `extra_button_event(button_key, pressed)`
  and `device_supports_button(key)` (checks the connected device's advertised
  `supported_buttons`).
* `core/mouse_hook_macos.py` provides `other_button_event(btn, pressed,
  supported_buttons)` used by `OtherMouseDown`/`OtherMouseUp`: buttons 2, 3, 4
  map to middle/back/forward as before; button 5 maps to `dpi_switch` only if
  the connected device advertises `"dpi_switch"`, otherwise returns `None` and
  the event passes through untouched. Existing per-button gesture pad arming
  (`release_button_gesture`, etc.) is preserved.
* `core/mouse_hook_linux.py` replaces the hard `dev.info.vendor == _LOGI_VENDOR`
  filter in `_find_mouse_device` with `_is_supported_evdev_vendor(dev)`:
  Logitech hardware is always accepted; non-Logitech evdev devices are
  accepted only when a `DeviceProfile` matches them. `_build_evdev_connected_device`
  uses `profile_to_device_info` for profiled non-Logitech mice.
  `_extra_button_event` (called from `_handle_button`) maps evdev
  `BTN_TASK` to `dpi_switch` only when advertised and `value in (0, 1)` (no key
  repeat); otherwise the event is written straight to the virtual device.
* No shipped profile claims `dpi_switch` today (the TK-MS029's DPI control is
  on-device only, and its side buttons are buttons 4/5 -> `xbutton1` and
  `xbutton2`). Tests in `tests/test_extra_button_mapping.py` exercise the
  machinery with a synthetic profile and verify pass-through on Tecknet and
  generic profiles.
* Windows `Other` buttons are XBUTTON1/XBUTTON2 (`WM_XBUTTONDOWN`/`UP`), which
  the existing hook already handles; Windows only starts the presence watcher
  alongside the HID++ listener.

### Layouts and artwork (`core/device_layouts.py`)

`DEVICE_LAYOUTS` registers two new interactive, manually selectable layouts
(`manual_selectable: True`, so both appear in `get_manual_layout_choices()`).
Both appear in the manual layout picker even when no matching mouse is
connected, and `tecknet_ms029` is selected automatically for profiled mice.

* **`tecknet_ms029`** (`TECKNET_MS029_LAYOUT`): four hotspots on
  `images/tecknet-mice/ms029/mouse.png`:
  * `middle` — label `"Middle button"`, `summaryType: "mapping"` (opens the
    normal middle button editor on click), at measured wheel centre `(376, 392)`
    (`normX: 0.2371`, `normY: 0.4037`).
  * `xbutton2` — `"Forward button"` (forward side button, nearer nose, HID
    button 5), measured `(912, 534)` (`normX: 0.575`, `normY: 0.5499`).
  * `xbutton1` — `"Back button"` (back side button, nearer palm, HID button 4),
    measured `(1068, 435)` (`normX: 0.6734`, `normY: 0.448`).
    Positions verified on real `TK-MS029 BT1` hardware over BLE on macOS: the
    `(1068, 435)` pill sends Quartz button 3 (`xbutton1`) and the `(912, 534)`
    pill sends Quartz button 4 (`xbutton2`); in the angled view the nose
    points down-left, so `(1068, 435)` is nearer the palm.
  * `hscroll_left` — `"Horizontal scroll"`, `summaryType: "hscroll"`,
    `isHScroll: True`, measured `(966, 321)` (`normX: 0.6091`, `normY: 0.3306`).

  The PNG is **1586×971** RGBA; layout `image_width`/`image_height` are `460`
  and `282` (same `460` logical width as the landscape `mx_master` layout and
  centred in the 420 px tall QML image area, aspect ratio matched to the PNG).
  Labels mirror the MX layout placement: `middle` and `xbutton2` (`labelSide:
  "left"`) on the left, `hscroll_left` and `xbutton1` (`labelSide: "right"`) on
  the right, with offsets that keep label cards separated. Hotspots are far
  enough apart that the default 16 px dot in `HotspotDot.qml` suffices: no
  `dotScale`, no `isVScroll`, and no changes to `ui/qml/*` or `ui/backend.py`.

  **Artwork provenance:** `images/tecknet-mice/ms029/mouse.png` is an original
  illustration generated for Mouser with OpenAI image generation (`gpt-6-luna`)
  in a wide landscape three-quarter pose matching the real TK-MS029 shape (main
  wheel on the left button shelf, large metallic side thumbwheel above two
  side buttons, blue indicator LEDs, no logos or text). It is an original AI
  creation, not derived from Tecknet's website renders, and is shipped under
  Mouser's MIT license.

* **`tecknet_gm011`** (`TECKNET_GM011_LAYOUT`): the same idea for the Tecknet
  TK-GM011 — `middle`, `xbutton1` and `xbutton2` hotspots on
  `images/tecknet-mice/gm011/mouse.png`.  Details in
  [`tecknet-gm011.md`](tecknet-gm011.md).

* **`generic_mouse_buttons`** (`GENERIC_MOUSE_BUTTONS_LAYOUT`): manually
  selectable layout on `icons/mouse-simple.svg` with hotspots for `middle`,
  `xbutton1` and `xbutton2` only (matching `GENERIC_BUTTONS` and
  `GENERIC_MOUSE_PROFILE.buttons` — no `dpi_switch` hotspot, since no shipped
  profile advertises `dpi_switch`). The picker only applies to an already
  connected device (`setDeviceLayoutOverride` refuses when no device is
  connected); choosing a picture layout does **not** make the hook intercept
  events for an unprofiled mouse (the existing `generic_mouse` layout stays
  non-interactive). `GENERIC_MOUSE_PROFILE` has `vendor_ids=()` and is not in
  `DEVICE_PROFILES`, so `resolve_device_profile` never auto-matches it; it is
  a template for tests/explicit callers.

## Compatibility and pass-through guarantees

1. Logitech HID++ behaviour is unchanged: catalog, divert logic, family HID
   discovery and config migrations all stay as on master; HID++ always wins
   when connected and presence polling pauses.
2. Unknown mice and trackpads are never matched: on macOS/Windows they never
   become `_connected_device` so OS hooks never intercept for them, and on
   Linux `_is_supported_evdev_vendor` rejects them from evdev grabbing.
3. Extra button numbers (`dpi_switch`) pass through on devices that do not
   advertise that key.
4. `hidFeaturesReady` semantics unchanged (HID++ only). No config version bump
   and no new config button keys.
5. macOS Accessibility permission dialog and startup flow are untouched.

## Verification and platform status

* Verified live on **macOS** hardware with a Tecknet **TK-MS029 BT1**
  (`VID 0x25A7`, `PID 0xFAA0` over BLE): identification, side buttons and
  horizontal scroll from AC Pan.
* Verified live on **Windows** hardware with the same mouse behind its
  **2.4 GHz receiver** (`VID 0x25A7`, `PID 0xFA61`, product `"2.4G Receiver"`,
  5 buttons + wheel + Consumer AC Pan per report descriptor): presence
  resolves to `tecknet_ms029`, and a three-button descriptor behind the same
  receiver id is rejected.
* Not tried live on Linux hardware yet.
* Unit tests in `tests/test_hid_descriptor.py`, `tests/test_device_profiles.py`,
  `tests/test_device_presence.py`,
  `tests/test_device_layouts.py`, `tests/test_extra_button_mapping.py` and
  `tests/test_generic_device_support.py` cover:
  * `0xFAA0`-only PID and `tk-ms029`-only name matching plus rejection of
    `0x2510`–`0x2580` and broad `tecknet`/`tk-ms0` names;
  * shared `HID_API_SERIAL_LOCK` mutual exclusion and presence inside
    `device_presence` enumeration and `HidGestureListener` enumerate/open/close;
  * `_AutoreleasePool` entered/exited around presence enumeration;
  * `should_poll` pausing with zero enumerations while a Logitech HID++ mouse
    is connected, preservation of present state while paused, `wake()`
    immediate polling and prompt `stop()` despite a 5 s interval;
  * extra-button pass-through on unadvertised buttons, evdev vendor filtering
    and `dpi_switch` dispatch when advertised;
  * `set_dpi` returning `False` without calling the listener when no HID++
    device is ready (and still calling it when HID++ is ready);
  * hotspot placement on the measured artwork pixels and button sets matching
    the profile.
* CI (`.github/workflows/ci.yml`) runs the full unittest suite on
  `ubuntu-latest`, `windows-latest` and `macos-15`; `ubuntu-latest` also runs
  `py_compile` on `main_qml.py core/*.py ui/*.py` and `qmllint` on
  `ui/qml/*.qml`. CodeQL and the PR security gate also run on `ubuntu-latest`.
* Scope note: `dongle_product_ids` (`0xFA61`) matching is implemented in
  `device_presence` (macOS/Windows hidapi polling); Linux evdev matching
  (`_is_supported_evdev_vendor`) uses id/name only and does not claim `0xFA61`.
* Soak scenario `hid_presence` in `tools/memory_soak.py` repeats real
  `enumerate_mouse_devices()` and cache-bypassing `_hidapi_report_descriptor`
  open/read/close (on attached receiver interfaces, or a real enumerated HID
  interface when none is attached) and reports footprint / handle / Mach-port
  growth per step.
