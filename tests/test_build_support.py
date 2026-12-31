import os
import re
import stat
import unittest

from build_support import (
    normalized_qt_library_stem,
    should_keep_linux_qt_asset,
    windows_version_resource,
)


class LinuxQtAssetFilterTests(unittest.TestCase):
    def test_normalizes_versioned_abi3_shared_library_names(self):
        cases = {
            "/tmp/_internal/PySide6/libpyside6.abi3.so.6.11": "pyside6",
            "/tmp/_internal/PySide6/libpyside6qml.abi3.so.6.11": "pyside6qml",
            "/tmp/_internal/PySide6/libshiboken6.abi3.so.6.11": "shiboken6",
        }

        for path, expected in cases.items():
            with self.subTest(path=path):
                self.assertEqual(normalized_qt_library_stem(path), expected)

    def test_keeps_versioned_pyside6_abi3_runtime_library(self):
        runtime_paths = [
            "/tmp/_internal/PySide6/libpyside6.abi3.so.6.11",
            "/tmp/_internal/PySide6/libpyside6qml.abi3.so.6.11",
            "/tmp/_internal/PySide6/libshiboken6.abi3.so.6.11",
        ]

        for path in runtime_paths:
            with self.subTest(path=path):
                self.assertTrue(should_keep_linux_qt_asset(path))

    def test_keeps_core_qt_dependency_libraries(self):
        dependency_paths = [
            "/tmp/_internal/PySide6/Qt/lib/libQt6DBus.so.6",
            "/tmp/_internal/PySide6/Qt/lib/libQt6XcbQpa.so.6",
            "/tmp/_internal/PySide6/Qt/lib/libicui18n.so.73",
            "/tmp/_internal/PySide6/Qt/lib/libicuuc.so.73",
            "/tmp/_internal/PySide6/Qt/lib/libicudata.so.73",
        ]

        for path in dependency_paths:
            with self.subTest(path=path):
                self.assertTrue(should_keep_linux_qt_asset(path))

    def test_drops_unneeded_qt_webengine_binary(self):
        path = "/tmp/_internal/PySide6/Qt/lib/libQt6WebEngineCore.so.6"
        self.assertFalse(should_keep_linux_qt_asset(path))

    def test_drops_optional_qml_style_family(self):
        path = "/tmp/_internal/PySide6/qml/QtQuick/Controls/Fusion/Button.qml"
        self.assertFalse(should_keep_linux_qt_asset(path))


class LinuxPermissionPackagingTests(unittest.TestCase):
    def test_linux_permission_helper_files_exist(self):
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        helper = os.path.join(
            root, "packaging", "linux", "install-linux-permissions.sh"
        )
        rules = os.path.join(
            root, "packaging", "linux", "69-mouser-logitech.rules"
        )

        self.assertTrue(os.path.isfile(helper))
        if os.name == "posix":  # Windows does not keep the executable bit
            self.assertTrue(os.stat(helper).st_mode & stat.S_IXUSR)
        self.assertTrue(os.path.isfile(rules))

    def test_linux_spec_packages_linux_files_into_linux_directory(self):
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        spec_path = os.path.join(root, "Mouser-linux.spec")
        with open(spec_path, encoding="utf-8") as spec_file:
            spec_text = spec_file.read()

        linux_assets = (
            "69-mouser-logitech.rules",
            "install-linux-permissions.sh",
            "io.github.tombadash.mouser.desktop.in",
        )
        for asset_name in linux_assets:
            with self.subTest(asset=asset_name):
                self.assertRegex(
                    spec_text,
                    re.compile(
                        rf'os\.path\.join\(ROOT, "packaging", "linux", '
                        rf'"{re.escape(asset_name)}"\),\s*"linux",',
                        re.MULTILINE,
                    ),
                )
                self.assertNotIn(
                    f'os.path.join("linux", "{asset_name}")',
                    spec_text,
                )


class WindowsVersionResourceTests(unittest.TestCase):
    @staticmethod
    def _parse(version):
        """Evaluate the resource the way PyInstaller does, with plain stand-ins."""
        names = {
            "VSVersionInfo": lambda ffi, kids: (ffi, kids),
            "FixedFileInfo": lambda **fields: fields,
            "StringFileInfo": lambda tables: tables[0],
            "StringTable": lambda _language, strings: dict(strings),
            "StringStruct": lambda name, value: (name, value),
            "VarFileInfo": lambda values: values,
            "VarStruct": lambda name, values: (name, values),
        }
        ffi, kids = eval(windows_version_resource(version), names)
        return ffi, kids[0]

    def test_product_name_and_version_match_the_release(self):
        ffi, strings = self._parse("3.7.5")

        self.assertEqual(strings["ProductName"], "Mouser")
        self.assertEqual(strings["ProductVersion"], "3.7.5")
        self.assertEqual(strings["FileVersion"], "3.7.5")
        self.assertEqual(ffi["prodvers"], (3, 7, 5, 0))
        self.assertEqual(ffi["filevers"], (3, 7, 5, 0))

    def test_unusual_version_still_builds(self):
        ffi, strings = self._parse("dev")

        self.assertEqual(ffi["prodvers"], (0, 0, 0, 0))
        self.assertEqual(strings["ProductVersion"], "dev")


if __name__ == "__main__":
    unittest.main()
