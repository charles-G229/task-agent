# 双向记录命令

`python -m task_agent.handoffs --state /absolute/handoffs.json sync --file INPUT.json`

输入：request_id、binding固定project-learning、trigger为stage/manual；source_thread固定统筹ID、target_thread固定已确认ChatGPT ID（可省略沿默认）。outbound和inbound可独立为空，非空项含previous（首次空字符串）、position（集成提交/已完成对话轮次）、summary、sources非空数组、category。分类为engineering/learning/decision/discussion/echo；echo还必须提供origin_id指向已发送记录。

same request/body跨stage/manual重复返回原记录；新request但两边均为当前已确认position返回no_change。previous与当前不符拒绝；存在未决同方向时需先接续该记录，不能新建ID绕过审批拒绝。程序不排序opaque轮次ID，顺序证据由读取方核对。

出站：claim --id ENTRY --request-id REQUEST；receipt --id ENTRY --attempt ATTEMPT --outcome OUTCOME --evidence 实际回读轮次或错误。confirmed后仅推进outbound位置。

入站：merge --id ENTRY --evidence 实际仓库归并提交/文件及来源，或明确忽略讨论/已知回声的核对依据。仅此后推进inbound位置，程序不会写项目任务、派发代码或宣告理解通过。

status查看部分结果；stage-done把已保存交付和同步结果关联到队列阶段事件。此接口不直接调用远端工具，pending不是已发送；partial通过两方向状态分别呈现，不隐藏失败。
