"""Tests for atomic_report."""

from __future__ import annotations

import errno
import json
import os
import pathlib
import tempfile
import unittest
from unittest import mock

from codex_fleet import atomic_report


class PublishTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = pathlib.Path(self._tmp.name)
        self.target = self.root / "status.json"

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def _entries(self) -> list[str]:
        return sorted(entry.name for entry in self.root.iterdir())

    def test_publishes_compact_utf8_json(self) -> None:
        record = {"status": "ok", "temperature": "22°C", "count": 2, "ready": True}
        atomic_report.publish(self.target, record)
        raw = self.target.read_bytes()
        expected = (
            '{"status":"ok","temperature":"22°C","count":2,"ready":true}'
        ).encode("utf-8")
        self.assertEqual(raw, expected)
        self.assertEqual(json.loads(raw.decode("utf-8")), record)
        self.assertNotIn(b"\n", raw)
        self.assertNotIn(b": ", raw)
        self.assertNotIn(b", ", raw)
        self.assertEqual(self._entries(), ["status.json"])

    def test_replaces_existing_snapshot(self) -> None:
        self.target.write_text('{"old":true}\n', encoding="utf-8")
        atomic_report.publish(self.target, {"new": 1})
        self.assertEqual(self.target.read_bytes(), b'{"new":1}')
        self.assertEqual(self._entries(), ["status.json"])

    def test_fsync_precedes_replace(self) -> None:
        events: list[str] = []
        real_fsync = os.fsync
        real_replace = os.replace

        def fsync(fd: int) -> None:
            events.append("fsync")
            real_fsync(fd)

        def replace(src: str, dst: pathlib.Path) -> None:
            events.append("replace")
            real_replace(src, dst)

        with mock.patch.object(atomic_report.os, "fsync", side_effect=fsync):
            with mock.patch.object(atomic_report.os, "replace", side_effect=replace):
                atomic_report.publish(self.target, {"ok": True})
        self.assertEqual(events, ["fsync", "replace"])
        self.assertEqual(json.loads(self.target.read_text("utf-8")), {"ok": True})
        self.assertEqual(self._entries(), ["status.json"])

    def test_rejects_nonfinite_values_without_changes(self) -> None:
        self.target.write_bytes(b'{"old":true}')
        for bad in (float("nan"), float("inf"), float("-inf")):
            with self.subTest(bad=bad):
                with self.assertRaises(ValueError):
                    atomic_report.publish(self.target, {"value": bad})
                self.assertEqual(self.target.read_bytes(), b'{"old":true}')
                self.assertEqual(self._entries(), ["status.json"])
        with self.assertRaises(ValueError):
            atomic_report.publish(self.target, {"nested": [1.0, float("nan")]})
        self.assertEqual(self.target.read_bytes(), b'{"old":true}')
        self.assertEqual(self._entries(), ["status.json"])

    def test_rejects_wrong_argument_types(self) -> None:
        with self.assertRaises(TypeError):
            atomic_report.publish(str(self.target), {"ok": True})
        with self.assertRaises(TypeError):
            atomic_report.publish(self.target, [("ok", True)])
        self.assertEqual(self._entries(), [])

    def test_rejects_symlink_target(self) -> None:
        referent = self.root / "referent.json"
        referent.write_bytes(b"untouched")
        try:
            self.target.symlink_to(referent)
        except OSError as exc:
            self.skipTest(f"symlinks unavailable: {exc}")
        with self.assertRaises(ValueError):
            atomic_report.publish(self.target, {"ok": True})
        self.assertTrue(self.target.is_symlink())
        self.assertEqual(referent.read_bytes(), b"untouched")
        self.assertEqual(self._entries(), ["referent.json", "status.json"])

        self.target.unlink()
        self.target.symlink_to(self.root / "missing.json")
        with self.assertRaises(ValueError):
            atomic_report.publish(self.target, {"ok": True})
        self.assertTrue(self.target.is_symlink())
        self.assertFalse((self.root / "missing.json").exists())

    def test_failed_fsync_preserves_target_and_removes_temp(self) -> None:
        self.target.write_bytes(b'{"old":true}')

        def fail(fd: int) -> None:
            raise OSError(errno.EIO, "fsync failed")

        with mock.patch.object(atomic_report.os, "fsync", side_effect=fail):
            with self.assertRaises(OSError):
                atomic_report.publish(self.target, {"new": True})
        self.assertEqual(self.target.read_bytes(), b'{"old":true}')
        self.assertEqual(self._entries(), ["status.json"])

    def test_failed_replace_preserves_target_and_removes_temp(self) -> None:
        self.target.write_bytes(b'{"old":true}')

        def fail(src: str, dst: pathlib.Path) -> None:
            raise OSError(errno.EIO, "replace failed")

        with mock.patch.object(atomic_report.os, "replace", side_effect=fail) as repl:
            with self.assertRaises(OSError):
                atomic_report.publish(self.target, {"new": True})
        self.assertEqual(repl.call_count, 1)
        self.assertEqual(self.target.read_bytes(), b'{"old":true}')
        self.assertEqual(self._entries(), ["status.json"])

    def test_retries_transient_sharing_failures_on_windows(self) -> None:
        real_replace = os.replace
        attempts = 0

        def flaky(src: str, dst: pathlib.Path) -> None:
            nonlocal attempts
            attempts += 1
            if attempts == 1:
                raise PermissionError(errno.EACCES, "sharing violation")
            if attempts == 2:
                raise OSError(errno.EBUSY, "lock violation")
            real_replace(src, dst)

        with mock.patch.object(atomic_report, "_WINDOWS", True):
            with mock.patch.object(atomic_report.os, "replace", side_effect=flaky):
                with mock.patch.object(atomic_report.time, "sleep") as sleep:
                    atomic_report.publish(self.target, {"ok": True})
        self.assertEqual(attempts, 3)
        self.assertEqual(sleep.call_count, 2)
        delays = [entry.args[0] for entry in sleep.call_args_list]
        self.assertTrue(all(delay <= atomic_report._RETRY_MAX_DELAY for delay in delays))
        self.assertEqual(self.target.read_bytes(), b'{"ok":true}')
        self.assertEqual(self._entries(), ["status.json"])

    def test_windows_sharing_retries_are_bounded_and_clean_up(self) -> None:
        self.target.write_bytes(b'{"old":true}')

        def locked(src: str, dst: pathlib.Path) -> None:
            raise PermissionError(errno.EACCES, "locked")

        with mock.patch.object(atomic_report, "_WINDOWS", True):
            with mock.patch.object(atomic_report.os, "replace", side_effect=locked) as repl:
                with mock.patch.object(atomic_report.time, "sleep") as sleep:
                    with self.assertRaises(PermissionError):
                        atomic_report.publish(self.target, {"new": True})
        self.assertEqual(repl.call_count, atomic_report._REPLACE_ATTEMPTS)
        self.assertEqual(sleep.call_count, atomic_report._REPLACE_ATTEMPTS - 1)
        self.assertEqual(self.target.read_bytes(), b'{"old":true}')
        self.assertEqual(self._entries(), ["status.json"])


if __name__ == "__main__":
    unittest.main()
