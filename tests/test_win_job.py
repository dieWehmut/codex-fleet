import sys
import unittest
from unittest import mock

from codex_fleet import win_job


class FakeKernel32:
    def __init__(self) -> None:
        self.calls = []
        self.fail_set = False
        self.fail_open = False
        self.fail_assign = False

    def create_job(self) -> int:
        self.calls.append(("create_job",))
        return 10

    def set_kill_on_close(self, job: int) -> None:
        self.calls.append(("set_kill_on_close", job))
        if self.fail_set:
            raise OSError("set failed")

    def open_process(self, pid: int) -> int:
        self.calls.append(("open_process", pid))
        if self.fail_open:
            raise OSError("open failed")
        return 20

    def assign(self, job: int, process: int) -> None:
        self.calls.append(("assign", job, process))
        if self.fail_assign:
            raise OSError("assign failed")

    def close_handle(self, handle: int) -> None:
        self.calls.append(("close_handle", handle))


class WindowsJobTests(unittest.TestCase):
    def windows_job(self, api: FakeKernel32) -> win_job.WindowsJob:
        with mock.patch.object(win_job.sys, "platform", "win32"), mock.patch.object(
            win_job, "_Kernel32", return_value=api
        ):
            return win_job.WindowsJob()

    def test_unsupported_platform_does_not_bind_kernel32(self) -> None:
        with mock.patch.object(win_job.sys, "platform", "linux"), mock.patch.object(
            win_job, "_Kernel32"
        ) as kernel32:
            with self.assertRaises(win_job.UnsupportedPlatformError):
                win_job.WindowsJob()
        kernel32.assert_not_called()

    def test_context_attaches_one_pid_and_closes_both_handles(self) -> None:
        api = FakeKernel32()
        with mock.patch.object(win_job.sys, "platform", "win32"), mock.patch.object(
            win_job, "_Kernel32", return_value=api
        ):
            with win_job.WindowsJob() as job:
                self.assertIsNone(job.attach(1234))
        self.assertEqual(
            api.calls,
            [
                ("create_job",),
                ("set_kill_on_close", 10),
                ("open_process", 1234),
                ("assign", 10, 20),
                ("close_handle", 20),
                ("close_handle", 10),
            ],
        )

    def test_configuration_failure_closes_job(self) -> None:
        api = FakeKernel32()
        api.fail_set = True
        with mock.patch.object(win_job.sys, "platform", "win32"), mock.patch.object(
            win_job, "_Kernel32", return_value=api
        ):
            with self.assertRaisesRegex(OSError, "set failed"):
                win_job.WindowsJob()
        self.assertEqual(api.calls[-1], ("close_handle", 10))

    def test_assignment_failure_still_closes_process_handle(self) -> None:
        api = FakeKernel32()
        api.fail_assign = True
        job = self.windows_job(api)
        with self.assertRaisesRegex(OSError, "assign failed"):
            job.attach(4321)
        self.assertEqual(api.calls[-1], ("close_handle", 20))
        job.close()
        self.assertEqual(api.calls[-1], ("close_handle", 10))

    def test_open_failure_does_not_close_or_assign_job_process(self) -> None:
        api = FakeKernel32()
        api.fail_open = True
        job = self.windows_job(api)
        with self.assertRaisesRegex(OSError, "open failed"):
            job.attach(100)
        self.assertNotIn(("close_handle", 20), api.calls)
        job.close()

    def test_pid_validation_is_exact(self) -> None:
        api = FakeKernel32()
        job = self.windows_job(api)
        for pid in (True, False, 1.0, "1", None):
            with self.subTest(pid=pid), self.assertRaises(TypeError):
                job.attach(pid)
        for pid in (0, -1, 2**32):
            with self.subTest(pid=pid), self.assertRaises(ValueError):
                job.attach(pid)
        self.assertFalse(any(call[0] == "open_process" for call in api.calls))
        job.close()

    def test_duplicate_attach_and_closed_job_are_rejected(self) -> None:
        api = FakeKernel32()
        job = self.windows_job(api)
        job.attach(100)
        with self.assertRaisesRegex(RuntimeError, "already attached"):
            job.attach(101)
        self.assertEqual(
            [call for call in api.calls if call[0] == "open_process"],
            [("open_process", 100)],
        )
        job.close()
        job.close()
        with self.assertRaisesRegex(RuntimeError, "closed"):
            job.attach(102)
        self.assertEqual(api.calls.count(("close_handle", 10)), 1)

    @unittest.skipUnless(sys.platform == "win32", "Windows structure sizes")
    def test_native_limit_structure_has_expected_size(self) -> None:
        import ctypes

        pointer_size = ctypes.sizeof(ctypes.c_void_p)
        expected = 144 if pointer_size == 8 else 112
        self.assertEqual(ctypes.sizeof(win_job._ExtendedLimitInformation), expected)


if __name__ == "__main__":
    unittest.main()
