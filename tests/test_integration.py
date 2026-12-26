"""No remote calls. Spawn only the deterministic CLI double bundled here."""
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import unittest

ROOT = Path(__file__).resolve().parents[1]
COMMAND = [sys.executable, "-B", str(ROOT / "codex-fleet"), "--json",
           "--codex-bin", str(ROOT / "tests" / "fake_codex.py")]


class CommandTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)

    def call(self, *args, data=None, rc=0):
        cp = subprocess.run([*COMMAND,*args],input=data,capture_output=True,cwd=self.root,timeout=35)
        self.assertEqual(cp.returncode, rc, (cp.stdout,cp.stderr))
        out = json.loads(cp.stdout)
        self.assertEqual(out["ok"],rc==0)
        return out

    def tasks(self, prompts):
        return json.dumps([{"id":f"t{i}","prompt":p} for i,p in enumerate(prompts)],
                          ensure_ascii=False).encode()

    def test_probe_and_preview_leave_no_state(self):
        self.assertTrue(self.call("doctor")["login_reported"])
        report = self.call("run","-","--dry-run",data=self.tasks(["ok plan"]))
        self.assertEqual(report["count"],1)
        self.assertFalse((self.root/".fleet").exists())
        self.assertNotIn("prompt",report["tasks"][0])

    def test_per_worker_budget_is_visible_and_respected(self):
        opts = ["run", "-", "--worker-mib", "999999999", "-j", "120"]
        args = {"data": self.tasks(["ok"])}
        preview = self.call(*opts,"--dry-run",**args)
        self.assertEqual(preview["admission_limit"],0)
        self.assertFalse((self.root/".fleet").exists())
        run = self.call(*opts,rc=1,**args)
        self.assertEqual(run["peak_running"],0)
        self.assertEqual(run["counts"],{"not_started":1})
        self.assertEqual(run["stop_reason"],"memory_reserve")
        self.call("run","-","--worker-mib","-1",rc=2,**args)

    def test_unicode_multiline_and_reconciliation(self):
        p = "ok \n你好 🌊 ' $HOME & $() | > XX\r\n"
        report = self.call("run","-","--run-id","z","-j","2","--stagger-ms","0",
                           data=self.tasks([p,"warn","delay:0.25","delay:0.25"]))
        self.assertEqual(report["counts"],{"completed":4})
        self.assertEqual(report["peak_running"],2)
        result = self.call("read","z","t0")
        self.assertEqual(result["answer"],hashlib.sha256(p.encode()).hexdigest())
        self.assertEqual(self.call("read","z","t1")["warnings"],1)
        self.assertEqual(len(self.call("list")["runs"]),1)
        self.assertEqual(self.call("status","z")["state"],"completed")
        self.assertFalse(self.call("cancel","z")["requested"])
        self.call("run","-","--run-id","z",data=self.tasks(["ok"]),rc=2)
        self.assertFalse((self.root/"XX").exists())

    def test_limits_and_failures(self):
        r = self.call("run","-","-j","1","--run-id","cap",
                      data=self.tasks(["quota","ok should stay queued"]),rc=1)
        self.assertEqual(r["counts"],{"limited":1,"not_started":1})
        r = self.call("run","-","-j","2","--run-id","bad",
                      data=self.tasks(["partial","malformed","fail","nonzero"]),rc=1)
        self.assertEqual(r["counts"],{"failed":4})
        self.assertEqual(self.call("read","cap","t1")["status"],"not_started")

    def test_limit_drains_an_already_active_task(self):
        data=self.tasks(["delay:0.9","quota","ok should remain queued"])
        r=self.call("run","-","--run-id","drain","-j","2","--stagger-ms","0",
                    data=data,rc=1)
        self.assertEqual(r["counts"],{"completed":1,"limited":1,"not_started":1})
        self.assertEqual(r["stop_reason"],"model_limit")
        self.assertEqual(self.call("read","drain","t0")["answer"],
                         hashlib.sha256(b"delay:0.9").hexdigest())
        self.assertFalse((self.root/".fleet"/"drain"/"t2.result.json").exists())

    def test_resources_and_private_receipt_integrity(self):
        dry=self.call("run","-","--run-id","reserve","--min-free-mib","999999999",
                      data=self.tasks(["ok"]),rc=1)
        self.assertEqual(dry["counts"],{"not_started":1})
        self.assertEqual(dry["peak_running"],0)
        self.call("run","-","--run-id","integrity",data=self.tasks(["ok"]))
        path=self.root/".fleet"/"integrity"/"t0.result.json"
        path.write_text(json.dumps({"id":"other","status":"completed","answer":"foreign"}))
        response=self.call("read","integrity","t0",rc=2)
        self.assertNotIn("foreign",str(response))

    def test_untrusted_input_excluded_from_errors(self):
        marker="marker-that-must-remain-private"
        for args,data in [(["--"+marker],b""),(["run","-"],b"["+marker.encode()),
                          (["run","-"],json.dumps([{"id":"/"+marker,"prompt":marker}]).encode())]:
            cp=subprocess.run([*COMMAND,*args],input=data,capture_output=True,cwd=self.root,timeout=8)
            self.assertEqual(cp.returncode,2)
            self.assertNotIn(marker.encode(),cp.stdout+cp.stderr)

    def test_malformed_and_unapproved_writes(self):
        self.call("run","-",data=b"NO DATA",rc=2)
        self.call("run","-",data=b'[{"id":"a","prompt":"ok","sandbox":"workspace-write"}]',rc=2)
        self.call("run","-","--run-id","../bad",data=self.tasks(["ok"]),rc=2)
        self.call("status","../bad",rc=2)
        self.call("--unknown",rc=2)
        self.assertFalse((self.root/".fleet").exists())

    def test_timeout_with_nested_process(self):
        report = self.call("run","-","--timeout-ms","600",data=self.tasks(["child"]),rc=1)
        self.assertEqual(report["counts"],{"timeout":1})

    def test_cancel_only_live_owner_and_avoid_double_dispatch(self):
        p = subprocess.Popen([*COMMAND,"run","-","-j","1","--run-id","cancel-me"],
                             stdin=subprocess.PIPE,stdout=subprocess.PIPE,
                             stderr=subprocess.PIPE,cwd=self.root)
        try:
            p.stdin.write(self.tasks(["delay:12","ok never"]))
            p.stdin.close()
            p.stdin = None
            snapshot = self.root/".fleet"/"cancel-me"/"status.json"
            for _ in range(200):
                if snapshot.exists() and json.loads(snapshot.read_bytes())["counts"].get("running")==1:
                    break
                time.sleep(.04)
            else:
                self.fail("no running worker")
            self.call("run","-","--run-id","other",data=self.tasks(["ok"]),rc=2)
            self.assertTrue(self.call("cancel","cancel-me")["requested"])
            out,err = p.communicate(timeout=10)
            self.assertEqual(p.returncode,130,(out,err))
            self.assertEqual(json.loads(out)["counts"],{"cancelled":1,"not_started":1})
        finally:
            if p.poll() is None:
                p.kill()
                p.wait()

    def test_dead_coordinator_does_not_count_as_running(self):
        self.call("run","-","--run-id","old",data=self.tasks(["ok"]))
        path = self.root/".fleet"/"old"/"status.json"
        row = json.loads(path.read_bytes())
        row.update(state="running",counts={"running":1})
        row["tasks"][0]["status"]="running"
        path.write_text(json.dumps(row))
        check = self.call("status","old","--tasks")
        self.assertEqual(check["state"],"interrupted")
        self.assertEqual(check["counts"],{"unknown":1})
        self.assertFalse(self.call("cancel","old")["requested"])


if __name__=="__main__":
    unittest.main()
