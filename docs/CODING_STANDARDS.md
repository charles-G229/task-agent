# 工程约定

<a id="tui-only-entry"></a>
## TUI 唯一用户交互入口

2026-12-04 用户明确决定：现有 TUI 是 Task Agent 唯一用户交互入口。后续功能开发、交互体验与端到端验收必须落在 `TUI → bridge/session/runner → Graph` 的实际链路中，不新增或扩展独立 CLI 交互流程，独立 CLI 实验不算产品交付。

启动 TUI 的终端命令、内部 Python API、自动化测试和开发脚本属于技术基础设施，不构成另一套用户入口。已有 `run/chat` 本轮保留，不再作为后续功能和用户验收路径；清理另行定范围。旧文档的 CLI 演进描述以本条最新决定为准；未来 Web 等入口仅保留路线候选，不能据此绕过当前约束。

当前 Interrupt / Resume 必须在 TUI 展示具体待审批操作和参数，提供批准/拒绝，通过同一 thread 的 `Command(resume)` 接续。等待审批单独呈现，不得记为完成或失败；拒绝不执行工具，并提供匹配调用的 ToolMessage；正常恢复无重复写入；PostgreSQL 暂停后退出重开同一会话仍可处理审批。实际 TUI 端到端记录与自动化共同作为工程验收证据，用户体验和学习确认另记。

## 目录与依赖组织

- Python 源码放在 `src/task_agent/`，由根目录 `pyproject.toml` 声明包发现与命令入口。开发环境使用 editable 安装，导入路径为 `task_agent`。
- 终端客户端放在 `apps/tui/`，包含自己的 `src/`、`tests/`、`package.json` 和 `bun.lock`。Python 后端通过版本化 JSONL 与它通信。
- Python 测试放在根目录 `tests/`，运行后分析脚本放在 `scripts/`。计划与进度继续以 `docs/PLAN.md` 和 `docs/PROGRESS.md` 为准。
- 仓库根目录保存项目说明、依赖与质量配置、Compose 和协作约定。Python 模块按当前职责保留直接可定位的文件，新增子包时依据实际功能边界组织。
- 源码 checkout 的根路径由 `paths.py` 定位，配置与 launcher 共用。TUI 子进程默认解释器相对客户端源码定位到根目录 `.venv`，launcher 传入的解释器优先。
- `--workspace` 与 `--trace-dir` 相对调用者的工作目录解析。密钥优先使用环境变量，源码运行可读取 checkout 根目录 `api_key`，数据库配置通过环境变量传入。
- 本地依赖、凭据、缓存与执行记录由 `.gitignore` 管理。调整目录后同步维护包发现、静态检查、启动路径、测试替换目标和文档命令。

## 入口与初始化可读性

- 多个入口共用的模型、持久化、图与会话组装保留单一来源，不在入口中各写一套。入口只负责参数/协议适配、显式选项及交互循环。
- 资源生命周期通过 `with` 或 `ExitStack.enter_context()` 明确表达；初始化失败回滚资源，成功后由实际使用方持有至关闭。不要为了复用增加无实际职责的配置类或层级。
- 差异选项在调用处显式传入；同一选项影响图与会话时，由公共初始化一次传递，避免行为漂移。结构调整同步模块说明和测试替换位置，让读者可以直接追踪调用链。

## 类型与数据边界

- Python 语法目标为 3.11 及以上，函数参数与返回值完整标注。
- 工具结果与业务数据结构放在 `contracts.py`，模型消息与图状态沿用 LangChain、LangGraph 类型。
- 工具参数由 Pydantic 严格校验，拒绝额外字段和隐式数值转换。跨字段约束在文件操作或执行前检查。
- `cast` 只向类型检查器说明结构。外部文件、工具参数和执行结果在实际边界完成必要的运行时校验。

## 当前代码模块职责

以下 Python 模块均位于 `src/task_agent/`。

- `__main__.py` 负责 run/chat 参数、Workspace 初始化与进程退出码。
- `session_factory.py` 通过 `open_chat_session()` 统一模型、数据库、会话选择、图和 ChatSession 初始化，明确连接的上下文生命周期。
- `session.py` 负责交互命令、逐轮输入、会话检查、Workspace 绑定和状态查询。
- `persistence.py` 管理 PostgreSQL 连接、PostgresSaver 初始化、会话目录查询与 advisory lock。
- `config.py` 管理模型配置与密钥读取，`paths.py` 定位源码 checkout。
- `graph.py` 组装任务消息，定义消息状态、节点和边。
- `tools.py` 定义对模型开放的工具及参数模型，将调用交给绑定的 Workspace。
- `workspace.py` 集中处理路径解析、读写范围、文件类型及数量和大小限制。
- `contracts.py` 定义工具返回结构。
- `runner.py` 保存执行记录并展示节点进度，支持界面订阅结构化执行事件。
- `bridge.py` 管理 TUI 的 JSONL 协议、执行状态与会话操作，stdout 专用于协议。
- `tui.py` 使用当前 Python 环境启动终端前端。
- `apps/tui/` 保存 TypeScript、OpenTUI 与 Solid 客户端及锁定依赖。
- `scripts/trace_to_markdown.py` 将指定运行记录转换为 Markdown，供运行后分析。

旧排查业务的 data、baseline 与 fixtures 已保存在 Demo Git 基线中。连续对话与 PostgreSQL 持久化已接入，自动化及真实 TUI 的跨进程恢复已验收，详细范围与剩余项目见 PROGRESS.md。后续 Sandbox 执行能力按 PLAN.md 推进。

## 会话与持久化

- AgentState 继承 MessagesState，messages 使用 add_messages 合并，workspace_root 保存首次输入的 canonical Workspace 路径；approval_required 保存审批启用标记，authorized_batch 绑定当前已批准批次，工具返回后清空。
- 首轮写入初始化消息和目录绑定，完成轮次后的新输入仅追加 HumanMessage。恢复前核对保存的目录绑定，首次输入尚未合并进 State 时通过 checkpoint 元数据检查。拒绝目录不匹配与缺少绑定的旧状态。
- 通过 graph.get_state() 的 next、消息与 tasks.interrupts 区分完成、未完成和等待审批。等待审批只接受TUI明确批准/拒绝，经 approval.respond、会话锁和当前interrupt/批次绑定校验后使用同thread Command(resume)；session.resume只选择历史会话。普通未完成执行才使用 /retry 与 None，避免重复追加用户消息。缺少审批标记的旧pending存档安全拒绝接续并提示新会话；完整旧会话可在下一轮启用审批。
- 一个同步后端会话使用一个 PostgreSQL 连接，生命周期覆盖TUI子进程中的交互循环；存量CLI连接管理保留兼容。PostgresSaver.setup() 由 migration advisory lock 保护，单轮 advisory lock 覆盖状态检查、执行与同步持久化，同一会话并发执行返回占用提示。
- 持久化图采用 durability="sync"，退出时释放连接。工具外部副作用与 checkpoint 存储之间仍有中断窗口，恢复后可能重执行工具，相关故障恢复专项随后续阶段深入。
- 数据库 URL 通过 AGENT_DATABASE_URL 读取，.env 由终端显式加载。凭据与连接原始异常文本避免写入日志和 CLI。
- 每轮 JSONL 关联 thread_id、Workspace、起始 checkpoint 与接续标志，起始消息保留合并后的上下文。node.enter记录实际节点进入，approval保存待审批参数，结束状态waiting_approval与completed/error/cancelled分开。状态和历史展示有数量与文本长度限制；审批参数不得截断后批准，超限须拒绝处理。

- 默认启动自动生成会话 ID，首条问题产生 checkpoint 后可在历史中发现。/sessions 通过编号选择，--continue 选择当前 Workspace 最近会话，与 --thread-id 互斥。
- 会话目录由已保存 checkpoint 派生，列表查询按需补齐 agent_sessions。缓存刷新使用 checkpoint_id 单调比较，避免并发旧结果覆盖新目录。目录缺失或滞后不影响发现已保存会话。
- 对 PostgresSaver 表结构的读取集中在 persistence.py，升级锁定依赖时验证目录查询和旧数据恢复。恢复选择先校验会话存在性、占用和 Workspace，成功后切换当前 ID。分页每页 20 条，其他进程的活动可能改变下一页排序。

## Workspace 与文件操作

- 任务根目录必须存在。工具操作先解析实际目标，再校验根目录范围，覆盖相对路径、绝对路径、符号链接和新建文件父目录。
- 读取和搜索支持的 UTF-8 文本扩展名由 Workspace 统一管理。拒绝特殊文件，设置文件大小、返回字符数、扫描规模和结果数量上限。
- 写入限定在 `outputs/`，默认拒绝覆盖，覆盖需显式参数。返回 Workspace 相对路径，便于报告引用和用户核对。
- 截断、分页与扫描限制通过工具返回值表达，调用方依据实际返回范围组织结论。
- 工具结果中的文件内容作为待分析资料进入模型上下文。任务指令和文件内容的角色在 Prompt 中保持明确。
- 当前按个人受控的稳定目录验证文件访问边界，宿主恶意并发替换符号链接的隔离能力待后续专门验证。

## 错误与验证

预期的参数错误和文件 I/O 错误经 ToolNode 返回给模型。未知程序错误结束运行并记录错误类型。达到图步数上限时返回退出码 2，用户中断时返回 130，其余失败返回 1。

Ruff 负责基础错误、导入排序和格式，mypy 使用严格模式。通用回归覆盖消息更新、工具错误反馈、图终止、CLI 结束记录和模型配置。文件工具测试覆盖路径越界、符号链接、文件类型、读写限制、覆盖策略和截断反馈。会话回归使用受控模型与 InMemorySaver，覆盖连续输入、初始化消息、线程隔离、Workspace 绑定、未完成执行和命令处理。PostgreSQL 集成测试通过 AGENT_TEST_DATABASE_URL 显式开启，验证独立进程接续和会话锁。代码执行与计算产物测试随 Sandbox 接入加入。自动化测试由助手直接执行，包含相关回归与已配置的 PostgreSQL 集成测试。失败先定位和修复，再复跑并记录通过、失败与跳过情况。用户参与真实模型体验、产物核对与学习验收。

受控模型测试验证执行流程，真实 DeepSeek 运行验证工具选择和报告效果。进度文档分别记录自动化检查、用户真实运行反馈和待完成的理解验收。

## 终端客户端约定

- TypeScript 启用 strict，Bun 与 OpenTUI 的实际版本及锁文件随代码记录。界面组件消费已校验的协议数据，协议解析集中在客户端边界。
- Python stdout 专用于一行一个 JSON 对象的协议，诊断写 stderr，执行记录沿用独立 JSONL。模型凭据通过进程环境和现有配置读取，界面只展示允许公开的状态。
- 命令关联 request_id，执行关联 run_id、thread_id，工具关联 tool_call_id。runner消费messages/updates/custom流；tool.proposed仅表示提议，tool.started才表示开始执行。界面区分等待审批与执行完成，取消请求和取消完成分别表达；迟到accepted回复不得覆盖已经结束或重新待审批的界面状态。
- 输入、消息历史、文件预览和日志读取设置边界，长内容显示截断状态。文件访问复用 Workspace，日志查看限定本次配置的记录目录。
- 子进程生命周期由 TUI 管理。正常退出先请求后端清理并等待，异常退出需关闭通信与进程，恢复使用已有 checkpoint。
- 前端静态检查使用 `apps/tui` 的 check 脚本，受控界面演示用于检查终端行为。真实模型和完整功能验收遵循仓库协作分工。
