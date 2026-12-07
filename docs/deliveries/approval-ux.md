# TUI 审批交互修复（2026-12-07）

1. 角色与规则：执行负责人 `/root/approval_ux`，遵循 WORKFLOW 职责规则；父任务负责定向审查与集成。
2. 本轮范围：用户明确要求修改审批交互。独立工作树 `/tmp/task-agent-approval-ux`、分支 `codex/approval-ux`，基线 `f5c5739`。本轮不修改后端 interrupt/resume、启动配置、剪贴板或全局命令。
3. 派发证据：父任务通过 collaboration 派发并收到执行接单；职责、工作树、范围已核对。旧 interrupt 任务卡的学习验收不据此自动关闭。
4. 交付：确认面板默认展示写入路径、覆盖选项、明确标注的内容预览；不推断新增/覆盖事实。完整 JSON 参数和标识可滚动查看，保留控制字符转义。默认焦点为详情，方向键/Tab 切换，Enter 或鼠标直接决定，A/R 和命令保留。提交锁定，失败可重试；接受后回到对话。Esc 从详情返回摘要，再收起面板；待确认提示持续存在，F2/点击重开。重复中断/终态通知不重置选择或强制重开已收起面板。整批批准仍不构成文件事务。
5. 工程验证：前端 20 项测试、77 个断言通过；保留原有批次绑定、迟到 accepted 响应、同批错误终态等竞态验证，新增实际 OpenTUI 方向键/Enter、鼠标、失败重试、预览转义和窄屏验证。80×24、40×20 的操作区和摘要均可见。TypeScript、Ruff、格式（89 文件）、mypy（34 文件）通过，git diff --check 通过。完整 Python 124 项通过，含真实 PostgreSQL 10 项，零跳过；初次 sandbox 数据库连接受限，获工具升级后完整重跑通过。
6. 实际运行与后续：80×24 PTY 经生产 TUI→bridge/session/runner/graph 和本机 PostgreSQL，确定性模型提出两次写入；批准使用右方向键+Enter，暂停时零文件，继续后两份报告内容正确；拒绝使用左方向键+Enter，零文件。两场景均记录 waiting_approval→completed。未调用真实 ChatDeepSeek，不替代用户体验与学习验收。父任务可集成后展示给用户。

本机可核查证据（不入 Git）：

- `/tmp/approval-ux-ts.log`、`/tmp/approval-ux-python.log`。
- `/tmp/approval-ux-80x24.txt`、`/tmp/approval-ux-40x20.txt`：真实 OpenTUI test renderer 的字符帧，父任务已查看。
- `/tmp/approval-ux-approve.ansi`、`/tmp/approval-ux-reject.ansi`：实际 PTY 录制。
- `/tmp/approval-ux-pty-approve/runs/`、`/tmp/approval-ux-pty-reject/runs/`：执行记录；approve 目录额外保留最初 ANSI 匹配超时留下的暂停记录，该次未提交决定。修正测试驱动的 ANSI 匹配后完成上述两场景。
- `/tmp/approval-ux-pty-approve/outputs/report-1.md`、`report-2.md` 分别为 `Report 1\n`、`Report 2\n`；reject 无产物。

本次只更新具体产品说明和交付文件，不重启已暂停的协作看板事项，不将工程测试记作用户验收。
