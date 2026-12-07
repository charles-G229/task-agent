# 双向记录命令

从源码 checkout 根目录先执行 `python -m pip install -e ./devtools`，工具独立于 Agent 产品包。

`python -m task_agent_devtools.handoffs --state /absolute/handoffs.json sync --file INPUT.json`

输入：request_id、binding固定project-learning、trigger为stage/manual；source_thread固定历史来源ID（不认证当前操作者）、target_thread固定已确认ChatGPT ID（可省略沿默认）。outbound和inbound可独立为空，非空项含previous（首次空字符串）、position（集成提交/已完成对话轮次）、summary、sources非空数组、category。分类为engineering/learning/decision/discussion/echo；echo还必须提供origin_id指向已发送记录。

same request/body跨stage/manual重复返回原记录；新request但两边均为当前已确认position返回no_change。previous与当前不符拒绝；存在未决同方向时需先接续该记录，不能新建ID绕过审批拒绝。程序不排序opaque轮次ID，顺序证据由读取方核对。

出站：claim --id ENTRY --request-id REQUEST；receipt --id ENTRY --attempt ATTEMPT --outcome OUTCOME --evidence 实际回读轮次或错误。confirmed后仅推进outbound位置。

入站：merge --id ENTRY --evidence 实际仓库归并提交/文件及来源，或明确忽略讨论/已知回声的核对依据。仅此后推进inbound位置，程序不会写项目任务、派发代码或宣告理解通过。

status查看部分结果；stage-done把已保存交付和同步结果关联到队列阶段事件。此接口不直接调用远端工具，pending不是已发送；partial通过两方向状态分别呈现，不隐藏失败。

## 本地接续与审计

`work`只读列出未处理阶段、可复用交付ID、通知待核对/受限状态及positions。活动助手或已授权原生heartbeat先运行`stage --queue-state PATH`补齐，再取`work`逐项核对产物、publish或复用交付、处理同步，最后stage-done；同一事件重复完成必须使用相同关联及证据。stage_result保存交付ID及同步结论；处理完成不代表通知送达。没有活动助手时不会执行，也不新增唤醒或轮询。

`review --id ENTRY --request-id REQUEST --operator ACTUAL_OPERATOR --decision continue_local|retain_restriction|reconcile_delivery --evidence TEXT`在原ID追加明确决定、实际操作者、来源、当时限制和时间。同request重放幂等，改正文拒绝。它仅是审计入口，不是解锁：开发恢复授权不代表平台审批通过，held_policy/policy_denied保留，未知/已接受送达继续核对，不产生新尝试或位置。当前没有可信平台解除接口，不宣称支持解除；限制来源及旧尝试均保留。
