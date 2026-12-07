# 开发工具与 Agent 产品包分离

1. 角色与规则：执行负责人 `/root/devtools_split`，按 WORKFLOW 的执行分工接受父任务派发；用户本轮明确要求调整目录。只做结构迁移，不恢复已停止的协作开发、发送或自动化。
2. 范围：基线 `4f1a3d3`；`/tmp/task-agent-devtools-split`，分支 `codex/devtools-split`。`dashboard.py`、`coordination.py`、`handoffs.py` 移至 `devtools/src/task_agent_devtools/`；独立 pyproject，仅依赖 Pydantic；测试移至 `devtools/tests/`，演示脚本移至 `devtools/scripts/`。根 Agent 包只导出 `task-agent`。不留旧模块兼容壳。
3. 接口与数据：三个辅助控制台命令名不变，模块命令改为 `task_agent_devtools.*`。独立 checkout_root 定位同一仓库，前端仍在 `apps/dashboard/`；`project/records.json`、文档、运行账本路径及内容均未迁移。更新 DASHBOARD、工具 README 和 Skill 命令引用，不修改历史交付、总管理文件或主仓库未提交 README。
4. 验证：Agent 118 项通过，含已配置 PostgreSQL、审批和真实进程故障恢复，零跳过；辅助工具 40 项通过（含新增 checkout 路径验证）。Ruff、格式（85 文件）、Agent mypy（32 文件）、辅助 mypy（9 文件）通过。看板前端 12 项、TUI 14 项/52 断言及 TUI 类型检查通过。TUI 测试须在 apps/tui 目录运行以加载 JSX 配置；初次根目录运行误用默认 JSX，调整为既有标准命令后通过。
5. 安装与隔离：临时 venv 成功 editable 安装两个包；wheel 内容及入口核对无互相混入。仅 Pydantic 及其依赖的独立辅助环境可导入三个模块、运行 dashboard --check，无 task_agent；移除辅助包后 Agent 118 项含 PG 回归再次通过。已安装 dashboard 在随机本机端口、从 /tmp 启动，/、/app.js、/api/project、/api/coordination、/api/handoffs 全部 HTTP 200，测试进程已关闭。生产服务/环境/账本未修改。最初镜像下载发生 SSL 错误，转用本地依赖副本及系统 setuptools 构建，不变更依赖版本。
6. 交接：父任务审查并集成本提交，维护主 README，再安装两套 editable 包、重启原看板并核对数据未变。用户体验未代验收；未发送跨任务通知或启动自动化。安装和检查命令见 devtools/README.md。历史 Skill 个人副本不在本提交范围，若未来使用需由调用方同步命令路径。

本次验证日志位于 `/tmp/devtools-split-agent-tests.log`、`/tmp/devtools-split-tools-tests.log`、`/tmp/devtools-split-agent-isolation.log`、`/tmp/devtools-only-tests.log`、`/tmp/devtools-split-dashboard-bun.log`、`/tmp/devtools-split-tui.log`；临时 wheel 位于 `/tmp/devtools-split-wheels/`。这些是本地检查证据，不作为产品运行数据提交。

## 主仓库集成与部署核对

父任务已快进集成94ed6b4，保留并更新用户此前要求的README总览。主仓库两个editable包已离线重新安装；安装元数据确认Agent仅导出task-agent，三个辅助命令归task-agent-devtools，旧task_agent辅助模块无法导入。原8766看板已切换到task_agent_devtools.dashboard，5个HTTP入口均返回200。project/records.json、state.json和handoffs.json迁移前后SHA256完全一致；个人两个协作Skill的命令引用已同步。README与开发工具说明中的本地链接检查通过。本次未新增能力、发送消息或启用自动化。
