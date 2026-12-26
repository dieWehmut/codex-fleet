"""Offline stand-in for integration tests. Never starts a real CLI."""
import json
from pathlib import Path
import sys
import time

args=sys.argv[1:]
if args==["--version"]:
    print("1.2.3")
    raise SystemExit(0)
if args==["--list-models"]:
    print("Kimi-K3.1-Pro\nDeepSeek-Flash\nextra-provider-string")
    raise SystemExit(0)
model=args[args.index("-m")+1]
tools=args[args.index("--tools")+1]
path=args[args.index("-w")+1]
if (args!=["-w",path,"-m",model,"--reasoning-effort","max","--strict-mcp-config",
           "--permission-mode","dont_ask","--tools",tools,"-p","--max-model-request-retries","0",
           "--no-session-persistence","--output-format","json"]
        or tools not in ("","Read") or Path(path).resolve()!=Path.cwd().resolve()):
    raise SystemExit(14)
body=sys.stdin.buffer.read().decode("utf-8")
alias={"Kimi-K3.1-Pro":"kmodel_latest","DeepSeek-Flash":"dfmodel"}[model]
data={"type":"result","subtype":"success","is_error":False,"result":"examined "+body,
      "modelUsage":{alias:{"inputTokens":10,"outputTokens":2,"credits":1.25}},
      "session_id":"omitted-session","permission_denials":[]}
if body=="limited":
    print("private diagnostics: request failed, 429",file=sys.stderr)
    raise SystemExit(3)
if body=="bilingual":
    data.update(subtype="error",is_error=True,error={"message":"请求过于频繁"})
if body=="different":
    data.update(modelUsage={"unexpected":{}})
if body=="denied":
    data.update(permission_denials=[{"tool":"Read","path":"sensitive-value"}])
if body=="partial":
    sys.stdout.buffer.write(b"{")
    raise SystemExit(0)
if body=="silent":
    raise SystemExit(0)
if body=="long":
    time.sleep(60)
if body=="read":
    data["result"]="Read allowed" if tools=="Read" else "prompt only"
if body=="read-family":
    data["result"]="Read enabled" if tools=="Read" else "prompt-only"
if body=="loud":
    sys.stderr.buffer.write(b"private-diagnostic!"*50000)
if body=="invalid":
    sys.stdout.buffer.write(b"\xff")
    raise SystemExit(0)
raw=json.dumps(data,indent=2 if body=="pretty" else None,ensure_ascii=False).encode()
sys.stdout.buffer.write(raw+b"\n")
if body=="unreliable":
    raise SystemExit(7)
