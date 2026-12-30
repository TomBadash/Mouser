import os
import sys
import unittest
import ctypes
from types import SimpleNamespace
from unittest.mock import ANY, MagicMock, patch

try:
    import main_qml
except Exception:  # pragma: no cover - env without PySide6 / project deps
    main_qml = None


@unittest.skipIf(main_qml is None, "main_qml / PySide6 not available")
class MacOSLauncherPathTests(unittest.TestCase):
    def test_named_executable_uses_venv_shim_directory(self):
        executable = "/tmp/Mouser/.venv/bin/python"

        def fake_isfile(path):
            return path in {executable, "/tmp/Mouser/.venv/pyvenv.cfg"}

        with (
            patch.object(main_qml.sys, "executable", executable),
            patch.object(main_qml.os.path, "isfile", side_effect=fake_isfile),
        ):
            self.assertEqual(
                main_qml._macos_named_executable_path(),
                "/tmp/Mouser/.venv/bin/Mouser",
            )

    def test_named_executable_uses_project_fallback_outside_venv(self):
        with (
            patch.object(main_qml.sys, "executable", "/usr/bin/python3"),
            patch.object(main_qml.os.path, "isfile", return_value=False),
            patch.object(main_qml, "ROOT", "/tmp/Mouser"),
        ):
            self.assertEqual(
                main_qml._macos_named_executable_path(),
                "/tmp/Mouser/build/macos/bin/Mouser",
            )

    def test_relaunch_noops_off_macos(self):
        with (
            patch.object(main_qml.sys, "platform", "linux"),
            patch.object(main_qml.os, "execv") as execv,
        ):
            main_qml._maybe_relaunch_with_mouser_process_name()
        execv.assert_not_called()

    def test_relaunch_stages_symlink_and_execs_named_path(self):
        executable = "/tmp/Mouser/.venv/bin/python"
        target = "/tmp/Mouser/.venv/bin/Mouser"
        staging = f"{target}.staging.1234"

        def fake_isfile(path):
            return path in {executable, "/tmp/Mouser/.venv/pyvenv.cfg"}

        with (
            patch.object(main_qml.sys, "platform", "darwin"),
            patch.object(main_qml.sys, "executable", executable),
            patch.object(main_qml.sys, "argv", ["main_qml.py", "--show-window"]),
            patch.object(main_qml.os.path, "isfile", side_effect=fake_isfile),
            patch.object(main_qml.os, "makedirs") as makedirs,
            patch.object(main_qml.os, "symlink") as symlink,
            patch.object(main_qml.os, "replace") as replace,
            patch.object(main_qml.os, "getpid", return_value=1234),
            patch.object(main_qml.os, "execv") as execv,
            patch.dict(main_qml.os.environ, {}, clear=True),
        ):
            main_qml._maybe_relaunch_with_mouser_process_name()

        makedirs.assert_called_once_with("/tmp/Mouser/.venv/bin", exist_ok=True)
        symlink.assert_called_once_with(executable, staging)
        replace.assert_called_once_with(staging, target)
        execv.assert_called_once_with(target, [target, "main_qml.py", "--show-window"])


@unittest.skipIf(main_qml is None, "main_qml / PySide6 not available")
class AppIdentityTests(unittest.TestCase):
    def test_app_icon_uses_linux_runtime_asset(self):
        with (
            patch.object(main_qml.sys, "platform", "linux"),
            patch.object(main_qml, "linux_runtime_icon_path", return_value="/tmp/Mouser/linux/icons/hicolor/256x256/apps/io.github.tombadash.mouser.png"),
            patch.object(main_qml.os.path, "isfile", return_value=True),
            patch.object(main_qml, "QIcon", side_effect=lambda path: path),
        ):
            self.assertEqual(
                main_qml._app_icon(),
                "/tmp/Mouser/linux/icons/hicolor/256x256/apps/io.github.tombadash.mouser.png",
            )

    def test_app_icon_uses_ico_on_windows(self):
        with (
            patch.object(main_qml.sys, "platform", "win32"),
            patch.object(main_qml, "ROOT", "/tmp/Mouser"),
            patch.object(main_qml.os.path, "isfile", return_value=True),
            patch.object(main_qml, "QIcon", side_effect=lambda path: path),
        ):
            self.assertEqual(
                main_qml._app_icon(),
                "/tmp/Mouser/images/logo.ico",
            )

    def test_windows_app_user_model_id_is_set_on_windows(self):
        set_app_id = MagicMock(return_value=0)
        fake_windll = SimpleNamespace(
            shell32=SimpleNamespace(SetCurrentProcessExplicitAppUserModelID=set_app_id)
        )

        with (
            patch.object(main_qml.sys, "platform", "win32"),
            patch.object(ctypes, "windll", fake_windll, create=True),
        ):
            main_qml._configure_windows_app_user_model_id()

        set_app_id.assert_called_once_with(main_qml.WINDOWS_APP_USER_MODEL_ID)

    def test_windows_app_user_model_id_noops_off_windows(self):
        with (
            patch.object(main_qml.sys, "platform", "linux"),
            patch.object(ctypes, "windll", create=True) as windll,
        ):
            main_qml._configure_windows_app_user_model_id()

        self.assertFalse(windll.mock_calls)

    def test_linux_desktop_file_name_is_set_on_linux(self):
        app = MagicMock()

        with patch.object(main_qml.sys, "platform", "linux"):
            main_qml._configure_linux_desktop_file_name(app)

        app.setDesktopFileName.assert_called_once_with(
            main_qml.LINUX_DESKTOP_FILE_BASENAME
        )

    def test_linux_desktop_file_name_noops_off_linux(self):
        app = MagicMock()

        with patch.object(main_qml.sys, "platform", "darwin"):
            main_qml._configure_linux_desktop_file_name(app)

        app.setDesktopFileName.assert_not_called()

    def test_macos_dock_icon_refresh_schedules_immediate_and_delayed_reapply(self):
        with (
            patch.object(main_qml.sys, "platform", "darwin"),
            patch.object(main_qml.QTimer, "singleShot") as single_shot,
        ):
            main_qml._schedule_macos_dock_icon_refresh()

        self.assertEqual(
            [call.args for call in single_shot.call_args_list],
            [
                (0, main_qml._install_macos_dock_icon),
                (250, main_qml._install_macos_dock_icon),
            ],
        )


@unittest.skipIf(main_qml is None, "main_qml / PySide6 not available")
class MacOSStatusItemReinstallTests(unittest.TestCase):
    _global_names = (
        "_MACOS_ACTIVATION_POLICY_REGULAR",
        "_MACOS_NATIVE_STATUS_ITEM",
        "_MACOS_NATIVE_STATUS_TARGET",
        "_MACOS_STATUS_ITEM_PARAMS",
        "_MACOS_STATUS_ITEM_REINSTALL_GENERATION",
    )

    def setUp(self):
        self._original_globals = {
            name: getattr(main_qml, name) for name in self._global_names
        }
        for name in self._global_names:
            self.addCleanup(setattr, main_qml, name, self._original_globals[name])

    @staticmethod
    def _attached_status_item():
        return SimpleNamespace(
            button=lambda: SimpleNamespace(window=lambda: object())
        )

    def _queue_reinstall_callbacks(self):
        callbacks = []
        with (
            patch.object(main_qml.sys, "platform", "darwin"),
            patch.object(
                main_qml.QTimer,
                "singleShot",
                side_effect=lambda delay, callback: callbacks.append((delay, callback)),
            ),
        ):
            main_qml._schedule_macos_status_item_reinstall()
        self.assertEqual([delay for delay, _ in callbacks], [0, 250])
        return [callback for _, callback in callbacks]

    def test_successful_immediate_reinstall_skips_delayed_replacement(self):
        main_qml._MACOS_STATUS_ITEM_PARAMS = ("menu", lambda: None)
        status_item = self._attached_status_item()

        def install(*_args):
            main_qml._MACOS_NATIVE_STATUS_ITEM = status_item
            return status_item

        with patch.object(
            main_qml,
            "_install_native_macos_status_item",
            side_effect=install,
        ) as installer:
            immediate, delayed = self._queue_reinstall_callbacks()
            immediate()
            delayed()

        installer.assert_called_once_with("menu", ANY)

    def test_delayed_reinstall_runs_only_when_immediate_attempt_failed(self):
        main_qml._MACOS_STATUS_ITEM_PARAMS = ("menu", lambda: None)
        status_item = self._attached_status_item()

        def install(*_args):
            if installer.call_count == 1:
                return None
            main_qml._MACOS_NATIVE_STATUS_ITEM = status_item
            return status_item

        with patch.object(
            main_qml,
            "_install_native_macos_status_item",
            side_effect=install,
        ) as installer:
            immediate, delayed = self._queue_reinstall_callbacks()
            immediate()
            delayed()

        self.assertEqual(installer.call_count, 2)

    def test_delayed_reinstall_runs_when_appkit_detaches_the_new_item(self):
        main_qml._MACOS_STATUS_ITEM_PARAMS = ("menu", lambda: None)
        status_item = self._attached_status_item()

        def install(*_args):
            main_qml._MACOS_NATIVE_STATUS_ITEM = status_item
            return status_item

        with patch.object(
            main_qml,
            "_install_native_macos_status_item",
            side_effect=install,
        ) as installer:
            immediate, delayed = self._queue_reinstall_callbacks()
            immediate()
            main_qml._MACOS_NATIVE_STATUS_ITEM = None
            delayed()

        self.assertEqual(installer.call_count, 2)

    def test_policy_change_invalidates_stale_reinstall_callbacks(self):
        main_qml._MACOS_STATUS_ITEM_PARAMS = ("menu", lambda: None)
        main_qml._MACOS_ACTIVATION_POLICY_REGULAR = False
        main_qml._MACOS_STATUS_ITEM_REINSTALL_GENERATION = 10
        appkit = SimpleNamespace(
            NSApplicationActivationPolicyRegular="regular",
            NSApplicationActivationPolicyAccessory="accessory",
            NSApp=SimpleNamespace(setActivationPolicy_=MagicMock()),
        )
        callbacks = []

        with (
            patch.object(main_qml.sys, "platform", "darwin"),
            patch.object(main_qml, "_macos_appkit", return_value=appkit),
            patch.object(main_qml, "_install_macos_dock_icon"),
            patch.object(main_qml, "_schedule_macos_dock_icon_refresh"),
            patch.object(
                main_qml.QTimer,
                "singleShot",
                side_effect=lambda delay, callback: callbacks.append((delay, callback)),
            ),
            patch.object(main_qml, "_install_native_macos_status_item") as installer,
        ):
            main_qml._set_macos_activation_policy(regular=True)
            main_qml._set_macos_activation_policy(regular=False)
            self.assertEqual([delay for delay, _ in callbacks], [0, 250])
            immediate, delayed = [callback for _, callback in callbacks]
            immediate()
            delayed()

        installer.assert_not_called()
        self.assertEqual(main_qml._MACOS_STATUS_ITEM_REINSTALL_GENERATION, 12)

    def test_failed_initial_native_install_leaves_qt_fallback_unarmed(self):
        main_qml._MACOS_STATUS_ITEM_PARAMS = None

        with (
            patch.object(main_qml.sys, "platform", "darwin"),
            patch.object(main_qml, "_macos_appkit", return_value=None),
        ):
            self.assertIsNone(
                main_qml._install_native_macos_status_item("menu", lambda: None)
            )

        self.assertIsNone(main_qml._MACOS_STATUS_ITEM_PARAMS)
        with (
            patch.object(main_qml.sys, "platform", "darwin"),
            patch.object(main_qml.QTimer, "singleShot") as single_shot,
        ):
            main_qml._schedule_macos_status_item_reinstall()
        single_shot.assert_not_called()

    def test_remove_failure_keeps_existing_item_and_does_not_replace_it(self):
        original_item = object()
        original_target = object()
        original_params = ("old-menu", lambda: None)
        status_bar = SimpleNamespace(
            removeStatusItem_=MagicMock(side_effect=RuntimeError("remove failed"))
        )
        appkit = SimpleNamespace(
            NSStatusBar=SimpleNamespace(systemStatusBar=lambda: status_bar)
        )
        main_qml._MACOS_NATIVE_STATUS_ITEM = original_item
        main_qml._MACOS_NATIVE_STATUS_TARGET = original_target
        main_qml._MACOS_STATUS_ITEM_PARAMS = original_params

        with (
            patch.object(main_qml.sys, "platform", "darwin"),
            patch.object(main_qml, "_macos_appkit", return_value=appkit),
            patch("builtins.print") as printed,
        ):
            self.assertIsNone(
                main_qml._install_native_macos_status_item("new-menu", lambda: None)
            )

        status_bar.removeStatusItem_.assert_called_once_with(original_item)
        self.assertIs(main_qml._MACOS_NATIVE_STATUS_ITEM, original_item)
        self.assertIs(main_qml._MACOS_NATIVE_STATUS_TARGET, original_target)
        self.assertIs(main_qml._MACOS_STATUS_ITEM_PARAMS, original_params)
        printed.assert_called_once()


@unittest.skipIf(main_qml is None, "main_qml / PySide6 not available")
class MacOSStatusItemEventTests(unittest.TestCase):
    def _appkit(self, event=None):
        return SimpleNamespace(
            NSLeftMouseDown=1,
            NSRightMouseDown=3,
            NSOtherMouseDown=25,
            NSControlKeyMask=1 << 18,
            NSAlternateKeyMask=1 << 19,
            NSApp=SimpleNamespace(currentEvent=lambda: event),
        )

    def _event(self, event_type, modifiers=0):
        return SimpleNamespace(type=lambda: event_type, modifierFlags=lambda: modifiers)

    def test_status_event_routes_plain_left_click_to_primary(self):
        appkit = self._appkit()
        event = self._event(appkit.NSLeftMouseDown)
        self.assertFalse(main_qml._macos_status_event_opens_menu(event, appkit))

    def test_status_event_routes_right_control_and_option_click_to_menu(self):
        appkit = self._appkit()
        self.assertTrue(
            main_qml._macos_status_event_opens_menu(
                self._event(appkit.NSRightMouseDown),
                appkit,
            )
        )
        self.assertTrue(
            main_qml._macos_status_event_opens_menu(
                self._event(appkit.NSLeftMouseDown, appkit.NSControlKeyMask),
                appkit,
            )
        )
        self.assertTrue(
            main_qml._macos_status_event_opens_menu(
                self._event(appkit.NSLeftMouseDown, appkit.NSAlternateKeyMask),
                appkit,
            )
        )

    def test_status_click_dispatches_to_selected_handler(self):
        calls = []
        menu_event = self._event(3)
        appkit = self._appkit(menu_event)

        main_qml._dispatch_macos_status_item_click({
            "appkit": appkit,
            "primary": lambda: calls.append("primary"),
            "menu": lambda: calls.append("menu"),
        })

        self.assertEqual(calls, ["menu"])


@unittest.skipIf(main_qml is None, "main_qml / PySide6 not available")
class MacOSSystemQuitReasonTests(unittest.TestCase):
    def _descriptor(self, value):
        return SimpleNamespace(enumCodeValue=lambda: main_qml._four_char_code(value))

    def _appkit(self, *, descriptor):
        apple_event = SimpleNamespace(
            attributeDescriptorForKeyword_=lambda keyword: (
                descriptor if keyword == main_qml._four_char_code("why?") else None
            )
        )
        manager = SimpleNamespace(currentAppleEvent=lambda: apple_event)
        return SimpleNamespace(
            NSAppleEventManager=SimpleNamespace(
                sharedAppleEventManager=lambda: manager
            )
        )

    def test_system_quit_reason_codes_are_allowed_through(self):
        for reason in ("quia", "shut", "rest", "rlgo", "logo", "rrst", "rsdn"):
            with self.subTest(reason=reason):
                with (
                    patch.object(main_qml.sys, "platform", "darwin"),
                    patch.object(
                        main_qml,
                        "_macos_appkit",
                        return_value=self._appkit(descriptor=self._descriptor(reason)),
                    ),
                ):
                    self.assertTrue(
                        main_qml._macos_current_quit_is_system_session_event()
                    )

    def test_missing_or_unknown_quit_reason_stays_user_quit(self):
        for descriptor in (None, self._descriptor("quit")):
            with self.subTest(descriptor=descriptor):
                with (
                    patch.object(main_qml.sys, "platform", "darwin"),
                    patch.object(
                        main_qml,
                        "_macos_appkit",
                        return_value=self._appkit(descriptor=descriptor),
                    ),
                ):
                    self.assertFalse(
                        main_qml._macos_current_quit_is_system_session_event()
                    )


@unittest.skipIf(main_qml is None, "main_qml / PySide6 not available")
class MacOSQuitAndAccessibilityTests(unittest.TestCase):
    def test_quit_filter_hides_window_and_blocks_app_quit(self):
        root_window = MagicMock()
        event = MagicMock()
        event.type.return_value = main_qml.QEvent.Type.Quit
        event_filter = main_qml._MacOSQuitToTrayFilter(root_window)

        self.assertTrue(event_filter.eventFilter(None, event))

        root_window.hide.assert_called_once()
        event.ignore.assert_called_once()

    def test_quit_filter_allows_explicit_tray_quit(self):
        root_window = MagicMock()
        event = MagicMock()
        event.type.return_value = main_qml.QEvent.Type.Quit
        event_filter = main_qml._MacOSQuitToTrayFilter(root_window)

        event_filter.allow_quit()

        self.assertFalse(event_filter.eventFilter(None, event))
        root_window.hide.assert_not_called()
        event.ignore.assert_not_called()

    def test_quit_filter_allows_system_session_quit(self):
        root_window = MagicMock()
        event = MagicMock()
        event.type.return_value = main_qml.QEvent.Type.Quit
        event_filter = main_qml._MacOSQuitToTrayFilter(root_window)

        with patch.object(
            main_qml,
            "_macos_current_quit_is_system_session_event",
            return_value=True,
        ):
            self.assertFalse(event_filter.eventFilter(None, event))

        root_window.hide.assert_not_called()
        event.ignore.assert_not_called()

    def test_session_quit_fallback_does_not_allow_ordinary_quit(self):
        event_filter = main_qml._MacOSQuitToTrayFilter(MagicMock())

        with patch.object(
            main_qml,
            "_macos_current_quit_is_system_session_event",
            return_value=False,
        ):
            self.assertFalse(
                main_qml._allow_macos_session_quit_if_requested(event_filter)
            )

        event = MagicMock()
        event.type.return_value = main_qml.QEvent.Type.Quit
        self.assertTrue(event_filter.eventFilter(None, event))

    def test_session_quit_fallback_allows_system_quit(self):
        event_filter = main_qml._MacOSQuitToTrayFilter(MagicMock())

        with patch.object(
            main_qml,
            "_macos_current_quit_is_system_session_event",
            return_value=True,
        ):
            self.assertTrue(
                main_qml._allow_macos_session_quit_if_requested(event_filter)
            )

        event = MagicMock()
        event.type.return_value = main_qml.QEvent.Type.Quit
        self.assertFalse(event_filter.eventFilter(None, event))

    def test_engine_start_not_scheduled_without_accessibility(self):
        engine = MagicMock()

        with patch("PySide6.QtCore.QTimer.singleShot") as single_shot:
            started = main_qml._schedule_engine_start(
                engine,
                accessibility_granted=False,
            )

        self.assertFalse(started)
        single_shot.assert_not_called()
        engine.start.assert_not_called()

    def test_engine_start_schedules_when_accessibility_is_granted(self):
        engine = MagicMock()

        with patch("PySide6.QtCore.QTimer.singleShot") as single_shot:
            started = main_qml._schedule_engine_start(
                engine,
                accessibility_granted=True,
            )

        self.assertTrue(started)
        delay, callback = single_shot.call_args.args
        self.assertEqual(delay, 0)

        callback()
        engine.start.assert_called_once()

    def test_engine_start_invokes_handoff_hook_before_starting(self):
        engine = MagicMock()
        order = []
        engine.start.side_effect = lambda: order.append("engine.start")

        class _FakeTimer:
            last = None

            def __init__(self):
                _FakeTimer.last = self
                self.timeout = SimpleNamespace(connect=self._connect)
                self.stopped = False

            def _connect(self, cb):
                self.callback = cb

            def setInterval(self, ms):
                pass

            def start(self):
                pass

            def stop(self):
                self.stopped = True

        trusted = iter([False, True])
        with (
            patch.object(main_qml, "QTimer", _FakeTimer),
            patch.object(main_qml, "is_process_trusted", side_effect=lambda: next(trusted)),
        ):
            started = main_qml._schedule_engine_start(
                engine,
                accessibility_granted=False,
                on_engine_start=lambda: order.append("stop_preview"),
            )

            self.assertFalse(started)
            timer = _FakeTimer.last
            timer.callback()
            self.assertEqual(order, [])

            timer.callback()
            self.assertTrue(timer.stopped)
            self.assertEqual(order, ["stop_preview", "engine.start"])
            engine.start.assert_called_once()

    def test_accessibility_check_exception_fails_closed(self):
        locale_mgr = SimpleNamespace(tr=lambda key: key)

        with (
            patch.object(main_qml.sys, "platform", "darwin"),
            patch.object(main_qml, "is_process_trusted", side_effect=RuntimeError("boom")),
        ):
            self.assertFalse(main_qml._check_accessibility(locale_mgr))

    def test_tray_minimized_notice_is_scheduled_with_module_qtimer(self):
        tray = MagicMock()
        locale_mgr = SimpleNamespace(tr=lambda key: f"translated:{key}")

        with patch.object(main_qml.QTimer, "singleShot") as single_shot:
            main_qml._schedule_tray_minimized_notice(tray, locale_mgr)

        delay, callback = single_shot.call_args.args
        self.assertEqual(delay, 400)

        callback()
        tray.showMessage.assert_called_once_with(
            "Mouser",
            "translated:tray.tray_message",
            main_qml.QSystemTrayIcon.MessageIcon.Information,
            5000,
        )


class _FakeSignal:
    def __init__(self):
        self._slots = []

    def connect(self, slot):
        self._slots.append(slot)

    def emit(self, *args):
        for slot in list(self._slots):
            slot(*args)


class _FakeMessageBox:
    instances = []
    Icon = SimpleNamespace(Warning="warning")
    StandardButton = SimpleNamespace(Ok="ok")

    def __init__(self):
        self.icon = None
        self.window_title = ""
        self.text = ""
        self.informative_text = ""
        self.standard_buttons = None
        self.modal = True
        self.window_modality = None
        self.visible = False
        self.exec_called = False
        self.finished = _FakeSignal()
        _FakeMessageBox.instances.append(self)

    def setIcon(self, icon):
        self.icon = icon

    def setWindowTitle(self, title):
        self.window_title = title

    def setText(self, text):
        self.text = text

    def setInformativeText(self, text):
        self.informative_text = text

    def setStandardButtons(self, buttons):
        self.standard_buttons = buttons

    def setModal(self, modal):
        self.modal = modal

    def setWindowModality(self, modality):
        self.window_modality = modality

    def show(self):
        self.visible = True

    def exec(self):
        self.exec_called = True

    def close(self):
        was_visible = self.visible
        self.visible = False
        if was_visible:
            self.finished.emit(0)


class _FakeDialogTimer:
    instances = []

    def __init__(self, parent=None):
        self.parent = parent
        self.interval = None
        self.active = False
        self.timeout = _FakeSignal()
        _FakeDialogTimer.instances.append(self)

    def setInterval(self, ms):
        self.interval = ms

    def start(self):
        self.active = True

    def stop(self):
        self.active = False

    def isActive(self):
        return self.active


@unittest.skipIf(main_qml is None, "main_qml / PySide6 not available")
class MacOSAccessibilityDialogTests(unittest.TestCase):
    def setUp(self):
        from ui.locale_manager import LocaleManager

        main_qml._close_accessibility_dialog()
        _FakeMessageBox.instances.clear()
        _FakeDialogTimer.instances.clear()
        self.locale_mgr = LocaleManager(language="en")

    def tearDown(self):
        main_qml._close_accessibility_dialog()
        _FakeMessageBox.instances.clear()
        _FakeDialogTimer.instances.clear()

    def _patch_dialog_classes(self):
        return (
            patch.object(main_qml, "QMessageBox", _FakeMessageBox),
            patch.object(main_qml, "QTimer", _FakeDialogTimer),
        )

    def test_non_macos_returns_true_without_opening_settings(self):
        with (
            patch.object(main_qml.sys, "platform", "linux"),
            patch.object(main_qml, "is_process_trusted") as trusted,
            patch.object(main_qml, "open_accessibility_settings") as open_settings,
        ):
            self.assertTrue(main_qml._check_accessibility(self.locale_mgr))

        trusted.assert_not_called()
        open_settings.assert_not_called()
        self.assertEqual(_FakeMessageBox.instances, [])

    def test_already_trusted_checks_without_prompt_and_shows_no_dialog(self):
        with (
            patch.object(main_qml.sys, "platform", "darwin"),
            patch.object(main_qml, "is_process_trusted", return_value=True) as trusted,
            patch.object(main_qml, "open_accessibility_settings") as open_settings,
        ):
            self.assertTrue(main_qml._check_accessibility(self.locale_mgr))

        trusted.assert_called_once_with(prompt=False)
        open_settings.assert_not_called()
        self.assertEqual(_FakeMessageBox.instances, [])

    def test_untrusted_opens_settings_and_shows_non_modal_dialog_without_exec(self):
        box_patch, timer_patch = self._patch_dialog_classes()
        with (
            patch.object(main_qml.sys, "platform", "darwin"),
            patch.object(main_qml, "is_process_trusted", return_value=False) as trusted,
            patch.object(main_qml, "open_accessibility_settings", return_value=True) as open_settings,
            box_patch,
            timer_patch,
        ):
            self.assertFalse(main_qml._check_accessibility(self.locale_mgr))
            self.assertIs(main_qml._accessibility_dialog, _FakeMessageBox.instances[0])
            self.assertIsNotNone(main_qml._accessibility_dialog_timer)

        trusted.assert_called_once_with(prompt=False)
        open_settings.assert_called_once_with()
        self.assertEqual(len(_FakeMessageBox.instances), 1)
        box = _FakeMessageBox.instances[0]
        self.assertTrue(box.visible)
        self.assertFalse(box.exec_called)
        self.assertFalse(box.modal)
        self.assertEqual(box.window_modality, main_qml.Qt.WindowModality.NonModal)
        self.assertEqual(box.window_title, self.locale_mgr.tr("accessibility.title"))
        self.assertEqual(box.text, self.locale_mgr.tr("accessibility.text"))
        self.assertEqual(box.informative_text, self.locale_mgr.tr("accessibility.info"))
        self.assertIn("System & App Protection Override", box.text)
        self.assertIn("Mouser.app", box.text)
        self.assertEqual(len(_FakeDialogTimer.instances), 1)
        self.assertTrue(_FakeDialogTimer.instances[0].active)

    def test_exception_fails_closed_without_opening_settings_or_dialog(self):
        box_patch, timer_patch = self._patch_dialog_classes()
        with (
            patch.object(main_qml.sys, "platform", "darwin"),
            patch.object(main_qml, "is_process_trusted", side_effect=RuntimeError("boom")),
            patch.object(main_qml, "open_accessibility_settings") as open_settings,
            box_patch,
            timer_patch,
        ):
            self.assertFalse(main_qml._check_accessibility(self.locale_mgr))

        open_settings.assert_not_called()
        self.assertEqual(_FakeMessageBox.instances, [])
        self.assertIsNone(main_qml._accessibility_dialog)

    def test_dialog_stays_open_until_trusted_then_auto_closes_and_stops_timer(self):
        box_patch, timer_patch = self._patch_dialog_classes()
        state = {"trusted": False}

        def _trusted(prompt=False):
            self.assertFalse(prompt)
            return state["trusted"]

        with (
            patch.object(main_qml.sys, "platform", "darwin"),
            patch.object(main_qml, "is_process_trusted", side_effect=_trusted),
            patch.object(main_qml, "open_accessibility_settings", return_value=True),
            box_patch,
            timer_patch,
        ):
            self.assertFalse(main_qml._check_accessibility(self.locale_mgr))
            box = _FakeMessageBox.instances[0]
            timer = _FakeDialogTimer.instances[0]

            timer.timeout.emit()
            self.assertTrue(box.visible)
            self.assertTrue(timer.active)
            self.assertIs(main_qml._accessibility_dialog, box)

            state["trusted"] = True
            timer.timeout.emit()
            self.assertFalse(box.visible)
            self.assertFalse(timer.active)
            self.assertIsNone(main_qml._accessibility_dialog)
            self.assertIsNone(main_qml._accessibility_dialog_timer)

    def test_manual_close_stops_timer_and_clears_module_refs(self):
        box_patch, timer_patch = self._patch_dialog_classes()
        with (
            patch.object(main_qml.sys, "platform", "darwin"),
            patch.object(main_qml, "is_process_trusted", return_value=False),
            patch.object(main_qml, "open_accessibility_settings", return_value=True),
            box_patch,
            timer_patch,
        ):
            self.assertFalse(main_qml._check_accessibility(self.locale_mgr))
            box = _FakeMessageBox.instances[0]
            timer = _FakeDialogTimer.instances[0]
            self.assertTrue(timer.active)

            box.close()
            self.assertFalse(timer.active)
            self.assertIsNone(main_qml._accessibility_dialog)
            self.assertIsNone(main_qml._accessibility_dialog_timer)

    def test_untrusted_flow_starts_engine_live_and_closes_dialog_once_granted(self):
        box_patch, timer_patch = self._patch_dialog_classes()
        engine = MagicMock()
        state = {"trusted": False}

        with (
            patch.object(main_qml.sys, "platform", "darwin"),
            patch.object(
                main_qml, "is_process_trusted",
                side_effect=lambda prompt=False: state["trusted"],
            ),
            patch.object(main_qml, "open_accessibility_settings", return_value=True),
            box_patch,
            timer_patch,
        ):
            granted = main_qml._check_accessibility(self.locale_mgr)
            self.assertFalse(granted)
            self.assertFalse(
                main_qml._schedule_engine_start(engine, accessibility_granted=granted)
            )
            box = _FakeMessageBox.instances[0]
            dialog_timer = _FakeDialogTimer.instances[0]
            engine_timer = engine._accessibility_poll_timer

            dialog_timer.timeout.emit()
            engine_timer.timeout.emit()
            engine.start.assert_not_called()
            self.assertTrue(box.visible)

            state["trusted"] = True
            engine_timer.timeout.emit()
            dialog_timer.timeout.emit()

            engine.start.assert_called_once_with()
            self.assertFalse(engine_timer.active)
            self.assertFalse(dialog_timer.active)
            self.assertFalse(box.visible)

    def test_accessibility_locale_strings_are_accurate_in_all_locales(self):
        from ui.locale_manager import _TRANSLATIONS

        for lang in ("en", "zh_CN", "zh_TW"):
            with self.subTest(locale=lang):
                strings = _TRANSLATIONS[lang]
                text = strings["accessibility.text"]
                info = strings["accessibility.info"]
                self.assertIn("System & App Protection Override", text)
                self.assertIn("System & App Protection Override", info)
                self.assertIn("Mouser", text)
                self.assertIn("+", text)
                self.assertIn("Mouser.app", text)
                self.assertNotIn("Privacy_AccessibilityApps", text + info)
                self.assertNotIn("universalAccessAuthWarn", text + info)

        en_text = _TRANSLATIONS["en"]["accessibility.text"]
        self.assertIn("'System & App Protection Override'", en_text)
        self.assertIn("no restart", en_text.lower())
        self.assertNotIn("then restart Mouser", en_text)
        self.assertIn("\u65e0\u9700\u91cd\u542f", _TRANSLATIONS["zh_CN"]["accessibility.text"])
        self.assertIn("\u7121\u9700\u91cd\u65b0\u555f\u52d5", _TRANSLATIONS["zh_TW"]["accessibility.text"])


if __name__ == "__main__":
    unittest.main()
