from types import SimpleNamespace
import ctypes
import unittest
from unittest import mock

from codex_fleet import fleet_resources as resources

MIB = 1024 * 1024


class TextParsingTests(unittest.TestCase):
    def test_memavailable_is_selected(self):
        text = "MemTotal: 1000 kB\nMemAvailable: 1234 kB\nMemFree: 5 kB\n"
        self.assertEqual(resources._parse_memavailable_kib(text), 1234)

    def test_memavailable_rejects_bad_layouts(self):
        cases = (
            "MemFree: 12 kB",
            "MemAvailable: 12",
            "MemAvailable: 12 MB",
            "MemAvailable: -1 kB",
            "MemAvailable: 1.5 kB",
        )
        for text in cases:
            with self.subTest(text=text):
                self.assertIsNone(resources._parse_memavailable_kib(text))

    def test_numeric_parser_is_strict(self):
        for value in (True, "-1", "1.0", "²", "", None):
            with self.subTest(value=value):
                self.assertIsNone(resources._parse_nonnegative_int(value))
        self.assertEqual(resources._parse_nonnegative_int(" 42\n"), 42)

    def test_unlimited_cgroup_uses_host_value(self):
        meminfo = "MemAvailable: 8192 kB\n"
        self.assertEqual(
            resources._available_from_text(meminfo, "max\n", "100\n"), 8
        )

    def test_cgroup_remaining_can_lower_host_value(self):
        meminfo = "MemAvailable: 65536 kB\n"
        self.assertEqual(
            resources._available_from_text(
                meminfo, str(20 * MIB), str(5 * MIB)
            ),
            15,
        )

    def test_host_value_can_be_lower_than_cgroup_remaining(self):
        meminfo = "MemAvailable: 4096 kB\n"
        self.assertEqual(
            resources._available_from_text(
                meminfo, str(20 * MIB), str(5 * MIB)
            ),
            4,
        )

    def test_exhausted_cgroup_returns_zero(self):
        meminfo = "MemAvailable: 4096 kB\n"
        self.assertEqual(
            resources._available_from_text(meminfo, str(MIB), str(2 * MIB)), 0
        )

    def test_limited_cgroup_requires_valid_current(self):
        meminfo = "MemAvailable: 4096 kB\n"
        self.assertIsNone(resources._available_from_text(meminfo, str(MIB)))
        self.assertIsNone(
            resources._available_from_text(meminfo, str(MIB), "unknown")
        )

    def test_result_is_floored_to_whole_mib(self):
        self.assertEqual(resources._available_from_text("MemAvailable: 1536 kB"), 1)
        self.assertIsNone(resources._bytes_to_mib(True))


class PlatformTests(unittest.TestCase):
    @mock.patch.object(resources.os, "name", "posix")
    def test_linux_reads_proc_and_cgroup(self):
        values = {
            resources._MEMINFO_PATH: "MemAvailable: 32768 kB\n",
            resources._CGROUP_MAX_PATH: str(12 * MIB),
            resources._CGROUP_CURRENT_PATH: str(4 * MIB),
        }
        with mock.patch.object(resources.sys, "platform", "linux"), mock.patch.object(
            resources, "_read_text", side_effect=values.get
        ) as read_text:
            self.assertEqual(resources.available_mib(), 8)
        self.assertEqual(
            read_text.call_args_list,
            [
                mock.call(resources._MEMINFO_PATH),
                mock.call(resources._CGROUP_MAX_PATH),
                mock.call(resources._CGROUP_CURRENT_PATH),
            ],
        )

    def test_windows_uses_global_memory_status(self):
        with mock.patch.object(resources.os, "name", "nt"), mock.patch.object(
            resources, "_windows_available_bytes", return_value=3 * MIB + 99
        ):
            self.assertEqual(resources.available_mib(), 3)

    @mock.patch.object(resources.os, "name", "posix")
    def test_unsupported_platform_returns_none(self):
        with mock.patch.object(resources.sys, "platform", "darwin"):
            self.assertIsNone(resources.available_mib())

    def test_windows_api_populates_status(self):
        lengths = []

        def invoke(pointer):
            status = ctypes.cast(
                pointer, ctypes.POINTER(resources._MEMORYSTATUSEX)
            ).contents
            lengths.append(status.dwLength)
            status.ullAvailPhys = 9 * MIB + 77
            return 1

        windll = SimpleNamespace(
            kernel32=SimpleNamespace(GlobalMemoryStatusEx=invoke)
        )
        with mock.patch.object(resources.ctypes, "windll", windll, create=True):
            self.assertEqual(resources._windows_available_bytes(), 9 * MIB + 77)
        self.assertEqual(lengths, [ctypes.sizeof(resources._MEMORYSTATUSEX)])

    def test_windows_api_failure_returns_none(self):
        windll = SimpleNamespace(
            kernel32=SimpleNamespace(GlobalMemoryStatusEx=lambda _: 0)
        )
        with mock.patch.object(resources.ctypes, "windll", windll, create=True):
            self.assertIsNone(resources._windows_available_bytes())


if __name__ == "__main__":
    unittest.main()
