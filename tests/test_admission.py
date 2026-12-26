"""CPU-only tests for low-memory and slow-growing child processes."""
import asyncio
from pathlib import Path
from types import SimpleNamespace
import tempfile
import unittest
from unittest.mock import patch

from codex_fleet.engine import Coordinator
from codex_fleet.fleet_resources import admission_limit


class AdmissionTests(unittest.TestCase):
    def test_initial_fanout_charges_starting_workers(self):
        self.assertEqual(admission_limit(100, 7168, 4096, 512), 6)
        self.assertEqual(admission_limit(2, 7168, 4096, 512), 2)

    def test_legacy_mode_and_unknown_capacity(self):
        self.assertEqual(admission_limit(200, None, 0, 0), 200)
        self.assertEqual(admission_limit(200, None, 1, 0), 0)
        self.assertEqual(admission_limit(200, None, 0, 1), 0)
        self.assertEqual(admission_limit(200, 80, 80, 0), 200)
        self.assertEqual(admission_limit(200, 80, 80, 1), 0)
        self.assertEqual(admission_limit(200, 81, 80, 1), 1)
        for cost in (-1, True, 0.1):
            with self.assertRaises(ValueError):
                admission_limit(5, 1024, 128, cost)

    def simulate(self, samples, worker=100, **opts):
        args = SimpleNamespace(run_id="simulation", jobs=100, min_free_mib=200,
                               worker_mib=worker, stagger_ms=0, announce=None,**opts)
        tasks = [{"id":str(i),"prompt":"synthetic","sandbox":"read-only","timeoutMs":5000}
                 for i in range(5)]
        with tempfile.TemporaryDirectory() as root, patch(
            "codex_fleet.engine.available_mib", side_effect=samples
        ):
            runner = Coordinator(args, [], tasks, Path(root))
            async def worker_stub(task):
                runner.update(task["id"], "running")
                await asyncio.sleep(0.18)
                runner.update(task["id"], "completed")
            runner.work = worker_stub
            return asyncio.run(runner.run())

    def test_flat_memory_readings_do_not_permit_oversubscription(self):
        report = self.simulate(lambda: 400)
        self.assertEqual(report["counts"], {"completed":5})
        self.assertEqual(report["admission_limit"], 2)
        self.assertLessEqual(report["peak_running"], 2)

    def test_zero_admission_does_not_spin(self):
        for free in (None, 299):
            report = self.simulate(lambda: free)
            self.assertEqual(report["counts"], {"not_started":5})
            self.assertEqual(report["stop_reason"], "memory_reserve")

    def test_drop_after_launch_drains_only_inflight_work(self):
        samples = iter([800,800])
        report = self.simulate(lambda: next(samples,270))
        self.assertEqual(report["counts"], {"completed":1, "not_started":4})
        self.assertEqual(report["min_sampled_free_mib"], 270)

    def test_elastic_admission_recovers_before_first_job(self):
        samples = iter([None, 270, 500])
        report=self.simulate(lambda:next(samples,500),elastic=True,wait_memory_ms=3000)
        self.assertEqual(report["counts"], {"completed":5})
        self.assertEqual(report["peak_admission_limit"],3)
        self.assertEqual(report["min_sampled_free_mib"],270)

    def test_elastic_respects_a_sudden_drop(self):
        samples=iter([500,500,200,200,200])
        report=self.simulate(lambda:next(samples,800),elastic=True,wait_memory_ms=3000)
        self.assertEqual(report["counts"], {"completed":5})
        self.assertEqual(report["min_sampled_free_mib"],200)
        self.assertEqual(report["peak_admission_limit"],6)

    def test_elastic_flat_samples_charge_starting_workers(self):
        report=self.simulate(lambda:400,elastic=True)
        self.assertEqual(report["counts"],{"completed":5})
        self.assertLessEqual(report["peak_running"],2)
