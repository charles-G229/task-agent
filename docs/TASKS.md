# 项目任务与交接

更新于 2026-12-04。由项目统筹维护；状态和验收定义见 [WORKFLOW.md](WORKFLOW.md)。本文件承载任务卡，project/records.json 为页面展示摘要，由统筹同步维护。DASH-001 对应稳定页面 ID dashboard-v1，COORD-001 对应 collaboration。

## 当前状态入口（2026-12-04）

本节由统筹从 `project/records.json` 任务卡维护导航摘要，完整字段与证据以对应任务卡为准，不另建队列事实源。

- 当前执行：COORD-002自动推进/持久结果/页面，由执行任务01a23c94-e523-7ef0-9529-ea376f58534e（6cca，codex/coordination-queue）实现和完整验证；统筹负责调度、抽查与集成。COORD-004由适配子任务并行核对，不声明四场景已通过。
- 并行：COORD-003独立任务01a23cc5-d100-7f71-83da-859130ef037f（7236）已交付人工双端往返/增量冲突验证，统筹整合46c5e7a；待写入队列结果和用户体验。与A不共享写入文件。COORD-004子代理/root/orchestrator_fit在/tmp与18766调查和小任务实测。统筹最终整合。仅处理这三项明确授权范围，不激活远期/候选/暂缓项。
- 待用户核对：DASH-003深色/内容、TUI体验及学习验收，不由自动执行代替。
- 唤醒：原生heartbeat `task-agent` ACTIVE，每5分钟触发当前统筹任务；用automation_update查看/暂停。创建成功不等于闲置唤醒已实测。无运行项且无可执行项时暂停，并报告失败/阻塞/待验收，不空转。
- 最新决定：用户明确要求实际闭环及失败继续；单并发、最多2次尝试、失败依赖阻塞、先持久记录后派发，重启先核对外部运行。详细实现与测试由负责人完成，统筹按缺口检查。COORD-004支撑现成调度选择；复杂调度平台仍需试用证据。
- 待处理：最小CLI持久适配与页面待交付；实际工具派发/自动继续/失败/重启幂等/停止批次须演示。运行结果拟使用独立runs/coordination/state.json，不把路线图当授权队列。
- 最近交接：本轮执行任务短方案；已完成规则见[上下文减负阶段交付](deliveries/coordination-context.md)。新交付将记录docs/deliveries/coordination-queue.md。

本轮用户授权的三点归并COORD-002/003，未新增重复任务。记录收到后才回执；工具消息发送成功不等于对方持久登记。既有需求范围保留，长期历史见下文及PROGRESS，按缺口阅读。

## 当前目标

完成 WORKFLOW.md「可视化页面第一版」：本地网页浏览当前目标、任务进度、每日记录、对话分工和成果文档，支持筛选、搜索与详情，展示记录时间和来源。刷新及重启后可读取持久记录。自动 Agent 编排留待后续。

## 职责入口

| 入口 | 名称及 ID | 职责与执行位置 | 最近交接 |
| --- | --- | --- | --- |
| 项目统筹 | 当前项目统筹任务；`01a23c94-450a-7de3-a58c-e3d7b729987c` | 维护 PLAN.md、PROGRESS.md、任务清单；核对依赖、阶段结果与最终交付。worktree：`/home/charles/.codex/worktrees/4bbe/task-agent` | 2026-12-03 已读取五份背景文件并核对基线 |
| 学习交流 | task-agent｜学习交流；`01a23c94-9242-7e33-b06f-e2d78e86cb79` | 跟代码、讨论设计和失败案例；实现需求交执行负责人。worktree：`/home/charles/.codex/worktrees/20ab/task-agent` | 2026-12-03 原讨论交接：初始化完成，等待用户问题 |
| 可视化执行 | task-agent｜项目可视化第一版；`01a23c94-e523-7ef0-9529-ea376f58534e` | 负责页面实现、测试、使用说明和交付摘要。worktree：`/home/charles/.codex/worktrees/6cca/task-agent`；分支 codex/project-dashboard | 2026-12-03 已交付并集成，待用户体验验收 |
| 历史讨论 | 规划 Agent 工程学习路径；`01a21343-3707-7653-b5b9-6a4675ea4b45` | 历史决定来源；实际 Agent 主仓库为 `/home/charles/project/task-agent` | 本次初始化指令来源 |

## DASH-002：四视图改版

- 目标：解决首版长页面平铺、信息权重接近和待参与事项不突出的问题。
- 范围：当前重点、任务、学习路径、活动与成果四个独立视图；保留既有搜索、状态/日期筛选、来源预览、刷新和错误/空状态。
- 验收条件：导航切换独立视图；首页区分产品里程碑与看板事项并突出用户参与；任务按阶段分组、默认当前待办、已完成收起、可切全部；右侧详情保留上下文、Esc 关闭和焦点恢复；学习基线/当前/后续分开，工程验证与理解验收不混同；活动、文档、负责人、来源和时间可追溯；窄屏可用；相关自动化、静态和浏览器验证通过。
- 依赖：主仓库 4a24644；用户在学习交流已确认原型并明确授权实施。原型为 HTML fragment，Tweak 不接生产，旧快照不作当前数据；暂缓原因不成为新状态。
- 执行位置：task-agent｜项目可视化第一版，ID 01a23c94-e523-7ef0-9529-ea376f58534e；既有 worktree /home/charles/.codex/worktrees/6cca/task-agent，要求以最新主仓库准备分支；实际分支 codex/dashboard-redesign。统筹负责最终整合。
- 状态：已完成（2026-12-04 用户最新反馈认可当前视觉；深色及内容完整性新需求由DASH-003承接）。页面稳定 ID：dashboard-redesign。
- 结果与遗留：四视图已集成到主仓库，8766 服务已重启；剩余用户页面体验和初始内容核对。
- 来源：学习交流任务 01a23c94-9242-7e33-b06f-e2d78e86cb79 的授权交接；原型 /home/charles/.codex/visualizations/2026/12/03/01a23c94-9242-7e33-b06f-e2d78e86cb79/project-redesign.html。
- 记录归属：执行负责人负责代码、必要结构迁移、测试、使用说明和交付摘要；统筹维护总记录和 JSON 内容，结构变化先同步。

### DASH-002 后端阶段交接（2026-12-04）

执行负责人已取入统筹提交 48366d5、d0fb58e（执行分支对应 d443ab9、f681920），兼容字段已实现。统筹读取 `/tmp/dashboard-redesign-python-tests.log` 核对完整 106 项测试通过；执行方报告零跳过，包含 PostgreSQL 4 项与看板 10 项，Ruff、格式和 mypy 通过。此为前端整合前的后端阶段结果，不代表四视图整体通过。

前端仍在独立 worktree 实现，随后由执行负责人整合并做浏览器验收。主仓库 8766 未改动；扩展 JSON 待与新版服务一同集成。最终交付仅列需要纳入的代码提交，避免重复纳入统筹文档及数据提交。当前仍为进行中，无已报告阻塞。

## DASH-003：深色默认主题与完整路线

- 目标：保留用户认可布局，默认深色；补齐完整工程规划及学习专题，保持首页聚焦。
- 范围：主题、任务里程碑/规划性质筛选、学习专题详情与四维证据；总记录和来源审计。
- 验收条件：默认深色对比度可读；PLAN的V0.1～V0.3及候选范围可查询；01～09专题与03/04/09断点完整；历史计划不覆盖最新决定；来源及核对时间可追溯；近期/后续/候选不改变五状态；首页不平铺后续任务；自动化/浏览器验证通过。
- 依赖：0c1ee21四视图基线，用户最新认可布局并授权深色与内容补齐。
- 执行位置：现有可视化执行负责人01a23c94-e523-7ef0-9529-ea376f58534e，6cca worktree，codex/dashboard-dark；统筹4bbe负责内容与集成。
- 状态：待验收（代码、内容审计与主仓库集成完成，待用户核对）。页面ID dashboard-completeness。
- 结果：统筹已审计本地四份总文档并回读00～10最近相关记录，生成33项路线任务（另新增2项协作需求，共35项）、14项学习条目。深色与完整展示代码已交付并集成；验证及来源见下方交接。
- 遗留：用户最终深色与内容验收；不推断用户已掌握。来源范围、冲突取舍与任务映射见 ROADMAP_AUDIT.md。全部规划任务的精确卡片由统筹维护在 project/records.json，页面只读。

## COORD-001：统筹入口初始化

- 目标：建立能够接收交接、查询进展并集中维护记录的统筹入口。
- 范围：背景读取、Git 基线核对、职责与任务记录；本轮不实施页面代码。
- 验收条件：读完 AGENTS.md、WORKFLOW.md、PLAN.md、PROGRESS.md、CODING_STANDARDS.md；确认 dcfb719 基线与用户已确认范围；记录近期目标、历史验证和剩余验收。
- 依赖：原讨论的初始化交接；已收到。
- 执行位置：当前统筹 worktree；初始 HEAD 为 dcfb719，detached HEAD；统筹负责记录及后续整合核对。
- 状态：已完成（2026-12-03）。
- 结果：主仓库与统筹 worktree 均为 dcfb719，祖先检查通过，初始工作区干净。WORKFLOW.md 明确记载协作与首版范围已确认。
- 证据：本任务工具输出；PROGRESS.md「提交当前基线，准备工作流专题」「真实 TUI 端到端验收」；WORKFLOW.md「可视化页面第一版」。
- 遗留：当前记录已随页面整合到主仓库；三个入口已登记，分支与提交已核对，见集成交接。

## DASH-001：本地项目可视化入口第一版

- 目标：用户可从页面找到当前目标、进展、当天成果、待处理事项与证据位置。
- 范围：严格遵循 WORKFLOW.md「可视化页面第一版」；技术和数据结构由执行任务在此范围内确定。
- 验收条件：实际项目记录；状态筛选、搜索和任务详情；按日期查看成果、学习、决定和用户待办；可追溯更新时间和来源；更新记录后刷新可见、服务重启后仍可读取；工程与学习状态分别呈现。
- 依赖：已确认的 dcfb719 协作及范围基线；执行入口正式交接已收到。
- 执行位置：执行负责人、ID 和 worktree 见上表；前端由其独立子任务推进，执行负责人整合代码。统筹负责汇总记录、协调主仓库集成和最终验收。分支与提交已核对，见集成交接。
- 状态：已完成（体验由DASH-002承接，用户已认可改版布局；历史工程证据保留）。
- 结果与遗留：实现及自动化完成，主仓库已集成；首版体验验收由 DASH-002 / dashboard-redesign 承接，保留历史工程证据，不单独推进。页面摘要通过 deferred_reason 表达此安排，仍保留待验收状态。详见下方集成交接。

## 分项验收账目

### DASH-001 实现阶段交接（2026-12-03）

来源：执行任务 `01a23c94-e523-7ef0-9529-ea376f58534e` 主动交接。基线 dcfb719；此为实现中历史交接，最终结果见下方集成交接。

- 实现：Python 标准库只读 loopback 服务与无依赖 HTML/CSS/JS；新增 `task-agent-dashboard` 命令，默认 TUI 入口保持不变。
- 记录归属：`project/records.json` 是 PLAN/PROGRESS/TASKS 的展示摘要，统筹为唯一汇总维护者；交接时按稳定任务 ID 更新摘要、来源和核对时间，不自动回写总文档。跨 worktree 更新经 Git 整合后生效。
- 来源访问：仅白名单文档预览，不公开源码或凭据静态目录；已填入三个入口 ID，不使用未经验证的深链。
- 下一验收：执行提交、页面预览、完整验证与使用说明；统筹核对摘要与总记录一致性，协调主仓库整合，再由用户验收页面体验。

| 维度 | 已有证据 | 待办 |
| --- | --- | --- |
| 代码验证 | 交付完整 102 项 Python、5 项前端测试通过；统筹复跑主仓库 6 项看板测试及静态检查通过 | 代码集成验证完成，用户体验待验收 |
| 真实模型与产物 | 已记录助手真实 TUI 报告生成、修订、连续追问、重启恢复、隔离、工具错误与同步取消；证据目录 `/tmp/task-agent-tui-e2e-20261203/`，本轮未重新检查该目录 | 用户原报告字段语义修订、真实未完成节点接续、用户终端体验；页面使用验收 |
| 学习理解 | State 到模型输入已有讲解记录，历史主题成果保留于 PROGRESS.md | State 简短设计验收；Interrupt / Resume 实验与理解验收暂缓，等待学习入口承接 |

## 下一次交接

正式交接来源为历史讨论任务于 2026-12-03 发来的消息。统筹已向执行任务同步记录归属和交付要求，并使用 wait_threads 读取一次当前状态；后续在阶段变化、阻塞和交付时核对，避免频繁查询。交付需包含验证命令和结果（含跳过）、提交、页面地址与启动方式、记录更新方式、证据和遗留事项。统筹核对 WORKFLOW.md 验收标准和可访问页面，协调主仓库集成，用户体验单列待验收。

## DASH-001 集成交接（2026-12-03T23:53:25+08:00）

执行交付分支 codex/project-dashboard，基础 dcfb719，提交 4492e18、e659e12；统筹分支 codex/project-coordination 顺序纳入为 9cff92d、f8d2ba1。主仓库 main 从干净状态快进至 f8d2ba1，未覆盖用户修改。统筹记录提交为 72772a0，本次状态同步随后单独提交。

已审阅服务、前端、测试与 docs/deliveries/dashboard-v1.md，并核对 /tmp/dashboard-tests.log 的 102 项通过结果（交付报告含 PostgreSQL 4 项、零跳过）。主仓库重新安装 editable 后，task-agent-dashboard --check、6 项看板测试、Ruff、格式检查（39 文件）、mypy（27 文件）通过。初次禁用构建隔离安装缺少 setuptools，改用 PyPI 隔离构建后成功。没有新模型调用。

主仓库运行入口：`.venv/bin/task-agent-dashboard --port 8766`，地址 http://127.0.0.1:8766；统筹已在浏览器确认实际页面加载。8765 仍为执行 worktree 的历史预览。执行方已验证搜索、筛选、详情、来源、空/错误状态、刷新与重启、桌面与窄屏；详见交付摘要。同步 JSON 后已在浏览器确认刷新读取最新状态，TASKS 来源全文可打开。

剩余：用户页面体验与初始内容核对。学习理解、原报告修订和真实未完成节点恢复独立追踪，不因页面交付而关闭。

## DASH-002 集成交接（2026-12-04T00:15:26+08:00）

执行代码 e69ed28、c116799 与摘要 69d3c0a 已纳入统筹分支（a4cf023、a84c8cb、9299c39），主仓库从干净状态快进到 9299c39，保留统筹扩展 JSON。旧 8766 服务已停止，新代码与数据同时整合后用 `.venv/bin/task-agent-dashboard --port 8766` 重启，记录校验通过。

执行交付证据见 docs/deliveries/dashboard-redesign.md；完整 106 项 Python 日志此前已核对，本次另核对最终 HTTP 日志10项通过。统筹在整合分支复跑看板10项和前端模型5项通过，Ruff、格式（40文件）、mypy（27文件）通过。完整回归及TUI验证引用执行交付结果，本轮未重复全部套件。

页面状态和 user_action 已更新为待用户体验验收；首版体验仍由本任务承接，暂缓实验不重复列入随后推进。工程通过不替代用户体验或学习理解验收。

统筹主仓库浏览器复核：8766 新首页正确展示产品里程碑、改版与 TUI 两项用户参与；随后推进仅原报告修订。任务导航只显示任务视图，改版详情含最新状态和证据；Esc 关闭后焦点返回原任务行。已检查首页桌面截图并保留页面供用户验收。

## DASH-003 集成交接（2026-12-04T00:28:11+08:00）

执行代码73830e3、cabbb00、dc8e89e、a5f2ab0在统筹分支依次为862422d、a608bdd、57568bb、dcd8c09。主仓库从干净0c1ee21快进至dcd8c09，旧8766服务先停止，代码与扩展JSON一起发布后重启，结构校验通过。

执行方完整Python109项（含PG4和看板13）无跳过，深色13组对比度最低5.10:1，完整数据桌面与390px浏览器验证见docs/deliveries/dashboard-dark.md和dashboard-roadmap.md。统筹复跑看板13、最终前端10、Ruff、格式和mypy通过；来源/字段/专题覆盖审计通过。共有V0.1七项、V0.2九项、V0.3八项、协作六项、候选五项；学习14条覆盖01～09和10补充。

本次只将新增COORD-002/003持久入队并回执，没有执行双端同步或自动调度；不承诺严格FIFO或未经验证的ChatGPT写入能力。当前DASH-003待用户深色与内容验收，学习掌握不因工程通过而改变。

统筹主服务浏览器复核：默认深色，后续筛选17项按V0.2/V0.3归组，学习14条可达；已检查RAG抽屉课程范围、学习接续与独立实现状态。新增COORD-004后总任务36项；登记本身不构成工具适配或试用通过。

## 自动接续检查点（原生批次运行中）

已集成main 1c921c4，主服务8766已重启。执行完整118 Python/12前端；统筹8队列/14 HTTP检查通过（初次socket受限，提升后通过；项目用unittest而非pytest）。B交付51cd0e1整合46c5e7a，C最终报告已入docs/deliveries/orchestrator-trial.md，脱敏证据main/runs/coord004。

- heartbeat task-agent ACTIVE，每5分钟。下一回合区分真实触发来源：仅执行任务消息不算heartbeat通过。用户不需发消息。
- **真实运行事实源**：`/home/charles/project/task-agent/runs/coordination/state.json`。批次`native-20261204`；workspace `/home/charles/.codex/worktrees/7236/task-agent/runs/native-coordination`。
- A已claim/bind/派发：attempt `3ff53b7d-4719-4cde-ba93-9a09fb391fed`；executor `01a23cc5-d100-7f71-83da-859130ef037f`。执行方被要求只完成最终回复，不主动消息唤醒。**不要重复派发A**。结果文件workspace下`result-<attempt>.json`。
- 接续：先wait_threads(timeout0)核对executor已结束，检查result和产物/日志；语义核对后用main `.venv/bin/python -m task_agent.coordination --state runs/coordination/state.json submit --attempt UUID --result FILE`。无结果且仍运行就等，不盲recover。
- 然后claim同批次，request-id用`native-20261204-claim-N`（N按已用领取ID递增），owner为统筹ID。dispatch_allowed=true才bind同executor并send_message。按任务A/B/F/D/C依赖自动选择；F仅真实Python退出7，最多2次，不修复；D预期阻塞；C独立继续。成功产物outputs/<ID>.txt精确NATIVE_<ID>_OK加LF，用排他创建。检查名native-output-check，日志evidence/<attempt>.log，结果result-<attempt>.json。已完成产物不能重写。
- CLI新进程每步本身覆盖进程重启读取；最终重放领取请求确认dispatch_allowed=false、三个成功产物各一次且F两次、D零尝试。保存汇总到main/runs/coordination/native-verification.json。UI抽查5项及F两次失败。
- 原生批次结束后处理`coord-deliveries-20261204`已授权归档批次（manifest main/runs/delivery-manifest.json）：领取→核对对应docs/deliveries报告和证据→生成workspace outputs/COORD-00N.md副本/evidence检查日志及result→submit。该批只记录此时实际交付核对，不伪造历史实现时间。C报告部分复用限制、B人工同步边界、A原生唤醒实测必须原样保留，用户验收pending。
- 所有可执行项耗尽且无运行项后暂停heartbeat task-agent（automation_update，保留prompt/rrule等字段），保存停止证据与成功/预期失败/阻塞/待用户验收汇总，更新总记录并最终交付。不要激活其他路线图任务。
