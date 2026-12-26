---
name: codex-fleet
description: Use the standalone codex-fleet CLI when authorized to supervise independent Codex CLI processes on this host. Use the WSL bridge for Windows to Linux dispatch.
---

Resolve `codex-fleet` on PATH or use the repository's `python3 -B codex-fleet` entry. Run from the task root and use an absolute private state directory if working across directories.

1. Check `codex-fleet --json doctor`. This only checks local CLI configuration. Keep credentials in the existing Codex login.
2. Give each distinct deliverable a unique task ID. Keep shared code read-only. Use separate worktrees and explicitly allowed scope for writers.
3. Preview the manifest with `codex-fleet --json run tasks.json --dry-run`. A real launch consumes the user's account. Set concurrency and reserves for the current host.

```bash
codex-fleet --json run tasks.json --run-id check-01 --jobs 4 --ephemeral
codex-fleet --json status check-01 --tasks
codex-fleet --json read check-01 api
```

Inspect actual changed files and test results. Keep logical task counts, live processes, returned responses, and accepted deliverables separate. If a run stalls, use `cancel` and reconcile receipts before relaunching any unfinished work. Never publish the state root. See the [CLI guide](../../README.md) for options.
