# 当前进度

更新于 2026-12-02。

## 当前正式基线与最近同步

00 的最新用户确认是“可以，没有，锁定方案，更新三份内容”。项目目标已锁定为 General-purpose Task Agent，首个完整 MVP 综合文档、数据与外部信息生成含图表和来源引用的研究分析报告。技术路线为 Python、LangGraph、ChatDeepSeek，按 CLI、FastAPI、Web 演进。

当前交付里程碑为 V0.1 基础 Harness。原三工具排查验收、平台联调及原业务报告扩展已从后续计划撤下。下文保留旧 Demo 的实现和失败记录，供迁移与面试回顾。

### 当前实现盘点

| 内容 | 实际状态 |
| --- | --- |
| 模型接入、图循环、ToolNode、节点日志与错误反馈 | 已有，可复用 |
| Ruff、mypy、受控模型测试、日志阅读脚本 | 已有，可复用 |
| Workspace、通用文件工具、可信脚本、真实文件分析 | 待实现 |
| 通用任务 Prompt、必要 State 与基础 Context 组装 | 待替换或扩展 |
| InMemorySaver、同进程多轮输入与会话分隔 | 待实现 |
| SQLite、Skills、RAG、MCP、隔离执行与基础 FastAPI | V0.2 待推进 |
| 异步服务、SSE、数据库、授权、Web 与部署 | V0.3 待推进 |

本次核对现有图、运行入口、模型配置、业务类型、测试入口与 Git 状态，并更新规划文档。上一轮 22 个测试通过的记录适用于旧 Demo，V0.1 尚未开发和验收。

### 近期执行顺序

1. Demo 收尾已完成，迁移起点使用 Git 标签 demo-langgraph-baseline。
2. 选定真实 CSV 与配套说明，明确指标、图表和报告验收要求。
3. 实现 Workspace 与通用文件工具，再接入受控的可信脚本分析和图表生成。
4. 调整 Prompt、CLI、必要 State 与 Context，接入 InMemorySaver 支持同进程连续交互。
5. 验证完整文件任务、错误与路径边界、执行上限、会话分隔，保存测试及真实模型记录。

文件修改范围、执行边界和分版本验收见 PLAN.md。迁移工作目录暂沿用当前 enterprise-agent，实际数据集、脚本参数及文件工具 Schema 在实现时确定。

### 学习联动

03 按 Session/Checkpoint、任务 State、State 到 Context、Interrupt 四项完成专项实践。SQLite 随 V0.2 接入，PostgreSQL 与 09 联动。04 继续 Prompt 与 Context，随后进入 05；06 跟随 V0.1 补充 Workspace 和可信执行；07 在 V0.2 接入 MCP；08 从当前版本积累评测；09 继续 FastAPI 并提前准备 Docker。

来源为「00｜学习规划与进度管理」2026-12-02 最新锁定方案及此前用户对 Harness、CLI 和受控执行的确认。新计划覆盖当天早先“产品方向待定”“继续验收三工具”的安排。

## Demo 收尾的异常回归验证

2026-12-02 用户授权助手完成异常回归测试，用户自行阅读异常链路。新增 tests/test_failure_paths.py，包含 9 个测试方法，部分方法通过 subTest 覆盖多种失败输入。

测试从 CLI 的 main 入口经过实际 Graph 和 runner，替换模型与工具依赖以确定性触发错误。覆盖正常结束、同批工具成功与超时、未捕获的工具 RuntimeError、模型空答案、无效工具调用、length/content_filter、错误消息类型、模型调用异常、工具完成后的模型失败、图执行上限及 KeyboardInterrupt。

核对每次运行仅有一条结束事件、结束状态、已有节点消息保留、工具消息调用 ID 对应及 main 返回的退出码。无效模型响应保留原始消息与原因，普通运行异常记录错误类型。测试中的 KeyboardInterrupt 与模型超时通过受控异常注入，实际网络超时、SDK 重试和操作系统信号行为仍需相应集成验证。

验证结果为完整 31 个测试通过，Ruff 检查与格式检查通过，mypy 严格检查通过。新增测试验证现有生产实现即可通过。用户已确认理解工具错误反馈、State 合并、模型节点再次调用，以及 runner 和 CLI 的异常退出链路。Demo 收尾完成，使用 Git 标签 demo-langgraph-baseline 标记迁移前代码与文档。

## 2026-12-02 早前学习同步记录

本次读取同一学习项目中的最新对话，按最新用户确认和实际讨论位置更新进度。

| 对话 | 今日更新 | 当前落点 |
| --- | --- | --- |
| 00｜学习规划与进度管理 | 明确四个核心模块与专题映射；用户确认 01 已完成评估并建立基线；讨论任务型 Agent 定位 | 当时理论主线进入 04、Backend 并行；产品方向现已由上文锁定 |
| 02｜Agent Architecture & Agent Loop | 补充 Checkpoint、Thread ID、RunnableConfig、Session/Turn/Invocation、存储后端、interrupt 与 Command(resume)；补充 DeepSeek choices/message/tool_calls 的层级 | 核心原理已学，新增持久化和人工介入内容待工程实践与验收 |
| 04｜Prompt & Context Engineering | 用户要求从 Prompt 重新梳理；以 DeepSeek 讲解 Message Roles；讨论 Message、History、State 与 Checkpoint 的关系 | Message Roles 已讲解，工程验收仍在进行；下一项为 Prompt Template |
| 09｜Python Backend | 最新可见内容截至 2026-12-01，涉及 RequestValidationError 与全局异常处理 | 全局 Exception Handler 的理解检查待回答 |

### 今日补充的认识

- Conversation/Session 可由应用映射为一个 LangGraph Thread。应用提供 thread_id，同一会话的多次输入可共享该标识。
- Checkpointer 负责状态快照的读写，运行配置承载 thread_id 等参数。内存 Saver、SQLite 和 PostgreSQL 的保存位置与生命周期已讨论。
- History 表示对话记录，在所讨论的实现中由 State.messages 承载。用户输入经图输入合并，模型回复经节点返回值和 reducer 合并，Checkpointer 保存相关执行状态。
- checkpoint 创建边界与存储完成时机已讨论，sync、async、exit 等保存模式进入理论学习范围。实际采用方式待工程验证。
- interrupt 与 Command(resume) 已讲解，讨论了恢复时节点重新执行以及副作用处理。
- DeepSeek 响应中的 choices 是候选响应列表，一份候选的 message 中可包含多个 tool_calls。
- 04 已讨论消息角色、应用指令、历史交互与提供商协议的映射。Context Assembly、Token Budget、History 压缩和长期 Memory 继续按专题顺序推进。

### 与本地工程对齐

本地已有 ChatDeepSeek、同步 graph.stream(updates)、单次运行消息累积与工具执行闭环。跨运行会话、checkpointer、HITL 和长期 Memory 仍处于待实现状态。对话中的异步调用和 PostgreSQL 示例作为学习材料记录，后续按项目需求落地。

本段记录当天较早的 Task-oriented Enterprise Agent 方向讨论。之后用户已锁定 General-purpose Task Agent 与综合研究分析 MVP，后续执行以上文和 PLAN.md 为准。

### 教学协作约定

正式展开新知识前，先说明当前进度、学习目标和本次工程问题，得到用户同意后再进行详细讲解。每次围绕一个明确问题，解释模块职责、输入输出和执行过程。讲解后先处理用户疑问，用户准备好后再进行工程场景验收。示例优先采用 DeepSeek API、ChatDeepSeek 和当前项目代码，涉及提供商协议、SDK 与框架时明确各层职责。

### 来源与读取范围

- 00｜学习规划与进度管理，2026-12-02 最新规划与定位讨论。
- 02｜Agent Architecture & Agent Loop，2026-12-02 Checkpoint/HITL 与响应协议补充。
- 04｜Prompt & Context Engineering，2026-12-02 最新 Message Roles 讨论及当天学习节奏调整。
- 09｜Python Backend，核对最新两轮，日期为 2026-12-01。

读取结果中部分代码块和图示显示为内容引用占位符。本次进度依据可见正文与用户发言整理，完整代码细节仍需结合本地源码或后续实际实现核对。

## 旧 Demo 已搭建

- 创建独立项目 `enterprise-agent`，安装本地虚拟环境。
- 使用 ChatDeepSeek 与 LangGraph 建立模型、工具循环和 CLI。
- 默认开放汇总工具，通过 `--all-tools` 开放趋势与事件。
- 迁入三个固定案例、查询适配器、确定性比较和参数校验。
- 保存起始消息、节点消息、工具调用、模型用量和结束状态到 JSONL。
- 配置 Ruff、mypy，保留业务测试并增加图迁移的回归测试。

## 已执行的检查

Ruff 检查、格式检查、mypy 严格检查和 pip 依赖一致性检查均通过。16 个 Python 文件通过 3.11 语法解析检查。此前 22 个测试包含代理环境、日志阅读器和时间窗口回归测试。本轮新增异常链路回归后，完整 31 个测试全部通过。已通过独立脚本入口导出并检查指定的真实运行记录。

本机已从旧项目复制本地 api_key，文件权限为 600，并通过 .gitignore 排除。

## 用户验证反馈

用户在窗口修复后重跑默认问题，并反馈检查结果没有问题。这次旧 Demo 验证依据用户反馈记录。

## 旧 Demo 验收状态

默认问题已由用户验证。全部工具排查曾列为待验收项，随本次业务方向调整撤出当前交付要求。

## 最近一次失败与修复

测试 `test_validation_error_returns_to_model` 首次运行失败。当前 ToolNode 会将 Pydantic 参数校验异常包装为 ToolInvocationError，初始处理配置仅包含 ValueError 和 OSError，遗漏了包装后的异常类型。已将 ToolInvocationError 加入处理范围，错误可转换成 ToolMessage 并返回模型。修复后完整套件 11 个测试通过。

DeepSeek 初始化曾因终端环境中的 socks:// 代理地址失败。已为同步与异步模型客户端配置 trust_env=False，并为数据平台查询使用空 ProxyHandler。新增测试覆盖错误代理环境下的初始化、直连设置、超时配置与环境变量保留。测试使用占位密钥和模拟查询响应，随后用户生成了真实运行记录，模型调用已完成。

## 执行记录阅读与实际发现

按用户的运行后分析流程，将转换功能移到独立脚本 `scripts/trace_to_markdown.py`。输入 JSONL 路径必填，默认生成同名 `.md`，支持 `-o` 指定输出路径。Agent CLI 保留 run 和 baseline。阅读视图展示消息、工具调用 ID、格式化参数和结果、UTC+08:00 时间对照、Token 用量及结束状态。

现有记录 `20261201T123514Z-8fd1888f.jsonl` 已导出。模型实际查询了 10:00–10:30 和 09:30–10:00，最终回答却标为 09:30–10:00 和 09:00–09:30，日期均为 2026-11-25，时区 UTC+08:00。对应查询结果被绑定到错误的窗口描述。此外，回答把样本限制用来否定已观测的错误率变化，需要后续评测明确区分观测值与推断。已完成下述窗口与证据链路修复，用户随后重跑默认问题并反馈检查结果没有问题。

## 时间窗口修复

- 复用固定流程的 windows 函数，为系统提示预先计算前半小时与最近半小时的毫秒范围。
- CLI 将本次 as_of 绑定到三个工具，超过参考时间的查询在访问数据源前返回错误，模型可通过 ToolMessage 调整参数。
- 三个工具结果携带 window，包含 start_ms、end_ms、start_iso 和 end_iso。趋势与事件结果同时携带服务名，事件结果携带 limit。
- 提示词要求时间和数字对应同一工具结果，并分别报告观测变化与小样本推断限制。
- 回归测试复现原日志的未来窗口，验证错误反馈、修正后双窗口查询和零请求结果，另覆盖跨日与时区换算。

测试中的模型回复使用受控替身，验证的是运行时边界和消息链路。用户已确认本次真实重跑结果正常。该 Demo 的最终自由文本缺少通用自动事实校验。后续在新文件分析任务中补充数值、产物和引用校验，复用本次失败分析经验。

## 图节点命名与学习反馈

按用户反馈，将模型调用节点命名为 model，对应函数为 call_model。流程为 START → model → tools → model → END。日志转换脚本同时识别历史 agent 节点名和当前 model 节点名。此前通过代码理解问答讨论了消息 reducer、条件路由、stream 执行入口和单次运行状态。

## 后续执行依据

采用文首的 V0.1 顺序及 PLAN.md。04 最近一次直接同步的位置是 Message Roles 工程验收，后续结合新任务学习 Prompt Template 与变量注入。

## 当前边界

CLI 展示节点完成后的进度，逐 token 输出留到后续学习。每次 CLI 调用创建一个新运行，跨运行对话与 checkpoint 尚待实现。记录包含节点输出的完整框架消息，响应完整性检查失败时保存原始 AIMessage，其他运行异常记录错误类型。同步中断尚未实现可恢复取消。

QueryAPI 是旧业务适配代码，计划在业务替换时清理。通用任务报告、会话和服务化按新里程碑推进。

## 依赖记录

当前环境使用 Python 3.14.4，代码语法目标为 Python 3.11。直接依赖固定在 pyproject.toml，完整安装版本记录在 requirements.lock。

| 依赖 | 版本 |
| --- | --- |
| httpx | 0.29.0 |
| langgraph | 1.2.24 |
| langchain-core | 1.8.5 |
| langchain-deepseek | 1.2.1 |
| pydantic | 2.14.4 |
| Ruff | 0.17.6 |
| mypy | 2.4.1 |
