# Interrupt / Resume 最小工程实验

2026-12-04，执行负责人 `/root/interrupt_executor`；独立 worktree `/tmp/task-agent-interrupt-resume`，分支 `codex/interrupt-resume-experiment`，基线 `beee406`。本轮只交付隔离实验，不修改生产图、TUI、协作队列或双端同步。

## 交付结果

真实 LangGraph + PostgreSQL 的五个跨进程场景通过；四项文件安全测试通过。确认输入用确定性布尔值，无 ChatDeepSeek/真实模型调用。用户学习理解与产品体验验收仍未完成。

可运行入口是 `scripts/interrupt_resume.py`（`python -m scripts.interrupt_resume`），针对性测试在 `tests/test_interrupt_experiment.py`。它使用项目现有 `Workspace` 写文件、`PostgresSaver` 保存 State；固定输入 `Deterministic report\n` 排除模型随机性。每次 start 创建全新目录和独立随机 PostgreSQL schema `ir_<uuid>`，没有生产会话目录和原报告写入。

| 真实场景 | 暂停时报告行数 | 恢复后批准值 | approval 节点进入次数 | write 节点进入次数 | 实际业务写入次数 | 最终报告行数 |
| --- | --- | --- | --- | --- | --- | --- |
| unsafe / approve | 1 | true | 2 | 1 | 2 | 2 |
| unsafe / reject | 1 | false | 2 | 1 | 2 | 2 |
| safe / approve | 0 | true | 2 | 1 | 1 | 1 |
| safe / reject | 0 | false | 2 | 1 | 0 | 0 |
| safe / approve / 写出后故障再恢复 | 0 | true | 2 | 2 | 1（另去重 1 次） | 1 |

unsafe 是故意错误的对照：在 `interrupt()` 之前读旧文件并追加一行。它在获得批准前已经写出，而且恢复时从节点开头重入，哪怕最终拒绝也已发生两次副作用。safe 的 approval 节点只提出确认，返回 approved 后由独立 write 节点执行；拒绝时不写。诊断日志 `events.jsonl` 本身会重复记录节点进入，这是观察手段，不是业务去重目标。

确认后放置副作用只解决此次正常暂停重入。为验证失败窗口，safe 使用稳定目标 `outputs/report.md` 和不可变内容比较：已有相同内容时直接返回，不再写；异内容拒绝覆盖。模拟写文件完成、write 节点返回前抛出 RuntimeError，再在新进程 `graph.invoke(None, ...)` 接续失败节点，观察到 `write_enter=2`、`business_write=1`、`write_deduplicated=1`。这不是任意并发/分布式系统的 exactly-once 保证。

## 复跑与逐步观察

从仓库根目录、已有 editable 安装的项目 Python 环境执行。沿用 README 的 PostgreSQL 启动配置，不打印数据库 URL；数据库用户需要创建及删除实验 schema 的权限。若配置了 `AGENT_TEST_DATABASE_URL`，优先使用它，否则使用 `AGENT_DATABASE_URL`。

```bash
source .venv/bin/activate
set -a
source .env
set +a

# 一键验证；每个 start/inspect/probe/resume/recover 都是独立 Python 子进程。
# 自动创建 /tmp/interrupt-evidence-*，输出 evidence.json 路径；清理数据库 schema，保留文件证据。
python -m scripts.interrupt_resume verify

# 四项不依赖数据库的文件安全检查
python -m unittest tests.test_interrupt_experiment -v
```

逐步运行可在暂停后检查，再显式给确认值。workspace 必须尚不存在；start 拒绝采用任何已有目录。

```bash
experiment_root="$(mktemp -d /tmp/interrupt-manual-XXXXXX)"
python -m scripts.interrupt_resume start --workspace "$experiment_root/safe" --mode safe
python -m scripts.interrupt_resume inspect --workspace "$experiment_root/safe"
python -m scripts.interrupt_resume resume --workspace "$experiment_root/safe" --decision approve
python -m scripts.interrupt_resume inspect --workspace "$experiment_root/safe"
python -m scripts.interrupt_resume cleanup --workspace "$experiment_root/safe"
```

将 safe 改为 unsafe 并选新目录可观察错误放置；`--decision reject` 传入 False。start 加 `--fail-after-write`（safe）后，resume 输出 `outcome=simulated_failure` 和待执行 write；再执行 `recover --workspace ...`，以 None 接续失败节点。它与 `Command(resume=bool)` 的人工确认恢复是两个不同动作。cleanup 仅删除 manifest 绑定的实验 schema，保留 workspace 文件；手动实验应在完成观察后调用。

## 实际状态证据

本次完整机器证据与五组文件：`/tmp/interrupt-resume-evidence-delivery-20261204/evidence.json` 及同目录场景子目录。该 JSON 的 SHA-256 为 `0a787ede4ea00aa37bfd34242f7418857e1fe016c65465968f0b7f586c200b28`。临时执行记录不提交 Git；下表保留关键脱敏观察，文件中有完整 thread、interrupt、checkpoint、进程 ID、状态、计数及 cleanup 回执。

以 safe / approve 为例：

| 时点 | PID | checkpoint | State / next / interrupt |
| --- | --- | --- | --- |
| start 后暂停 | 3034336 | `1f1ef813-ed28-644e-8000-6f5b4bb50c6c` | proposal 已保存；无 approved/result；next 为 approval；1 个带确认问题和完整 proposal 的 interrupt；文件不存在 |
| 新进程 inspect | 3034368 | 同上 | State、interrupt ID 和 payload 不变，未执行节点 |
| 新进程 resume(True) | 3034397 | `1f1ef814-0280-6c92-8002-bc83dec7e332` | approved=true、result=published；next 与 interrupts 为空；文件一行 |

其余场景的 start / inspect / resume PID 分别为 unsafe-approve `3034106/3034137/3034188`、unsafe-reject `3034226/3034250/3034301`、safe-reject `3034484/3034509/3034547`、safe 故障 `3034567/3034573/3034610`；故障恢复 PID 为 `3034615`。五次暂停都验证 `next=[approval]`、已保存 proposal 和一个 interrupt；五次最终新进程 inspect 验证恢复结果已保存。五个随机 schema 都收到删除回执。

不同 thread 的探针在独立的 `other-thread-probe` 子目录运行，以免诊断计数或文件与原 thread 混淆。该 ID 的初始 State 为空；直接对它传 `Command(resume=True)` 在当前版本会尝试从空状态执行 approval，因本实验缺少 proposal 抛 `KeyError('proposal')`。这是实验输入缺失，不是 LangGraph 主动拒绝新 ID。原 thread 的 checkpoint、interrupt 和业务计数不变。thread ID 只选择 checkpoint；它本身不自动建立应用层 Workspace 授权或隔离。

## 机制、版本和项目边界

已核对实际安装版本：LangGraph `1.2.24`、langgraph-checkpoint-postgres `3.2.1`、langchain-deepseek `1.2.1`、psycopg `3.3.9`。官方依据为 [Interrupts](https://docs.langchain.com/oss/python/langgraph/interrupts) 与 [interrupt API](https://reference.langchain.com/python/langgraph/types/interrupt)（2026-12-04 查阅）：同一 thread 配合 checkpointer 保存并加载状态；Command 的 resume 值成为 interrupt 的返回值；节点恢复会从头重入。以上具体行为均由本次安装版本实测，而非仅引用文档。

脚本 `approval` 的输入是带 proposal 的 State，输出是 approved；`write` 的输入是合并后的 State，输出 result。CLI 调用图并取 `get_state()` 观察持久结果。暂停不是保存 Python 调用栈继续下一行，未返回的节点局部变量也不是已提交 State。本例在 interrupt 前只有诊断记录，safe 的业务写入位于后续节点。应用负责校验确认类型、绑定 workspace、拒绝无待确认状态的 resume 和实现幂等写入；框架负责中断、checkpoint 和节点调度。

生产 `src/task_agent/graph.py` 仍是 ChatDeepSeek 模型/工具循环，本实验没有给它或 `apps/tui/` 接入 HITL。生产原有“模型问 A/B/C 后下一轮输入”仍不是 LangGraph interrupt；现有 `/retry`、取消也未改造。本次覆盖的是隔离图的真实 PostgreSQL 未完成 interrupt 接续和注入节点故障恢复，不能据此关闭生产 Agent 所有真实未完成执行恢复待办。

## 验证及限制

- `python -m scripts.interrupt_resume verify`：五场景通过，真实 PostgreSQL、跨进程、零跳过。首次受沙箱网络限制未连接成功，工具升级执行获准后实际验证；首次探针暴露新 thread 会进入空状态，调整隔离观察后保留真实行为。
- `python -m unittest tests.test_interrupt_experiment -v`：四项通过；验证相同内容不会改变 inode/mtime、异内容拒绝覆盖、start 拒绝已有目录、manifest 限制实验 schema/目录绑定。
- `python -m ruff check .`、`python -m ruff format --check .`、`python -m mypy` 通过；脚本补充检查 `MYPYPATH=src python -m mypy -p task_agent -m scripts.interrupt_resume` 通过。未运行与本次无关的前端/全量回归。
- 没有模型网络请求、生产流程改动、平台自动唤醒或成果回调动作；队列和同步继续暂停。用户理解验收独立待完成。
- 幂等示例仅针对独立单写者、稳定目录、单一不可变小文本输出。未验证并发竞争、恶意目录替换、数据库断电、硬 kill、事务性跨系统副作用；模拟故障不是硬断电。多动作/可编辑提案需要稳定操作 ID、内容版本和相应冲突策略后才能用于生产。
- `start` 若在创建 schema/初始化表期间失败，可能留下 manifest 和不完整 schema；可根据该目录运行 cleanup，数据库连接仍不可用时保留现场待恢复。verify 只自动清理本次成功 start 的场景，不触碰预存实验；清理失败写入 evidence.json 的 cleanup_error 并返回失败。
- `verify` 使用 Python 断言做验收，请使用正常 Python（不加 `-O`）；证据 JSON 仍包含每步观察，可独立核查。

## 六项交接

1. 当前目标：完成已授权的 Interrupt/Resume 最小工程实验，供学习入口展示。
2. 已完成：独立脚本、五个真实 PG 场景、四项文件安全测试、静态检查及上述说明；没有生产功能改动。
3. 未完成：用户理解/体验验收、生产 TUI HITL 集成及生产恢复待办不在本次自动关闭范围。
4. 负责人：本执行负责人负责本分支实现/验证；新统筹负责定向审查、总记录归并和主仓库集成；学习入口负责展示。
5. 阻塞：本次实验无剩余工程阻塞；协作队列/同步仍按用户要求暂缓，没有重启。
6. 证据入口：本文件、脚本、针对性测试及上述真实 evidence.json；最终提交号随执行交接提供。
