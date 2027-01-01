import re
import unittest

from ui.locale_manager import AVAILABLE_LANGUAGES, LocaleManager, _TRANSLATIONS


class LocaleManagerTranslationTests(unittest.TestCase):
    def test_french_covers_english_strings_and_placeholders(self):
        english = _TRANSLATIONS["en"]
        french = _TRANSLATIONS["fr"]
        self.assertEqual(french.keys(), english.keys())
        placeholders = re.compile(r"%\d+|\{\w+\}")
        for key, source in english.items():
            with self.subTest(key=key):
                self.assertTrue(french[key].strip())
                self.assertCountEqual(
                    placeholders.findall(source), placeholders.findall(french[key])
                )

    def test_switch_to_french_and_back(self):
        self.assertIn({"code": "fr", "name": "Français"}, AVAILABLE_LANGUAGES)
        lm = LocaleManager()
        lm.setLanguage("fr")
        self.assertEqual(lm.tr("scroll.language"), "Langue")
        self.assertEqual(lm.trButton("Back button"), "Précédent")
        self.assertEqual(lm.trProfile("default", "Default (All Apps)"), "Profil par défaut")
        self.assertEqual(lm.trProfile("default", "Photos"), "Photos")
        self.assertEqual(lm.trCategory("Mouse"), "Souris")
        self.assertEqual(lm.trAction("Copy (Cmd+C)"), "Copier (Cmd+C)")
        lm.setLanguage("en")
        self.assertEqual(lm.tr("scroll.language"), "Language")
        self.assertEqual(lm.trButton("Back button"), "Back button")

    def test_french_status_messages_preserve_user_data(self):
        lm = LocaleManager("fr")
        self.assertEqual(lm.trStatus("Saved"), "Enregistré")
        self.assertEqual(lm.trStatus("Profile: Saved"), "Profil actif\u00a0: Saved")
        self.assertEqual(lm.trStatus("Mouser 4.0 is available"), "Mouser 4.0 est disponible.")
        path = "/Images/été %1.png"
        self.assertEqual(lm.trStatus("Screenshot saved to " + path), "Capture enregistrée dans " + path)
        self.assertEqual(lm.trStatus("Unrecognized message"), "Unrecognized message")

    def test_french_ring_preserves_custom_shortcut_names(self):
        from ui.actions_ring_overlay import _resolve_ring_label

        self.assertEqual(_resolve_ring_label("copy", "Copy (Ctrl+C)", language="fr"), "Copier")
        self.assertEqual(_resolve_ring_label("custom:ctrl+c", "", "Copy", language="fr"), "Copy")

    def test_key_capture_error_messages_exist_in_all_locales(self):
        required = {
            "key_capture.error.unsupported_key",
            "key_capture.error.unknown_key",
            "key_capture.error.duplicate_key",
            "key_capture.error.multiple_main_keys",
            "key_capture.error.missing_main_key",
            "key_capture.error.empty_segment",
            "key_capture.error.unsupported",
        }

        for locale, strings in _TRANSLATIONS.items():
            with self.subTest(locale=locale):
                self.assertTrue(required.issubset(strings))
                for key in required:
                    self.assertTrue(strings[key].strip())

    def test_key_capture_recorder_strings_exist_in_all_locales(self):
        required = {
            "key_capture.placeholder_recording",
            "key_capture.record_hint",
            "key_capture.type_hint",
            "key_capture.mode_type",
            "key_capture.mode_record",
        }

        for locale, strings in _TRANSLATIONS.items():
            with self.subTest(locale=locale):
                self.assertTrue(required.issubset(strings))
                for key in required:
                    self.assertTrue(strings[key].strip())

    def test_key_capture_help_text_covers_the_supported_function_keys(self):
        for locale, strings in _TRANSLATIONS.items():
            with self.subTest(locale=locale):
                self.assertIn("f24", strings["key_capture.valid_keys"])

    def test_update_install_messages_exist_in_all_locales(self):
        required = {
            "scroll.update_idle",
            "scroll.update_available",
            "scroll.update_checking",
            "scroll.update_downloading",
            "scroll.update_verifying",
            "scroll.update_ready",
            "scroll.update_installing",
            "scroll.update_installed",
            "scroll.update_installed_version",
            "scroll.update_cancelled",
            "scroll.update_manual",
            "scroll.update_manual_windows",
            "scroll.update_manual_macos",
            "scroll.update_manual_linux",
            "scroll.update_no_asset",
            "scroll.update_error",
            "scroll.update_error_check_first",
            "scroll.update_error_network_error",
            "scroll.update_error_metadata_missing",
            "scroll.update_error_metadata_invalid",
            "scroll.update_error_permission_denied",
            "scroll.update_error_file_error",
            "scroll.update_error_install_failed",
            "scroll.update_error_sha256_mismatch",
            "scroll.update_error_size_mismatch",
            "scroll.update_error_expired_metadata",
            "scroll.update_error_older_build",
            "scroll.update_check",
            "scroll.update_download",
            "scroll.update_cancel",
            "scroll.update_verify",
            "scroll.update_install",
            "scroll.update_open_release",
        }

        for locale, strings in _TRANSLATIONS.items():
            with self.subTest(locale=locale):
                self.assertTrue(required.issubset(strings))
                for key in required:
                    self.assertTrue(strings[key].strip())


class AccessibilityLocaleTests(unittest.TestCase):
    """The QML accessibility labels added in this batch reference these
    keys. Missing them in a non-English locale silently regresses to a
    KeyError-as-empty-string in the QML lookup ``s[...]``, which leaves
    screen readers reading nothing for an interactive control.
    """

    REQUIRED_KEYS = frozenset({
        "dialog.close",
        "scroll.ignore_trackpad",
        "scroll.ignore_trackpad_desc",
        "scroll.smart_shift",
    })
    ENGLISH_VALUES = frozenset({
        "Close",
        "Ignore trackpad",
        "Only respond to mouse events, not trackpad or Magic Mouse",
    })

    def test_required_accessibility_keys_present_in_all_locales(self):
        for locale, strings in _TRANSLATIONS.items():
            with self.subTest(locale=locale):
                missing = self.REQUIRED_KEYS - strings.keys()
                self.assertFalse(missing, f"{locale} missing keys: {missing}")
                for key in self.REQUIRED_KEYS:
                    self.assertTrue(
                        strings[key].strip(),
                        f"{locale}.{key} is blank",
                    )

    def test_chinese_locales_do_not_passthrough_english(self):
        """Trackpad strings used to ship English text in the zh_CN and
        zh_TW maps. Pin that they are now actually localized."""
        for locale in ("zh_CN", "zh_TW"):
            with self.subTest(locale=locale):
                for key in (
                    "scroll.ignore_trackpad",
                    "scroll.ignore_trackpad_desc",
                ):
                    self.assertNotIn(
                        _TRANSLATIONS[locale][key],
                        self.ENGLISH_VALUES,
                        f"{locale}.{key} still ships English",
                    )
                self.assertNotEqual(
                    _TRANSLATIONS[locale]["scroll.smart_shift"],
                    "SmartShift",
                    f"{locale}.scroll.smart_shift still ships English",
                )


class ScrollActionLocaleTests(unittest.TestCase):
    ACTION_EXPECTED = {
        "fr": {
            "Scroll Up": "Défiler vers le haut",
            "Scroll Down": "Défiler vers le bas",
            "Scroll Left": "Défiler vers la gauche",
            "Scroll Right": "Défiler vers la droite",
        },
        "zh_CN": {
            "Scroll Up": "\u5411\u4e0a\u6eda\u52a8",
            "Scroll Down": "\u5411\u4e0b\u6eda\u52a8",
            "Scroll Left": "\u5411\u5de6\u6eda\u52a8",
            "Scroll Right": "\u5411\u53f3\u6eda\u52a8",
        },
        "zh_TW": {
            "Scroll Up": "\u5411\u4e0a\u6372\u52d5",
            "Scroll Down": "\u5411\u4e0b\u6372\u52d5",
            "Scroll Left": "\u5411\u5de6\u6372\u52d5",
            "Scroll Right": "\u5411\u53f3\u6372\u52d5",
        },
    }

    UI_EXPECTED = {
        "en": {
            "mouse.scroll_up": "Scroll up",
            "mouse.scroll_down": "Scroll down",
            "mouse.middle_click": "Middle click",
        },
        "fr": {
            "mouse.scroll_up": "Vers le haut",
            "mouse.scroll_down": "Vers le bas",
            "mouse.middle_click": "Clic du milieu",
        },
        "zh_CN": {
            "mouse.scroll_up": "\u5411\u4e0a\u6eda\u52a8",
            "mouse.scroll_down": "\u5411\u4e0b\u6eda\u52a8",
            "mouse.middle_click": "\u4e2d\u952e\u70b9\u51fb",
        },
        "zh_TW": {
            "mouse.scroll_up": "\u5411\u4e0a\u6372\u52d5",
            "mouse.scroll_down": "\u5411\u4e0b\u6372\u52d5",
            "mouse.middle_click": "\u4e2d\u9375\u9ede\u64ca",
        },
    }

    def test_tr_action_translates_scroll_actions(self):
        for locale, labels in self.ACTION_EXPECTED.items():
            lm = LocaleManager(locale)
            for english_label, translated in labels.items():
                with self.subTest(locale=locale, label=english_label):
                    self.assertEqual(lm.trAction(english_label), translated)
                    self.assertNotEqual(lm.trAction(english_label), english_label)

    def test_wheel_editor_strings_present_in_every_locale(self):
        for locale, strings in _TRANSLATIONS.items():
            for key in self.UI_EXPECTED["en"]:
                with self.subTest(locale=locale, key=key):
                    self.assertIn(key, strings)
        for locale, expected in self.UI_EXPECTED.items():
            for key, value in expected.items():
                with self.subTest(locale=locale, key=key):
                    self.assertEqual(_TRANSLATIONS[locale][key], value)


class ZoomResetLocaleTests(unittest.TestCase):
    """The Zoom Reset action ships in every locale, in the picker and in the ring."""

    ACTION_EXPECTED = {
        "fr": "Réinitialiser le zoom",
        "zh_CN": "\u91cd\u7f6e\u7f29\u653e",
        "zh_TW": "\u91cd\u8a2d\u7e2e\u653e",
    }

    def test_tr_action_localizes_zoom_reset(self):
        for locale, expected in self.ACTION_EXPECTED.items():
            with self.subTest(locale=locale):
                lm = LocaleManager(locale)
                self.assertEqual(lm.trAction("Zoom Reset"), expected)
                self.assertNotEqual(lm.trAction("Zoom Reset"), "Zoom Reset")

    def test_english_action_label_is_unchanged(self):
        self.assertEqual(LocaleManager("en").trAction("Zoom Reset"), "Zoom Reset")

    def test_french_ring_uses_the_short_zoom_reset_label(self):
        from ui.actions_ring_overlay import _resolve_ring_label

        self.assertEqual(
            _resolve_ring_label("zoom_reset", "Zoom Reset", language="fr"),
            "Zoom 100 %",
        )
        self.assertEqual(
            _resolve_ring_label("zoom_reset", "Zoom Reset", language="en"),
            "Zoom Reset",
        )


if __name__ == "__main__":
    unittest.main()
