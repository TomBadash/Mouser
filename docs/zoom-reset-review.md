# Review: adding a Zoom Reset action to the Navigation options

Status: decision record for this PR. The change is self-contained: one new
action in the per-platform `ACTIONS` tables, its ring entry, its icon and its
translations. No engine, QML, config or profile change.

## What "Zoom Reset" means

Browsers, editors, PDF viewers and Explorer reset the zoom level with
**Ctrl+0** (Windows/Linux) and **Cmd+0** (macOS). Adding it as a `zoom_reset`
action lets any button, gesture direction, ring slot or wheel mapping restore
100% zoom — the counterpart of the existing `zoom_in` / `zoom_out` actions,
which already live in the `Navigation` category.

## Decisions

| Question | Decision | Why |
| --- | --- | --- |
| Action id | `zoom_reset` | Matches the `zoom_in` / `zoom_out` naming scheme. |
| Label | `Zoom Reset` | Title case like the other action labels; translated through `_ACTION_TR`. |
| Category | `Navigation` | Next to Zoom In / Zoom Out in the picker and the README tables. |
| Windows | `[VK_CONTROL, VK_0]` (`VK_0 = 0x30`) | Ctrl+0; the `VK_OEM_*` neighbours already carry the same kind of constant. |
| Linux | `[KEY_LEFTCTRL, KEY_0]` | `KEY_0 = 11` already exists in the Linux key table. |
| macOS | no `keys`, handled in `_execute_mac_action` | Same shape as `zoom_in`/`zoom_out`, which are resolved in Python rather than through the table: one `send_key_combo([kVK_Command, kVK_ANSI_0], hold_ms=0)`. |
| macOS repeat count | **1 press**, not `_ZOOM_REPEAT = 3` | Repeating a reset is pointless, and it would fire Cmd+0 three times in apps where Cmd+0 does something else. Zoom in/out repeat because a gesture is a coarse step; a reset is idempotent. |
| Layout-aware digit | not in this PR | On layouts where the main-row digit needs Shift (AZERTY), a digit table would be needed. `master` has no such helper today, and `zoom_in`/`zoom_out` use the plain `kVK_ANSI_Equal` / `kVK_ANSI_Minus` constants too, so `zoom_reset` stays consistent with them. Worth revisiting together with a shared digit helper. |
| Wheel / hscroll mapping | untouched | `master` has no hscroll zoom state machine, and a reset has no direction to accumulate. Nothing to wire. |
| Actions Ring | short label + own icon | Every action id in each platform's `ACTIONS` table must appear in `RING_LABEL_MAP` and `RING_ICON_MAP` (guarded by tests), and the icon file must exist in `images/icons/ring/`. |
| Icon | new `magnifying-glass-reset.svg` | Reusing `magnifying-glass` (Find) or `arrow-counter-clockwise` (Undo) would read wrong inside the ring; a dedicated glyph keeps the icon set 1:1 with meaning. |
| Translations | fr / zh_CN / zh_TW | `Zoom Reset` → `Réinitialiser le zoom`, `重置缩放`, `重設縮放` (ring short label in French only — `_RING_TR` has no Chinese tables). |
| Stub table | untouched | The unsupported-platform stub `ACTIONS` table has no zoom entries at all. |

## Touchpoints

1. `core/key_simulator.py:270` — `VK_0 = 0x30` beside the `VK_OEM_*` constants.
2. `core/key_simulator.py:674-678` — win32 `ACTIONS`: `zoom_reset` after
   `zoom_out`. `execute_action` (line 792) is table-driven: **no change**.
3. `core/key_simulator.py:1245-1249` — macOS `_execute_mac_action`: single
   `send_key_combo([kVK_Command, kVK_ANSI_0], hold_ms=0)` then `return True`.
4. `core/key_simulator.py:1461-1465` — darwin `ACTIONS`: `zoom_reset` with
   `"keys": []`; `execute_action` (line 1602) calls `_execute_mac_action`
   first: **no change**.
5. `core/key_simulator.py:2009-2013` — linux `ACTIONS`: `zoom_reset` with
   `[KEY_LEFTCTRL, KEY_0]`. `execute_action` (line 2131): **no change**.
6. `core/key_simulator.py:2166` — stub `ACTIONS`: **no change**.
7. `ui/actions_ring_overlay.py:81` — `RING_LABEL_MAP["zoom_reset"] = "Zoom Reset"`.
8. `ui/actions_ring_overlay.py:136` — `RING_ICON_MAP["zoom_reset"] = "magnifying-glass-reset"`.
9. `images/icons/ring/magnifying-glass-reset.svg` — new asset (Phosphor-style,
   256 viewBox, `currentColor`, same shape language as the other files).
10. `ui/locale_manager.py:1560` (fr), `:1655` (zh_CN), `:1757` (zh_TW) — `_ACTION_TR`.
11. `ui/locale_manager.py:1900` (fr) — `_RING_TR` short label (`Zoom 100 %`).
12. `README.md:151`, `README_FR.md:153`, `README_CN.md:151` — Navigation row.
13. `tests/test_key_simulator.py:227` (macOS), `:566` (Windows), `:624` (Linux)
    — extend the zoom tests: action exists, category `Navigation`, expected
    keys, and one dispatch per platform.
14. `tests/test_locale_manager.py:254` — `_ACTION_TR` for fr/zh_CN/zh_TW and
    the French ring short label.

No QML change is needed: the action picker and the ring are driven entirely by
the platform `ACTIONS` table (`ui/backend.py:569-583`, `:636-650`), so the new
action appears in the Navigation group as soon as the table has it. No config
change is needed either: existing profiles keep working, and new mappings
validate against `ACTIONS` keys.

## Test guards that fail until every touchpoint is done

- `tests/test_config.py:627-638` — every action of every platform table needs a
  ring icon + ring name, and the icon directory must contain *exactly* the icons
  referenced by the maps (a new svg file is mandatory, an extra svg is a failure
  too).
- `tests/test_config.py:672-690` — default config actions must exist per platform.
- `tests/test_locale_manager.py:227-232` — translated action labels must differ
  from the English source.

## Residual risk

- `Zoom Reset` when a target app binds Ctrl+0 to something else (rare); the user
  can fall back to a custom shortcut, exactly as with Zoom In/Out.
- macOS: on layouts where the main-row digit needs Shift, `kVK_ANSI_0` alone
  sends the unshifted key; a layout-aware digit table would be needed there
  (see the decision table).
- The new SVG is hand-written in the Phosphor visual style; it is not copied
  from the Phosphor package, so its licence is the project's own.
