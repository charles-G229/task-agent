# 真实未完成节点接续交付

2026-12-04；执行负责人 `/root/pending_resume`；独立 worktree `/tmp/task-agent-pending-resume`，分支 `codex/pending-resume-validation`，基线 `8455dbee5a73239e8f5b594dfa5ab9f76a8af8a0`。遵循 WORKFLOW 2026-12-04 执行负责人职责；本轮由父任务成功派发并接单。仅修改恢复实现、测试和本报告，不改管理记录、协作服务或用户产物。

## 结果与实际边界

在现有 `TUI → bridge/session/runner → Graph → PostgreSQL` 链路验证真实故障。没有新增用户 CLI；测试脚本只替换模型工厂及故障点，实际使用 Bun/OpenTUI、BridgeTransport、生产 Graph 和 Workspace，未请求真实 DeepSeek，未使用 demo transport。

修复两个问题：

- 首个 model 节点失败时，原先 `approval_required` 尚未由成功 model 返回，恢复被误认为旧会话。现在 ChatSession 在首次/新轮输入时一并持久化审批策略，失败仍可 `/retry`；旧缺少标记的 pending 会话继续拒绝。
- `tools` 未完成时，结果可能尚未保存而外部写入已经发生。现在 `/retry` 只自动重放当前已知只读工具 `list_files/read_file/search_files` 的批次。含 `write_file` 或未知工具的批次拒绝自动重放，提示核对 outputs 和执行记录，再 `/new` 明确后续任务。无论 overwrite 为何，都不以现存文件推断写入成功或失败。

这是一项保守恢复边界，不是 exactly-once 实现。ToolNode 仍可能并行执行，批次部分成功不会回滚；没有引入事务性产物账本，也不能确认任意工具副作用。即使实际失败发生在写入前，只要 checkpoint 仍待执行写工具，当前也保守拒绝。用户核对产物是后续任务决策，不等于自动认领旧调用成功。

重复提交旧 approval 不构成绕过：已离开 interrupt 的工具失败没有待审批项，`approval.respond` 拒绝；两次 `/retry` 和旧批准请求后，文件时间戳及计数仍不变。普通新输入也继续受 pending 拦截。内部直接调用 Graph API 不属于用户入口，本轮没有扩展该接口的安全保证。

## 真实进程与 TUI/PTY 验证

每个场景使用独立 Workspace/thread；PostgreSQL 使用测试专属随机 schema，结束时已清理。实际键入任务、A、Ctrl+Q，重开相同 thread 后键入 `/retry`。原始记录保存在 `/tmp/pending-resume-e2e-20261204/`，脚本为 `/tmp/pending-resume-e2e.py`。

| 受控故障 | 重开观察与动作 | retry 实际节点 | 产物结果 |
| --- | --- | --- | --- |
| 首 model 内 RuntimeError | pending，重开 `/retry` 完成；原用户消息仅一条 | model → approval_gate → tools → model | 只读，无业务写入 |
| list_files 内未知 RuntimeError | pending，重开接续失败 tools 完成 | tools → model | 只读，可重放 |
| write_file 结果已保存后 model RuntimeError | pending，重开仅继续 model | model | 一次写入，mtime 不变 |
| 同批 write_file 成功、list_files RuntimeError | pending，重开 `/retry` 明确拒绝 | 无节点进入 | 一次写入，无重放、不回滚 |
| write_file 完成后、ToolNode 尚未返回，子进程 `os._exit(86)` | 无完成事件；退出后同 thread 重开仍 pending；`/retry` 明确拒绝 | 无节点进入 | 一次写入，内容和 mtime 不变 |

最后一个场景是真实进程终止，自动化验证退出码 86；不是同步取消，也不是手工 `update_state` 伪造 pending。两个含写场景启用 `overwrite=True`，因此 mtime 和写入计数能检出意外重放，不能仅靠“文件已存在”错误掩盖重复写入。

- [汇总](/tmp/pending-resume-e2e-20261204/summary.json)，SHA256 `5fb4e7ef7abb2330d80e29dae31724c4d08f3b371230c6d022816d463a3f6d34`，包含恢复状态、节点、文件内容与 mtime。
- 目录内 `*-pty.ansi` 是实际终端录制，`*-protocol.jsonl` 为后端协议；各场景 `runs/*.jsonl` 是执行日志。`write_crash` 原日志无结束记录，恢复拒绝通过协议可见；拒绝发生在 runner 前，不会伪造成功 trace。
- 首次针对性测试暴露测试断言误用协议字段 `next/type`，已按实际协议改为 `pending/role` 并检查实际 retry 节点；首次完整回归暴露旧任意 flaky 工具自动重放预期与新保守策略冲突，保留只读恢复/调用 ID 断言并新增未知工具拒绝断言。未放宽生产防护以满足旧测试。

本机临时证据不是永久归档；清理 `/tmp` 后需重新运行。已提交的测试夹具与测试保留故障复现能力。没有触碰原用户 Workspace 和报告，也没有将执行记录或凭据加入 Git。

## 自动化和剩余确认

新增 5 项真实 PostgreSQL/独立进程恢复测试，另新增未知工具拒绝回归；既有桥接进程测试工具仅增加可选测试模块参数。全量 Python 153 项通过（含 PostgreSQL 10 项，0 跳过）；Ruff、格式、mypy 通过。完整日志 `/tmp/pending-full-final.log`，静态日志 `/tmp/pending-static.log`，前端日志 `/tmp/pending-frontend.log`。前端 14 项、52 断言与 TypeScript 检查通过。测试均使用受控模型，用户真实模型体验和产物/学习验收仍待用户确认，不能据此自动关闭整个专题。

复现方式（从执行 worktree 根目录，数据库配置不打印）：

```bash
set -a
source /home/charles/project/task-agent/.env
set +a
export PYTHONPATH="$PWD/src:$PWD"
export AGENT_TEST_DATABASE_URL="$AGENT_DATABASE_URL"
/home/charles/project/task-agent/.venv/bin/python -m unittest discover -v
/home/charles/project/task-agent/.venv/bin/ruff check .
/home/charles/project/task-agent/.venv/bin/ruff format --check .
/home/charles/project/task-agent/.venv/bin/mypy
```

无需修改共享 editable 安装，PYTHONPATH 明确选择此 worktree。PTY 使用共享已安装 Bun 和前端依赖，不修改其内容。更换证据目录再运行 PTY 脚本，避免覆盖旧记录。
