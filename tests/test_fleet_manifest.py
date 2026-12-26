import json
import os
import tempfile
import unittest

from codex_fleet import fleet_manifest


class ParseManifestTests(unittest.TestCase):
    def test_windows_mounted_writer_case_alias(self):
        self.assertTrue(fleet_manifest._paths_overlap("/mnt/c/Foo", "/mnt/c/foo/sub"))
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.root = os.path.realpath(self.temporary.name)

    def tearDown(self):
        self.temporary.cleanup()

    def parse(self, value):
        return fleet_manifest.parse_manifest(json.dumps(value).encode(), self.root)

    def task(self, identifier="task", **changes):
        value = {"id": identifier, "prompt": "Do useful work"}
        value.update(changes)
        return value

    def test_bom_wrapper_name_and_defaults(self):
        raw = b'\xef\xbb\xbf{"tasks":[{"name":"build","prompt":"Build it"}]}'
        result = fleet_manifest.parse_manifest(raw, self.root)
        self.assertEqual(
            result,
            [{
                "id": "build",
                "prompt": "Build it",
                "cwd": self.root,
                "timeoutMs": 600000,
                "sandbox": "read-only",
            }],
        )

    def test_relative_cwd_and_overrides(self):
        os.mkdir(os.path.join(self.root, "child"))
        result = self.parse([self.task(cwd="child", timeoutMs=1, sandbox="workspace-write")])
        self.assertEqual(result[0]["cwd"], os.path.join(self.root, "child"))
        self.assertEqual(result[0]["timeoutMs"], 1)
        self.assertEqual(result[0]["sandbox"], "workspace-write")

    def test_duplicate_json_keys_are_rejected(self):
        raw = b'[{"id":"one","id":"two","prompt":"Work"}]'
        with self.assertRaisesRegex(ValueError, "duplicate JSON key"):
            fleet_manifest.parse_manifest(raw, self.root)

    def test_invalid_prompts(self):
        for prompt in ("", " \n\t", "bad\0prompt", "x" * 200001):
            with self.subTest(length=len(prompt)):
                with self.assertRaises(ValueError):
                    self.parse([self.task(prompt=prompt)])

    def test_timeout_rejects_bool_and_nonpositive_numbers(self):
        for timeout in (True, False, 0, -1, 1.5):
            with self.subTest(timeout=timeout):
                with self.assertRaises(ValueError):
                    self.parse([self.task(timeoutMs=timeout)])

    def test_unknown_keys_and_missing_cwd(self):
        with self.assertRaisesRegex(ValueError, "unknown task key"):
            self.parse([self.task(concurrency=2)])
        with self.assertRaisesRegex(ValueError, "not a directory"):
            self.parse([self.task(cwd="missing")])

    def test_id_safety_conflicts_and_portable_uniqueness(self):
        for identifier in ("../escape", "has space", "CON", "dot."):
            with self.subTest(identifier=identifier):
                with self.assertRaises(ValueError):
                    self.parse([self.task(identifier)])
        with self.assertRaisesRegex(ValueError, "conflicting"):
            self.parse([self.task("one", name="two")])
        with self.assertRaisesRegex(ValueError, "duplicate task id"):
            self.parse([self.task("Case"), self.task("case")])

    def test_readers_may_share_but_writers_may_not_overlap(self):
        readers = [self.task("one"), self.task("two")]
        self.assertEqual(len(self.parse(readers)), 2)
        writer = self.task("writer", sandbox="workspace-write")
        with self.assertRaisesRegex(ValueError, "overlapping"):
            self.parse([writer, self.task("reader")])
        with self.assertRaisesRegex(ValueError, "overlapping"):
            self.parse([writer, self.task("other", sandbox="workspace-write")])

    def test_ancestor_and_descendant_writer_overlap(self):
        os.mkdir(os.path.join(self.root, "child"))
        parent = self.task("parent", sandbox="workspace-write")
        child = self.task("child", cwd="child")
        with self.assertRaisesRegex(ValueError, "overlapping"):
            self.parse([parent, child])
        with self.assertRaisesRegex(ValueError, "overlapping"):
            self.parse([child, parent])

    def test_size_encoding_and_top_level_validation(self):
        with self.assertRaisesRegex(ValueError, "too large"):
            fleet_manifest.parse_manifest(b"x" * (8 * 1024 * 1024 + 1), self.root)
        with self.assertRaisesRegex(ValueError, "UTF-8"):
            fleet_manifest.parse_manifest(b"\xff", self.root)
        with self.assertRaises(ValueError):
            self.parse({"tasks": [], "extra": True})


if __name__ == "__main__":
    unittest.main()
