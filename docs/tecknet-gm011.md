# Tecknet TK-GM011 profile

Adds the Tecknet **TK-GM011** (a wireless gaming mouse sold with a "2.4G
Wireless Receiver") to Mouser's plain-HID device path described in
[`teknet-port.md`](teknet-port.md).  Nothing here touches the HID++ code path.

## Verified hardware

Everything below was measured on a real TK-GM011 connected on macOS.

| Fact | Value |
|---|---|
| Receiver vendor ID | `0x32C2` |
| Receiver product ID | `0x0027` |
| Receiver product string | `2.4G Wireless Receiver` |
| Receiver manufacturer string | `HS6219` |
| Transport | 2.4 GHz receiver only (no Bluetooth mode on this mouse) |

Because the ids belong to the **receiver** and say nothing about the mouse
paired to it, the profile is matched only through the descriptor-gated dongle
pass in `resolve_device_profile` — exactly like the TK-MS029 receiver
(`0x25A7` / `0xFA61`) inside `tecknet_ms029`:

* `vendor_ids=(0x32C2,)`, `dongle_product_ids=(0x0027,)`, `product_ids=()`,
  `name_patterns=()` — so neither the ids nor a name can claim the device on
  their own.
* `profile_supports_controls` must find buttons 3 (`middle`), 4 (`xbutton1`)
  and 5 (`xbutton2`) in the receiver's HID report descriptor.  A three-button
  mouse paired to the same receiver is therefore not claimed.
* The two Tecknet receivers are distinct ids, so the MS029 profile can never
  claim the GM011 receiver and vice versa (`tests/test_device_profiles.py`).

### Report descriptor

67 bytes, read through hidapi from the receiver interface:

```
05 01 09 02 a1 01 09 01 a1 00 05 09 19 01 29 08 15 00 25 01 95 08 75 01 81 02
05 01 09 30 09 31 16 01 f8 26 ff 07 75 0c 95 02 81 06 09 38 15 81 25 7f 75 08
95 01 81 06 05 0c 0a 38 02 95 01 81 06 c0 c0
```

`parse_descriptor` reads it as: **8 button bits**, 12-bit X/Y (`0x0FF8` range =
`-2048..2047`), 8-bit relative wheel, and one Consumer **AC Pan** input usage.
The AC Pan usage is declared but never emitted (see below), so the profile does
*not* claim `hscroll_left` / `hscroll_right`.

### Buttons that actually reach the host

Captured live from the receiver while pressing one control at a time (report
layout: byte 0 button bitmap, bytes 1–3 packed 12-bit X/Y, byte 4 wheel, byte 5
AC Pan):

| Control on the mouse | HID button bit | Config key |
|---|---|---|
| Left click | 1 | OS left click |
| Right click | 2 | OS right click |
| Wheel click | 3 | `middle` |
| Rear side button (nearer palm), "Back" | 4 | `xbutton1` |
| Front side button (nearer nose), "Forward" | 5 | `xbutton2` |

`TECKNET_GM011_BUTTONS = ("middle", "xbutton1", "xbutton2")`.

Controls that never reach the host:

* **Fire button** (the long paddle above the side buttons) does not emit a
  button bit at all — firmware translates it into three left clicks
  (three button-1 press/release pairs), so it cannot be remapped by an OS hook.
* **DPI +**, **DPI −** and the **lighting** button send nothing to the host.
* **No AC Pan events** were ever produced; the mouse has no horizontal wheel.
* Wheel notches arrive as a plain `±1` relative wheel, no hi-res wheel.

Consequences for the profile flags: `supports_dpi=False`,
`supports_gesture=False`, `supports_battery=False`, `has_hires_wheel=False`,
`has_thumbwheel=False`, no `dpi_switch` key.  `dpi_min=800` / `dpi_max=12800`
are metadata only (sensor writes are never attempted; see `Engine.set_dpi`).

The mouse's own manual lists six on-device DPI levels: green / red / blue /
yellow / purple / cyan, cycled with the DPI buttons and lit by the LEDs.

## Vendor Windows driver — what is (and is not) reachable

The vendor's Windows driver (`TK-GM011_Driver_SetupV1.0.9.exe`) was unpacked
and inspected to see whether Mouser could support the extra buttons.  Findings:

* Inno Setup 6.3.0 installer (needs innoextract built from `HEAD` to extract).
  Inside is an Electron + **Go 1.24.2** application (module `smurfs`, package
  `driver`, files `mouse_game_driver.go` and `dongle_driver.go`, using
  `github.com/karalabe/hid`).
* Device tables:
  * `device/modellist.json` — model ID `0x00710077` ("HTS068", `Mouse_Game`),
    plus dongles `0x01660003` ("BYKC 6239 Dongle") and `0x01660004`
    ("BYKC 6219 Dongle").  The GM011's receiver (`0x32C2` / `0x0027`) is not
    listed under these ids, so the driver reaches it through a different vendor
    report path.
  * `device/0x00710077/config.json` — `SensorInfo` S203, 61 steps, 800..12800
    DPI, `DPI.MaxLevels = 6`, defaults 800/1200/2400/3200/4800/8000.
    (Those defaults line up with the six LED colours in the manual; the
    profile therefore advertises the sensor's 800..12800 range.)
* `data/keymap.json` defines the driver's remappable functions, which is the
  full list of what the firmware can be told to send:

  | Index | Function |
  |---|---|
  | 0 | Left Click |
  | 1 | Right Click |
  | 2 | Middle Click |
  | 3 | Back |
  | 4 | Advance (Forward) |
  | 5 | DPI + |
  | 6 | DPI − |
  | 7 | Fire Key |
  | 8 | Wheel Up |
  | 9 | Wheel Down |

  The driver UI shows those as a "Key Function" list over four profiles
  ("Modes" 1–4) with Apply / Reset buttons.

**Conclusion:** the reprogrammable buttons are a *firmware* state written over
the vendor's own HID protocol, not extra host-side buttons.  Remapping only
chooses which of the ten functions above the firmware emits per mode; it can
never make the host see a button that is not already in the list.  Mouser
deliberately does not talk that protocol: it would be a hardware-specific
write path with no upstream testing, and it adds nothing that the OS hooks can
use.  The only host-visible effect is the already-handled left/right/wheel/
`xbutton1`/`xbutton2` set, plus the firmware's triple-left-click Fire button.

If mode switching or DPI programming is ever wanted, the implementation would
need: a raw output report reader/writer behind the dongle interface, the
vendor's per-model configuration blob, and a live GM011 to validate writes
against — none of which exists in this branch.

## Layout and artwork

`TECKNET_GM011_LAYOUT` (`core/device_layouts.py`, key `tecknet_gm011`,
`manual_selectable: True`) documents the shell with three hotspots on
`images/tecknet-mice/gm011/mouse.png` (PNG **1672×941** RGBA, layout
`image_width` 460 / `image_height` 259 — same logical width as the other
landscape layouts, aspect ratio matched, transparent background):

| Hotspot | Label | Side | Measured px | normX / normY |
|---|---|---|---|---|
| `middle` | Middle button (`summaryType: "mapping"`) | left | (480, 415) | 0.2871 / 0.4410 |
| `xbutton2` | Forward button | left | (980, 595) | 0.5861 / 0.6323 |
| `xbutton1` | Back button | right | (1140, 525) | 0.6818 / 0.5579 |

In the artwork's angled view the nose points down-left, so the forward pill
sits left of and *below* the back pill, and the main wheel sits left of both.
No `dotScale`, no `isVScroll`, no `isHScroll` — the hotspots are far enough
apart for the default dot and the default label pills.  `_LAYOUT_BUTTONS` in
`core/logi_devices.py` maps `tecknet_gm011` to the same three button keys so
the override picker resolves them like the other layouts.

**Artwork provenance:** `images/tecknet-mice/gm011/mouse.png` is an original
illustration generated for Mouser with OpenAI image generation (transparent
background, dark shell, no logos or text) matching the real TK-GM011 shape.
Like the MS029 art it is an original AI creation, not derived from Tecknet
renders, and ships under Mouser's MIT license.

## Tests

* `tests/test_hid_descriptor.py` — the 67-byte GM011 descriptor parses to
  8 buttons, AC Pan and wheel.
* `tests/test_device_profiles.py` (`TecknetGm011DongleMatchTests`) — receiver
  ids, ids-alone-not-enough, descriptor match, rejection of a three-button
  descriptor on the same receiver, button set, registration and
  `profile_to_device_info` output, and MS029/GM011 receiver isolation.
* `tests/test_device_layouts.py` — hotspot keys match the profile buttons and
  `get_buttons_for_layout`, side pills and labels, artwork dimensions/aspect/
  transparency, hotspot pixels on measured controls, spot and label spacing.

## Platform status

Verified live on macOS with the real mouse behind its receiver.  The plain-HID
presence path is shared with the MS029, so Windows should behave identically
through hidapi (not yet measured with a GM011), and Linux evdev matching is
id/name-based and therefore does **not** claim a receiver dongle (documented in
[`teknet-port.md`](teknet-port.md)).
