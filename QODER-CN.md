# Qoder CLI CN 舰队

`qodercn-fleet` 是独立进程调度入口。它和同一仓库的 `codex-fleet` 共用文件清单、内存准入、超时、取消和原子回执。Python 3.10 及以上，只用标准库。需要单独登录 Qoder CLI CN，实际程序名是 `qoderclicn`。不传入账户密钥。此适配器已在 Windows 原生 1.2.3 客户端上运行，Linux 测试覆盖模拟 CLI。

## 第一次运行

在解压的仓库根目录打开 PowerShell。前两条命令不生成模型答案，第三条开始消耗实际额度。

```powershell
python -B .\qodercn-fleet --json doctor
python -B .\qodercn-fleet --json run .\examples\qoder.json --dry-run --model Kimi-K3.1-Pro --jobs 40 --min-free-mib 6144 --worker-mib 384
python -B .\qodercn-fleet --json run .\examples\qoder.json --model Kimi-K3.1-Pro --run-id demo-01 --jobs 2 --min-free-mib 6144 --worker-mib 384 --wait-memory-ms 300000
```

也可以使用 `.\qodercn-fleet.cmd`，或安装包后直接调用 `qodercn-fleet`。自定义受信任的绝对程序路径用 `--qoder-bin`。doctor 读取版本和可用模型清单，没有试发付费请求。真实回执才会确认实际返回的模型标识。

## 任务与权限

任务文件使用 UTF-8，最外层是数组，或包含单个 `tasks` 数组的对象。每项可以有 `id` 或 `name`、必填 `prompt`、可选的 `cwd` 与 `timeoutMs`。相对目录以调用目录或 `--cwd` 为准。只接受 `read-only`。默认关闭所有内置工具，提示词通过标准输入发送，不进入命令行。每项独立运行。命令不加载附加 MCP 配置，关闭会话持久化，禁用模型请求重试。

`--read-files` 只开 Read 工具。**这不是操作系统沙箱。** 只在有权限的、清理过敏感信息的工作快照中使用。不要把私人数据、账户资料或令牌放入提示词或目录。默认模式会拒绝重复提示；允许读文件时，只有目录也相同才视为重复。若任务是代码开发，请要求返回补丁文本，审查通过后再应用。工具不替你提交、推送或改写源目录。

模型选项为 `Kimi-K3.1-Pro` 和默认的 `DeepSeek-Flash`。均请求 `--reasoning-effort max`。回执必须包含唯一的预期模型标识，当前已核对的内部名称分别是 `kmodel_latest` 和 `dfmodel`。模型缺失、混用、权限拒绝、输出异常或进程失败都不计成功。客户端未回传实际推理强度时，只报告请求值。额度耗尽或服务限流时停止放出新任务，保留在途工作。不会换模型、切账号或自动补跑。

## 监控与回收

另开终端，在相同目录执行。用 `--state` 时，查询也要指向相同路径。默认目录为 `.qodercn-fleet`。不要提交或共享该目录。进程日志不进入状态摘要，但最终回答本身可能包含敏感信息。

```powershell
python -B .\qodercn-fleet --json list
python -B .\qodercn-fleet --json status demo-01 --tasks
python -B .\qodercn-fleet --json read demo-01 wrap
python -B .\qodercn-fleet --json cancel demo-01
```

只有启动完成且尚未收回的子进程出现在 `running`，其中可能有等待网络的请求。排队、启动中和结束任务另计。结果还需人工或程序验收。相同批次名不覆盖，重做需选择新名称和明确的未交付任务。共用状态目录时，一个目录只有一个派发者，取消需使用匹配的后端入口。

## 大批次

用独立且有验收条件的任务填满真实清单，再以小批次实测每个工作进程的峰值。以下命令请求最多 40 个在途进程。机器只适合同时运行几个时，其余项目在队列中等待。

```powershell
python -B .\qodercn-fleet --json run .\tasks.json --model Kimi-K3.1-Pro --jobs 40 --run-id wave-01 --min-free-mib 6144 --worker-mib 384 --stagger-ms 500 --wait-memory-ms 900000 --timeout-ms 900000
```

Qoder 默认 `--jobs 4`、预留 4096 MiB、每个进程估算 384 MiB、启动间隔 350 ms、弹性准入。可用量下降会暂停后续启动；恢复时自动补位。实时上限可能小于正在正常退出的进程数，调度器不会为此杀掉在途工作。使用 `--no-elastic` 保持更保守的初始并发预算。预留量是启动门槛，其他应用或模型工具仍可能继续占用内存。Windows 和 WSL 有各自的测量口径，独立运行多个调度器时要为彼此预留空间。

测试命令为 `python -B -m unittest discover -s tests`。集成测试使用本地模拟程序，不需要模型账户。
