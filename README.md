# Enterprise Agent

项目目标为 General-purpose Task Agent，使用 Python、LangGraph 与 DeepSeek，通过通用工具完成任务。首个完整 MVP 综合文档、数据和外部信息生成带图表与引用的研究分析报告。

2026-12-02 已锁定新规划。当前代码仍为服务异常排查技术 Demo，V0.1 的 Workspace、通用文件工具、可信脚本和基础会话待实现。下列命令说明当前可运行代码，新版本范围、迁移安排及验收见 [计划](docs/PLAN.md) 和 [进度](docs/PROGRESS.md)。

## 交付路线

- V0.1 通过 CLI 分析真实 CSV 与说明文件，保存报告和至少一张图表，加入 InMemorySaver 基础会话。
- V0.2 接入 RAG、MCP、Skills、SQLite、Context 管理、隔离执行和基础 FastAPI，完成综合研究 MVP。
- V0.3 完成异步服务、SSE、数据库、授权、部署及最小 Web，形成求职交付版本。

## 运行当前技术 Demo

当前机器已经创建 `.venv` 并安装依赖。在项目目录执行以下命令。

```bash
cd /home/charles/project/enterprise-agent
source .venv/bin/activate
python -m unittest discover -v
python -m enterprise_agent baseline
python -m enterprise_agent run
```

`run` 会调用真实 DeepSeek API，产生 API 用量。默认使用 `deepseek-flash`、关闭 thinking，基础 URL 为 `https://api.deepseek.com`。密钥优先读取 `DEEPSEEK_API_KEY`，随后读取项目根目录 `api_key`。

项目内 DeepSeek 请求固定直连，同步与异步 HTTP 客户端均设置 `trust_env=False`。数据平台查询通过 `ProxyHandler({})` 使用直连。该配置随代码持久化，在新终端中直接使用普通启动命令即可。

默认数据来自包内 `fixtures/window_case.json`，参考时间取案例中的固定时间。换电脑时可按下列方式安装，随后设置自己的密钥。

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.lock
python -m pip install -e '.[dev]'
```

## 当前 Demo 的验证结果

默认只开放 `summarize_services`。模型自行选择查询窗口并调用工具。核对 checkout 从 4 次请求、25% 错误率变为 2 次请求、50%，inventory 两个窗口无请求。

程序会在系统提示中给出最近半小时与前半小时的精确窗口。正常运行入口将参考时间绑定到工具，超过该时间的查询会返回参数错误。三个工具的结果均携带 window，包含原始毫秒值和 UTC+08:00 时间，统计数据与查询范围一并返回。

每次运行会打印执行记录路径。`runs/*.jsonl` 的每一行是一条完整记录，按 `start → node → end` 排列。节点中的消息保留 `tool_calls`、`tool_call_id`、`usage_metadata` 和 `response_metadata`，可以对照观察模型请求工具、工具反馈和最终回答。起始 system 消息也会保存。

终端当前按节点完成输出进度。图通过 `add_messages` 累积消息，同一次运行的后续模型调用接收全部历史。`--recursion-limit` 默认 16，限制图的 superstep 数量，模型节点和工具节点分别推进图执行。

## 运行后分析日志

激活项目虚拟环境后，使用独立脚本转换指定的历史记录。

```bash
python scripts/trace_to_markdown.py runs/20261201T123514Z-8fd1888f.jsonl
```

默认在源文件旁生成同名 `.md` 文件，用 VS Code 预览即可。也可显式指定输出路径。

```bash
python scripts/trace_to_markdown.py runs/20261201T123514Z-8fd1888f.jsonl -o runs/report.md
```

脚本使用项目环境中已有的消息解析依赖。输入路径必填，每次转换明确选定一份记录。阅读版展示系统提示、用户问题、模型回复、工具参数和结果、Token 用量与结束状态，时间参数附带 UTC+08:00 对照。记录缺少结束事件时会显示提示，格式错误会指出行号。

## 当前 Demo 的工具与数据模式

```bash
python -m enterprise_agent run --all-tools '最近半小时哪个服务错误率升高？异常集中在哪段时间？给我可核对的事件。'
python -m enterprise_agent --fixture enterprise_agent/fixtures/no_baseline.json run
python -m enterprise_agent --api http://localhost:8000 --as-of 2026-11-25T10:00:00+08:00 run --all-tools
```

全局参数 `--fixture`、`--api` 和 `--as-of` 放在子命令之前。API 模式要求显式参考时间。该适配器访问平台的 `/api/v1/services`、`/api/v1/trends` 与 `/api/v1/events`，平台适配属于旧业务，后续迁移范围见计划。

## 主流程

```mermaid
flowchart LR
    START --> model[模型节点]
    model -->|tool_calls| tools[ToolNode]
    tools --> model
    model -->|最终回答| END
```

`graph.py` 定义图，`tools.py` 声明工具，`data.py` 提供数据查询，`runner.py` 保存执行记录。模型通信由 ChatDeepSeek 提供。

参数错误和查询 I/O 错误通过 ToolMessage 返回给模型。达到图步数上限会结束运行。Ctrl+C 会记录中断并退出。当前版本的 31 个自动化测试已通过，包含从 CLI 到 Graph、runner 的异常链路回归。用户已确认时间窗口修复后的默认问题运行结果正常，这些记录作为旧 Demo 学习成果，后续验收围绕新文件任务开展。

## 工程检查与计划

```bash
python -m ruff check .
python -m ruff format --check .
python -m mypy
```

后续路径见 [计划](docs/PLAN.md)，完成情况和待验证项见 [进度](docs/PROGRESS.md)，开发约定见 [工程规范](docs/CODING_STANDARDS.md)。
