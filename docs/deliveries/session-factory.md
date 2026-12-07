# 公共会话初始化重构（2026-12-07）

1. 角色与规则：执行负责人 `/root/session_factory`，遵循 WORKFLOW 职责规则。父任务负责审查及集成；本次不修改总体 records、TASKS、PROGRESS。
2. 任务与范围：用户明确指出 chat 与 TUI 重复初始化影响阅读，要求修复并在后续代码中保持清晰。复用模型、PostgreSQL/checkpointer、会话选择与 ChatSession 组装，保留两个入口的现有交互及审批差异。
3. 执行位置：基线 `1974499`；独立 worktree `/tmp/task-agent-session-factory`，分支 `codex/session-factory`。
4. 派发与接单：父任务通过 `collaboration.spawn_agent` 成功派发，本负责人已回执接单并独立实施。无其他子代理写入。
5. 差异与验证：新增 `session_factory.open_chat_session()` 上下文管理器，chat 的 `with` 和 bridge 的 `ExitStack.enter_context` 共用；审批开关显式传入且同时应用到图和会话。bridge 的 `state()` 失败回滚 session、初始化失败释放资源、成功持有到 close 的语义保留，close 仍先停 worker。README 更新阅读链及模块职责，CODING_STANDARDS 加入公共初始化单一来源、入口薄层及显式生命周期约定。新增 6 项测试，更新已有 mock 位置；全量 Python **124 项通过、0 跳过，含真实 PostgreSQL 10 项**（会话跨进程、TUI bridge 审批重开及故障恢复）。Ruff、格式检查（88 文件）、mypy（34 文件）通过。未改前端，在主仓库既有依赖环境复跑 **14 项 TUI 测试、52 断言**及 TypeScript check 均通过。
6. 下一步：父任务定向审查并集成到主仓库，展示两个入口对公共函数的调用。工程回归已完成；未调用真实 DeepSeek，不代替用户学习理解和真实模型体验。

测试运行使用主仓库 `.venv` 解释器，`PYTHONPATH=/tmp/task-agent-session-factory/src` 保证当前 worktree 源码，工作目录为该 worktree。PostgreSQL 从主仓库本地 `.env` 加载，不输出凭据；最初沙箱连接失败，获得本机数据库访问后完整重跑通过。完整日志在本机 `/tmp/session-factory-postgres-tests.log`（不提交）。前端使用主仓库 `.tools/bun/bin/bun`，源码未变化。

生命周期测试覆盖消费者异常、构图失败、无历史会话、最新会话选择、TUI 初始化状态读取失败后可重试、正常关闭及重复关闭；审批开关通过实际图执行验证：关闭时写文件完成，开启时停在审批且未写文件。现有 CLI 回归继续覆盖 chat、新会话及接续，真实 PG 回归覆盖两个后端入口。公共无历史提示统一为“当前 Workspace 没有历史会话，去掉 --continue 开始新对话”。
