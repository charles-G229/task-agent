# Interrupt / Resume 最小工程实验

> 历史机制证据：用户随后明确 TUI 为唯一交互入口。本文件的独立 CLI 实验保留供技术复核，不再作为用户操作或本轮产品交付入口；最新生产链路、操作和验证见 [TUI 审批闭环](tui-approval.md)。下文“本轮/最新”均指当时实验阶段。

2026-12-04，执行负责人 `/root/interrupt_executor`；独立 worktree `/tmp/task-agent-interrupt-resume`，分支 `codex/interrupt-resume-experiment`，基线 `beee406`。本轮只交付隔离实验，不修改生产图、TUI、协作队列或双端同步。

## 最新补充：统一 Tool Authorization Gate

按用户经学习入口转交的最新决定，Interrupt/Resume 理论学习已完成，本次只做最小工程实验与执行记录确认，不增加概念问答或理论验收。实现依据是转交的 `model → approval_gate → tools → model` 设计和可见片段；未声称完整审查 ChatGPT 占位可视化代码。首轮 `00a26d7` 的 unsafe/safe 对照完整保留。

新增入口 `scripts/tool_authorization_gate.py`，用真实 `AIMessage.tool_calls`、项目 `build_tools(Workspace)` 和 `ToolMessage` 构成隔离图；model 是返回固定消息的函数，未请求真实 ChatDeepSeek。应用策略只对实验的 `write_file` 调用暂停，`list_files` 允许直接执行，未支持的工具拒绝处理。两项写操作共用一次整批批准或拒绝，不做逐项批准。

- model 首次产生 `write-1`、`write-2` 两个 write_file 调用；最终收到结果后返回无工具调用的 AIMessage，条件边到 END。
- gate 只做可重入判断、绑定校验和 interrupt，没有业务文件副作用。额外的 model_enter/gate_enter/tools_enter 是写入 events.jsonl 的诊断计数，允许随重入重复，不属于报告写入。payload 包含 thread_id、完整调用 id/name/args、规范 JSON 的 batch_id。恢复传入同一绑定及显式布尔 approved；批准返回 `Command(goto="tools")`，拒绝为每个 id 返回 status=error 的 ToolMessage，然后 `Command(goto="model")`。不存在无条件 gate→tools 边。
- tools 再核对授权批次与当前调用完全一致，顺序调用项目工具并收集 ToolMessages；所有写文件动作在这里发生。授权是整批决定，**不是两个文件写入的原子事务**：若第二项失败，不能推断第一项回滚。本次仅验证确定性成功写场景，没有扩展故障事务平台。
- CLI 的 start/inspect 输出中断 payload，start 另保存 request.json。resume 要求显式 `--decision approve|reject`，先核对该请求与当前 pending interrupt，再对 manifest 绑定的同一 thread 使用 `Command(resume=answer)`。没有用 None、/retry 或普通新一轮消息代替审批恢复。

### 最新运行入口

仍从项目根目录加载现有 Python 环境及 PostgreSQL 配置，参照下方首轮命令的 `source .venv/bin/activate` 和 `source .env`。verify 自动选择全新临时目录，三个场景均使用新建随机 schema，结束清理数据库并保留观察文件。

```bash
python -m scripts.tool_authorization_gate verify
python -m unittest tests.test_tool_authorization_gate -v

# 手动跨进程：start 显示完整调用，中断后可先 inspect，再确认整批。
gate_root="$(mktemp -d /tmp/tool-gate-XXXXXX)"
python -m scripts.tool_authorization_gate start --workspace "$gate_root/approve"
python -m scripts.tool_authorization_gate inspect --workspace "$gate_root/approve"
python -m scripts.tool_authorization_gate resume --workspace "$gate_root/approve" --decision approve
python -m scripts.tool_authorization_gate cleanup --workspace "$gate_root/approve"
```

拒绝对照请用新的 workspace 并传 `--decision reject`。start 加 `--read-only` 验证只读策略，不发生中断。`--request <path>` 可提供此前保存的请求；修改 thread/id/name/args/batch_id 均不匹配，不执行工具，也不消费当前待确认中断。默认 request.json 来自对应 start。CLI 不提供切换到新 thread 的恢复捷径：新 ID 没有原 checkpoint，使用原请求也不匹配，不能授权另一会话。首轮实验记录了框架对空 thread 的原始行为，与这里的应用拒绝校验分开。

### 最新实际观察与验证

真实 PostgreSQL 证据 `/tmp/tool-gate-evidence-final-20261204/evidence.json`（临时文件未提交），SHA-256 `01ba199e13b5b90ef49fd7c302dde4d3effa4f744ac91de7ec7a9368fddc05c2`。三个 schema 均已清理，临时样本保留。

| 场景 | 暂停时报告/工具执行 | 决策后的 ToolMessages | model/gate/tools 进入次数；每项工具次数 | 最终状态 |
| --- | --- | --- | --- | --- |
| 两项整批批准 | 无报告，0 次 | write-1=success；write-2=success | 2/2/1；各 1 次 | 两份报告内容匹配；model 最终无 tool_calls；next 空 |
| 两项整批拒绝 | 无报告，0 次 | write-1=error；write-2=error，说明整批拒绝、未执行 | 2/2/0；各 0 次 | 无报告；model 最终无 tool_calls；next 空 |
| 只读 list_files | 无中断 | read-1=success | 2/1/1；1 次 | 无报告；model 最终无 tool_calls；next 空 |

批准案例 start/inspect/resume 分别 PID `3053522/3053612/3053724`，暂停 checkpoint `1f1ef848-64f0-69fb-8001-e845679d1c3a` 在独立 inspect 中保持不变；最终为 `1f1ef848-90f1-67b3-8004-5d0869e4f4c0`。拒绝案例 PID `3053830/3053867/3053958`，持久化状态同样跨进程核对。写场景暂停时 model/gate 各进入 1 次；同 thread 恢复后 gate 从头重入，最终为各 2 次。拒绝时 model 仍正常生成总结，tools 始终未进入。每个写场景都先尝试错 thread、错调用 id、错 content 三种确认，再 inspect 核对原 checkpoint 不变、工具零次、文件为空，然后用正确请求恢复。最终再启动新进程 inspect 验证全部消息已持久化。

批准中断的调用列表实际为：

```json
[
  {"id":"write-1","name":"write_file","args":{"path":"outputs/report-1.md","content":"Report 1\n"}},
  {"id":"write-2","name":"write_file","args":{"path":"outputs/report-2.md","content":"Report 2\n"}}
]
```

批次绑定包含 thread，保持调用顺序和完整参数，不是只看“用户说了批准”。SHA-256 用于一致性绑定，不是身份认证或防本机攻击的签名。CLI 会在图外拒绝错请求；gate 自身也再次校验，针对测试绕过 CLI 直接发送坏 Command 后证实零工具执行、零文件。直接绕过 CLI 消费错误 resume 可能使该任务进入失败状态，不提供任意修复流程，正常入口不会消费这种请求。

针对性测试实际向 gate 传入 `approved="approve"/"true"/1/null/[]/{}`，每个都抛出 ExperimentError，未进入 tools、未写报告。旧批准重用测试先真实批准并执行第一批两项写入，再在同 thread 注入另一批确定性 AIMessage（不同 id/args），执行到新的 interrupt，然后重用原先有效且已用过的批准；实际被 gate 拒绝，工具进入次数仍为原批的一次，原文件内容不变且无新文件。该测试通过 update_state(as_node="model") 布置下一批模型输出，随后 None 仅启动新 gate；审批恢复仍专用 Command(resume)，不将此测试准备步骤冒充正常审批入口。测试运行日志 `/tmp/tool-gate-tests-20261204.log`。

验证：三个真实 PG 场景通过（含六次错误请求被拒、同 thread 跨进程恢复、完整 AI/Tool 消息链、三个 schema 清理）；五个针对测试通过（各绑定字段、非布尔确认、绕过 CLI、未知工具/重复 ID、同 thread 的旧批准重用）；Ruff、format、默认 mypy 及 `MYPYPATH=src python -m mypy -p task_agent -m scripts.tool_authorization_gate` 通过。成功写计数仅在 write_file 返回 status=success 后增加，并同时核对 ToolMessage 状态和真实文件内容；不单靠计数宣称写入成功。

版本重新核对：LangGraph 1.2.24、PostgresSaver 包 3.2.1、langchain-deepseek 1.2.1、langchain-core 1.8.5。机制再次对照官方 [Interrupts](https://docs.langchain.com/oss/python/langgraph/interrupts) 与 [Graph API](https://docs.langchain.com/oss/python/langgraph/graph-api)，以本次安装版本的实测为准。

### 生产边界与后续确认

生产 graph.py 仍由 tools_condition 直接路由 ToolNode；runner.py 消费 messages/updates 并预期节点结果有 messages，没有完整审批事件及确认往返处理。bridge.py 的 `session.resume` **只是选择已保存历史会话**，不是 `Command(resume=...)`。本次独立 CLI 未接入生产 TUI，不表示现有界面已有批准按钮、审批事件或策略平台。

本批实验只证明正常暂停/批准/拒绝及绑定一致性；不承诺崩溃重试 exactly-once、并发授权、事务回滚或新模型会正确规划全部操作。首次实验的幂等故障对照继续保留，但不自动赋予这里两项写调用原子性。生产恢复待办不关闭，协作队列/双端同步仍暂停。当前只需学习入口展示工程结果并确认执行记录，不再追加理论验收。

## 首轮独立副作用实验（保留原始对照）

真实 LangGraph + PostgreSQL 的五个跨进程场景通过；四项文件安全测试通过。确认输入用确定性布尔值，无 ChatDeepSeek/真实模型调用。该首轮结果不替代用户验收；最新理论学习状态及本次执行记录确认见上方补充。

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
- 没有模型网络请求、生产流程改动、平台自动唤醒或成果回调动作；队列和同步继续暂停。按最新用户决定，理论已完成，不再新增理论验收；只确认实验执行记录。
- 幂等示例仅针对独立单写者、稳定目录、单一不可变小文本输出。未验证并发竞争、恶意目录替换、数据库断电、硬 kill、事务性跨系统副作用；模拟故障不是硬断电。多动作/可编辑提案需要稳定操作 ID、内容版本和相应冲突策略后才能用于生产。
- `start` 若在创建 schema/初始化表期间失败，可能留下 manifest 和不完整 schema；可根据该目录运行 cleanup，数据库连接仍不可用时保留现场待恢复。verify 只自动清理本次成功 start 的场景，不触碰预存实验；清理失败写入 evidence.json 的 cleanup_error 并返回失败。
- `verify` 使用 Python 断言做验收，请使用正常 Python（不加 `-O`）；证据 JSON 仍包含每步观察，可独立核查。

## 六项交接

1. 当前目标：完成已授权的 Interrupt/Resume 最小工程实验，供学习入口展示。
2. 已完成：首轮独立副作用实验及本次 Tool Authorization Gate 补充、真实 PG 和针对性测试、静态检查与说明；没有生产功能改动。
3. 未完成：执行记录待学习入口展示确认；生产 TUI HITL 集成及生产恢复待办不在本次自动关闭范围，不追加理论问答。
4. 负责人：本执行负责人负责本分支实现/验证；新统筹负责定向审查、总记录归并和主仓库集成；学习入口负责展示。
5. 阻塞：本次实验无剩余工程阻塞；协作队列/同步仍按用户要求暂缓，没有重启。
6. 证据入口：本文件、脚本、针对性测试及上述真实 evidence.json；最终提交号随执行交接提供。
