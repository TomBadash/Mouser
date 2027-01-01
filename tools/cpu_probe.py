"""Measure Mouser's CPU while its settings window is open.

Usage (from the repo root, with the app's interpreter)::

    python tools/cpu_probe.py --seconds 10                # window open, idle
    python tools/cpu_probe.py --seconds 10 --select middle # hotspot selected
    python tools/cpu_probe.py --seconds 10 --offscreen     # no window on screen

The scene is built the way the real app builds it — ``Main.qml`` on a real
``Backend`` over a stubbed config — so the scene graph, the hotspot overlay and
the page timers are all live.  The printed number is process CPU time (every
thread, user + sys) divided by wall time, i.e. what Activity Monitor reports
for one core.

Why this exists: the app is a Qt Quick window, and any animation that runs
repaints the *whole* window on every frame.  A 60 fps animation nobody can see
(e.g. the selected-hotspot pulse while another app is in front) is the single
largest idle CPU cost of the app, so it needs a repeatable before/after number.
"""

from __future__ import annotations

import argparse
import copy
import os
import sys
import time
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def _build_scene(args):
    """Build the window the way main_qml does; return (app, engine, page)."""
    from PySide6.QtCore import Q_ARG, QEvent, QMetaObject, QObject, QTimer, Qt
    from PySide6.QtQml import QQmlApplicationEngine
    from PySide6.QtQuickControls2 import QQuickStyle
    from PySide6.QtWidgets import QApplication

    import main_qml
    from core.config import DEFAULT_CONFIG
    from core.logi_devices import build_connected_device_info
    from ui.backend import Backend
    from ui.locale_manager import LocaleManager

    for target in ("load_config", "save_config", "supports_login_startup"):
        patch(f"ui.backend.{target}", return_value=(
            copy.deepcopy(DEFAULT_CONFIG) if target == "load_config" else False)
        ).start()
    patch("core.config.save_config").start()

    QQuickStyle.setStyle("Material")
    app = QApplication.instance() or QApplication([])
    backend = Backend(engine=None, root_dir=str(ROOT))
    if args.device:
        backend._mouse_connected = True
        backend._apply_device_layout(
            build_connected_device_info(product_name=args.device))
        backend.mouseConnectedChanged.emit()

    engine = QQmlApplicationEngine()
    engine.addImageProvider("appicons", main_qml.AppIconProvider(str(ROOT)))
    engine.addImageProvider("systemicons", main_qml.SystemIconProvider())
    context = engine.rootContext()
    refs = []
    for name, value in {
        "backend": backend,
        "uiState": main_qml.UiState(app),
        "lm": LocaleManager("en"),
        "launchHidden": False,
        "appVersion": "",
        "appBuildMode": "",
        "appCommit": "",
        "appLaunchPath": "",
    }.items():
        context.setContextProperty(name, value)
        # The context property does not own the Python object: without a
        # reference the wrapper is collected and QML sees null.
        refs.append(value)
    engine.load(Path(ROOT / "ui/qml/Main.qml").as_uri())
    app._probe_refs = refs  # keep the context objects alive for the run
    window = engine.rootObjects()[0]
    page = next(
        o for o in window.findChildren(QObject)
        if o.metaObject().indexOfProperty("selectedButton") >= 0)

    if args.select:
        QMetaObject.invokeMethod(
            page, "selectButton", Qt.DirectConnection,
            Q_ARG("QVariant", args.select))
        print(f"[probe] selected hotspot: {args.select!r} -> "
              f"selectedButton={page.property('selectedButton')!r}")

    # Let the engine finish its first frames before the clock starts.
    for _ in range(120):
        app.processEvents()
        time.sleep(0.005)
    return app, engine, window


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seconds", type=float, default=10.0)
    parser.add_argument("--settle", type=float, default=6.0,
                        help="seconds to wait after building the scene before the "
                             "clock starts, so the measurement is the settled "
                             "idle cost rather than the selection pulse")
    parser.add_argument("--select", default="",
                        help="hotspot key to select (e.g. middle, xbutton1)")
    parser.add_argument("--device", default="MX Master 4",
                        help="device profile to show ('' for none connected)")
    parser.add_argument("--offscreen", action="store_true",
                        help="render offscreen instead of on screen")
    args = parser.parse_args(argv)

    if args.offscreen:
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

    from PySide6.QtCore import QTimer

    app, _engine, _window = _build_scene(args)

    state = {"cpu0": None, "wall0": None}

    def start():
        state["cpu0"] = time.process_time()
        state["wall0"] = time.monotonic()

    def stop():
        cpu = time.process_time() - state["cpu0"]
        wall = time.monotonic() - state["wall0"]
        print(f"[probe] cpu={cpu:.3f}s wall={wall:.3f}s -> {100.0 * cpu / wall:.1f}% "
              f"of one core (select={args.select or '-'}, "
              f"offscreen={bool(args.offscreen)})")
        app.quit()

    QTimer.singleShot(int(args.settle * 1000), start)
    QTimer.singleShot(int((args.settle + args.seconds) * 1000), stop)
    app.exec()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
