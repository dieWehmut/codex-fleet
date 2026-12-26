"""Run a local synthetic batch and check interval overlap and completed outputs."""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--count",type=int,default=12)
    p.add_argument("--jobs",type=int,default=4)
    p.add_argument("--hold",type=float,default=8)
    args=p.parse_args()
    if not 1<=args.jobs<=args.count or not 0<args.hold<=120:
        p.error("require 1 <= jobs <= count and 0 < hold <= 120")
    root=Path(__file__).resolve().parents[1]
    tasks=[{"id":f"job-{i}","prompt":f"delay:{args.hold}" if i<args.jobs else f"ok {i}"}
           for i in range(args.count)]
    with tempfile.TemporaryDirectory() as tmp:
        work=Path(tmp)
        cmd=[sys.executable,"-B",str(root/"codex-fleet"),"--json","--codex-bin",
             str(root/"tests/fake_codex.py"),"run","-","--run-id","offline",
             "--stagger-ms","2","--jobs",str(args.jobs)]
        result=subprocess.run(cmd,input=json.dumps(tasks).encode(),cwd=work,stdout=subprocess.PIPE)
        if result.returncode:
            raise SystemExit(result.stdout.decode())
        data=json.loads(result.stdout)
        folder=work/".fleet"/"offline"
        final=json.loads((folder/"status.json").read_bytes())
        events=[]
        for t in final["tasks"]:
            events.extend([(t["started_at"],1),(t["ended_at"],-1)])
        for row in tasks:
            receipt=json.loads((folder/(row["id"]+".result.json")).read_bytes())
            expected=hashlib.sha256(row["prompt"].encode()).hexdigest()
            if receipt["answer"]!=expected or receipt["status"]!="completed":
                raise RuntimeError("incomplete synthetic output")
        active=peak=0
        for _,delta in sorted(events):
            active+=delta
            peak=max(peak,active)
        if active or peak!=data["peak_running"] or peak>args.jobs:
            raise RuntimeError("process counts do not reconcile")
        print(json.dumps({"synthetic":True,"completed":len(tasks),"observed_peak":peak,
                          "requested":args.jobs,"model_calls":0},sort_keys=True))


if __name__=="__main__":
    main()
