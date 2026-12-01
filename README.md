# Enterprise Agent

基于 LangGraph 与 DeepSeek 的企业数据助手。当前场景是服务异常排查，从两个时间窗口的请求量和错误率比较开始。

## 开始运行

当前机器已经创建 `.venv` 并安装依赖。在项目目录执行以下命令。

```bash
cd /home/charles/project/enterprise-agent
source .venv/bin/activate
python -m unittest discover -v
python -m enterprise_agent baseline
python -m enterprise_agent run
```

`run` 会调用真实 DeepSeek API，产生 API 用量。默认使用 `deepseek-flash`、关闭 thinking，基础 URL 为 `https://api.deepseek.com`。密钥优先读取 `DEEPSEEK_API_KEY`，随后读取项目根目录 `api_key`。

默认数据来自包内 `fixtures/window_case.json`，参考时间取案例中的固定时间。换电脑时可按下列方式安装，随后设置自己的密钥。

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.lock
python -m pip install -e '.[dev]'
```

## 第一轮观察

默认只开放 `summarize_services`。模型自行选择查询窗口并调用工具。核对 checkout 从 4 次请求、25% 错误率变为 2 次请求、50%，inventory 两个窗口无请求。

每次运行会打印执行记录路径。`runs/*.jsonl` 的每一行是一条完整记录，按 `start → node → end` 排列。节点中的消息保留 `tool_calls`、`tool_call_id`、`usage_metadata` 和 `response_metadata`，可以对照观察模型请求工具、工具反馈和最终回答。起始 system 消息也会保存。

终端当前按节点完成输出进度。图通过 `add_messages` 累积消息，同一次运行的后续模型调用接收全部历史。`--recursion-limit` 默认 16，限制图的 superstep 数量，模型节点和工具节点分别推进图执行。

## 完整排查与数据模式

```bash
python -m enterprise_agent run --all-tools '最近半小时哪个服务错误率升高？异常集中在哪段时间？给我可核对的事件。'
python -m enterprise_agent --fixture enterprise_agent/fixtures/no_baseline.json run
python -m enterprise_agent --api http://localhost:8000 --as-of 2026-11-25T10:00:00+08:00 run --all-tools
```

全局参数 `--fixture`、`--api` 和 `--as-of` 放在子命令之前。API 模式要求显式参考时间。该适配器访问平台的 `/api/v1/services`、`/api/v1/trends` 与 `/api/v1/events`，平台联调待完成。

## 主流程

```mermaid
flowchart LR
    START --> agent[模型节点]
    agent -->|tool_calls| tools[ToolNode]
    tools --> agent
    agent -->|最终回答| END
```

`graph.py` 定义图，`tools.py` 声明工具，`data.py` 提供数据查询，`runner.py` 保存执行记录。模型通信由 ChatDeepSeek 提供。

参数错误和查询 I/O 错误通过 ToolMessage 返回给模型。达到图步数上限会结束运行。Ctrl+C 会记录中断并退出。当前版本还需要通过用户运行的测试和真实调用确认行为。

## 工程检查与计划

```bash
python -m ruff check .
python -m ruff format --check .
python -m mypy
```

后续路径见 [计划](docs/PLAN.md)，完成情况和待验证项见 [进度](docs/PROGRESS.md)，开发约定见 [工程规范](docs/CODING_STANDARDS.md)。
