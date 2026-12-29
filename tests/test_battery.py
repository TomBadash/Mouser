import copy
import io
import re
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from core import hid_gesture
from core.config import DEFAULT_CONFIG
from core.engine import CONNECT_BATTERY_READ_ATTEMPTS, Engine

try:
    from PySide6.QtCore import QCoreApplication, QUrl
    from PySide6.QtQml import QQmlComponent, QQmlEngine
    from ui.backend import Backend
    from ui.locale_manager import _TRANSLATIONS
except ModuleNotFoundError:
    Backend = None

STATUS = hid_gesture.FEAT_BATTERY_STATUS
UNIFIED = hid_gesture.FEAT_UNIFIED_BATT
UNKNOWN = hid_gesture.BATTERY_LEVEL_UNKNOWN


class BatteryPayloadTests(unittest.TestCase):
    def test_battery_status_payloads(self):
        for params, expected in (
            ([50, 20, 0], (50, False)),
            ([0, 0, 0], (0, False)),
            ([0, 0, 1], (UNKNOWN, True)),
            ([0, 0, 2], (UNKNOWN, True)),
            ([0, 0, 3], (100, True)),
            ([0, 0, 4], (UNKNOWN, True)),
            ([0, 0, 5], (UNKNOWN, False)),
            ([60, 50, 1], (60, True)),
        ):
            with self.subTest(params=params):
                self.assertEqual(
                    hid_gesture.HidGestureListener._parse_battery_params(params, STATUS),
                    expected,
                )

    def test_unified_battery_keeps_its_real_level_while_charging(self):
        parse = hid_gesture.HidGestureListener._parse_battery_params
        self.assertEqual(parse([37, 4, 1], UNIFIED), (37, True))
        self.assertEqual(parse([0, 1, 1], UNIFIED), (0, True))
        self.assertIsNone(parse([], UNIFIED))

    def test_charge_complete_is_forwarded_after_charging(self):
        seen = []
        listener = hid_gesture.HidGestureListener(on_battery=lambda *a: seen.append(a))
        listener._battery_feature_id = STATUS
        out = io.StringIO()
        with redirect_stdout(out):
            for params in ([50, 20, 0], [0, 0, 1], [0, 0, 1], [0, 0, 3], [90, 50, 0]):
                listener._handle_battery_notification(params)
        self.assertEqual(
            seen, [(50, False, "mouse"), (UNKNOWN, True, "mouse"),
                   (100, True, "mouse"), (90, False, "mouse")]
        )
        self.assertIn("Battery event: level unknown (charging)", out.getvalue())


class ConnectBatteryReadTests(unittest.TestCase):
    def _run(self, results, passes):
        with (
            patch("core.engine.DeviceHook"),
            patch("core.engine.AppDetector"),
            patch("core.engine.load_config", return_value=copy.deepcopy(DEFAULT_CONFIG)),
        ):
            engine = Engine()
        seen = []
        engine.set_battery_callback(lambda *a: seen.append(a))
        read = Mock(side_effect=results)
        engine.hook._hid_gesture = SimpleNamespace(
            connected_device=object(), smart_shift_supported=True,
            read_all_batteries=read, read_smart_shift=Mock(),
        )
        stop = Mock()
        stop.is_set.return_value = False
        stop.wait.side_effect = [False] * (passes - 1) + [True]
        engine._battery_poll_loop(stop)
        engine.hook._hid_gesture.read_smart_shift.assert_not_called()
        return read, seen

    def test_reads_exactly_once_while_window_is_hidden(self):
        read, seen = self._run([{"mouse": (20, False)}], passes=5)
        read.assert_called_once_with()
        self.assertEqual(seen, [({"mouse": (20, False)},)])

    def test_retries_failed_read_a_limited_number_of_times(self):
        read, seen = self._run([{}] * 10, passes=8)
        self.assertEqual(read.call_count, CONNECT_BATTERY_READ_ATTEMPTS)
        self.assertEqual(seen, [])


@unittest.skipIf(Backend is None, "PySide6 not installed in test environment")
class BackendBatteryTests(unittest.TestCase):
    def setUp(self):
        patcher = patch("ui.backend.save_config")
        self.save = patcher.start()
        self.addCleanup(patcher.stop)

    def _backend(self, cfg=None, key="mx_vertical"):
        with (
            patch("ui.backend.load_config",
                  return_value=cfg or copy.deepcopy(DEFAULT_CONFIG)),
            patch("ui.backend.supports_login_startup", return_value=False),
        ):
            backend = Backend()
        backend._mouse_connected = True
        backend._connected_device_key = key
        backend._device_display_name = "MX Vertical"
        self.alerts = []
        backend.batteryLow.connect(lambda name, level: self.alerts.append((name, level)))
        return backend

    @staticmethod
    def _feed(backend, *events):
        for level, charging in events:
            backend._handleBatteryChange({"mouse": (level, charging)})

    def test_reported_mx_vertical_sequence_alerts_once_per_level(self):
        backend = self._backend()
        charging = (UNKNOWN, True)
        self._feed(
            backend, (90, False), (50, False), (20, False),
            charging, (20, False), charging, (20, False), charging,
            (90, False), charging, (90, False),
            (50, False), (20, False), (5, False), charging, (90, False), (50, False),
        )
        self.assertEqual([level for _, level in self.alerts], [20, 20, 5])
        self.assertEqual(self.alerts[0][0], "MX Vertical")

        self._feed(backend, charging)
        self.assertEqual(backend.batteryLevel, UNKNOWN)
        self.assertTrue(backend.batteryCharging)
        self.assertEqual(backend.batteryLastKnownLevel, 50)

    def test_straight_to_critical_alerts_once(self):
        backend = self._backend()
        self._feed(backend, (50, False), (5, False), (4, False), (20, False))
        self.assertEqual([level for _, level in self.alerts], [5])

    def test_no_alert_while_charging(self):
        backend = self._backend()
        self._feed(backend, (4, True), (15, True), (100, True))
        self.assertEqual(self.alerts, [])
        self.assertEqual(backend.batteryLastKnownLevel, -1)

    def test_state_survives_restart_and_is_per_device(self):
        backend = self._backend()
        self._feed(backend, (20, False))
        cfg = copy.deepcopy(backend._cfg)

        backend = self._backend(cfg)
        self._feed(backend, (UNKNOWN, True))
        self.assertEqual(backend.batteryLastKnownLevel, 20)
        self._feed(backend, (20, False))
        self.assertEqual(self.alerts, [])

        self.assertEqual(self._backend(cfg, key="other").batteryLastKnownLevel, -1)

    def test_unchanged_level_is_not_saved_again(self):
        backend = self._backend()
        self._feed(backend, (50, False), (50, False), (UNKNOWN, True), (50, False))
        self.save.assert_called_once()

    def test_defaults_are_not_mutated_and_bad_state_is_ignored(self):
        cfg = copy.deepcopy(DEFAULT_CONFIG)
        cfg["settings"]["battery_state"] = {"mx_vertical": {"level": "x", "alerted": []}}
        backend = self._backend(cfg)
        self.assertEqual(backend.batteryLastKnownLevel, -1)
        self._feed(backend, (20, False))
        self.assertEqual(len(self.alerts), 1)
        self.assertEqual(DEFAULT_CONFIG["settings"]["battery_state"], {})

    def test_failed_save_does_not_block_the_alert(self):
        self.save.side_effect = OSError("disk full")
        backend = self._backend()
        with redirect_stdout(io.StringIO()):
            self._feed(backend, (5, False))
        self.assertEqual(len(self.alerts), 1)

    def test_background_save_keeps_a_newly_chosen_language(self):
        backend = self._backend()
        backend.syncLanguage("zh_CN")
        self._feed(backend, (50, False))
        self.assertEqual(self.save.call_args.args[0]["settings"]["language"], "zh_CN")

    def test_keyboard_reading_alerts_for_the_keyboard_and_keeps_the_mouse(self):
        backend = self._backend()
        backend._engine = SimpleNamespace(connected_devices=[
            SimpleNamespace(device_type="mouse", key="mx_vertical",
                            display_name="MX Vertical"),
            SimpleNamespace(device_type="keyboard", key="craft",
                            display_name="Craft"),
        ])
        backend._handleBatteryChange({"mouse": (80, False), "keyboard": (60, False)})
        # An unsolicited notification covers one device only.
        backend._handleBatteryChange({"keyboard": (15, False)})

        self.assertEqual(self.alerts, [("Craft", 15)])
        self.assertEqual(backend.batteryLevel, 80)
        self.assertEqual(backend._battery_by_type["keyboard"], (15, False))
        self.assertEqual(backend._battery_state("mx_vertical")["level"], 80)
        self.assertEqual(backend._battery_state("craft")["level"], 15)

    def test_alert_text_formats_in_every_language(self):
        for lang, strings in _TRANSLATIONS.items():
            with self.subTest(lang=lang):
                text = strings["tray.battery_low"].format(device="MX", level=5)
                self.assertIn("MX", text)
                self.assertIn("5%", text)
                self.assertIn("{level}", strings["device.battery_charging_last"])
                self.assertTrue(strings["device.battery_charging"])
                self.assertTrue(strings["device.battery_charged"])


@unittest.skipIf(Backend is None, "PySide6 not installed in test environment")
class BatteryBadgeTests(unittest.TestCase):
    def test_badge_text_and_low_state(self):
        app = QCoreApplication.instance() or QCoreApplication([])
        self.assertIsNotNone(app)
        qml = (Path(__file__).parents[1] / "ui/qml/DevicePage.qml").read_text("utf-8")
        badge = qml[qml.index("id: battBadge"):qml.index("// Connection status badge")]
        visible = re.search(r"visible: (.+)", badge).group(1)
        shown = re.search(r"shownLevel:\s*(.+)", badge).group(1)
        text = re.search(
            r"text: (\{.*?\n {40}\})\n", badge, re.S
        ).group(1)
        engine = QQmlEngine()
        for level, charging, last, expected in (
            (50, False, 50, (True, "50%", 50)),
            (-1, True, 50, (True, "Charging (last 50%)", 100)),
            (-1, True, -1, (True, "Charging", 100)),
            (100, True, 50, (True, "Charged", 100)),
            (37, True, 20, (True, "37%", 100)),
            (5, False, 5, (True, "5%", 5)),
        ):
            with self.subTest(level=level, charging=charging, last=last):
                component = QQmlComponent(engine)
                component.setData((
                    "import QtQml\nQtObject {\n"
                    "property bool deviceConnectedHere: true\n"
                    "property var pageDevice: ({battery: %d, batteryCharging: %s,"
                    " batteryLastKnown: %d})\n"
                    "property var s\n"
                    "property bool vis: %s\nproperty int shown: %s\n"
                    "property string label: %s\n}"
                    % (level, str(charging).lower(), last, visible, shown, text)
                ).encode(), QUrl())
                obj = component.createWithInitialProperties({"s": _TRANSLATIONS["en"]})
                self.assertIsNotNone(obj, component.errorString())
                self.assertEqual(
                    (obj.property("vis"), obj.property("label"), obj.property("shown")),
                    expected,
                )


if __name__ == "__main__":
    unittest.main()
