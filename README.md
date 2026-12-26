# codex-fleet

从 0.3.0 起，同一套任务队列提供 `codex-fleet` 与 [`qodercn-fleet`](QODER-CN.md) 两个入口。后者调用原生 `qoderclicn`，可选 Kimi-K3.1-Pro 或 DeepSeek-Flash，固定请求最高推理档。两个入口有独立的默认状态目录，未选定的后端不会自动接替。

用一个 JSON 文件并行启动独立的 Codex CLI 进程。Python 3.10 及以上，运行时只用标准库，支持 Windows 和 Linux。默认只读，任务经标准输入传递。每个工作进程都关闭 Codex 的两代原生多代理功能，沿用目标环境的登录、模型和推理档位。

从 Windows 调用 Linux 里的 Codex，请看 [wsl-codex-fleet](https://github.com/dieWehmut/wsl-codex-fleet)。需要在 DeepSeek Harness 内调度、追问和读取会话，请看 [dsh-codex-fleet](https://github.com/dieWehmut/dsh-codex-fleet)。三者共享任务清单的基础字段，各自独立计数。

## 三步运行

先克隆仓库，在仓库根目录运行。Windows 可将下文的 `python3` 换为 `python` 或使用 `.\codex-fleet.cmd`。

```bash
python3 -B codex-fleet --json doctor
python3 -B codex-fleet run examples/read-only.json --dry-run
python3 -B codex-fleet run examples/read-only.json --jobs 2 --run-id review-01
```

前两步不调用模型。第三步使用真实账号额度。也可以通过 `python3 -m pip install .` 安装到选定的虚拟环境，之后直接运行 `codex-fleet`。无需在任务文件里配置 API 密钥。用 `--codex-bin` 选择可信的本机可执行文件。在 Windows 上，官方 npm 的 CMD 入口会解析为 Node 加脚本路径。

## 任务清单

两个入口都接受 `--elastic` 和 `--wait-memory-ms`。前者在空闲内存变化后重新估算可接纳的并发量，始终不超过 `--jobs`。后者在没有在途进程且内存不足时最多等待给定毫秒，默认不等待。等待期间可从另一终端取消。Qoder 默认开启弹性调度，Codex 需要显式开启。已有任务继续运行，内存预留只控制新进程的准入。

```json
[
  {"id":"api","prompt":"Inspect the API contract. Return three risks.","cwd":"."},
  {"id":"tests","prompt":"Inspect the tests for unsupported input shapes.","timeoutMs":900000}
]
```

也接受 `{"tasks":[...]}` 和 `name` 作为 `id` 的别名。使用 `run -` 从标准输入读取。UTF-8，最多 8 MiB，单个提示最多 200000 字符。ID 在批次内忽略大小写去重，最多 64 位，首字符为字母或数字。详见 [JSON Schema](task-file.schema.json)。程序还校验路径、冲突、重复 JSON 键与字节数。

相对 `cwd` 以启动目录或 `--cwd` 为基准。读任务可以共享目录。写任务需要显式传入 `--allow-write` 并在对应条目声明 `"sandbox":"workspace-write"`。把各写任务放进预先准备好的独立目录或 Git 工作树。程序会拒绝同一批次中与写目录相等或互为上下级的其他目录，不会代你创建分支、提交或清理文件。清单作者负责划定任务边界，沙箱限制由安装的 Codex CLI 实施。

## 状态、结果与取消

运行命令保持前台，在启动后把 run_id 打印到标准错误。可从第二个终端查询。默认运行目录为 `.fleet`。跨目录查询时使用相同的绝对 `--state` 路径。每个状态根目录同一时刻仅允许一个调度进程，防止意外重复启动。不同状态根目录之间没有跨机锁或全局配额协调。

```bash
codex-fleet --json list --limit 5
codex-fleet --json status review-01 --tasks
codex-fleet --json read review-01 api
codex-fleet --json cancel review-01
```

| 字段 | 如何理解 |
|---|---|
| `queued`、`starting` | 尚未获得进程或正在创建，均不算运行中 |
| `running` | 已启动且尚未收回的外部进程，可能在等待网络 |
| `peak_running` | 该批次曾经同时运行的进程数峰值，无法证明服务端同时推理数 |
| `completed` | 退出码为零、成功完成事件、非空最终回复。仍需独立验收文件与测试 |
| `limited`、`not_started` | 已收到明确服务限流，或资源不足、取消等导致未启动 |
| `failed`、`timeout`、`cancelled` | 失败、超时或取消，保留回执，不自动重跑 |
| `interrupted`、`unknown` | 调度进程丢失。请先核查已写入文件和进程，避免重复操作 |

状态快照为近实时数据，原子写入。取消仅向该批运行中的协调器写入请求，Linux 通过子进程组、Windows 通过 Job Object 收回自己启动的进程。强制中止操作系统或使用另一个沙箱隔离的子进程可能留下未确认工作。常规操作请使用 `cancel` 并等到状态终结。

## 控制并发和费用

大批量启动时，进程的内存常在启动几秒后才增长。先用小批次测算每个进程带工具时的峰值，再预留额外余量。下面的示例把每个进程按 512 MiB 估算，保留 4096 MiB 可用内存，先做不消耗额度的预检。

```bash
python3 -B codex-fleet --json run tasks.json -j 120 --min-free-mib 4096 --worker-mib 512 --dry-run
```

`admission_limit` 是本批次能同时启动的进程数上限。若启动时可用 16384 MiB，上例最多同时运行 24 个进程，退出后释放名额。每次补派前都会检查当前剩余内存能否再容纳一个进程和指定余量。填入的峰值过低，或其他程序在运行中占用更多内存，都可能使余量不足。该选项不限制单进程内存，也不会强行结束运行中的任务。启用预算但读不到内存时不会派发。未设置 `--worker-mib` 时保持旧版本行为。

`--jobs` 默认 4，可显式设置更高并发。用 `--stagger-ms` 错开进程启动，`--timeout-ms` 设置每项预算，`--min-free-mib` 设置内存准入门槛。低于门槛时暂停新任务，最后一个任务退出后仍不足则结束并标记未启动项。默认不设内存门槛。Linux 读取 MemAvailable 和可用的 cgroup v2 限额，Windows 读取可用物理内存。门槛只约束派发，无法限制每个进程之后的内存增长。实际并发还取决于硬件、CLI 和服务提供方。

`--ephemeral` 请求 CLI 不持久化会话。`--minimal` 关闭本批次插件、应用和网页检索。`--skip-git-repo-check` 仅在明确允许的非仓库目录使用。调度器不会换模型、绕过额度限制或重试失败的真实工作。收到明确限流事件后停止继续派发，等待在途任务。CLI 自身可能按其配置重连。

`--json` 将单个 JSON 对象写到标准输出，包含 `ok`，错误时包含 `error`。退出码 0 表示完成，1 表示批次有未成功项，2 表示输入或运行错误，3 表示本机登录检查失败，130 表示已取消。预览时会返回 `ok`、`state`、`count`、任务范围和源文件摘要。状态不包含提示原文，结果文件可能包含模型输出、文件内容和会话 ID，请使用私有的状态目录，避免将回执提交到代码仓库。保留登录信息的生命周期由原 CLI 管理。

## 离线测试

```bash
python3 -B -m unittest discover -s tests
python3 -B tools/benchmark.py --count 500 --jobs 112
```

测试和压测启动的是本仓库的本地模拟进程，不消耗模型额度。压测会真实占用进程、内存和 CPU。可从较小规模开始。日常使用参考 [仓库技能](skills/codex-fleet/SKILL.md)。本项目采用 [MIT 许可](LICENSE)，独立实现了 DSH 插件的部分批量任务接口。
