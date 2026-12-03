# 完整路线与学习来源审计

本次核对时间：2026-12-04T00:23:43+08:00（北京时间）。由项目统筹维护；不是实时对话状态。目的为补齐看板展示，不代表授权立即实施全部规划。

## 证据范围与优先级

读取当前主仓库 PLAN、PROGRESS、TASKS、WORKFLOW，并使用 Codex read_thread 回读 ChatGPT 学习项目：00～04 各最近3轮，05～09各最近1轮，10最近1轮。01的长总结、00长规划与部分示例存在截断或内容引用占位符；未声称读完全部历史，不据不可见代码或附件推断掌握程度。此前文档与最新可见对话交叉核对，没有把助手建议直接当用户验收。

优先采用最新用户明确决定；本地工程进度以新近验证记录为准，学习状态以已记录的用户确认和专题最近摘要为准。历史学习对话落后于代码实现时分别记录，不能将待接入的旧清单覆盖已验证的PostgreSQL成果。

## 关键取舍

- 用户最新反馈认可当前布局，默认改深色并补齐任务和学习；覆盖先前要求视觉返工的中间反馈。四视图视觉基线保留，新增内容/主题另行验收。
- 01和02依据00与本地正式基线标为已建立基线，不因01旧消息仍建议Client实验重新开启整门课程。
- 03最新用户收敛为Session/Checkpoint、State到Context与最小Interrupt实验；State只补简短设计验收。多Task/五字段Schema/Artifact版本/跨存储一致性是候选，不列近期必做。
- PostgreSQL持久化、真实TUI恢复/隔离已有工程证据；用户终端体验、完整机制解释和真实未完成节点接续仍独立待验收。Interrupt仍暂缓。
- 04最新专题摘要明确Message Roles基础验收通过，下一节是System Prompt设计；Template随后推进。修正本地旧摘要的“Roles待验收、下一项直接Template”。其余Context/History/Memory不能推断已掌握。
- 05～08仅建立地图/范围，暂无正式专题学习验收。06旧规划的可信脚本/脚本白名单过渡方案被2026-12-03本地用户决定撤销；直接采用V0.2执行工具+Sandbox，不恢复固定脚本注册表或独立本机执行器。
- 09继续Exception Handling收尾：Handler/Middleware关系、响应开始后的异常；Routing/Request/Pydantic/异步部分学习。Docker适当前置，PostgreSQL代码接入不代表数据库知识完整验收。
- Redis按缓存/限流实际需要接入；Kafka/Kubernetes、复杂多Agent、Runtime/Scheduler属候选或后置学习，不是MVP新增硬依赖。
- 10已建立并讨论MCP/Skills/Tools面试问题；没有综合面试通过证据。00负责规划，不混作技术能力课程。
- 自动化测试、助手真实模型运行、用户体验和学习理解四类证据分开；本次资料整理不生成新的模型运行或技术验收结论。

## 对话来源

| 专题 | 对话及核对范围 | 最近可见结论 |
| --- | --- | --- |
| 00 | [00｜学习规划与进度管理](https://chatgpt.com/c/6b03e59f-92b8-83ec-aebb-ad182b565fdb) | 最近3轮：正式规划、专题组织、MCP与Skills/Tools讨论；旧执行过渡方案已被本地更新覆盖 |
| 01 | [01｜LLM 基础与模型协议](https://chatgpt.com/c/6b05515b-5238-83ec-b270-243682ef5225) | 最近3轮：阶段总结/文档；长文截断，基线状态取00及本地已确认记录 |
| 02 | [02｜Agent Architecture & Agent Loop](https://chatgpt.com/c/6b03e9d4-eb58-83ec-a07c-ea3a8a6a74e0) | 最近3轮：Choice层级与Checkpoint/Thread补充，核心完成状态取正式基线 |
| 03 | [03｜LangGraph](https://chatgpt.com/c/6b100871-2414-83ec-b4a7-a48e2901c0a6) | 最近3轮：最新用户收敛三项，覆盖较早五字段Schema实施清单 |
| 04 | [04｜Prompt & Context Engineering](https://chatgpt.com/c/6b0f77b0-5ccc-83ec-b1e5-6dcc3159b2c1) | 最近3轮：Roles基础验收通过，System Prompt待继续 |
| 05 | [05｜RAG](https://chatgpt.com/c/6b100dfe-d430-83ec-9ffd-143c15145c38) | 最近1轮：路线建立，尚未正式学习 |
| 06 | [06｜Agent Engineering & Harness](https://chatgpt.com/c/6b100e0a-00e4-83ec-9c25-b6c41bedd1e9) | 最近1轮：能力地图待确认；执行路线以本地后续决定修正 |
| 07 | [07｜MCP & Multi-Agent](https://chatgpt.com/c/6b100e14-a114-83ec-adaf-e5841084c854) | 最近1轮：地图建立，MCP优先，Multi-Agent后置 |
| 08 | [08｜Evaluation & Observability](https://chatgpt.com/c/6b100e4c-9b20-83ec-8553-664349b1f8d5) | 最近1轮：地图建立，待E01；没有检查代码的早期建议不当工程事实 |
| 09 | [09｜Python Backend](https://chatgpt.com/c/6b0a72e8-c008-83ec-9c57-97191275e8de) | 最近1轮：更新范围及FastAPI异常处理收尾断点 |
| 10 | [10｜面试训练与能力评估](https://chatgpt.com/c/6b0a6d3e-b1e4-83ec-a4b6-965e9f92b5bb) | 最近1轮：MCP/Skills/Tools面试答法，未见综合验收 |

## 工程任务覆盖映射

规划性质与任务状态是不同维度：“近期/后续/候选”不新增任务状态。暂缓用独立原因；已完成折叠。首页只显示近期未完成事项，完整范围在任务页按里程碑和规划性质查询。任务卡精确验收、依赖、执行位置及四维状态保存在 project/records.json，以下稳定ID供对照。

| 里程碑 | ID | 交付内容 | 规划性质 |
| --- | --- | --- | --- |
| 项目协作 | dashboard-redesign | 项目看板四视图改版 | 近期 |
| 项目协作 | dashboard-v1 | 本地项目可视化第一版 | 近期 |
| V0.1 | workspace | Workspace 与通用文件工具 | 近期 |
| V0.1 | tui-checkpoint | TUI、多轮与 PostgreSQL 恢复 | 近期 |
| V0.1 | report-fix | 原练习报告字段语义修订 | 近期 |
| V0.1 | interrupt | 03：Interrupt / Resume 最小实验 | 近期 |
| 项目协作 | collaboration | 项目统筹与学习交流入口 | 近期 |
| 项目协作 | dashboard-completeness | 深色默认主题与完整任务/学习路径 | 近期 |
| V0.1 | v01-context | 基础 Context 与模型输入链路核对 | 近期 |
| V0.1 | v01-evaluation | V0.1 报告与证据评测收尾 | 近期 |
| V0.1 | pending-resume | 真实未完成节点接续验证 | 近期 |
| V0.2 | v02-rag | 文档解析与 RAG 证据链 | 后续 |
| V0.2 | v02-mcp | MCP 外部信息接入 | 后续 |
| V0.2 | v02-skills | Skills 发现与按需加载 | 后续 |
| V0.2 | v02-context | Context 预算与历史管理 | 后续 |
| V0.2 | v02-memory | 基础跨会话 Memory 实验 | 后续 |
| V0.2 | v02-planning | 必要 Planning 与任务进度 | 后续 |
| V0.2 | v02-sandbox | Sandbox 执行与资源边界 | 后续 |
| V0.2 | v02-analysis | 真实数据计算、图表与研究报告 | 后续 |
| V0.2 | v02-api | 基础 FastAPI 入口与服务化接入 | 后续 |
| V0.3 | v03-async | 异步执行、SSE 与任务生命周期 | 后续 |
| V0.3 | v03-api-data | 用户/会话/任务/产物 API 与业务持久化 | 后续 |
| V0.3 | v03-auth | 用户与会话授权 | 后续 |
| V0.3 | v03-workspace | Workspace 隔离与执行可靠性 | 后续 |
| V0.3 | v03-recovery | 恢复、幂等与副作用实验 | 后续 |
| V0.3 | v03-deploy | Compose 部署与最小 Web | 后续 |
| V0.3 | v03-evaluation | 质量回归与可观测性完善 | 后续 |
| V0.3 | v03-career | 求职交付、失败案例与面试材料 | 后续 |
| 按需扩展 | candidate-state | 多 Task、五字段 State 与 Artifact 版本 | 候选 |
| 按需扩展 | candidate-redis | Redis 缓存/限流与进阶基础设施 | 候选 |
| 按需扩展 | candidate-multiagent | Subagent 与复杂多 Agent 协作 | 候选 |
| 按需扩展 | candidate-runtime | 高级 Runtime、Scheduler 与 Recovery | 候选 |
| 按需扩展 | candidate-dashboard | 页面 Agent 调用与自动工作流 | 候选 |

新增协作需求COORD-002（轻量队列）、COORD-003（双端阶段交接）作为35项总任务中的两项，持久卡片见records，排队索引见TASKS；不改变上表33项路线覆盖。

## 学习内容完整性

01～09全部独立可定位，03补Session/Checkpoint、State/Context、Interrupt三项；04分别保留已通过的Roles和待推进课程；09区分当前FastAPI断点与数据库/Docker/Redis后续。10作为跨专题面试验收补充。详情包含完整P0/P1/P2范围、下一步、工程实现、自动化、用户体验、理解状态、来源及核对时间。课程清单表示范围，不表示全部已学，也不等于近期全部实施。

页面学习“当前停留”表示各专题已记录断点，不承诺所有主题同时开展。首页只提供有限接续点，完整专题在学习路径查看。后续具体教学仍遵循一次一个明确问题，不提前展开。

## 当前缺口

深色与完整数据展示需执行负责人验证并由统筹集成，用户仍需核对新增主题可读性与记录准确性。旧历史记录中的测试数量、旧任务状态保留其日期；本审计不将历史数字表述为实时测试结果。
