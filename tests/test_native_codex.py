import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from codex_fleet import native_codex


class ResolveCliTests(unittest.TestCase):
    def platform(self, value):
        return mock.patch.object(native_codex.sys, "platform", value)

    def test_linux_uses_discovered_executable(self):
        with self.platform("linux"), mock.patch.object(
            native_codex.shutil, "which", return_value="/usr/local/bin/codex"
        ) as which:
            self.assertEqual(native_codex.resolve_cli(), ["/usr/local/bin/codex"])
        which.assert_called_once_with("codex")

    def test_macos_absolute_executable_bypasses_search(self):
        with self.platform("darwin"), mock.patch.object(
            native_codex.shutil, "which"
        ) as which:
            self.assertEqual(
                native_codex.resolve_cli("/tmp/test codex"), ["/tmp/test codex"]
            )
        which.assert_not_called()

    def test_absolute_python_stub_uses_current_interpreter(self):
        with self.platform("linux"):
            self.assertEqual(
                native_codex.resolve_cli("/tmp/codex_stub.PY"),
                [sys.executable, "/tmp/codex_stub.PY"],
            )

    def test_discovered_python_stub_is_rejected(self):
        with self.platform("linux"), mock.patch.object(
            native_codex.shutil, "which", return_value="/tmp/codex.py"
        ):
            with self.assertRaisesRegex(RuntimeError, "absolute path"):
                native_codex.resolve_cli()

    def test_missing_executable_fails_clearly(self):
        with self.platform("linux"), mock.patch.object(
            native_codex.shutil, "which", return_value=None
        ):
            with self.assertRaisesRegex(FileNotFoundError, "not found"):
                native_codex.resolve_cli()

    def test_windows_native_executable_is_direct(self):
        with self.platform("win32"), mock.patch.object(
            native_codex.shutil, "which", return_value=r"C:\Codex\codex.EXE"
        ):
            self.assertEqual(
                native_codex.resolve_cli(), [r"C:\Codex\codex.EXE"]
            )

    def test_windows_cmd_shim_uses_node_and_official_script(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            shim = root / "codex.cmd"
            script = root / native_codex._NPM_SCRIPT
            script.parent.mkdir(parents=True)
            script.write_text("", encoding="utf-8")
            results = {"codex": str(shim), "node.exe": r"C:\Node\node.exe"}
            with self.platform("win32"), mock.patch.object(
                native_codex.shutil, "which", side_effect=results.__getitem__
            ):
                self.assertEqual(
                    native_codex.resolve_cli(), [r"C:\Node\node.exe", str(script)]
                )

    def test_windows_shim_requires_official_script(self):
        with self.platform("win32"), mock.patch.object(
            native_codex.shutil, "which", return_value="/npm/codex.cmd"
        ):
            with self.assertRaisesRegex(FileNotFoundError, "entry point"):
                native_codex.resolve_cli()

    def test_windows_shim_requires_node(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            script = root / native_codex._NPM_SCRIPT
            script.parent.mkdir(parents=True)
            script.write_text("", encoding="utf-8")
            with self.platform("win32"), mock.patch.object(
                native_codex.shutil,
                "which",
                side_effect=[str(root / "codex.bat"), None],
            ):
                with self.assertRaisesRegex(FileNotFoundError, "node.exe"):
                    native_codex.resolve_cli()

    def test_powershell_shim_is_rejected(self):
        with self.platform("win32"), mock.patch.object(
            native_codex.shutil, "which", return_value=r"C:\npm\codex.ps1"
        ):
            with self.assertRaisesRegex(RuntimeError, "unsupported"):
                native_codex.resolve_cli()

    def test_unsupported_platform_fails_before_search(self):
        with self.platform("freebsd"), mock.patch.object(
            native_codex.shutil, "which"
        ) as which:
            with self.assertRaisesRegex(RuntimeError, "unsupported platform"):
                native_codex.resolve_cli()
        which.assert_not_called()

    def test_command_type_and_content_are_validated(self):
        for value in (None, 1, Path("codex"), b"codex"):
            with self.subTest(value=value), self.assertRaises(TypeError):
                native_codex.resolve_cli(value)
        with self.assertRaises(ValueError):
            native_codex.resolve_cli("  ")


if __name__ == "__main__":
    unittest.main()
