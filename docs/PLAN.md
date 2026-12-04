# General-purpose Task Agent 路径与计划

更新于 2026-12-04。当前工程范围以本文件为准，验证结果见 PROGRESS.md；完整任务映射与学习来源核对见 ROADMAP_AUDIT.md。旧对话中已撤销的执行过渡方案不恢复。

## 当前管理与推进入口

总体管理由新统筹a60d接管，职责唯一依据[WORKFLOW](WORKFLOW.md#role-authority)。用户已暂缓COORD-002成果闭环与COORD-003双端同步后续修复/尝试，等回来明确继续；已有本地交付与未完成项保留，任务状态和暂缓原因见records及[TASKS](TASKS.md)。Interrupt/Resume原独立实验保留为机制证据。用户最新明确TUI为唯一交互入口，原执行负责人已交付真实TUI审批/恢复闭环，自动化及实际TUI三场景通过；待用户体验和执行记录确认。旧CLI实验不代表此次产品交付。03理论已完成，待TUI工程与执行记录确认后收尾，不追加理论验收，不建复杂权限平台。入口强制规范见[CODING_STANDARDS](CODING_STANDARDS.md#tui-only-entry)。

## 职业与产品目标

近期面向深圳、广州的 Python Agent 应用开发、AI 工具集成和 Agent 后端岗位，以八周在职学习作为求职准备参考。长期向 Agent Systems / Platform Engineer 发展，沿 Harness、任务生命周期、执行环境、恢复和并发控制深入。

产品目标已确认为 General-purpose Task Agent，类似轻量级 Cowork。首个完整 MVP 综合本地文档、数据和外部信息完成研究分析任务，在 Workspace 中生成带数据、图表和可核对引用的报告。项目目录与发行包名为 task-agent，Python 包名为 task_agent。

采用 Python、LangGraph、DeepSeek / ChatDeepSeek，基于通用工具、Skills 和模型动态决策逐步建设 Harness。Graph Runtime、工具节点和 checkpoint 使用框架能力，RAG 采用成熟组件集成，MCP 使用标准协议与 SDK。Deep Agents、OpenHands、OpenCode 作为遇到具体问题时的架构参考。

当前及后续功能开发、体验和端到端验收统一使用现有 TUI。启动命令、内部 API、测试和开发脚本属于技术基础设施。原 CLI → FastAPI → Web 演进叙述不再驱动当前实现；未来 Web 入口仅作候选，需另行明确范围。当前已接入连续对话与 PostgreSQL 持久化，下一步按正常入口验收多轮与重启接续。后续代码执行直接围绕 Sandbox 接入，模型通过执行工具运行自行编写或复用的脚本，完成计算与绘图。业务流程由模型根据任务和工具结果选择下一步。

## 当前代码与迁移起点

旧手写项目 service-triage-agent 的学习基线提交为 6f86567。当前 task-agent 已有 ChatDeepSeek、LangGraph 工具循环、CLI、消息与节点记录、参数校验和测试基础。

服务异常排查 Demo 已完成技术验证使命。其三工具业务扩展、平台联调和原业务报告评测从当前交付计划中撤下。旧 Demo 已完成异常链路回归与用户理解验收，迁移前代码和文档使用 Git 标签 demo-langgraph-baseline 保存。

| 现有位置 | 后续处理 |
| --- | --- |
| config.py | 复用 ChatDeepSeek 配置、直连、超时与重试 |
| graph.py | 复用模型节点、ToolNode、tools_condition、响应检查，替换排查 Prompt，接入会话与必要 State |
| runner.py | 复用同步节点输出、JSONL 和结束状态，补充会话、任务与产物关联 |
| __main__.py | 调整为任务、Workspace 与会话入口，替换旧 fixture、as_of、baseline 等业务参数 |
| tools.py | 复用参数校验方式，接入通用文件工具，后续按 Sandbox 方案增加代码执行工具 |
| contracts.py | 依据实际工具结果、任务和产物需要调整类型 |
| data.py、baseline.py、fixtures | 在业务替换时移除对应旧业务代码与数据 |
| tests | 保留图循环、错误反馈、执行上限、模型配置、日志等通用回归，替换旧业务断言 |
| scripts/trace_to_markdown.py | 复用运行后分析入口，按新工具返回格式调整展示 |
| pyproject.toml、requirements.lock | 保留类型与质量配置，新增依赖时核实版本并更新锁定记录 |

工程采用同仓布局，Python 包位于 `src/task_agent/`，终端客户端位于 `apps/tui/`，Python 测试、脚本和文档分别位于根目录的 `tests/`、`scripts/` 和 `docs/`。Python 通过 editable 安装提供统一命令入口。

后续以单一项目持续演进，文件与抽象随具体功能增加。长期能力地图用于定位职责，目录结构按当前实际调用关系组织。

## 三个工程里程碑

| 版本 | 交付目标 | 主要内容 |
| --- | --- | --- |
| V0.1 当前 | TUI 读取 CSV 与配套说明、保存有来源的报告，支持连续对话与重启接续 | Workspace、通用文件工具、基础 Context、PostgreSQL Checkpoint、执行记录与评测 |
| V0.2 | 综合资料与外部信息完成完整研究分析 MVP | 文档解析与 RAG、MCP、Skills、Context 管理、基础 Memory、Planning、Sandbox 代码执行与计算绘图、基础 FastAPI |
| V0.3 | 可部署、可演示、可测试的求职交付版本 | 异步执行、SSE、用户及会话授权、PostgreSQL 业务数据持久化、Workspace 隔离、恢复实验、Compose、候选 Web（另行确认入口范围）与回归评测 |

V0.3 是八周参考目标，按实际投入与求职反馈控制范围。Redis 的工程接入以缓存、限流等实际需求为依据，Kafka、Subagents 和复杂多 Agent 协作属于后续按需实验。

## V0.1 实现范围与顺序

2026-12-03 当前验收结果已补齐。自动化回归 93 项 Python 与 5 项 TypeScript 通过，真实 TUI 已完成报告生成和修订、连续追问、重启恢复、会话隔离、工具错误和同步取消检查。证据见 PROGRESS.md。03 的 TUI Interrupt / Resume 审批闭环已交付，待用户体验与执行记录确认；理论已完成，旧隔离实验仅作机制证据。原用户报告的字段语义修订、真实未完成执行接续和用户终端体验继续作为待办。

### 1. 以已保存基线确定验收任务

Demo 基线包含 31 项通过的自动化测试、异常验收和已知失败记录。当前已在 /tmp/agent-file-task/inputs 准备人工 CSV 与说明，用于文件读取、报告落盘和连续追问验收。核对文件来源、字段解释、缺失值与实际记录。V0.2 计算与图表验收时选定允许使用的真实数据集，并准备可独立核对的计算结果。

### 2. Workspace 与文件工具

本轮已实现 Workspace、四个文件工具及 CLI/图接入，40 项自动化测试通过，真实模型验收待执行。以下范围作为本轮实现与后续维护依据。

实现一个本地任务目录，明确根目录、输入文件、中间结果和最终产物位置。新增最小 workspace 模块集中处理路径解析与文件访问边界，通用工具在 tools.py 中调用这些能力。

当前文件工具包含 list_files、read_file、write_file 和 search_files。V0.1 首先支持 CSV 与配套文本说明，PDF、Excel 等复杂文档解析在 V0.2 集成。

文件路径应按实际解析结果校验，覆盖相对路径、绝对路径、符号链接及新建目标的父目录。读取、搜索和返回内容需要有数量或大小上限，并反馈截断信息。写入范围、覆盖行为和产物返回结构在实现时明确。报告写入实际文件，并返回可定位的 Workspace 相对路径。

### 3. 连续对话与 PostgreSQL 持久化

已实现 chat --workspace 默认自动新建会话，/sessions 按标题和时间选择历史，--continue 接续当前 Workspace 最近会话。--thread-id 保留精确指定入口，支持连续输入、新建会话和恢复已有会话。吸收 03 的 PostgreSQL 选型，使用 PostgresSaver 保存 checkpoint，thread_id 关联会话。03 的讨论用于机制理解和验收参考，真实数据库跨进程恢复与模型效果待用户验收。

compose.yaml 提供 PostgreSQL 17 与持久化 Volume，端口绑定本机 55432。应用从 AGENT_DATABASE_URL 读取连接配置，每个同步 CLI 管理一个连接与 Saver 生命周期，Graph 编译时接入 Checkpointer，采用同步持久化。数据库初始化与同一会话的执行分别通过 advisory lock 保护。

AgentState 保存消息和 canonical Workspace 路径，首轮注入初始化消息，后续仅追加 HumanMessage。恢复前校验 Workspace 绑定，未完成执行通过 /retry 接续，追加新问题前要求处理待执行状态。/state 和 /history 提供有限状态摘要与最近 checkpoint，/new 新建会话，/exit 退出。逐轮核对用户输入、AIMessage 和 ToolMessage 的保存、加载与合并属于接下来的用户验收。

现有 chat 入口采用编号选择与分页。用户已批准将长期交互入口升级为 TypeScript、OpenTUI 与 Solid TUI，具体范围见下节。恢复时显示最近消息和未完成状态。agent_sessions 会话目录按已保存的 checkpoint 自动补齐，标题取首条用户输入，空会话不登记。列表兼容接入目录功能前保存的会话。Web 界面保留为 V0.3 候选，另行明确入口范围后推进。

以下验收统一通过现有 TUI；上文 chat 命令仅描述存量实现，不是后续开发或用户验收入口。

- 同一会话连续追问，能够延续此前的任务、消息和文件引用。
- 新建另一会话，其状态独立。
- 退出 TUI 后重新启动，选择原会话继续，确认历史状态从 PostgreSQL 恢复。
- 检查保存的 State 与 checkpoint 历史，核对消息追加、初始化消息和 Workspace 绑定。

状态查询可结合 get_state() 和 get_state_history() 辅助验证。Pending Writes 与部分失败恢复随故障恢复任务深入，当前连续对话验收以以上功能结果为准。

InMemorySaver 可用于受控测试。SQLite 保留概念了解，当前工程持久化采用 PostgreSQL。PostgreSQL 的连接管理、事务与异步接入随 09 深入，用户授权随服务化阶段推进。

### 终端交互客户端建设

2026-12-03 用户批准建设长期使用的终端 TUI 交互，并授权 subagent 后台实施。交互工程与 03 学习并行，教学继续围绕现有 Python Agent 代码推进。

采用同仓 TypeScript、OpenTUI 与 Solid 前端，Python 继续承担 LangGraph、工具、会话、Checkpoint 和执行记录。前后端通过带版本和请求标识的 stdio JSONL 通信，执行事件关联 Thread、Run 与工具调用。新增 task-agent tui 入口，原 run/chat 保留为存量兼容，本轮不删除，不再扩展交互或承担后续功能验收；清理另行定范围。

交付范围包括多行输入与粘贴、中文显示、输入历史与命令提示、滚动对话、流式 Markdown、工具摘要与展开、历史会话与恢复、产物预览、执行耗时、取消、失败接续和日志查看。先用受控演示检查终端框架的输入、布局与长内容，再接入真实 Python 执行与 PostgreSQL。

同步执行的取消采用协作方式。收到取消请求后显示正在取消，待当前同步模型或工具操作返回、图执行清理并释放会话锁后确认结束。界面关闭等待后端清理。后续异步执行阶段继续改善取消延迟。

验收使用一个完整文件任务，覆盖生成报告、追问、产物查看、退出恢复、新会话隔离、错误与取消。助手完成代码、静态检查和自动化回归，用户参与真实模型体验与使用验收。接口、运行命令和限制记录在 TUI.md，完成状态记录在 PROGRESS.md。

### 当前专题——Codex 分工与项目可视化

2026-12-03 用户确认优先解决 Codex 分工与项目可视化两项问题，先采用当前方案，在使用中按实际问题迭代。开发协作采用 Codex 现有功能，以 task-agent 本地项目组织项目统筹、学习交流和按交付创建的执行任务。约定任务卡、五种任务状态、阶段交接和执行负责人，Subagent 与独立 worktree 按任务需要使用。详细规则与落地状态见 [开发协作约定](WORKFLOW.md)。

当前职责与协作方案、可视化页面第一版范围均已确认并落文档。页面采用随项目启动的本地网页，聚合当前目标、任务进度、每日记录、对话分工和成果文档，支持浏览、筛选、搜索及详情查看。助手在阶段交接时更新持久化项目记录，页面展示更新时间与来源，工程验证与学习掌握分别记录。具体范围及验收标准见 WORKFLOW.md。统筹、学习交流与可视化执行入口已创建，名称、ID 和 worktree 登记于 TASKS.md。首版已实现版本化 JSON 记录、页面读取和来源边界验证；统筹负责总记录、阶段核对和主仓库集成，执行任务负责代码、使用说明与交付摘要。页面实现、自动化与浏览器验证及主仓库集成已完成，当前待用户页面体验和初始内容核对；主仓库入口 task-agent-dashboard，验收预览端口 8766。

2026-12-04 用户已批准四视图改版：当前重点、任务、学习路径、活动与成果。DASH-002 已实现并通过工程与浏览器验证，统筹已集成主仓库并重启 8766；当前待用户体验和初始记录核对，证据见 TASKS.md。

页面发起 Agent 执行、自动编排与模块化工作流作为后续扩展方向，结合实际使用再安排。此前 Agent Orchestrator 与 Symphony 的调研作为参考。Interrupt / Resume最小实验已于2026-12-04按用户新授权恢复，当前负责人/状态见records的interrupt任务卡；此前暂缓为历史决定。

### 03 学习收敛与工程衔接

按本对话最新讨论，03 聚焦现有项目的三项结果。先完成连续对话的保存、会话隔离与重启恢复验收，再沿 model 节点核对 State 到 DeepSeek 实际请求的组织过程，最后完成最小 interrupt 与 Command(resume) 实验，观察节点重入和副作用。

State 补一次简短设计验收，说明字段用途、更新方、Reducer、读取方及对执行的影响。完成标准为能沿代码解释一次连续对话、一次重启恢复和一次人工暂停恢复。后续 Context 裁剪、压缩与 Memory 接入 04。

此前在 03 中选择的多 Task 模式与五字段 Schema 保留为候选设计，结合具体功能需求重新评估必要性。Artifact 版本、任务路由与跨存储一致性随实际工程需求深入。当前使用 messages 与 workspace_root，并通过独立 Thread 保存会话。

### 4. Agent 接入与基础 Context

复用 START → model → tools → model 的图循环。通用任务 Prompt 说明目标、可用工具、Workspace 边界、证据与产物要求。

模型输入组织任务、必要历史、工具声明、工具结果和文件引用。文件内容按需通过工具读取，限制单次返回规模。State 字段依据当前任务实际需要扩展，逐一说明更新者、合并或覆盖语义，以及新任务时的重置行为。运行时依赖和大型文件内容通过独立对象或 Workspace 管理。

### 5. 测试、真实模型运行与解释

在每项能力接入时补充必要回归测试，保留受控模型测试和用户真实 DeepSeek 运行两类记录。测试框架沿用当前 unittest，后续按项目需求选择 pytest。

解释一次任务从 TUI 输入、会话恢复、Context 组装、模型决策、文件工具执行、状态更新到报告落盘的调用关系。每次验收保留成功记录、失败分析和设计取舍。

### V0.1 验收条件

- 模型能根据 CSV 与说明文件自主组合文件工具，完成资料检查与报告任务。
- 报告实际保存在 Workspace，描述和引用可追溯到输入记录，缺失值与零值处理符合说明。
- 同一会话可连续追问，原 Python 进程退出后可由新进程恢复并继续，不同会话的状态相互隔离。
- 工具错误可反馈，非法路径被拒绝。
- 工具输出截断、执行上限与异常结束有明确记录。
- 自动化测试覆盖路径越界、符号链接、文件产物，以及会话、消息链路与终止。
- 记录模型与依赖版本、调用次数、Token 和耗时，完成真实模型验收。

## V0.2 完整 MVP

在 V0.1 验收后推进下列能力。

- 文档解析、Chunking、Embedding、检索、Rerank 与来源引用，形成可验证的 RAG 链路。
- 通过 MCP 接入至少一个真实可用的外部信息服务。
- Skills 的发现、元数据与按需加载，按需要增加任务步骤和进度记录。
- Context Token Budget、历史裁剪和必要压缩，完成基础跨会话 Memory 实验。
- 沿用 PostgreSQL Checkpoint，补充暂停与恢复实验及服务化接入。
- 接入 Sandbox 代码执行工具，具体运行方案在该阶段选型。模型按任务编写或复用脚本，执行后读取结果并按需修正，完成数据计算与至少一张图表。常用稳定逻辑按实际复用需求保留为脚本、专用 Tool 或 MCP 服务。
- 执行工具返回退出码、受限 stdout/stderr、超时与错误状态、产物引用。验证执行终止、资源清理、产物可访问性、计算结果和报告引用一致性。
- 增加基础 FastAPI 入口。

模型生成代码的执行需要先完成隔离配置与测试，包含非 root 用户、最小挂载、宿主敏感目录和 Docker Socket 的访问限制、默认限制网络、CPU/内存/进程数/时间限制、执行后清理，以及凭据隔离。以个人受控环境为验收范围。

验收任务综合本地多格式资料、RAG 证据和 MCP 外部信息，按需使用 Skills，生成真实报告及图表，核对数值与引用，并验证跨进程会话连续性及执行限制。

## V0.3 工程化与求职交付

实现用户、会话、任务和产物 API，异步模型与图执行、SSE 输出和任务生命周期管理。扩展 PostgreSQL 业务数据持久化、会话授权、Workspace 隔离、基础中断与恢复、Docker Compose 部署及最小 Web 展示。Redis 在存在明确缓存或限流需求时接入。

完善任务成功率、数值与引用校验、失败回归、请求与执行关联、Token/耗时/错误追踪。形成可演示应用、项目说明、真实失败分析与简历材料。持续投递既有经验适配岗位，并用招聘反馈调整求职交付重点。

## 学习主线与工程衔接

保留四个核心模块，专题 01～08 承载具体学习，09 并行支撑后端。Harness 能力在 06 与工程实践中逐项学习。

| 模块与专题 | 当前状态与后续安排 |
| --- | --- |
| 模块一，01 | LLM 基础与模型协议已通过学习基线，按问题查漏 |
| 模块二，02、03 | Agent Loop 已完成，03 聚焦 Session、Checkpoint、State、Context 接口及 Interrupt 工程实验 |
| 模块三，04、05 | 04 继续 Prompt、Context、History、Memory，核心学习后进入 05 RAG |
| 模块四，06、07、08 | 06 跟随 V0.1 学习 Tools 与 Workspace，V0.2 加入 Sandbox 代码执行与 Skills，07 的 MCP 是 V0.2 必需能力，08 从 V0.1 开始评测 |
| 并行 09 | 继续 FastAPI，提前为 V0.2 学习 Docker 的镜像、挂载、网络与资源限制，后续推进数据库、SSE 和部署 |

### 03 剩余专项任务

1. Session / Checkpoint 验收。现有 PostgreSQL 与 TUI 恢复入口已实现，由用户运行多轮、会话隔离及独立进程恢复场景，结合记录解释保存与加载。
2. State 到 Context。观察 model 节点实际传给 ChatDeepSeek 的消息，确认字段选取、ToolMessage 与文件内容的参与方式。顺带完成 State 字段用途、更新和读取责任的简短验收。
3. Interrupt / Resume。理论已完成；在现有 TUI 内实现工具调用前展示参数、批准/拒绝、同 thread Command(resume) 和 PostgreSQL 退出重开恢复，验证等待状态、拒绝零执行及正常恢复无重复写入。独立实验保留，TUI 工程与执行记录确认后收尾，不新增理论验收。

三项完成后结束 03 专项学习。多 Task、Artifact 版本及复杂业务 State 作为候选方向，按实际需求展开。恢复与一致性专题结合 06/09 推进。

### 04 当前学习位置

2026-12-04重新读取04最新专题摘要：Message Roles基础理解已验收；下一节为System Prompt设计，再推进Prompt Template与变量注入。Few-shot、Structured Output、Injection待复核；Context部分理解，Token预算、历史裁剪/压缩和Memory待推进。基础Roles通过不代表整个04通过。来源与核对范围见ROADMAP_AUDIT.md。

Prompt Template、结构化输出、版本管理和注入处理结合通用任务实现。Context Assembly 围绕任务、历史、工具结果和文件引用展开，避免重新引入已结束的排查业务依赖。

### 09 当前学习位置与按需边界

最新专题断点为FastAPI Exception Handling收尾：异常处理器与Middleware执行关系、流式响应开始后的异常语义。ASGI、DI、Middleware已学不等于完整工程验收；Routing、Request/Response、Pydantic及异步部分学习，Lifespan、SSE、多Worker及综合实践待推进。Docker基础为V0.2适当前置；数据库、Redis和后端部署课程范围详见学习路径。Redis工程按实际缓存/限流需要接入，Kafka/Kubernetes与复杂分布式不作为近期硬依赖。

### 当前看板补齐交付

用户已认可四视图布局，DASH-003已完成默认深色和完整工程/学习路线展示并集成主仓库，待用户核对。规划项补录不等于授权立即实施；首页聚焦近期，完整V0.1/V0.2/V0.3及候选按里程碑查询。01～09专题覆盖与核对来源见ROADMAP_AUDIT.md，面试专题10作为补充。工程实现、自动化、用户体验、学习理解分别记录。

## 评测与协作

评测贯穿三个版本，检查任务完成、产物有效性、数值、引用、工具约束、Context 保留和效率。文件存在、数值一致和引用标识优先由确定性代码校验，报告结论及引用支持关系在初期结合人工核对。

一次推进一个可运行问题，简短说明机制与工程影响。Schema 先给出整体推荐方案，再集中讨论需要调整的部分。助手负责常规实现、审查、静态检查和自动化测试，主动定位修复测试失败。用户参与真实模型调用、产物核对、观察与学习验收，双方结合失败记录分析，按明确授权调整分工。保留每周一个可运行成果、一条失败记录和一段可独立解释的设计取舍。

近期投入参考 Agent 与 Harness 65%、Python Backend 25%、项目整合与面试 10%，按实际时间调整。学习与开发交叉推进，每个版本以验收结果进入下一阶段。
