// Tells Mouser which program has the focus, so that it can switch profiles on
// GNOME Wayland. Based on https://github.com/flexagoon/focused-window-dbus
//
// MIT License, Copyright (c) 2022 flexagoon. The full text is in LICENSE.
//
// Every program in the session can read this, so it gives the path of the
// focused program and nothing else: no window title, no window list.
import Gio from "gi://Gio";
import GLib from "gi://GLib";
import Shell from "gi://Shell";
import { Extension } from "resource:///org/gnome/shell/extensions/extension.js";

const DBUS_SCHEMA = `
<node>
    <interface name="org.mouser.FocusWatcher">
        <method name="GetFocusApp">
            <arg type="s" direction="out" name="window" />
        </method>
        <signal name="FocusChanged">
            <arg type="s" name="window" />
        </signal>
    </interface>
</node>`;

export default class FocusWatcherExtension extends Extension {
  #windowTracker = null;
  #focusConnection = null;
  #dbus = null;

  #getExecutablePath(pid) {
    if (!pid || pid <= 0) return "";
    try {
      return GLib.file_read_link(`/proc/${pid}/exe`) || "";
    } catch (e) {
      // The process has gone, or belongs to someone else.
      return "";
    }
  }

  GetFocusApp() {
    const focusWindow = global.display.focus_window;
    if (!focusWindow) return "{}";
    return JSON.stringify({
      executable: this.#getExecutablePath(focusWindow.get_pid()),
    });
  }

  enable() {
    this.#dbus = Gio.DBusExportedObject.wrapJSObject(DBUS_SCHEMA, this);
    this.#dbus.export(Gio.DBus.session, "/github/mouser");

    this.#windowTracker = Shell.WindowTracker.get_default();
    this.#focusConnection = this.#windowTracker.connect(
      "notify::focus-app",
      () => {
        this.#dbus.emit_signal(
          "FocusChanged",
          new GLib.Variant("(s)", [this.GetFocusApp()]),
        );
      },
    );
  }

  disable() {
    if (this.#focusConnection) {
      this.#windowTracker?.disconnect(this.#focusConnection);
      this.#focusConnection = null;
    }
    this.#windowTracker = null;

    if (this.#dbus) {
      this.#dbus.flush();
      this.#dbus.unexport();
      this.#dbus = null;
    }
  }
}
