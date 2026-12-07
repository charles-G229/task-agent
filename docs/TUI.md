# 终端客户端

本轮实现采用 TypeScript、Solid 与 OpenTUI，Python 负责 Agent 执行。交互客户端以 `task-agent` 启动，使用当前虚拟环境中的 Python 创建协议子进程。

## 环境与启动

前端锁定 Bun 1.4.5、OpenTUI 0.9.13、Solid 1.9.20 和 TypeScript 5.9.3。`apps/tui/bun.lock` 记录完整解析版本。当前机器的 Bun 位于项目 `.tools/bun/bin/bun`，launcher 会先查询 PATH，再使用这个本地路径。

在项目根目录安装前端依赖。

```bash
.tools/bun/bin/bun install --cwd apps/tui --frozen-lockfile
```

其他机器先按照 [Bun 官方安装说明](https://bun.sh/docs/installation) 安装对应版本，再在 `apps/tui` 目录执行 `bun install --frozen-lockfile`。

界面演示包含内置的消息与工具事件，可以检查终端渲染和输入。

```bash
source .venv/bin/activate
task-agent --demo
```

连接真实 Agent 时沿用 PostgreSQL 与模型配置。

```bash
source .venv/bin/activate
set -a
source .env
set +a
task-agent
```

接续当前 Workspace 的最近会话。

```bash
task-agent --continue
```

省略子命令默认启动 TUI，`task-agent tui` 也可显式启动。TUI 是唯一用户交互入口。`run` 与 `chat` 只保留存量兼容，不再扩展或用于新功能验收。

TUI 默认 Workspace 为 `/tmp/agent-file-task`，可直接运行 `task-agent`。临时切换目录使用 `task-agent --workspace /你的任务目录`。

`--thread-id` 可指定会话，与 `--continue` 互斥。`--trace-dir` 指定执行记录目录，`--recursion-limit` 控制图步数。启动时将 Workspace 和记录目录转换为绝对路径，Bun 的工作目录位于 `apps/tui/`，Python 配置与包由 launcher 传入的解释器决定。

## 日常操作

| 操作 | 快捷方式 |
| --- | --- |
| 发送消息 | Enter |
| 插入换行 | Ctrl+J，支持扩展键盘协议时也可用 Shift+Enter 或 Alt+Enter |
| 输入历史 | Alt+↑ / Alt+↓，范围为本次启动期间 |
| 命令补全 | 输入 `/` 后按 Tab |
| 历史会话 | Ctrl+P 或 `/sessions`，↑↓ 选择，Enter 恢复，PgUp/PgDn 翻页 |
| 新建会话 | Ctrl+N 或 `/new` |
| 展开工具详情 | 点击工具行，Ctrl+T 或 `/tools` 切换全部 |
| 产物预览 | `/files`，选择后按 Enter |
| 执行详情 | Ctrl+L 或 `/details` |
| 查看待审批操作 | 自动弹出；F2 / 点击待确认提示 / `/approval` 重开，PgUp/PgDn 滚动 |
| 整批批准 / 拒绝 | 面板方向键选择 + Enter 或鼠标；A / R 与 `/approve` / `/reject` 保留备用 |
| 接续非审批类未完成执行 | `/retry` |
| 取消当前执行 | Esc、Ctrl+C 或 `/cancel` |
| 退出 | Ctrl+Q 或 `/exit`，等待后台清理 |
| 查看帮助 | `/help` |

对话区支持鼠标滚轮与 PgUp/PgDn，Ctrl+End 返回底部。面板打开时 Esc 关闭面板。选择文本后 Ctrl+C 请求复制，文件预览中 Ctrl+Y 请求复制路径，具体剪贴板行为取决于终端对 OSC52 的支持。

恢复后展示最近 20 条可见消息，并标注显示截断，完整历史保存在 PostgreSQL。会话筛选作用于当前页的 20 个会话。文件预览显示前 16,000 字符，执行详情读取前 256,000 字符，超出部分提示打开对应文件。完整模型和工具记录保持在 JSONL 中。

## 工具审批

当前应用策略对包含 `write_file` 的整个调用批次暂停，只读批次直接执行。“需要确认”面板先展示写入路径、覆盖选项与明确标注的内容预览，不推断文件是否已存在。默认选中“查看完整详情”，Enter 打开未截断的完整参数及调用标识。方向键（或 Tab）切换操作，Enter 或鼠标直接允许/拒绝全部调用，无需退出输入命令。等待时没有工具开始事件或业务写入，状态为“等待审批”。详情内 Esc 返回摘要，再按 Esc 收起面板，不等于拒绝；主界面保持“操作尚未执行”提示，F2 或点击可重开。提交时禁重复操作，失败保留当前审批供重试；接受决定后自动回对话并显示批准/拒绝及继续执行状态。

批准只适用于当前 thread、interrupt 和绑定了调用 id/name/args 的批次；后端使用 `Command(resume=决定)` 恢复原图。拒绝绕过 tools，为每项调用生成匹配的错误 ToolMessage，模型继续总结并结束。非法值、过期批次、另一会话的决定不执行工具。重复点击被界面锁定，后端还会检查当前持久状态；失败后保留待审批内容供重新核对。

整批批准不是事务：ToolNode 可并行执行，部分失败不会回滚已写文件。正常暂停/恢复每项只执行一次；写入后保存 checkpoint 前崩溃仍可能重放，未承诺任意故障恰好一次。为保证完整可审阅，规范 JSON 超过 256,000 字节的批次会明确拒绝，不能靠截断参数来批准。

## 目录与调用关系

| 位置 | 职责 |
| --- | --- |
| `src/task_agent/tui.py` | 定位前端与 Bun，传递当前 Python 解释器，替换启动进程 |
| `apps/tui/src/` | 布局、输入、Markdown、会话与执行详情，以及协议客户端 |
| `src/task_agent/bridge.py` | 命令校验、响应与事件、会话操作、运行控制和清理 |
| `src/task_agent/session.py` | 会话目录绑定、未完成执行检查与逐轮输入 |
| `src/task_agent/runner.py` | 图运行、完整执行记录和可订阅事件 |
| `src/task_agent/persistence.py` | PostgreSQL Checkpoint、会话目录与 advisory lock |

```mermaid
flowchart LR
    TUI[OpenTUI / Solid] <-->|stdio JSONL| Bridge[Python bridge]
    Bridge --> Session[ChatSession]
    Session --> Runner[runner]
    Runner --> Graph[LangGraph]
    Graph --> Model[ChatDeepSeek]
    Graph --> Tools[Workspace 工具]
    Graph --> Checkpoint[PostgreSQL]
    Runner --> Log[执行 JSONL]
```

前端 stdout 与终端显示由 OpenTUI 管理。Python stdout 只承载协议对象，每行一个 JSON。运行错误以稳定的类型与提示返回，完整消息和工具数据继续保存在执行记录中。

## 协议约定

协议版本为 1。请求携带 `request_id`、`method` 和对象型 `params`。响应携带相同请求标识、`ok` 及 `result` 或 `error`。事件使用 `type=event` 与 `event` 名称，并按需要携带 `request_id`、`thread_id`、`run_id`。

| 方法 | 用途 |
| --- | --- |
| `initialize` | 绑定 Workspace、配置后端并选择初始会话 |
| `sessions.list` | 分页查询当前 Workspace 的历史 |
| `session.new` / `session.resume` / `session.state` | 创建、恢复与读取会话 |
| `turn.start` / `turn.retry` | 提交新问题或接续待完成执行 |
| `approval.respond` | 同 thread 的整批批准/拒绝，携带 interrupt_id、batch_id 和布尔 approved |
| `turn.cancel` | 请求取消指定运行 |
| `file.read` | 通过 Workspace 读取文本产物 |
| `trace.read` | 有界读取配置目录中的执行记录 |
| `shutdown` | 等待当前执行清理并退出 |

会话状态包含 `approval`（无待审批时为 null）。`session.resume` 仅选择历史会话，不是 `Command(resume)`；审批恢复由 `approval.respond` 触发。`turn.interrupted` 和 `turn.finished(status=waiting_approval)` 携带当前审批，不能当作成功或失败。模型调用使用 `tool.proposed`，只有真正进入工具执行才发 `tool.started`。

执行事件覆盖开始、文本片段、完整消息、工具开始和完成、产物、阶段以及最终状态。文本片段用于即时显示，完整消息用于完成后的渲染与去重。工具开始表示执行器已准备进入工具节点，完成事件提供返回状态。当前模型一次发出多个工具调用时，ToolNode 可以并行执行。

## 取消、退出和恢复

当前 Agent 使用同步模型与工具接口。取消请求设置协作取消状态，界面显示正在取消。执行器在可检查的边界结束图流，等待在途操作与资源清理，释放会话锁后发送最终取消事件。因此取消延迟可能包含当前网络请求的超时及重试时间。

正常退出请求后端 shutdown 并等待结束。前端通信断开时后端同样执行清理。已经持久化的消息和图状态留在原 Thread，之后恢复会话时依据 pending 和 approval 状态接续。待审批会话自动重开面板，通过批准/拒绝继续，`/retry` 和普通新消息都会被拦截。缺少审批标记的旧 pending checkpoint（例如升级前停在 tools）拒绝直接恢复，并提示新建会话重新提出任务，避免绕过 gate。

工具外部副作用和 checkpoint 保存之间存在中断窗口。接续可能再次调用尚未保存结果的工具，恢复提示需结合已有文件和日志核对。后续取消延迟与副作用恢复专项沿原学习计划推进。

## 验证

2026-12-04 当前审批交付：Python 147 项通过，含 5 项真实 PostgreSQL 集成测试，零跳过；前端 14 项、52 个断言通过，包含 accepted 响应晚于同批结束事件的竞态回归。静态检查通过。实际 TUI 经生产 bridge/session/runner/graph，在真实 PostgreSQL 上验证批准、拒绝和暂停退出重开三个路径。模型仅由测试夹具替换为确定性消息，未调用真实 ChatDeepSeek，也未使用 demo transport。原始 PTY 录制、协议、日志和实际文件见 [交付证据](deliveries/tui-approval.md)。以下 2026-12-03 条目为历史基线。

2026-12-03 自动化验证已完成，Python 完整套件 93 项通过，包含 4 项 PostgreSQL 集成测试，TypeScript 协议测试 5 项通过。历史截断用例修正了模拟回复 ID 复用问题，并补充逐轮成功与历史完整性断言。

2026-12-03 真实 TUI 验收通过正常入口完成文件报告、同会话纠错、跨进程恢复、新会话隔离、历史选择、产物和日志预览，以及不存在文件的工具错误反馈。独立验收目录为 `/tmp/task-agent-tui-e2e-20261203/`，6 份运行记录中 5 次完成、1 次取消，详细结果见 PROGRESS.md。报告首版对未知金额作出过度推断，已经通过用户式追问修正，该案例继续用于效果评测。

真实取消在发出请求后等待在途模型调用结束，约 9 秒后确认完成。该次模型结果已作为 pending write 保存，get_state() 合并后为完成状态，/retry 因没有待执行节点而拒绝。取消后的实际恢复方式应依据持久化状态判断，真实未完成节点接续另行验收。

静态检查沿用 Python 的 Ruff 与 mypy，前端运行 TypeScript 检查。

```bash
.venv/bin/ruff check .
.venv/bin/ruff format --check .
.venv/bin/mypy
.tools/bun/bin/bun run --cwd apps/tui check
```

新增 18 项 Python bridge、5 项 launcher 和 5 项 TypeScript 协议回归。自动化回归由助手直接执行，用户参与真实模型体验与使用验收，结果记录在 PROGRESS.md。验收同时覆盖中文输入与粘贴、多行、长回答滚动、Markdown 表格、工具展开、产物预览、历史选择、退出恢复、取消与失败接续。

```bash
python -m unittest tests.test_bridge tests.test_tui_launcher tests.test_paths -v
.tools/bun/bin/bun test --cwd apps/tui tests
AGENT_TEST_DATABASE_URL="$AGENT_DATABASE_URL" python -m unittest discover -s tests -v
```

受控原型已在 100×36 和 64×25 尺寸检查中文粘贴、换行、演示流、工具详情、会话列表与文件预览。实际 PTY 已通过正常 launcher 启动演示界面并以 Ctrl+Q 退出。上述检查结果覆盖渲染和启动，真实模型参与的 TUI 端到端体验验收继续由用户执行。

终端对 Shift+Enter 等组合键的报告方式不同，输入快捷键以界面帮助和实际终端结果为准。TUI 当前通过仓库源码启动，分发为独立安装包属于后续发布工作。

技术依据见 [OpenTUI Solid 官方说明](https://github.com/anomalyco/opentui/tree/main/packages/solid) 与 [OpenTUI Core 官方说明](https://github.com/anomalyco/opentui/tree/main/packages/core)。
