# TUI 工具审批与持久恢复交付

2026-12-04，执行负责人 `/root/interrupt_executor`，独立位置 `/tmp/task-agent-interrupt-resume`，分支 `codex/interrupt-resume-experiment`；规范基线 `bcd8dab`。前端由授权子代理在独立 `/tmp/task-agent-tui-approval-ui` 实现，再由负责人整合、验证。本次修改生产链路，原 [Interrupt / Resume 实验](interrupt-resume.md) 仅保留历史机制证据。管理记录和协作队列未修改。

## 用户操作

配置 Python、Bun、PostgreSQL 和模型后，从仓库根目录执行 `task-agent --workspace /你的任务目录`。这是既有 TUI 启动命令，未新增独立 CLI 交互。

提出文件任务后，模型若发出包含 `write_file` 的调用批次，TUI 自动显示整批工具审批：每项 id、工具名和完整参数。PgUp/PgDn 滚动核对，A 批准，R 拒绝；Esc 只收起面板，可用 TUI `/approval` 重开，或 `/approve`、`/reject` 决定。等待审批单独显示，文件尚未写入。只读批次不暂停。

退出后用相同 Workspace 和 `--continue` 或相同 `--thread-id` 重开，待审批仍在。`session.resume` 是选择历史会话；实际决定走 `approval.respond`，由 session 使用原 thread 的 `Command(resume=决定)` 接续，不能用 `/retry`、`None` 或普通新消息代替审批。旧 run/chat 保留兼容，停止功能扩展和新验收使用。

## 实现与边界

`TUI → bridge → ChatSession → runner → model → approval_gate → tools → model`；模型无调用时结束。新增 `approval.py` 负责批次规范 JSON、SHA256 绑定和决定检查。绑定包含 thread、调用 id/name/args；session 另外核对当前 interrupt id。严格要求布尔批准值，过期批次、不同会话、重复决定不能执行工具。

Gate 只判断和 interrupt，不写业务文件。批准在 tools 再检查当前调用是否匹配，实际调用既有 Workspace 工具；拒绝绕过 tools，为所有待处理调用生成匹配 id 的错误 ToolMessage，再交模型总结。混合批次只要含写工具就整体暂停；拒绝整个批次，包括其中只读项。每次决定只针对一批，不是永久授权。

runner 区分 `waiting_approval` 和 `completed/error/cancelled`，写入完整审批 payload，并用 `node.enter` 记录 model/gate/tools 的实际进入。TUI 只把 `tool.proposed` 当作提出，收到 `tool.started` 才显示执行。前端用结算版本保护迟到 accepted 响应：同批 error 或 waiting_approval 先到时不重新设为 busy。该竞态曾在测试中真实复现两条失败，修复后通过。

缺少审批标记的旧 pending checkpoint（包括升级前已停在 tools）拒绝 `/retry` 并提示新建会话，防止绕过新增 gate。已有完整会话下一轮可进入新审批流程。

审批是整批决定，不是文件事务。生产 ToolNode 可并行执行，部分失败不会回滚已成功文件；写入后 checkpoint 前崩溃仍可能重复执行。本次证明正常恢复每项一次，不承诺任意崩溃 exactly-once。规范 JSON 超过 256,000 字节会明确报错，避免隐藏或截断参数后批准。尚未建设复杂权限平台。

## 实际 TUI 与 PostgreSQL 证据

最终验证目录：`/tmp/tui-approval-e2e-final-20261204/`。`summary.json` SHA256：`3d49fdf2525f24c12b7a1ca26fbd972ed0a983973137b52bee30c3ec40893bd1`。真实 Bun/OpenTUI 界面在 110×42 PTY 中键入任务、A/R 和 Ctrl+Q，通过实际 BridgeTransport、生产 bridge/session/runner/graph、PostgresSaver 与 Workspace 执行。测试只把模型工厂替换为 `tests.approval_support` 的确定性 AIMessage/tool_calls，**未请求真实 ChatDeepSeek，未使用 demo transport**。这证明交互与持久恢复工程链路，不替代真实模型效果和用户体验确认。

| 场景 | 操作与状态 | 总节点进入次数 model / gate / tools | 业务文件 |
| --- | --- | --- | --- |
| 批准 | 输入任务→waiting_approval→A→completed | 2 / 2 / 1 | 暂停 0；批准后 report-1.md、report-2.md 各一次 |
| 拒绝 | 输入任务→waiting_approval→R→模型总结→completed | 2 / 2 / 0 | 始终 0；两项匹配错误 ToolMessage |
| 重开 | 暂停→Ctrl+Q→同 thread 新进程→原审批→A→completed | 2 / 2 / 1 | 退出前 0；恢复后两项各一次 |

固定调用为 `write-1/write-2`，工具 `write_file`，参数分别为 `outputs/report-1.md` + `Report 1\n`、`outputs/report-2.md` + `Report 2\n`。批准及重开目录实存对应内容；拒绝目录无 outputs。重开返回的完整审批与退出前一致。真实 PG 随机 schema 已清理，文件和运行日志保留。

- 汇总：[summary.json](/tmp/tui-approval-e2e-final-20261204/summary.json)，含完整暂停/结束/恢复状态、参数、ToolMessages、工具次数、文件内容和节点进入次数。
- 原始录制：[批准](/tmp/tui-approval-e2e-final-20261204/approve-pty.ansi)、[拒绝](/tmp/tui-approval-e2e-final-20261204/reject-pty.ansi)、[暂停退出](/tmp/tui-approval-e2e-final-20261204/restart-pty.ansi)、[重开](/tmp/tui-approval-e2e-final-20261204/restart-reopened-pty.ansi)。同目录 `*-protocol.jsonl` 为原始后端协议，各 Workspace 的 `runs/*.jsonl` 为后端日志。
- 可阅画面：[待审批](/tmp/tui-approval-e2e-final-20261204/approve-pty-pending.png)、[拒绝结果](/tmp/tui-approval-e2e-final-20261204/reject-pty-completed.png)、[重开审批](/tmp/tui-approval-e2e-final-20261204/restart-reopened-pty-pending.png)。这些 PNG 是原始 ANSI 录制重建画面，不是原生桌面截图；原始证据是录制、协议、日志与文件。
- PTY 自动操作脚本保留 `/tmp/tui-approval-e2e-final.py`（测试基础设施，非产品入口），使用 pexpect，模型替换在测试夹具中。重跑时应更换证据目录以保留旧文件；使用已配置数据库，脚本在 finally 清理自建 schema。意外强杀需按 summary 中 schema 名手动清理，不能删除共享 schema。

## 自动化与静态检查

安装版本重新核对：LangGraph 1.2.24、langgraph-checkpoint-postgres 3.2.1、langchain-deepseek 1.2.1、langchain-core 1.8.5、psycopg 3.3.9；前端锁版本未变。框架机制依据延续已核对的官方 [Interrupts](https://docs.langchain.com/oss/python/langgraph/interrupts) 和 [Graph API](https://docs.langchain.com/oss/python/langgraph/graph-api)，本次又通过真实生产图验证同 thread 持久恢复和 gate 重入。

新增 7 项 Python 审批测试（6 项生产 bridge/内存检查 + 1 项 PG 跨进程）：批准、重复决定、拒绝、只读、非法/不同绑定、旧 pending 绕过防护、超大 payload，检查真实文件、日志和 ToolMessages。完整套件 147 项通过，含 5 项 PostgreSQL、零跳过。前端共 14 项测试、52 断言，通过审批视图、键盘、恢复和事件竞态。Ruff、格式、mypy 和 TypeScript 检查通过。新增 node.enter 后，旧日志断言已明确区分进入事件与完成结果，未以删掉功能断言掩盖事件变化。

从仓库根目录加载既有环境，数据库 URL 不打印、不提交：

```bash
source .venv/bin/activate
set -a
source .env
set +a
AGENT_TEST_DATABASE_URL="$AGENT_DATABASE_URL" python -m unittest discover -v
python -m unittest tests.test_tui_approval.ApprovalBridgeTests -v
.tools/bun/bin/bun test --cwd apps/tui tests
.tools/bun/bin/bun run --cwd apps/tui check
ruff check .
ruff format --check .
mypy
```

最终日志：`/tmp/tui-approval-python-final.log`、`/tmp/tui-approval-python-final-targeted.log`、`/tmp/tui-approval-frontend-final.log`。完整运行数据属于本地证据，不入 Git；本说明保存脱敏观察摘要，临时目录清理后需重新运行，不能把本地链接当永久归档。

理论学习已完成，不新增理论问答。本轮工程覆盖 TUI 审批的真实未完成节点与重开恢复，其他故障恢复、真实模型效果和用户体验/执行记录确认仍分别记录；执行负责人不自行宣布整个专题关闭。
