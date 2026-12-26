import json
import tempfile
import unittest
from pathlib import Path

from codex_fleet.fleet_manifest import parse_manifest


class Contract(unittest.TestCase):
    def test_large_compatible_batch(self):
        with tempfile.TemporaryDirectory() as root:
            data = [{"name": f"item-{i}", "prompt": "Inspect file " + str(i)} for i in range(500)]
            tasks = parse_manifest(json.dumps(data).encode(), root)
            self.assertEqual(len(tasks), 500)
            self.assertTrue(all(t["sandbox"] == "read-only" for t in tasks))
            self.assertEqual(tasks[-1]["id"], "item-499")
            self.assertEqual(Path(tasks[-1]["cwd"]), Path(root).resolve())

    def test_empty_is_not_success(self):
        with self.assertRaises(ValueError):
            parse_manifest(b'[]', ".")
