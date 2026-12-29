# Mouser Focus Watcher

A small GNOME Shell extension (GNOME 45 and later). On Wayland, GNOME does not
tell programs which window has the focus, so without it Mouser cannot switch
profiles per app.

It answers one question on the session D-Bus: the path of the focused program.
It does not share window titles or a list of open windows.

- Object: `/github/mouser` on `org.gnome.Shell`
- Interface: `org.mouser.FocusWatcher`
- Method `GetFocusApp`, signal `FocusChanged`: a JSON string such as
  `{"executable": "/usr/bin/nautilus"}`, or `{}` when nothing has the focus

Install it from Mouser's settings page, log out and back in, and press
**Enable** there. To try it by hand:

```bash
gdbus call --session --dest org.gnome.Shell --object-path /github/mouser \
  --method org.mouser.FocusWatcher.GetFocusApp
```

Based on [focused-window-dbus](https://github.com/flexagoon/focused-window-dbus)
by flexagoon, MIT License (see `LICENSE`).
