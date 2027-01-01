<div align="center">

<img src="images/logo_icon.png" width="120" alt="Mouser logo" />

# Mouser

**Make every button on your Logitech mouse do what you want.**

A free, open-source alternative to Logitech Options+ that runs entirely on your computer.<br />
No account. No cloud. No telemetry.

[![Latest release](https://img.shields.io/github/v/release/TomBadash/Mouser?style=flat-square&color=00d4aa&label=release)](https://github.com/TomBadash/Mouser/releases/latest)
[![Total downloads](https://img.shields.io/github/downloads/TomBadash/Mouser/total?style=flat-square&color=00d4aa&label=downloads)](https://github.com/TomBadash/Mouser/releases)
[![GitHub stars](https://img.shields.io/github/stars/TomBadash/Mouser?style=flat-square&color=00d4aa&label=stars)](https://github.com/TomBadash/Mouser/stargazers)
[![Contributors](https://img.shields.io/github/contributors/TomBadash/Mouser?style=flat-square&color=00d4aa)](https://github.com/TomBadash/Mouser/graphs/contributors)
[![MIT license](https://img.shields.io/github/license/TomBadash/Mouser?style=flat-square&color=00d4aa)](LICENSE)
<br />
[![Tests](https://img.shields.io/github/actions/workflow/status/TomBadash/Mouser/ci.yml?branch=master&style=flat-square&label=tests)](https://github.com/TomBadash/Mouser/actions/workflows/ci.yml)
[![CodeQL](https://img.shields.io/github/actions/workflow/status/TomBadash/Mouser/codeql.yml?branch=master&style=flat-square&label=CodeQL)](https://github.com/TomBadash/Mouser/actions/workflows/codeql.yml)
![Windows, macOS and Linux](https://img.shields.io/badge/works%20on-Windows%20%7C%20macOS%20%7C%20Linux-475569?style=flat-square)
![Bluetooth, Logi Bolt and Unifying](https://img.shields.io/badge/connects%20by-Bluetooth%20%7C%20Bolt%20%7C%20Unifying-475569?style=flat-square)
[![Sponsor](https://img.shields.io/badge/sponsor-%E2%9D%A4-ea4aaa?style=flat-square)](https://github.com/sponsors/TomBadash)

**English** · [Français](README_FR.md) · [简体中文](README_CN.md)

[Download](#download) · [First steps](#first-steps) · [What it can do](#what-it-can-do) · [Supported mice](#supported-mice) · [Help](#help) · [Contribute](#contribute)

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/mouse-dark.webp" />
  <img src="docs/images/mouse-light.webp" width="860" alt="Mouser's main window: an MX Master 3S with a label on each button showing what it does, and app profiles on the left" />
</picture>

</div>

## Download

Pick your system. The download starts right away.

<div align="center">

[![Download for Windows](https://img.shields.io/badge/Download-Windows-00a88a?style=for-the-badge)](https://github.com/TomBadash/Mouser/releases/latest/download/Mouser-Windows.zip)<br />
![Downloads of this version](https://img.shields.io/github/downloads/TomBadash/Mouser/latest/Mouser-Windows.zip?style=flat-square&color=00a88a&label=this%20version&displayAssetName=false)
![Downloads of all versions](https://img.shields.io/github/downloads/TomBadash/Mouser/Mouser-Windows.zip?style=flat-square&color=00a88a&label=all%20versions&displayAssetName=false)

[![Download for Mac with Apple Silicon](https://img.shields.io/badge/Download-Mac%20(Apple%20Silicon)-00a88a?style=for-the-badge&logo=apple&logoColor=white)](https://github.com/TomBadash/Mouser/releases/latest/download/Mouser-macOS.zip)<br />
![Downloads of this version](https://img.shields.io/github/downloads/TomBadash/Mouser/latest/Mouser-macOS.zip?style=flat-square&color=00a88a&label=this%20version&displayAssetName=false)
![Downloads of all versions](https://img.shields.io/github/downloads/TomBadash/Mouser/Mouser-macOS.zip?style=flat-square&color=00a88a&label=all%20versions&displayAssetName=false)

[![Download for Mac with Intel](https://img.shields.io/badge/Download-Mac%20(Intel)-00a88a?style=for-the-badge&logo=apple&logoColor=white)](https://github.com/TomBadash/Mouser/releases/latest/download/Mouser-macOS-intel.zip)<br />
![Downloads of this version](https://img.shields.io/github/downloads/TomBadash/Mouser/latest/Mouser-macOS-intel.zip?style=flat-square&color=00a88a&label=this%20version&displayAssetName=false)
![Downloads of all versions](https://img.shields.io/github/downloads/TomBadash/Mouser/Mouser-macOS-intel.zip?style=flat-square&color=00a88a&label=all%20versions&displayAssetName=false)

[![Download for Linux](https://img.shields.io/badge/Download-Linux-00a88a?style=for-the-badge&logo=linux&logoColor=white)](https://github.com/TomBadash/Mouser/releases/latest/download/Mouser-Linux.zip)<br />
![Downloads of this version](https://img.shields.io/github/downloads/TomBadash/Mouser/latest/Mouser-Linux.zip?style=flat-square&color=00a88a&label=this%20version&displayAssetName=false)
![Downloads of all versions](https://img.shields.io/github/downloads/TomBadash/Mouser/Mouser-Linux.zip?style=flat-square&color=00a88a&label=all%20versions&displayAssetName=false)

</div>

There is no installer: unzip the file and open Mouser.

> [!TIP]
> **Which Mac do I have?** Open the Apple menu → **About This Mac**. If it says *Chip: Apple M…*, choose Apple Silicon. If it says *Processor: Intel*, choose Intel.

| | What you need |
|---|---|
| **Windows** | Windows 10 or 11 |
| **Mac** | macOS 14 (Sonoma) or later |
| **Linux** | A recent distribution with glibc 2.43 or later, such as Ubuntu 26.04. On an older one, [run Mouser from source](#build-from-source). |

Release notes and older versions are on the [releases page](https://github.com/TomBadash/Mouser/releases). How releases are signed: [code signing policy](CODE_SIGNING.md).

## First steps

**1. Quit Logitech Options+.** The two apps compete for control of the mouse, so only one can run at a time.

**2. Open Mouser.** Your system may ask you to confirm the first time:

<details>
<summary><b>Windows</b>: "Windows protected your PC"</summary>

<br />

1. Right-click the zip, choose **Extract All**, and open the extracted folder.
2. Double-click `Mouser.exe`.
3. If the blue SmartScreen window appears, click **More info**, then **Run anyway**. It appears because Mouser is not code-signed.

</details>

<details>
<summary><b>Mac</b>: "Mouser can't be opened", and the Accessibility permission</summary>

<br />

1. Unzip the file and move `Mouser.app` to your **Applications** folder.
2. Open it. If macOS blocks it, go to **System Settings → Privacy & Security**, scroll down, and click **Open Anyway**. It is blocked because Mouser is not notarized by Apple.
3. Allow Mouser in **System Settings → Privacy & Security → Accessibility**. Without this, macOS does not let Mouser change what the buttons do.

   **On macOS 27.3 or later** the place is **System Settings → Privacy & Security → System & App Protection Override**. Click **+**, choose Mouser, then **Bypass System Protections**. macOS shows strong warnings, because this permission lets an app control the whole Mac.

If you updated Mouser and the buttons stopped working, remove Mouser from that list and add it again. The [Mac guide](readme_mac_osx.md) has more detail.

</details>

<details>
<summary><b>Linux</b>: one command to allow access to the mouse</summary>

<br />

Run this once, in the folder you extracted:

```bash
./install-linux-permissions.sh
```

Reconnect the mouse, then start Mouser with `./Mouser`. You do not need to run it as root.

</details>

**3. Find the Mouser icon.** Mouser starts quietly in the background, so no window opens. Click its icon next to the clock (on Windows it may be behind the **^** arrow) or in the Mac menu bar, and choose **Open Settings** if a menu appears. Opening Mouser a second time also brings up the window.

**4. Click a dot on the mouse picture and choose an action.** It works immediately; there is nothing to save.

> [!NOTE]
> Closing the window leaves Mouser running, so your buttons keep working. To stop it completely, right-click the icon and choose **Quit Mouser**. To have it start with your computer, turn on **General → Startup → Start at login**.

## What it can do

| | |
|---|---|
| 🖱️ **Change any button** | Give the middle, back, forward, gesture and scroll-mode buttons, and the side wheel, a new job. |
| 🪟 **Different buttons per app** | Back can close a tab in Chrome and copy in VS Code. Mouser switches when you change apps. |
| 👆 **Gestures** | Hold a button and slide the mouse up, down, left or right for four more actions. Works with almost any button. |
| ⌨️ **Your own shortcuts** | Press a key combination once to record it, then put it on a button. |
| 🎯 **Pointer speed** | Set the DPI with a slider, or put your presets on a button and cycle through them. |
| 🌀 **Scrolling** | Switch between click-by-click and free-spinning, let SmartShift choose for you, or reverse the direction. |
| 📸 **Screenshots** | Capture an area or the full screen, to the clipboard or to a file. |
| 🔋 **Battery** | See the battery level, and get an alert at 20% and at 5%. |
| 🌗 **Your look, your language** | Light and dark themes. English, French, Simplified Chinese and Traditional Chinese. |

<details>
<summary><b>All the actions you can put on a button</b></summary>

<br />

| Group | Actions |
|---|---|
| **Windows and desktops** | Switch windows, show desktop, previous or next desktop, Task View (Windows), Activities (Linux), Mission Control, App Exposé, Launchpad and Cycle Desktops (Mac), search (Windows and Mac), lock screen |
| **Browser** | Back, forward, new tab, close tab, reopen closed tab, reload, next or previous tab (Windows and Mac) |
| **Editing** | Copy, paste, cut, undo, redo, select all, save, find, emoji picker, clipboard history and voice typing (Windows) |
| **Media** | Volume up, volume down, mute, play / pause, next or previous track |
| **Navigation** | Page Up, Page Down, Home, End, zoom in, zoom out |
| **Mouse** | Left, right, middle, back or forward click |
| **Scroll and pointer** | Switch scroll mode, toggle SmartShift, cycle DPI presets |
| **Screenshots** | Area or full screen, to the clipboard or to a file |
| **More** | Your own keyboard shortcut, Gesture Swipe, Actions Ring, or do nothing special |

</details>

<details>
<summary><b>What the buttons do before you change anything</b></summary>

<br />

| Button | Starts as |
|---|---|
| Back / Forward | Back / Forward, as usual |
| Middle click | Middle click, as usual |
| Side wheel | Scrolls sideways, as usual |
| Gesture button | Task View (Windows), Activities (Linux), App Exposé (Mac) |
| Button behind the wheel | Switches between click-by-click and free-spinning scroll |
| Actions Ring panel (MX Master 4) | Opens the Actions Ring |
| DPI button (MX Vertical, Lift, M750), precision button (MX Ergo) | Unchanged |

</details>

<div align="center">

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/general-dark.webp" />
  <img src="docs/images/general-light.webp" width="405" alt="General settings: pointer speed, SmartShift, scroll force and appearance" />
</picture>
<img src="docs/images/actions-ring.webp" width="405" alt="The Actions Ring: a round menu with Task View, Play / Pause, Show Desktop and Screenshot" />

**General settings, and the Actions Ring: a quick menu around your pointer**

</div>

## Supported mice

| Mouse | Support |
|---|---|
| **MX Master 4** | ✅ Full, with Actions Ring and haptic feedback (experimental) |
| **MX Master 3S, 3, 2S and the original** | ✅ Full |
| **MX Anywhere 3S, 3, 2S and 2** | ✅ Full |
| **MX Vertical** | ✅ Full, including the DPI button |
| **M720 Triathlon** | ✅ Full (its DPI is fixed at 1000) |
| **M585 / M590** | ✅ Full, including wheel tilt |
| **Lift and Signature Plus M750** | ✅ Full: middle, back, forward and DPI buttons, and DPI |
| **ERGO M575 / M575S** | ✅ Full: middle, back and forward buttons, and DPI |
| **MX Ergo** | ✅ Full: middle, back, forward and precision buttons, and wheel tilt |
| **Signature M650** | ✅ Full: middle, back and forward buttons |
| **G502 family** | ✅ Full: middle, back, forward, wheel tilt and DPI |
| **Other G series mice** (G203, G304, G603, G703 and similar) | 🔎 Middle, back and forward buttons, and DPI. Not tried on real mice yet. |
| **Other Logitech mice** | 🔎 Often detected, with the basic buttons |
| **Tecknet TK-MS029** | 🟡 Wheel click, both side buttons and side-wheel horizontal scroll, on an illustration of the mouse. No gesture, DPI or battery controls — see below. |

"Full" means Mouser shows a picture of your mouse and you can set each button it supports by clicking it.

**Mice that are not Logitech** are read as plain HID devices, so Mouser can only remap the buttons the mouse itself sends. They have no gesture button, no battery readout, and their DPI is changed on the mouse — Mouser stores your DPI preference but cannot apply it (software DPI needs HID++). A Tecknet TK-MS029 (vendor 0x25A7 with product 0xFAA0, or a product name containing `tk-ms029`, and — on macOS and Windows — behind its 2.4 GHz receiver on product 0xFA61 only when the HID report descriptor shows the same buttons and horizontal wheel) is recognised by itself and shown on an illustration of the mouse: the wheel click, both side buttons and the sideways scroll from the side wheel can each be set — the same control set an MX Master 3S offers, minus its gesture button. Its DPI is set on the mouse only. Any remappable button on a supported mouse can run any action Mouser itself supports. On an already connected mouse you can also pick the **Generic 5-button mouse** layout by hand.

**Yours is missing or not quite right?** You can help without writing code: in Mouser, click **Copy device info** below the mouse and paste it into a [device request](https://github.com/TomBadash/Mouser/issues/new?template=device_request.yml).

## Your privacy

Mouser reads your mouse and keeps its settings in one file on your computer. It has no account, no analytics and no ads. The only time it goes online is to ask GitHub whether there is a newer version, and you can turn that off under **General → Check for updates**. It never installs an update by itself. The full [privacy policy](CODE_SIGNING.md#privacy-policy) is part of the code signing policy.

## Help

<details>
<summary><b>I opened Mouser and nothing happened</b></summary>

<br />

It is probably running. Look for its icon next to the clock or in the Mac menu bar, or open Mouser again to bring up the window. If you prefer the window to open every time, turn off **General → Startup → Start minimized**.

On Linux, start it from a terminal to see any error. `GLIBC_2.43 not found` means your distribution is older than the download supports; [run it from source](#build-from-source) instead.

</details>

<details>
<summary><b>My mouse says "Not Connected"</b></summary>

<br />

1. Check that Logitech Options+ is fully closed, including its background process.
2. Turn the mouse off and on.
3. On Linux, check that you ran `install-linux-permissions.sh` and reconnected the mouse.

Mouser does not pair a new mouse with a Logi Bolt receiver. Pair it first with [Logi Web Connect](https://logiwebconnect.com/), then open Mouser.

</details>

<details>
<summary><b>The mouse is connected, but the buttons do nothing new</b></summary>

<br />

- **Mac:** check the Accessibility permission in [First steps](#first-steps).
- **Windows:** a program that runs as administrator ignores Mouser unless Mouser also runs as administrator. Some games ignore it too.
- Right-click the Mouser icon. If the menu says **Enable Remapping**, click it.

</details>

<details>
<summary><b>App profiles do not switch on Linux</b></summary>

<br />

Install `xdotool` on X11 or `kdotool` on KDE Wayland. On GNOME 45 or later with Wayland, open Mouser's settings page, install the GNOME extension there, log out and back in, and press **Enable extension**. Other Wayland desktops are not supported yet, so they always use the default profile.

</details>

<details>
<summary><b>My antivirus warns about Mouser</b></summary>

<br />

This has been [reported](https://github.com/TomBadash/Mouser/issues/296). Mouser is unsigned and listens to mouse buttons, and some security tools flag that combination. Download it only from this page, and if you are not sure, read the code or build it yourself. On a work computer, ask your IT team first.

</details>

<details>
<summary><b>Where are my settings and logs?</b></summary>

<br />

**Windows**
- Settings: `%APPDATA%\Mouser\config.json`
- Logs: `%APPDATA%\Mouser\logs`

**Mac**
- Settings: `~/Library/Application Support/Mouser/config.json`
- Logs: `~/Library/Logs/Mouser`

**Linux**
- Settings: `~/.config/Mouser/config.json`
- Logs: `~/.local/state/Mouser/logs`

To move your setup to another computer, copy `config.json`.

</details>

<a id="uninstall"></a>
<details>
<summary><b>How do I uninstall Mouser?</b></summary>

<br />

1. Turn off **General → Startup → Start at login**.
2. Right-click the Mouser icon and choose **Quit Mouser**.
3. Delete the Mouser folder, or `Mouser.app` on a Mac.
4. To remove your settings and logs too, delete the folders listed under "Where are my settings and logs?" above.

On a Mac, also remove Mouser from **System Settings → Privacy & Security → Accessibility** (**System & App Protection Override** from macOS 27.3 on).

On Linux, also remove the permission rule and the app menu entry:

```bash
sudo rm /etc/udev/rules.d/69-mouser-logitech.rules
rm -f ~/.local/share/applications/io.github.tombadash.mouser.desktop
```

</details>

<details>
<summary><b>What does not work yet</b></summary>

<br />

- If you use several Logitech mice on one computer, they share the same button settings.
- Reversed scrolling can misbehave in some games on Windows.
- On the list for later: pictures for more mice, separate settings per mouse, settings export and import, wider Wayland support, and plugins.

</details>

Still stuck? [Report a bug](https://github.com/TomBadash/Mouser/issues/new?template=bug_report.yml), [suggest a feature](https://github.com/TomBadash/Mouser/issues/new?template=feature_request.yml), or ask in [Discussions](https://github.com/TomBadash/Mouser/discussions). Found a security problem? Please follow the [security policy](.github/SECURITY.md).

## Contribute

Every bit helps, with or without code:

- ⭐ **Star the project** so others can find it.
- 🖱️ **Test your mouse** and [send its details](CONTRIBUTING_DEVICES.md).
- 🌍 **Improve a translation**, or report text that reads badly.
- 🛠️ **Send a pull request.** The [development guide](DEVELOPMENT.md) explains how Mouser works and how to run the tests.
- ❤️ **[Sponsor Mouser](https://github.com/sponsors/TomBadash)** if it saves you time.

### Build from source

You need Python 3.10 or later and `git`.

```bash
git clone https://github.com/TomBadash/Mouser.git
cd Mouser
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python main_qml.py
```

On Windows, use `.\.venv\Scripts\activate` instead of the `source` line. On Linux, also run `./packaging/linux/install-linux-permissions.sh` once and reconnect the mouse.

<details>
<summary><b>Build the app itself</b></summary>

<br />

- **Windows:** run `build.bat`. The app is created in `dist\Mouser\`.
- **Mac:** run `./build_macos_app.sh`. It creates `dist/Mouser.app`.
- **Linux:** install `libhidapi-dev`, then run `pyinstaller Mouser-linux.spec --noconfirm`. The app is created in `dist/Mouser/`.

Signing, target architecture and command-line options are in the [development guide](DEVELOPMENT.md#build-internals).

</details>

## Thanks

Mouser is built by its [contributors](https://github.com/TomBadash/Mouser/graphs/contributors). Thank you.

<details>
<summary><b>Who did what</b></summary>

<br />

- **[@andrew-sz](https://github.com/andrew-sz)**: macOS port: CGEventTap mouse hooking, Quartz key simulation, NSWorkspace app detection, and NSEvent media key support.
- **[@thisislvca](https://github.com/thisislvca)**: significant expansion of the project including macOS compatibility improvements, multi-device support, new UI features, and active triage of open issues.
- **[@awkure](https://github.com/awkure)**: cross-platform login startup (Windows registry + macOS LaunchAgent), single-instance guard, start-minimized option, and MX Master 4 detection.
- **[@hieshima](https://github.com/hieshima)**: Linux support (evdev + HID++ + uinput), mode-shift mapping, Smart Shift toggle, custom keyboard shortcut support, Linux connection-state stabilization, and macOS CGEventTap reliability fixes (auto re-enable on timeout, trackpad scroll filtering).
- **[@pavelzaichyk](https://github.com/pavelzaichyk)**: Next Tab / Previous Tab browser actions, persistent rotating log file storage, Smart Shift enhanced support (HID++ `0x2111`) with sensitivity control and scroll-mode sync.
- **[@nellwhoami](https://github.com/nellwhoami)**: Multi-language UI system (English, Simplified Chinese, Traditional Chinese) and Page Up / Page Down / Home / End navigation actions.
- **[@guilamu](https://github.com/guilamu)**: Mouse-to-mouse button remapping (left, right, middle, back, forward click) and HID++ stability fixes (stuck-button auto-release, auto-reconnect after consecutive timeouts, async dispatch queue for the Windows hook).
- **[@vcanuel](https://github.com/vcanuel)**: Logi Bolt receiver support on macOS via the `hidapi` fallback path.
- **[@farfromrefug](https://github.com/farfromrefug)**: smaller macOS bundle (Qt Quick Controls trim, QtDBus, Qt asset filtering).
- **[@MysticalMike60t](https://github.com/MysticalMike60t)**: README structure ideas (collapsible per-OS build sections).
- **[@davidnoyes](https://github.com/davidnoyes)**: Full Logitech MX Master 4 support: Actions Ring radial menu, per-slot haptics, stroke-aware gestures, dual-CID HID++ routing, and force-sensitivity control, integrating and adapting a range of community contributions; plus a charging-state indicator on the battery badge.
- **[@hughesyadaddy](https://github.com/hughesyadaddy)**: MX Master 4 firmware-first HID++ runtime, hardware-reported DPI persistence, Backend list-property memoization, and OS mouse-event passthrough when no Logitech device is connected.
- **[@laziukdavid](https://github.com/laziukdavid)**: Reworked swipe-gesture recognition and faster HID++ device detection.
- **[@FunJim](https://github.com/FunJim)**: Shift+wheel horizontal scroll on macOS/Windows/Linux, and preserving a symlinked config.json on atomic save.
- **[@chenqianhe](https://github.com/chenqianhe)**: macOS nested app-identity matching for per-app profiles.
- **[@liuxuAP369](https://github.com/liuxuAP369)**: Fractional macOS horizontal scroll delta handling.
- **[@winniesi](https://github.com/winniesi)**: Ping-pong desktop cycling action (macOS).
- **[@Archetipo95](https://github.com/Archetipo95)**: Physical scroll-wheel tilt support and reduced remapping latency on macOS.
- **[@zeward-lee](https://github.com/zeward-lee)**: Scan-code injection on remapped keystrokes so side-button copy/paste reaches UWP / Store apps.
- **[@ArtisticZhao](https://github.com/ArtisticZhao)**: Background HID polling no longer resets the system idle timer, so the display can sleep and the system can idle while Mouser runs (visibility-gated polling with an idle-grace period).
- **[@mizi](https://github.com/mizi)**: Scroll Force control: adjustable ratchet firmness for enhanced SmartShift (HID++ `0x2111`) devices, with a per-device Scroll page slider.
- **[@kevin-nous](https://github.com/kevin-nous)**: Original per-button slide-gesture concept (event-tap arming, dual-mode tap/gesture), which inspired the cross-platform "Gesture Swipe" action: any device-advertised button becomes a hold-and-slide gesture pad on Windows, macOS, and Linux.
- **[@unijiang](https://github.com/unijiang)**: Logitech M585/M590 Multi-Device Mouse support: device catalog entry (name/alias matched to avoid over-claiming the shared receiver PID), interactive hotspot layout, and wheel-tilt exposure as configurable left/right controls.
- **[@sim-pez](https://github.com/sim-pez)** and **[@leoliu0605](https://github.com/leoliu0605)**: faster, reliable Bluetooth reconnection on macOS.
- **[@tzagim](https://github.com/tzagim)**: low-battery alerts and an honest battery level while charging.
- **[@GeiserX](https://github.com/GeiserX)**: no more false 0% battery after pressing Back.
- **[@Terru03](https://github.com/Terru03)**: Mouser starts from `C:\Program Files` and other read-only folders.
- **[@RamiNoodle733](https://github.com/RamiNoodle733)** and **[@tdvk-hue](https://github.com/tdvk-hue)**: Linux fixes for the MX Vertical and for keyboards with a touchpad.
- **[@raduraducu](https://github.com/raduraducu)**, **[@l0000000lita](https://github.com/l0000000lita)**, **[@ZMel](https://github.com/ZMel)** and **[@Han1enG](https://github.com/Han1enG)**: macOS memory fixes and measurement tools.
- **[@PiLep](https://github.com/PiLep)**: French translation of the app.

</details>

## License

[MIT](LICENSE). Mouser is an independent project, not affiliated with or endorsed by Logitech. "Logitech", "MX Master" and "Options+" are trademarks of Logitech International S.A.
