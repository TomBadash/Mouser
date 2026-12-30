import unittest
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from core import accessibility


class AccessibilityTests(unittest.TestCase):
    def test_returns_true_on_non_macos(self):
        with patch.object(accessibility.sys, "platform", "linux"):
            self.assertTrue(accessibility.is_process_trusted())

    def test_uses_basic_trust_check_without_prompt(self):
        fake_app_services = SimpleNamespace(
            AXIsProcessTrusted=lambda: False,
        )
        fake_core_foundation = SimpleNamespace(
            CFRelease=lambda _: None,
        )

        with (
            patch.object(accessibility.sys, "platform", "darwin"),
            patch("core.accessibility._load_frameworks", return_value=(
                fake_app_services,
                fake_core_foundation,
            )),
        ):
            self.assertFalse(accessibility.is_process_trusted())

    def test_macos_framework_load_failure_is_not_trusted(self):
        with (
            patch.object(accessibility.sys, "platform", "darwin"),
            patch("core.accessibility._load_frameworks", return_value=False),
        ):
            self.assertFalse(accessibility.is_process_trusted())

    def test_macos_trust_check_failure_is_not_trusted(self):
        def fail_trust_check():
            raise RuntimeError("trust API unavailable")

        fake_app_services = SimpleNamespace(
            AXIsProcessTrusted=fail_trust_check,
        )
        fake_core_foundation = SimpleNamespace(
            CFRelease=lambda _: None,
        )

        with (
            patch.object(accessibility.sys, "platform", "darwin"),
            patch("core.accessibility._load_frameworks", return_value=(
                fake_app_services,
                fake_core_foundation,
            )),
        ):
            self.assertFalse(accessibility.is_process_trusted())

    def test_uses_prompt_api_when_requested(self):
        calls = []
        fake_app_services = SimpleNamespace(
            AXIsProcessTrusted=lambda: False,
            AXIsProcessTrustedWithOptions=lambda options: calls.append(options) or False,
        )
        fake_core_foundation = SimpleNamespace(
            CFRelease=lambda options: calls.append(("release", options)),
        )

        with (
            patch.object(accessibility.sys, "platform", "darwin"),
            patch("core.accessibility._load_frameworks", return_value=(
                fake_app_services,
                fake_core_foundation,
            )),
            patch("core.accessibility._create_prompt_options", return_value="options"),
        ):
            self.assertFalse(accessibility.is_process_trusted(prompt=True))

        self.assertEqual(calls, ["options", ("release", "options")])

    def test_non_prompting_trust_check_never_calls_with_options_api(self):
        fake_app_services = SimpleNamespace(
            AXIsProcessTrusted=lambda: False,
            AXIsProcessTrustedWithOptions=MagicMock(
                side_effect=AssertionError("prompt API must not be called")
            ),
        )
        fake_core_foundation = SimpleNamespace(CFRelease=lambda _: None)

        with (
            patch.object(accessibility.sys, "platform", "darwin"),
            patch("core.accessibility._load_frameworks", return_value=(
                fake_app_services,
                fake_core_foundation,
            )),
        ):
            self.assertFalse(accessibility.is_process_trusted(prompt=False))

        fake_app_services.AXIsProcessTrustedWithOptions.assert_not_called()


class OpenAccessibilitySettingsTests(unittest.TestCase):
    def test_url_targets_privacy_accessibility_not_accessibility_apps(self):
        self.assertEqual(
            accessibility.ACCESSIBILITY_SETTINGS_URL,
            "x-apple.systempreferences:com.apple.preference.security?Privacy_Accessibility",
        )
        self.assertNotIn("Privacy_AccessibilityApps", accessibility.ACCESSIBILITY_SETTINGS_URL)

    def test_opens_settings_via_async_open_command(self):
        popen = MagicMock()
        with (
            patch.object(accessibility.sys, "platform", "darwin"),
            patch("core.accessibility.subprocess.Popen", popen),
        ):
            self.assertTrue(accessibility.open_accessibility_settings())

        popen.assert_called_once()
        argv = popen.call_args.args[0]
        self.assertEqual(argv, ["open", accessibility.ACCESSIBILITY_SETTINGS_URL])
        self.assertEqual(
            argv[1],
            "x-apple.systempreferences:com.apple.preference.security?Privacy_Accessibility",
        )

    def test_noop_off_macos(self):
        popen = MagicMock()
        with (
            patch.object(accessibility.sys, "platform", "linux"),
            patch("core.accessibility.subprocess.Popen", popen),
        ):
            self.assertFalse(accessibility.open_accessibility_settings())

        popen.assert_not_called()

    def test_returns_false_when_open_command_cannot_launch(self):
        with (
            patch.object(accessibility.sys, "platform", "darwin"),
            patch(
                "core.accessibility.subprocess.Popen",
                side_effect=OSError("open not found"),
            ),
        ):
            self.assertFalse(accessibility.open_accessibility_settings())


if __name__ == "__main__":
    unittest.main()
