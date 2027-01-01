import io
import unittest
from unittest.mock import patch

try:
    import main_qml
except Exception:  # pragma: no cover - env without PySide6 / project deps
    main_qml = None


@unittest.skipIf(main_qml is None, "main_qml / PySide6 not available")
class CliArgTests(unittest.TestCase):
    def test_help_exits_zero(self):
        for flag in ("-h", "--help"):
            with self.subTest(flag=flag):
                with patch("main_qml.os.write") as mock_write:
                    with self.assertRaises(SystemExit) as ctx:
                        main_qml._parse_cli_args(["main_qml.py", flag])
                self.assertEqual(ctx.exception.code, 0)
                mock_write.assert_called_once_with(
                    1, main_qml._CLI_USAGE.encode("utf-8")
                )

    def test_help_short_circuits_before_other_args(self):
        with patch("main_qml.os.write") as mock_write:
            with self.assertRaises(SystemExit) as ctx:
                main_qml._parse_cli_args(["main_qml.py", "--start-hidden", "--help"])
        self.assertEqual(ctx.exception.code, 0)
        self.assertTrue(mock_write.called)

    def test_help_falls_back_to_stdout_when_fd_write_fails(self):
        fake_out = io.StringIO()
        with patch("main_qml.os.write", side_effect=OSError("bad fd")), patch(
            "sys.stdout", fake_out
        ):
            with self.assertRaises(SystemExit) as ctx:
                main_qml._parse_cli_args(["main_qml.py", "--help"])
        self.assertEqual(ctx.exception.code, 0)
        self.assertEqual(fake_out.getvalue(), main_qml._CLI_USAGE)

    def test_regular_args_still_parse(self):
        argv, backend, hidden, force_show = main_qml._parse_cli_args(
            ["main_qml.py", "--hid-backend=hidapi", "--start-hidden"]
        )
        self.assertEqual(argv, ["main_qml.py"])
        self.assertEqual(backend, "hidapi")
        self.assertTrue(hidden)
        self.assertFalse(force_show)

    def test_missing_hid_backend_value_still_errors(self):
        with self.assertRaises(SystemExit) as ctx:
            main_qml._parse_cli_args(["main_qml.py", "--hid-backend"])
        self.assertNotEqual(ctx.exception.code, 0)


if __name__ == "__main__":
    unittest.main()
