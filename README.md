# Task Agent

项目目标为 General-purpose Task Agent，使用 Python、LangGraph 与 DeepSeek，通过通用工具完成任务。首个完整 MVP 综合文档、数据和外部信息生成带图表与引用的研究分析报告。

当前已实现 Workspace 文件任务、CLI 连续对话与 PostgreSQL Checkpoint。Agent 能列举、读取、搜索文本文件，将报告保存到 `outputs/`，并按会话标识继续追问。真实数据库跨进程恢复和 DeepSeek 多轮效果待用户验收。Sandbox 代码执行和图表生成安排在 V0.2。旧服务排查 Demo 保存在 Git 标签 `demo-langgraph-baseline`，其后的 `057cb1c` 提交补充了注释。

项目目录为 `/home/charles/project/task-agent`，Python 包为 `task_agent`。安装后使用 `task-agent` 命令，也支持 `python -m task_agent`。

## 工程目录

```text
task-agent/
├── src/task_agent/       # Python 包，Agent、工具、会话与客户端接入
├── apps/tui/             # TypeScript 终端客户端，独立 package.json 与 bun.lock
│   ├── src/              # 界面、协议、子进程通信与演示
│   └── tests/            # 前端协议测试
├── tests/                # Python 单元测试与 PostgreSQL 集成测试
├── scripts/              # 运行后分析脚本
├── docs/                 # 计划、进度、工程规范与 TUI 使用说明
├── pyproject.toml        # Python 依赖、入口、打包与静态检查配置
├── requirements.lock     # Python 完整依赖版本
├── compose.yaml          # 本地 PostgreSQL 服务
└── AGENTS.md             # 仓库协作约定
```

Python 模块按当前职责组织在 `src/task_agent/` 中。阅读主流程可依次查看 `__main__.py`、`session.py`、`runner.py` 和 `graph.py`。TUI 通过 `bridge.py` 复用会话与执行逻辑，`tui.py` 负责启动前端，`paths.py` 集中定位源码目录中的资源。

本地文件包括 `.venv/`、`.tools/`、`apps/tui/node_modules/`、`runs/`、`.env` 和 `api_key`，均由 Git 忽略。任务资料与报告放在 `--workspace` 指定的目录中。项目根目录是安装、检查和 Compose 命令的统一入口。

采用 Python `src` 布局，首次安装或迁移旧 checkout 后执行 `python -m pip install -e '.[dev]'`。安装后可在其他目录使用 `task-agent` 和 `python -m task_agent`，Workspace 及执行记录的相对路径以启动目录为准。TUI 当前随源码 checkout 运行。

## 交付路线

- V0.1 通过 CLI 读取 CSV 与说明文件、保存有来源的报告，加入 PostgreSQL Checkpoint、多轮会话和跨进程恢复。
- V0.2 接入 RAG、MCP、Skills、Context 管理、Sandbox 代码执行与计算绘图、基础 FastAPI，完成综合研究 MVP。
- V0.3 完成异步服务、SSE、数据库、授权、部署及最小 Web，形成求职交付版本。

## 安装与模型配置

当前机器已创建 `.venv` 并安装依赖。在项目目录激活环境即可运行。

```bash
cd /home/charles/project/task-agent
source .venv/bin/activate
```

换电脑时按下列方式安装，再设置自己的 API 密钥。

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.lock
python -m pip install -e '.[dev]'
```

`run` 和 `chat` 中提交的问题调用真实 DeepSeek API，会产生 API 用量。默认使用 `deepseek-flash`、关闭 thinking，基础 URL 为 `https://api.deepseek.com`。密钥优先读取 `DEEPSEEK_API_KEY`，随后读取源码 checkout 根目录的 `api_key`。独立安装 Python 包时可通过 `DEEPSEEK_API_KEY` 配置密钥。同步与异步 HTTP 客户端及 Transport 均设置 `trust_env=False`，模型请求使用 IPv4 直连。Transport 的 `local_address="0.0.0.0"` 避免本机到 DeepSeek 的 IPv6 连接超时。2026-12-03 实测原连接阶段约 90 秒，配置后约 18 毫秒，首段文本约 0.34 秒到达。

## 准备任务目录（含存量 run 兼容用法）

为任务准备一个独立目录，将允许 Agent 读取的 CSV 和配套说明放入 `inputs/`。本机已准备人工练习数据，包含 12 条销售记录、3 个产品和字段说明。换电脑时需自行准备输入文件。

```bash
mkdir -p /tmp/agent-file-task/inputs /tmp/agent-file-task/outputs
task-agent run --workspace /tmp/agent-file-task '读取 inputs 中的 CSV 和说明，整理文件来源、字段含义和可确认的信息，将简短报告保存为 outputs/report.md。'
```

`--workspace` 指向已存在的任务根目录。工具可读取根目录内的文本文件，`inputs/` 是便于组织文件的约定。省略问题时使用默认文件检查与简短报告任务。

```bash
task-agent run --workspace /tmp/agent-file-task
task-agent run --help
```

写入范围限定为 `outputs/`，工具成功后返回 Workspace 相对路径。默认拒绝覆盖已有文件，需要覆盖时明确要求 Agent 使用 `overwrite=true`。单次运行的自动化验证与真实模型验收分别记录在 [进度](docs/PROGRESS.md)。

本轮验收时检查报告文件是否实际生成、引用的输入文件与内容是否相符，并尝试要求读取 Workspace 外的路径，观察错误工具消息与后续模型响应。指标计算和图表验收随 V0.2 的 Sandbox 代码执行接入开展。

## 连续对话与数据库

`chat` 使用 PostgreSQL 保存会话。Compose 项目标识固定为 `enterprise-agent`，关联已有容器 `enterprise-agent-postgres-1` 和数据卷 `enterprise-agent_agent_pgdata`。数据库 advisory lock 延用已有命名，以支持改名前后客户端互斥。项目 `compose.yaml` 提供 PostgreSQL 17，以命名 Volume 保存数据库文件，端口绑定在本机 `127.0.0.1:55432`。

本机已生成包含随机密码的 `.env`，文件权限为 0600，PostgreSQL 容器已通过健康检查。当前机器直接使用已有配置。换电脑时在项目根目录准备 `.env`，填写下列两项，将两处 `CHANGE_ME` 替换为同一个随机密码，使用十六进制字符可直接放入连接 URL。`.env` 已加入 Git 忽略规则。

```dotenv
AGENT_POSTGRES_PASSWORD=CHANGE_ME
AGENT_DATABASE_URL=postgresql://agent:CHANGE_ME@127.0.0.1:55432/agent
```

应用从环境变量读取数据库 URL。每个新终端先加载 `.env`，再启动数据库和会话。

```bash
cd /home/charles/project/task-agent
source .venv/bin/activate
set -a
source .env
set +a
docker compose up -d --wait postgres
task-agent chat --workspace /tmp/agent-file-task
```

首次连接自动执行 checkpoint 表初始化。一个同步 CLI 持有一个数据库连接，退出时释放。初始化过程使用 migration lock，单轮状态读取、执行和持久化使用会话 advisory lock，同一会话正在执行时另一进程会得到占用提示。

进入 CLI 后直接输入问题，模型回复后继续追问。默认自动生成会话 ID，首次提交问题时保存 checkpoint，直接退出的空会话不会出现在列表中。退出后重新启动，输入 `/sessions` 选择旧会话，或使用下面的命令接续当前 Workspace 最近的会话。

```bash
task-agent chat --workspace /tmp/agent-file-task --continue
```

`--continue` 在没有历史时会提示去掉该参数开始新对话。`--thread-id` 保留用于精确定位，两个参数互斥。恢复后显示最近 6 条消息范围内的用户、助手和工具文本摘要，并提示未完成执行。

`/sessions` 按最近活动时间展示当前 Workspace 的会话，每页 20 条。输入编号恢复，`n` 下一页、`p` 上一页，回车返回当前对话。标题截取首条用户问题的前 60 个字符，换行合并为空格。会话时间按终端所在机器的本地时区显示。选择失败时保留当前会话。

| 命令 | 行为 |
| --- | --- |
| `/new` | 生成新会话 ID，继续使用当前 Workspace |
| `/sessions` | 查看当前 Workspace 的历史会话并按编号恢复 |
| `/state` | 查看会话、Workspace、消息数量、待执行节点及最近 6 条消息摘要 |
| `/history` | 查看最近 5 个 checkpoint 的时间、ID 与消息数量 |
| `/retry` | 接续未完成的图执行，沿用已有输入 |
| `/help` | 显示命令说明 |
| `/exit` | 退出 CLI，随后可以使用相同 ID 重新进入 |

`/sessions`、`/state`、`/history`、`/new` 和帮助命令由应用处理。EOF 正常退出，Ctrl+C 返回 130。图执行失败后 CLI 退出，重启后用 `/sessions` 选择原会话，先查看 `/state`，轮次待接续时使用 `/retry` 或 `/new`。未完成的轮次会阻止追加新问题，避免破坏工具调用与结果的配对。`/retry` 可能再次执行尚未保存结果的工具，接续前核对执行记录和已有产物。

会话目录保存在 `agent_sessions` 表，首次启动新版时自动建表。列表从 checkpoint 发现会话，并按需补齐标题、创建时间和最近活动时间，兼容已有保存记录及目录未刷新前的进程中断。读取目录和预览使用数据库中的历史。目录同步依赖当前锁定的 PostgresSaver 表结构，升级依赖时需运行 PostgreSQL 集成回归。分页期间其他进程产生新活动时，列表顺序可能变化。

会话保存 canonical Workspace 路径。恢复到其他目录或读取缺少绑定字段的旧状态时会拒绝执行，需要使用原目录或新会话 ID。首次输入尚未合并进 State 时，通过 checkpoint 元数据核对 Workspace，再按 `/retry` 接续。当前完整历史作为模型上下文，历史裁剪和压缩随后续 Context 管理推进。

单次任务仍使用 `run`，其状态保存在本次执行内。连续对话的数据库配置与服务由 `chat` 使用。

### 历史纯文本连续对话验证

1. 使用默认 `chat` 进入，要求读取字段说明，再追问一个依赖上轮信息的问题。
2. 使用 `/state`、`/history` 核对消息追加和 checkpoint，检查系统初始化消息仅注入一次。
3. `/exit` 后重新启动，使用 `/sessions` 按编号恢复并继续追问，再退出后用 `--continue` 接续，核对历史来自 PostgreSQL。
4. `/new` 后检查新状态，确认其消息独立，再用 `/sessions` 回到旧会话。打开空会话直接退出后，检查列表没有增加空记录。
5. 使用另一 Workspace 和原 ID 启动，确认绑定检查生效。

真实模型回复、文件产物与数据库恢复结果由用户运行后记录到 PROGRESS.md。

## 交互式终端界面

`task-agent` 使用 OpenTUI 与 Solid 提供滚动对话、流式文本、工具详情、会话选择和产物预览。Python Agent 通过本地 JSONL 子进程协议执行任务。安装、协议、取消语义与验收步骤见 [终端客户端说明](docs/TUI.md)。

```bash
.tools/bun/bin/bun install --cwd apps/tui --frozen-lockfile
task-agent --demo
task-agent --continue
```

省略子命令默认启动 TUI，`task-agent tui` 也可显式启动。TUI 是唯一用户交互入口；`run` 与 `chat` 仅保留存量兼容，不再扩展功能，也不作为新功能验收路径。上述纯文本命令记录仅供历史维护。

TUI 默认 Workspace 为 `/tmp/agent-file-task`，可直接运行 `task-agent`。临时切换目录使用 `task-agent --workspace /你的任务目录`。

真实模式需要先加载上面的 PostgreSQL 环境配置。演示模式使用内置内容，可以独立检查界面。模型调用和工具执行沿用现有项目。取消会等待当前同步操作与图清理完成，实际状态由后端返回。

写文件前自动打开整批工具审批面板，完整显示调用及参数。核对后按 A 批准或 R 拒绝，PgUp/PgDn 滚动查看；Esc 只关闭面板，可用 `/approval` 重开，或在 TUI 输入 `/approve`、`/reject`。等待审批时没有文件写入，也不标记本轮成功或失败。退出后以同一 Workspace 和 `--continue`（或相同 `--thread-id`）重开仍可决定；不能用 `/retry` 或下一条消息代替决定。只读工具无需审批。整批批准不是文件事务，不承诺崩溃重试恰好执行一次。完整工程证据见 [TUI 审批交付](docs/deliveries/tui-approval.md)。

## 四个文件工具

| 工具 | 功能与返回限制 |
| --- | --- |
| `list_files` | 列举一个目录的直接子项，最多返回 100 项，结果包含截断状态 |
| `read_file` | 按字符偏移读取 UTF-8 文本，每次默认 8,000 字符，最高 16,000，单文件上限 1 MiB，通过 next_offset 与 eof 继续翻页 |
| `search_files` | 大小写敏感的字面量搜索，匹配文件名与文本内容，每次最多 20 项，返回行号、截断及跳过数量 |
| `write_file` | 将不超过 1 MiB 的 UTF-8 文本写入 `outputs/`，默认拒绝覆盖，显式参数可允许覆盖 |

文本读写支持 `.txt`、`.md`、`.csv`、`.tsv`、`.json`、`.log`、`.yaml` 和 `.yml`，文件名搜索覆盖普通文件。路径经实际解析后校验，根目录外的目标及指向根目录外的符号链接会返回错误。特殊文件拒绝访问。目录列举最多扫描 1,000 个条目。搜索最多扫描 1,000 个条目、200 个普通文件、100 个目录和 4 MiB 文本，跳过目录符号链接与无法读取的目标。检查 `truncated`、`skipped` 和 `scanned_files` 可以判断搜索范围，文件名命中的 `line` 为 `null`，正文命中行号从 1 开始。具体参数可在 `tools.py` 的 Pydantic 模型中查看。

当前边界适用于个人受控、目录结构稳定的本地 Workspace。宿主进程恶意并发替换符号链接的隔离能力尚未验证。任务目录中的文件内容会随工具结果进入模型请求，应使用允许交给模型处理的资料。

## 主流程与执行记录

```mermaid
flowchart LR
    TUI[TUI 指定 Workspace] --> Bridge[bridge / session / runner]
    Bridge --> model[模型节点]
    model -->|tool_calls| gate[approval_gate]
    gate -->|只读或整批批准| tools[ToolNode]
    gate -->|拒绝及匹配 ToolMessages| model
    tools --> workspace[Workspace 文件访问]
    workspace --> tools
    tools --> model
    model -->|最终回答| END
```

`__main__.py` 解析任务与 Workspace，`session.py` 管理连续输入和会话状态，`persistence.py` 管理数据库连接、Saver 与锁。`tools.py` 将工具绑定到目录，`workspace.py` 校验路径并执行文件操作，`graph.py` 编排模型和工具，`runner.py` 展示进度并保存执行记录。模型通信由 ChatDeepSeek 提供。

参数错误与文件 I/O 错误通过 `ToolMessage` 返回模型。超出处理范围的程序错误向 runner 和 CLI 传播。达到图执行上限时退出码为 2，Ctrl+C 为 130，其他失败为 1。

每轮图执行打印 JSONL 记录路径，默认保存在启动命令的当前工作目录下的 `runs/`，可通过 `--trace-dir` 指定位置。记录包括 `start`、节点进入 `node.enter`、节点结果 `node`、待审批 `approval` 与 `end`；暂停的结束状态为 `waiting_approval`，恢复另起执行记录，保留起始完整历史、工具调用、工具结果、Token 用量和结束状态。持续对话还记录 thread_id、起始 checkpoint、Workspace 与是否接续未完成执行，便于关联多轮日志。

终端订阅 messages、updates 与 custom 流事件；工具提出和实际开始分别显示。模型文本片段立即打印并刷新，完整工具调用和结果按节点完成输出。已流式显示的文本在节点结束时去重，JSONL 保存完整节点消息。流式文本可能在最终响应校验前显示，截断或中途失败以结束状态判定。State 继承 MessagesState，使用 `add_messages` 合并消息，并保存 Workspace 绑定。`chat` 首轮提交初始化消息，后续仅追加新 HumanMessage，持久化执行采用 `durability="sync"`。`--recursion-limit` 默认 16，限制每轮图的 superstep 数量。

## 运行后分析日志

激活项目虚拟环境后，将下例路径替换为本次实际生成的 JSONL 文件，使用独立脚本转换。

```bash
python scripts/trace_to_markdown.py runs/运行记录.jsonl
python scripts/trace_to_markdown.py runs/运行记录.jsonl -o runs/report.md
```

默认在源文件旁生成同名 `.md`，可以用 VS Code 预览。阅读版展示系统提示、用户问题、模型回复、工具参数和结果、Token 用量与结束状态。记录缺少结束事件时会显示提示，格式错误会指出行号。

## 工程检查与计划

2026-12-04 TUI 审批完整回归为 Python 147 项通过（包含 5 项 PostgreSQL 集成测试，0 项跳过），前端 14 项测试、52 个断言通过；Ruff、格式、mypy、TypeScript 检查通过。真实 TUI 三路径使用受控模型和真实 PostgreSQL，未调用真实 ChatDeepSeek，证据见交付说明。常规自动化测试由助手直接执行，真实模型体验、产物核对与学习验收由用户参与。

Workspace 基线已有 40 项自动化测试通过记录。连续对话初版 9 项受控测试有通过记录。当前累计 20 项会话测试与 4 项 PostgreSQL 集成测试，覆盖列表、选择恢复、最近会话接续、旧数据补齐及目录刷新。用户已反馈改名前的测试套件运行成功，具体条数和跳过项待输出补充。改名后用户按启用 PostgreSQL 集成测试的完整命令运行，并反馈通过。随后助手按用户授权实测流式输出，并完成包含 4 项 PostgreSQL 集成测试的完整 68 项回归。Ruff、格式、mypy 静态检查通过，真实 DeepSeek 文件任务与多轮效果待用户验收。

```bash
python -m unittest discover -s tests -v
python -m ruff check .
python -m ruff format --check .
python -m mypy
.tools/bun/bin/bun run --cwd apps/tui check
```

显式启用 PostgreSQL 集成测试，验证独立 Python 进程之间的状态接续及会话锁。测试使用独立会话 ID，读取当前配置的数据库。

```bash
AGENT_TEST_DATABASE_URL="$AGENT_DATABASE_URL" python -m unittest tests.test_postgres_sessions -v
```

后续路径见 [计划](docs/PLAN.md)，完成情况和待验证项见 [进度](docs/PROGRESS.md)，开发约定见 [工程规范](docs/CODING_STANDARDS.md)。

## 本地项目看板

运行 `task-agent-dashboard`（或 `python -m task_agent.dashboard`），打开 http://127.0.0.1:8765 查看目标、任务、每日记录、对话分工和来源文档。看板独立于默认 TUI，无需模型或数据库连接。记录位于 `project/records.json`，维护和边界见 [看板说明](docs/DASHBOARD.md)。

### 协作成果与阶段同步

执行批次页新增成果版本与同步记录。`python -m task_agent.handoffs --state runs/coordination/handoffs.json status`读取本地账本；完整输入格式、两个Skill和当前通信限制见[协作交付](docs/deliveries/local-collaboration-workflows.md)。队列CLI submit只自动记录阶段事件，实际Skill处理需要助手运行；不新增轮询。
