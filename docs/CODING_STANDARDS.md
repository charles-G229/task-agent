# Python 工程约定

## 类型与数据边界

- Python 语法目标为 3.11 及以上，函数参数与返回值完整标注。
- 工具结果与业务数据结构放在 `contracts.py`，模型消息与图状态沿用 LangChain、LangGraph 类型。
- 工具参数由 Pydantic 严格校验，拒绝额外字段和隐式数值转换。跨字段约束在文件操作或执行前检查。
- `cast` 只向类型检查器说明结构。外部文件、工具参数和执行结果在实际边界完成必要的运行时校验。

## 当前代码模块职责

- `__main__.py` 负责 run/chat 参数、Workspace 初始化与进程退出码。
- `session.py` 负责交互命令、逐轮输入、会话检查、Workspace 绑定和状态查询。
- `persistence.py` 管理 PostgreSQL 连接、PostgresSaver 初始化、会话目录查询与 advisory lock。
- `config.py` 管理模型配置与密钥读取。
- `graph.py` 组装任务消息，定义消息状态、节点和边。
- `tools.py` 定义对模型开放的工具及参数模型，将调用交给绑定的 Workspace。
- `workspace.py` 集中处理路径解析、读写范围、文件类型及数量和大小限制。
- `contracts.py` 定义工具返回结构。
- `runner.py` 保存执行记录并展示节点进度。
- `scripts/trace_to_markdown.py` 将指定运行记录转换为 Markdown，供运行后分析。

旧排查业务的 data、baseline 与 fixtures 已保存在 Demo Git 基线中。连续对话与 PostgreSQL 持久化已接入，数据库恢复与真实模型验收待用户完成。后续 Sandbox 执行能力按 PLAN.md 推进。

## 会话与持久化

- AgentState 继承 MessagesState，messages 使用 add_messages 合并，workspace_root 保存首次输入的 canonical Workspace 路径。
- 首轮写入初始化消息和目录绑定，完成轮次后的新输入仅追加 HumanMessage。恢复前核对保存的目录绑定，首次输入尚未合并进 State 时通过 checkpoint 元数据检查。拒绝目录不匹配与缺少绑定的旧状态。
- 通过 graph.get_state() 的 next 和最后一条消息检查轮次是否完成，追加问题前要求显式 /retry 接续或 /new 新建会话。接续以 None 作为图输入，避免重复添加用户消息。
- 一个同步 CLI 使用一个 PostgreSQL 连接，生命周期覆盖交互循环。PostgresSaver.setup() 由 migration advisory lock 保护，单轮 advisory lock 覆盖状态检查、执行与同步持久化，同一会话并发执行返回占用提示。
- 持久化图采用 durability="sync"，退出时释放连接。工具外部副作用与 checkpoint 存储之间仍有中断窗口，恢复后可能重执行工具，相关故障恢复专项随后续阶段深入。
- 数据库 URL 通过 AGENT_DATABASE_URL 读取，.env 由终端显式加载。凭据与连接原始异常文本避免写入日志和 CLI。
- 每轮 JSONL 关联 thread_id、Workspace、起始 checkpoint 与接续标志，起始消息保留合并后的上下文。状态和历史展示有数量与文本长度限制。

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

Ruff 负责基础错误、导入排序和格式，mypy 使用严格模式。通用回归覆盖消息更新、工具错误反馈、图终止、CLI 结束记录和模型配置。文件工具测试覆盖路径越界、符号链接、文件类型、读写限制、覆盖策略和截断反馈。会话回归使用受控模型与 InMemorySaver，覆盖连续输入、初始化消息、线程隔离、Workspace 绑定、未完成执行和命令处理。PostgreSQL 集成测试通过 AGENT_TEST_DATABASE_URL 显式开启，验证独立进程接续和会话锁。代码执行与计算产物测试随 Sandbox 接入加入。功能测试由用户运行，按明确授权调整分工。

受控模型测试验证执行流程，真实 DeepSeek 运行验证工具选择和报告效果。进度文档分别记录自动化检查、用户真实运行反馈和待完成的理解验收。
