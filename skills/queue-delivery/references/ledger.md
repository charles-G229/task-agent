# 本地账本接口

从源码checkout根目录使用editable环境，示例 `python -m task_agent.handoffs --state /home/charles/project/task-agent/runs/coordination/handoffs.json COMMAND`。原队列使用 `python -m task_agent.coordination`。所有新helper只做本地记录，不发送消息。

publish --file JSON 必需字段：request_id、task_id、batch_id、attempt_id、owner、goal、capability、entrypoints数组、validation对象（passed/failed/skipped/not_run四个数组）、limitations数组、next_step、evidence数组、execution(succeeded/failed/blocked/cancelled/partial)、scope_result(complete/partial/blocked)。user_acceptance默认pending，不可由此接口标accepted。kind为project/controlled_test/batch_summary。版本按batch_id/task_id追加，同请求不同正文拒绝，同最新正文换请求ID也不创建新版本。

已存在明确审批拒绝且本次不允许再发送时，hold --id ENTRY --reason 实际拒绝来源，记录held_policy且不伪造通知尝试。此状态无自动重试边。

claim --id ENTRY --request-id REQUEST 返回dispatch_allowed和attempt.id。不获得许可不发送。payload完整正文和marker可用于形成短通知。

receipt --id ENTRY --attempt ATTEMPT --outcome confirmed|sent_unconfirmed|retryable_failure|policy_denied|unknown --evidence TEXT。evidence必须包含实际工具结果、目标轮次或故障证据；禁止为测试真实发送伪回执。错误/截断/缺分页不是成功回读。

stage --queue-state PATH 扫描终态尝试并补齐唯一事件，不启动模型。stage-done --id EVENT --delivery DELIVERY --sync-evidence TEXT 关联已保存交付与同步结论；不等同外发成功。status读取所有记录。UI：本地看板→执行批次→成果版本与同步记录，详情包含完整payload和通知尝试。

所有命令采用锁、原子替换及fsync；只存脱敏摘要/必要代码片段，不搬入密钥或完整运行日志。大小上限8MiB，满时保留旧状态并失败；不要静默清历史。命令退出2表示操作未完成，先核对再处理。远端通信与本地commit之间没有跨系统事务。
