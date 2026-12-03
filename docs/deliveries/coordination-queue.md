# COORD-002 开发协作队列

## 契约（实施中）

这是开发协作记录适配，不是 Agent 产品执行工具。原生 heartbeat 与 Codex 任务派发由统筹调用；CLI 不调用桌面工具、不自行执行路线图任务。

默认状态文件为 `runs/coordination/state.json`（Git 忽略），与 `project/records.json` 分离。JSON 原子替换并 fsync，独立 flock 文件串行化修改。显式授权 manifest 定义批次 ID、请求 ID、授权说明、工作目录和有序任务；任务有稳定请求 ID、依赖、验收文件/检查、最大尝试数（默认2）、重试是否安全（默认false）以及用户验收要求。拒绝循环依赖及重复 ID。

CLI：`python -m task_agent.coordination --state PATH init --manifest FILE`；`claim --batch ID --request-id ID --owner TEXT`；`bind --attempt ID --executor-id ID`；`submit --attempt ID --result FILE`；`recover --attempt ID --reason TEXT --stopped`；`review --batch ID --task ID --decision accepted|rejected --note TEXT`；`status`。每次 stdout 输出一个 JSON，错误非零退出。

claim 全局单并发，只领取显式批次中依赖成功的任务。同一领取请求重放返回原尝试且 `dispatch_allowed=false`，不能据此再次派发。attempt_id 是 UUID；任务 request_id 跨批次去重。成功依赖以工程验证为准，用户验收独立保留。失败只有显式 retry_safe=true 才允许有限重试；失败依赖阻塞，独立项继续。无可执行时输出明确原因。

submit 保留变更、验证（passed/failed/skipped/not_run）、错误、下一步、提交与文件/脱敏日志路径及SHA256；成功必须满足manifest规定检查及产物，核对文件内容hash和Git提交存在。证据校验代表内容存在且与提交声明一致，不能替代用户体验或语义验收。失败必须有错误说明。终态结果相同重交幂等，冲突拒绝。

崩溃/重启不会自动重领running任务。先查原执行任务及副作用；有完整结果用submit补交。确认外部执行已停但结果不确定时recover持久标为blocked，保留人工接续理由，不盲目重试。不能承诺任意外部副作用exactly-once。

只读页面 `/api/coordination` 返回 `{schema_version:1, updated_at, batches:[...]}`。每批含 `id,request_id,title,authorization,workspace,created_at,tasks`；每任务含 `id,request_id,title,instructions,depends_on,max_attempts,retry_safe,required_artifacts,required_checks,requires_review,status,blocked_reason,user_acceptance,review_note,attempts`；尝试含 `id,claim_request_id,number,owner,executor_id,started_at,ended_at,status,result`。结果含 `status,changes,validation:[{name,status,exit_code,evidence:[{path,sha256}]}],artifacts:[{path,sha256}],commits,error,next_step,verified_at`。状态英文 pending/running/succeeded/failed/cancelled/blocked，验收 pending/not_required/accepted/rejected。空记录正常，读取异常显示独立错误，不影响原看板。

## 验证与交付

实施中，最终测试、演示与提交证据待补充。
