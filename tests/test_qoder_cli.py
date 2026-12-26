"""End-to-end tests with the current interpreter and a non-networked fake."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import unittest

ROOT=Path(__file__).resolve().parents[1]
COMMAND=[sys.executable,"-B",str(ROOT/"qodercn-fleet"),"--json","--qoder-bin",
         str(ROOT/"tests/fake_qoder.py")]


class EndToEnd(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.cwd=Path(self.tmp.name)
        self.root=self.cwd/".qodercn-fleet"

    def call(self,*args,rows=None,code=0,cli=COMMAND):
        blob=json.dumps(rows,ensure_ascii=False).encode() if rows is not None else b""
        cp=subprocess.run([*cli,*args],cwd=self.cwd,input=blob,capture_output=True,timeout=30)
        self.assertEqual(cp.returncode,code,(cp.stdout[:500],cp.stderr[:200]))
        data=json.loads(cp.stdout)
        self.assertIs(data["ok"],code==0)
        return data

    def batch(self,values,*extra,name="run1",code=0):
        records=[dict(id=f"q{i}",prompt=text) for i,text in enumerate(values)]
        return self.call("run","-","--run-id",name,"--worker-mib","0","--min-free-mib","0",
                         "--stagger-ms","0",*extra,rows=records,code=code)

    def test_doctor_and_preview_are_read_only(self):
        probe=self.call("doctor")
        self.assertEqual(probe["backend"],"qodercn")
        self.assertEqual(set(probe["available_models"]),{"Kimi-K3.1-Pro","DeepSeek-Flash"})
        self.assertFalse(probe["generation_tested"])
        r=self.batch(["sensitive-prompt"],"--dry-run")
        self.assertEqual(r["access"],"prompt")
        self.assertNotIn("sensitive-prompt",json.dumps(r))
        self.assertFalse(self.root.exists())

    def test_chinese_stdin_exact_model_and_receipt(self):
        text="符号\n句子 ! ' & $ \U0001f315"
        out=self.batch([text,"read","pretty","loud"],"-j","2","--model","Kimi-K3.1-Pro")
        self.assertEqual(out["counts"],{"completed":4})
        self.assertLessEqual(out["peak_running"],2)
        r=self.call("read","run1","q0")
        self.assertEqual(r["model_id"],"kmodel_latest")
        self.assertEqual(r["answer"],"examined "+text)
        self.assertEqual(r["usage"]["credits"],1.25)
        self.assertEqual(self.call("read","run1","q1")["answer"],"prompt only")
        self.assertNotIn("omitted-session",json.dumps(r))
        self.assertNotIn("private-diagnostic",json.dumps(self.call("read","run1","q3")))
        self.assertEqual(self.call("list")["runs"][0]["backend"],"qodercn")
        self.assertEqual(self.call("status","run1","--tasks")["tasks"][0]["status"],"completed")

    def test_duplicate_ids_prompts_and_different_directories(self):
        self.batch(["duplicate"," duplicate "],"--dry-run",code=2)
        (self.cwd/"alternate").mkdir()
        rows=[{"id":"a","prompt":"inspect"},{"id":"b","prompt":"inspect","cwd":"alternate"}]
        self.call("run","-","--dry-run",rows=rows,code=2)
        self.call("run","-","--read-files","--dry-run",rows=rows)
        self.call("run","-","--dry-run",rows=[{"id":"a","prompt":"x","sandbox":"workspace-write"}],code=2)

    def test_read_flag_and_default_flash(self):
        self.batch(["read"],"--read-files")
        r=self.call("read","run1","q0")
        self.assertEqual(r["model_id"],"dfmodel")
        self.assertEqual(r["answer"],"Read allowed")
        self.batch(["second"],code=2)
        self.assertEqual(self.call("read","run1","q0")["answer"],"Read allowed")

    def test_limits_stop_admission(self):
        for word in ("limited","bilingual"):
            out=self.batch([word,"must not start"],"-j","1",name=word,code=1)
            self.assertEqual(out["counts"],{"limited":1,"not_started":1})
            self.assertEqual(out["stop_reason"],"model_limit")
            self.assertEqual(self.call("read",word,"q0")["answer"],"")
            self.assertFalse((self.root/word/"q1.result.json").exists())

    def test_rejected_transport_and_invalid_output(self):
        values=["different","invalid","denied","partial","silent","unreliable"]
        report=self.batch(values,code=1)
        self.assertEqual(report["counts"],{"failed":len(values)})
        for i in range(len(values)):
            d=self.call("read","run1",f"q{i}")
            self.assertFalse(d.get("answer"))
            self.assertNotIn("sensitive-value",json.dumps(d))

    def test_deadline_and_memory_wait(self):
        self.assertEqual(self.batch(["long"],"--timeout-ms","900",code=1)["counts"],{"timeout":1})
        r=self.call("run","-","--run-id","no-launch","--min-free-mib","999999999",
                    "--wait-memory-ms","100",rows=[dict(id="one",prompt="none")],code=1)
        self.assertEqual((r["stop_reason"],r["counts"]),("memory_reserve",{"not_started":1}))

    def test_cancel_wait_without_touching_other_backend(self):
        p=subprocess.Popen([*COMMAND,"run","-","--run-id","held","--min-free-mib","999999999",
                     "--wait-memory-ms","20000"],cwd=self.cwd,stdin=subprocess.PIPE,
                     stdout=subprocess.PIPE,stderr=subprocess.PIPE)
        try:
            p.stdin.write(b'[{"id":"task","prompt":"never"}]')
            p.stdin.close()
            p.stdin=None
            deadline=time.monotonic()+10
            while not (self.root/"held"/"status.json").is_file() and time.monotonic()<deadline:
                time.sleep(.05)
            self.call("cancel","held",cli=[sys.executable,"-B",str(ROOT/"codex-fleet"),
                      "--json","--state",str(self.root)],code=2)
            self.assertTrue(self.call("cancel","held")["requested"])
            out,_=p.communicate(timeout=10)
            self.assertEqual(json.loads(out)["state"],"cancelled")
        finally:
            if p.poll() is None:
                p.kill()
                p.wait()
