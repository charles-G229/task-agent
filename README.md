# Task Agent

基于 **Python + LangGraph + DeepSeek** 的 General-purpose Task Agent。目标是综合本地文档、数据和外部信息，在 Workspace 中生成可核对来源的研究分析报告。

**当前是 V0.1 文件任务与持久会话阶段，尚未完成完整研究分析 MVP。** 已有文件工具、终端交互、工具审批、PostgreSQL 持久化、故障接续和执行记录；RAG、外部信息接入、Sandbox 计算绘图等仍待建设。

截至 **2026-12-07**，项目回归 Agent 主线：停止继续推进协作队列、双端同步机制和看板收尾等支线，保留已有成果。此次决定已向 ChatGPT 学习规划对话同步并收到确认。接下来围绕现有 Agent 开展学习与实践，具体下一项尚未确认，不重复实现已有能力。

## 当前能力与缺口

| 能力 | 当前状态 | 边界或待办 |
| --- | --- | --- |
| Workspace 与文件工具 | 已实现列举、读取、搜索、写入 | 以 UTF-8 文本及 CSV 为主；写入限定 `outputs/` |
| 文件分析与报告 | 可由模型读取资料并保存 Markdown 报告 | 来源、字段语义与推断质量仍需核对；尚无可靠计算与绘图执行工具 |
| 交互终端 | OpenTUI + Solid，支持流式对话、工具详情、会话选择、产物预览 | TUI 是当前唯一用户交互入口 |
| 连续对话与持久化 | PostgreSQL Checkpoint、历史会话、跨进程恢复、Workspace 绑定和会话锁 | 当前将完整消息历史作为模型上下文 |
| 写入审批 | 含写工具的批次先暂停，由用户批准或拒绝；退出重开仍可处理 | 整批审批不等于文件事务，部分成功不会回滚 |
| 故障接续 | 模型及只读工具失败可接续；不确定写入拒绝自动重放 | 不保证任意副作用恰好执行一次；用户体验验收独立保留 |
| 执行记录 | 每轮 JSONL、节点和工具事件、Token 用量、结束状态 | 可回看执行过程，尚不等于完整 Evaluation 体系 |
| Context、RAG 与外部工具 | 基础消息组织已有；裁剪/压缩、RAG、MCP 等尚待接入 | 学习进度与工程实现分开记录 |
| Sandbox 与服务化 | 后续规划 | 尚未提供代码隔离执行、计算绘图或完整后端服务 |

已完成的文件分析、审批和恢复能力是后续实践的基础。近期需要明确的工程工作包括 Context 管理、效果评测及 RAG 等能力接入；这里列出缺口，不代表已确定新的开发顺序。

## 一次任务如何运行

```mermaid
flowchart LR
    User[用户] --> TUI[终端 TUI]
    TUI <-->|stdio JSONL| Bridge[Python bridge / session]
    Bridge --> Runner[runner]
    Runner --> Model[LangGraph model 节点 / ChatDeepSeek]
    Model -->|工具调用| Gate[approval_gate]
    Gate -->|只读或用户批准| Tools[Workspace 文件工具]
    Gate -->|拒绝结果| Model
    Tools --> Model
    Model -->|最终回答| TUI
    Runner --> Trace[执行 JSONL]
    Bridge <--> PG[PostgreSQL Checkpoint / 会话目录]
```

LangGraph 负责图执行和 checkpoint；应用负责 Workspace 边界、审批策略、会话管理和结果展示。模型依据用户任务和工具结果选择下一步。目前没有独立的代码执行工具，CSV 可以作为文本读取，但不能将模型生成的数字视为经过程序计算验证的结果。

## 快速开始

需要 Python 3.11+、Bun 和支持交互显示的终端。真实模式还需要 PostgreSQL 与 DeepSeek 密钥；本仓库提供 Docker Compose 数据库配置。命令默认从仓库根目录执行，本机路径为 `/home/charles/project/task-agent`。

### 1. 安装依赖

```bash
cd /home/charles/project/task-agent
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.lock
python -m pip install -e '.[dev]'

bun install --cwd apps/tui --frozen-lockfile
```

已有环境无需重复创建。当前项目使用的 Bun 为 1.4.5；本机也可将上述 `bun` 替换为 `.tools/bun/bin/bun`。TUI 依赖源码 checkout 与 editable 安装，启动器优先查找 PATH 中的 Bun，再使用项目本地版本。

无需模型或数据库即可查看演示界面：

```bash
task-agent --demo
```

### 2. 配置模型和数据库

模型密钥优先读取 `DEEPSEEK_API_KEY`，也可从源码 checkout 根目录的本地 `api_key` 文件读取。当前 `config.py` 配置为 `ChatDeepSeek`、`deepseek-flash`、关闭 thinking，API 地址为 `https://api.deepseek.com`。真实任务会产生 API 用量。

数据库配置放入未提交的 `.env`，将两处 `CHANGE_ME` 替换为相同的随机密码。已有本机配置直接使用，不要覆盖。

```dotenv
AGENT_POSTGRES_PASSWORD=CHANGE_ME
AGENT_DATABASE_URL=postgresql://agent:CHANGE_ME@127.0.0.1:55432/agent
```

应用读取环境变量，需在终端显式加载：

```bash
source .venv/bin/activate
set -a
source .env
set +a
docker compose up -d --wait postgres
```

Compose 使用 PostgreSQL 17，监听本机 `127.0.0.1:55432`，数据保存在命名 Volume。为复用已有数据，Compose 项目标识仍为 `enterprise-agent`。首次连接会初始化 checkpoint 与会话目录所需表。

### 3. 启动真实任务

```bash
mkdir -p /tmp/agent-file-task/inputs /tmp/agent-file-task/outputs
# 将允许模型读取的 CSV、字段说明等文件放入 inputs/。
task-agent --workspace /tmp/agent-file-task
```

在 TUI 输入，例如：

> 读取 inputs 中的 CSV 和字段说明，整理数据来源、字段含义和可确认的信息。区分事实、推断和缺失信息，将简短报告保存为 outputs/report.md。

出现“需要确认”面板后，先查看写入路径和内容预览；用方向键选择“查看完整详情”“允许本次执行”或“拒绝本次执行”，按 **Enter** 确认，也可直接点击。**A / R** 快捷键保留。Esc 从详情返回摘要，再按 Esc 收起；待确认提示可点击或用 **F2** 重开。完成后用 `/files` 查看产物，再继续追问或要求修订。

退出后恢复当前 Workspace 最近会话：

```bash
task-agent --workspace /tmp/agent-file-task --continue
```

默认 Workspace 为 `/tmp/agent-file-task`。可用 `--thread-id` 指定会话，与 `--continue` 互斥；`--trace-dir` 指定日志目录。`task-agent tui` 也可显式启动。历史 `run` / `chat` 命令仅保留兼容，不作为新功能或用户验收入口。

## 常用操作与恢复边界

| 操作 | TUI 入口 |
| --- | --- |
| 发送 / 换行 | Enter / Ctrl+J |
| 选择历史会话 | `/sessions` 或 Ctrl+P |
| 新建独立会话 | `/new` 或 Ctrl+N |
| 查看产物 / 执行详情 | `/files` / `/details` |
| 重开审批面板 | `/approval` |
| 批准 / 拒绝当前批次 | 面板 A / R，或 `/approve` / `/reject` |
| 接续非审批类未完成执行 | `/retry` |
| 请求取消 / 正常退出 | `/cancel` / Ctrl+Q |
| 帮助 | `/help` |

恢复时依据持久化状态处理：

- **等待审批**：重开同一会话后批准或拒绝，不能用 `/retry` 代替决定。
- **模型失败或只读工具批次未完成**：可用 `/retry` 接续，沿用原输入。
- **写入结果已保存，后续模型失败**：只继续模型节点，不再次执行已保存的工具结果。
- **写后崩溃、部分工具成功，或未知工具结果不确定**：拒绝自动重放。核对已有产物与记录后，通过 `/new` 明确后续任务。

未完成执行会阻止追加普通新问题。缺少审批标记的旧 pending 会话安全拒绝接续。取消采用协作方式，需要等待在途同步调用与清理结束，不是立即杀死操作。完整操作和协议见 [TUI 说明](docs/TUI.md)；故障恢复以最新[专项交付](docs/deliveries/pending-resume-validation.md)为准。

## Workspace 与文件工具

| 工具 | 行为 |
| --- | --- |
| `list_files` | 列出目录直接子项，最多返回 100 项 |
| `read_file` | 分页读取 UTF-8 文本，默认 8,000 字符，单次最高 16,000 字符 |
| `search_files` | 大小写敏感的字面量搜索，匹配文件名或正文，返回行号及截断信息 |
| `write_file` | 写入 `outputs/` 下的 UTF-8 文件，默认拒绝覆盖，显式 `overwrite=true` 可覆盖 |

支持 `.txt`、`.md`、`.csv`、`.tsv`、`.json`、`.log`、`.yaml` 和 `.yml` 文本；单文件读写上限为 1 MiB。路径解析后检查 Workspace 边界，拒绝越界路径及指向根目录外的符号链接，目录扫描和搜索也有数量/容量限制。

当前边界面向个人受控、目录结构稳定的本地 Workspace，尚未验证恶意宿主并发替换路径的隔离能力。文件内容会作为工具结果进入模型请求，应使用允许交给模型的资料。

## 代码导航

```text
task-agent/
├── src/task_agent/       # Python Agent、会话、工具及 TUI 接口
├── apps/tui/             # TypeScript / OpenTUI / Solid 客户端
├── apps/dashboard/       # 开发进度看板前端，与 Agent 交互入口分开
├── devtools/             # 独立安装的开发辅助包、配置与测试
│   └── src/task_agent_devtools/  # 看板后端、协作队列和交接账本
├── tests/                # Agent 测试、受控模型及 PostgreSQL 集成测试
├── scripts/              # 执行记录分析脚本
├── docs/                 # 设计、规范、历史进度和交付证据
├── project/records.json  # 本地进度看板记录
├── skills/              # 已保留的开发协作技能，与 Agent 产品能力分开
├── pyproject.toml        # Python 依赖、命令入口和检查配置
├── requirements.lock     # Python 锁定依赖
└── compose.yaml          # 本地 PostgreSQL
```

`src/task_agent/` 只包含 Agent 产品代码；开发辅助模块位于 `devtools/`，单独安装和测试，核心包不导入它们。`skills/` 中的协作技能也不等同于未来 Agent 产品的 Skills 能力。

阅读一次真实任务，可按 `__main__.py → tui.py → bridge.py → session_factory.py → session.py → runner.py → graph.py` 追踪。

TUI 后端的 `Bridge.initialize()` 与保留的 chat 入口都调用 `open_chat_session()`。chat 用 `with` 覆盖交互循环；TUI 用 `ExitStack.enter_context()` 持有同一个上下文，直到 `Bridge.close()` 释放。两者复用初始化逻辑，各自进程持有连接；审批开关在调用处显式传入（TUI 为 `True`，chat 保持 `False`）。

| 模块 | 职责 |
| --- | --- |
| `config.py` | ChatDeepSeek、密钥、超时与模型连接配置 |
| `graph.py` / `approval.py` | State、模型/工具节点、审批与图路由 |
| `tools.py` / `workspace.py` | 工具参数校验、文件访问与目录边界 |
| `session_factory.py` | 公共 `open_chat_session()`：创建模型、打开 PostgreSQL、选择会话、组装图和 ChatSession；退出上下文释放连接 |
| `session.py` / `persistence.py` | 逐轮输入、接续检查、Checkpoint、会话目录与锁 |
| `runner.py` / `bridge.py` | 执行记录、流式事件、TUI 协议与运行控制 |
| `apps/tui/src/` | 终端视图、输入、协议客户端与产物预览 |

`.venv/`、`.tools/`、`node_modules/`、`.env`、`api_key` 和 `runs/` 属于本地数据，由 Git 忽略。旧服务排查 Demo 保存在标签 `demo-langgraph-baseline`，不再是当前产品业务。

## 验证与运行记录

最近一次故障接续交付完成 **153 项 Python 测试（含 10 项 PostgreSQL）、14 项前端测试/52 个断言**，静态检查通过；实际 TUI/PTY 验证了 5 个故障场景。与协作模块合并后另跑 **48 项相关回归**及静态检查通过。这些是已记录的交付证据，不是本次 README 编辑重新执行的测试，也不代表当前仓库全量测试总数。

受控模型测试证明执行机制；真实 DeepSeek 的报告质量、用户体验和学习理解需要分别确认。证据见 [TUI 审批交付](docs/deliveries/tui-approval.md)、[故障接续专项](docs/deliveries/pending-resume-validation.md)和[集成记录](docs/deliveries/deferred-resume-20261204.md)。

从仓库根目录运行 Agent 检查（开发辅助测试已迁入 `devtools/tests/`，单独命令见[开发工具说明](devtools/README.md)）：

```bash
source .venv/bin/activate
python -m unittest discover -s tests -v
python -m ruff check .
python -m ruff format --check .
python -m mypy
bun run --cwd apps/tui check
bun run --cwd apps/tui test
```

未设置 `AGENT_TEST_DATABASE_URL` 时数据库测试会跳过。加载 `.env` 并启动数据库后，可对完整套件启用真实 PostgreSQL 集成测试：

```bash
AGENT_TEST_DATABASE_URL="$AGENT_DATABASE_URL" python -m unittest discover -s tests -v
```

每轮执行默认保存到启动目录的 `runs/`，记录节点、工具、审批、Token 用量和结束状态。执行失败与等待审批分别记录，日志也可能因进程崩溃而缺少结束事件。转换为便于阅读的 Markdown：

```bash
python scripts/trace_to_markdown.py runs/实际记录.jsonl
```

## 后续方向与文档

| 阶段 | 目标 | 当前定位 |
| --- | --- | --- |
| V0.1 | 文件任务、TUI、持久会话、执行控制及报告核对 | 主要基础能力已实现，效果评测与用户验收仍需收尾 |
| V0.2 | 文档解析/RAG、外部信息与 MCP、Context、Skills、Sandbox 计算绘图 | 后续研究分析 MVP 范围，尚未整体实现 |
| V0.3 | 异步后端、SSE、授权隔离、部署与回归评测 | 后续服务化方向；新用户入口需另行确认 |

学习侧已确认 04 理论完成、待实践；RAG 学习完成度、Evaluation 基线和下一具体实践仍需确认。Multi-Agent 与成熟开源贡献保留为后续学习/候选，不自动扩成第二条产品主线。

- [工程计划](docs/PLAN.md)：阶段范围与历史设计。
- [进度记录](docs/PROGRESS.md)：历史验证和用户反馈。
- [任务入口](docs/TASKS.md)：任务卡导航。
- [工程规范](docs/CODING_STANDARDS.md)：代码职责与 TUI 入口约束。
- [TUI 使用说明](docs/TUI.md)：完整交互与协议。

部分历史文档仍保留旧 CLI、协作暂缓和早期恢复描述；阅读时结合日期及最新交付。2026-12-07 的方向以本 README 开头的用户决定为准，本次只更新项目总览，不重新启动旧支线。

开发辅助工具已移出 Agent 包，需要时从仓库根目录单独安装：

```bash
python -m pip install -e ./devtools
task-agent-dashboard --port 8766
```

打开 [本地看板](http://127.0.0.1:8766)。原 `task-agent-dashboard`、`task-agent-coordination`、`task-agent-handoffs` 命令名保留；模块入口改为 `python -m task_agent_devtools.dashboard` 等，不再使用 `task_agent.dashboard`。已有项目记录和运行账本路径不变，安装主包不会自动安装这些辅助命令。详情见[开发工具说明](devtools/README.md)。

看板展示工程进度，不是 Agent 任务执行入口。协作队列、成果账本和同步技能作为已有辅助成果保留，此次仅调整代码归属，不恢复支线建设。
