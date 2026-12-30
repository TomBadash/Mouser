import unittest

from ui.locale_manager import LocaleManager, _TRANSLATIONS


class LocaleManagerTranslationTests(unittest.TestCase):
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
    EXPECTED = {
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

    def test_tr_action_translates_scroll_actions_in_chinese_locales(self):
        for locale, labels in self.EXPECTED.items():
            lm = LocaleManager(locale)
            for english_label, translated in labels.items():
                with self.subTest(locale=locale, label=english_label):
                    self.assertEqual(lm.trAction(english_label), translated)
                    self.assertNotEqual(lm.trAction(english_label), english_label)

    def test_tr_button_translates_vertical_scroll_in_chinese_locales(self):
        expected = {
            "zh_CN": "\u5782\u76f4\u6eda\u52a8",
            "zh_TW": "\u5782\u76f4\u6372\u52d5",
        }
        for locale, translated in expected.items():
            lm = LocaleManager(locale)
            for label in ("Vertical scroll", "Vertical Scroll"):
                with self.subTest(locale=locale, label=label):
                    self.assertEqual(lm.trButton(label), translated)
        self.assertEqual(LocaleManager("en").trButton("Vertical scroll"), "Vertical scroll")

    def test_vertical_scroll_strings_match_spec_in_all_locales(self):
        expected = {
            "en": {
                "mouse.vertical_scroll": "Vertical Scroll",
                "mouse.configure_vscroll_actions": (
                    "Configure separate actions for scroll up and down"
                ),
                "mouse.scroll_up": "SCROLL UP",
                "mouse.scroll_down": "SCROLL DOWN",
                "mouse.middle_click": "MIDDLE CLICK",
            },
            "zh_CN": {
                "mouse.vertical_scroll": "\u5782\u76f4\u6eda\u52a8",
                "mouse.configure_vscroll_actions": (
                    "\u4e3a\u5411\u4e0a\u548c\u5411\u4e0b\u6eda\u52a8"
                    "\u5206\u522b\u914d\u7f6e\u52a8\u4f5c"
                ),
                "mouse.scroll_up": "\u5411\u4e0a\u6eda\u52a8",
                "mouse.scroll_down": "\u5411\u4e0b\u6eda\u52a8",
                "mouse.middle_click": "\u4e2d\u952e\u70b9\u51fb",
            },
            "zh_TW": {
                "mouse.vertical_scroll": "\u5782\u76f4\u6372\u52d5",
                "mouse.configure_vscroll_actions": (
                    "\u70ba\u5411\u4e0a\u548c\u5411\u4e0b\u6372\u52d5"
                    "\u5206\u5225\u8a2d\u5b9a\u52d5\u4f5c"
                ),
                "mouse.scroll_up": "\u5411\u4e0a\u6372\u52d5",
                "mouse.scroll_down": "\u5411\u4e0b\u6372\u52d5",
                "mouse.middle_click": "\u4e2d\u9375\u9ede\u64ca",
            },
        }
        self.assertEqual(set(_TRANSLATIONS), set(expected))
        for locale, strings in expected.items():
            lm = LocaleManager(locale)
            for key, value in strings.items():
                with self.subTest(locale=locale, key=key):
                    self.assertEqual(_TRANSLATIONS[locale][key], value)
                    self.assertEqual(lm.tr(key), value)


if __name__ == "__main__":
    unittest.main()
