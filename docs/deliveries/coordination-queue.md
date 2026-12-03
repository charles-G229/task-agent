# COORD-002 开发协作队列

## 契约

这是开发协作记录适配，不是 Agent 产品执行工具。原生 heartbeat 与 Codex 任务派发由统筹调用；CLI 不调用桌面工具、不自行执行路线图任务。

默认状态文件为 `runs/coordination/state.json`（Git 忽略），与 `project/records.json` 分离。JSON 原子替换并 fsync，独立 flock 文件串行化修改。显式授权 manifest 定义批次 ID、请求 ID、授权说明、工作目录和有序任务；任务有稳定请求 ID、依赖、验收文件/检查、最大尝试数（默认2）、重试是否安全（默认false）以及用户验收要求。拒绝循环依赖及重复 ID。

CLI：`python -m task_agent.coordination --state PATH init --manifest FILE`；`claim --batch ID --request-id ID --owner TEXT`；`bind --attempt ID --executor-id ID`；`submit --attempt ID --result FILE`；`recover --attempt ID --reason TEXT --stopped`；`review --batch ID --task ID --decision accepted|rejected --note TEXT`；`status`。每次 stdout 输出一个 JSON，错误非零退出。

claim 全局单并发，只领取显式批次中依赖成功的任务。同一领取请求重放返回原尝试且 `dispatch_allowed=false`，不能据此再次派发。attempt_id 是 UUID；任务 request_id 跨批次去重。成功依赖以工程验证为准，用户验收独立保留。失败只有显式 retry_safe=true 才允许有限重试；失败依赖阻塞，独立项继续。无可执行时输出明确原因。

submit 保留变更、验证（passed/failed/skipped/not_run）、错误、下一步、提交与文件/脱敏日志路径及SHA256；成功必须满足manifest规定检查及产物，核对文件内容hash和Git提交存在。证据校验代表内容存在且与提交声明一致，不能替代用户体验或语义验收。失败必须有错误说明。终态结果相同重交幂等，冲突拒绝。

崩溃/重启不会自动重领running任务。先查原执行任务及副作用；有完整结果用submit补交。确认外部执行已停但结果不确定时recover持久标为blocked，保留人工接续理由，不盲目重试。不能承诺任意外部副作用exactly-once。

只读页面 `/api/coordination` 返回 `{schema_version:1, updated_at, batches:[...]}`。每批含 `id,request_id,title,authorization,workspace,created_at,tasks`；每任务含 `id,request_id,title,instructions,depends_on,max_attempts,retry_safe,required_artifacts,required_checks,requires_review,status,blocked_reason,user_acceptance,review_note,attempts`；尝试含 `id,claim_request_id,number,owner,executor_id,started_at,ended_at,status,result`。结果含 `status,changes,validation:[{name,status,exit_code,evidence:[{path,sha256}]}],artifacts:[{path,sha256}],commits,error,next_step,verified_at`。状态英文 pending/running/succeeded/failed/cancelled/blocked，验收 pending/not_required/accepted/rejected。空记录正常，读取异常显示独立错误，不影响原看板。

## 验证与交付

实现提交：cd3e07c（契约）、9d4a68e（前端）、6f807a7（核心与验证）；基础main f26e2c4。统筹维护总记录，本任务未编辑PLAN/PROGRESS/TASKS/records。Orchestrator适配调查仍由统筹并行推进；该工具原生依赖门控未验证为可用，本交付不扩展为复杂调度平台。

- 完整Python 118项通过，无跳过，含PostgreSQL4、队列8、看板HTTP14。完整日志 `/tmp/coordination-queue-tests.log`。
- 前端12项模型测试、JavaScript语法、Ruff、格式（48文件）、mypy（29文件）通过。
- 真实CLI演示每次操作均新建进程；实际工作子进程创建A/B/C产物、独立验证子进程核对内容与副作用次数，F真实退出7共两次，D零尝试阻塞；终态3成功/1失败/1阻塞，累计5次尝试，成功项用户验收待确认。
- 重放init/claim/submit不新增尝试；写产物后、提交结果前重新启动CLI仍报告running，补交原尝试后继续；最终重新启动claim返回no_runnable。并发回归12个独立进程从空闲状态领取仅1个获准，真实演示另有8个竞争调用均无重复执行。
- 原子提交异常回滚、坏JSON拒绝、符号链接/越界路径/错误hash拒绝、失败依赖传播、未明确安全重试不重试均有回归。缺日志、未绑定执行者、缺必需检查或跳过检查均不能提交成功。
- 独立审查发现Bearer/JSON/env凭据遗漏后已修复；增加带空格密码/DSN与幂等回归。复核无剩余阻断。浏览器发现批次模块缺导入后已修复；失败/运行中不计入待用户验收汇总。
- 浏览器已检查真实批次顺序、3成功/1失败/1阻塞、A成功证据、F两次失败详情、390px深色窄屏；损坏队列返回503时保留旧批次并明确错误，原项目记录正常，恢复后刷新重新显示。重启服务仍读同一终态。执行预览8767，未修改主预览8766。

未执行：真实模型/新产品任务、原生heartbeat唤醒与工具派发（由统筹另行实测）；未宣称用户已验收。F是预期受控失败，测试套件没有未修复失败。

## 精确命令与样例

所有命令从仓库根目录执行，使用editable Python环境；未重新安装入口时用模块方式。新console入口为 `task-agent-coordination`。

```bash
python -m task_agent.coordination --state /absolute/state.json init --manifest /absolute/manifest.json
python -m task_agent.coordination --state /absolute/state.json claim --batch BATCH --request-id STABLE_CLAIM --owner COORDINATOR
python -m task_agent.coordination --state /absolute/state.json bind --attempt UUID --executor-id CODEX_TASK_ID
python -m task_agent.coordination --state /absolute/state.json submit --attempt UUID --result /absolute/result.json
python -m task_agent.coordination --state /absolute/state.json status
# 仅在已核对外部执行停止且无法安全补交原结果时：
python -m task_agent.coordination --state /absolute/state.json recover --attempt UUID --stopped --reason '核对结果与待人工处理事项'
# 仅记录真实用户明确决定，note注明来源：
python -m task_agent.coordination --state /absolute/state.json review --batch BATCH --task TASK --decision accepted --note '用户确认的来源'
```

`claim`返回的`dispatch_allowed=true`是本次唯一派发许可；`false`时不要派发。`reason=running`先查对应执行任务；`request_replay`查原attempt，不能重复发送；`no_runnable`停止本批次推进。锁忙返回2，使用相同request_id重试。owner、attempt与返回workspace应随派发传给执行任务，异步创建中的clientThreadId不可冒充最终executor_id；取得真实执行任务ID再bind。任务停止不等于工程成功：负责人核对产物语义、实际验证和失败/跳过后，再提供结果文件。副作用结果不确定时不自动重试。

manifest中required_artifacts必须为workspace下的 `outputs/` 相对路径；验证证据必须为 `evidence/` UTF-8脱敏日志，单文件至多8MiB，不接受符号链接和隐蔽/凭据路径。SHA256必须与实际文件一致；成功的必需检查须passed、退出码0且有日志。Git证据只接受在workspace仓库可验证的完整40位commit SHA。证据只在提交时核对完整性，文件后续改变不代表原证据仍有效；重要交付应保留独立不可覆盖的日志和产物。检查语义由执行负责人/统筹承担，不能任意声明passed就视作用户验收。

字符串至多6000字符，状态总大小至多8MiB；常见凭据在状态和CLI输出落盘前脱敏，含凭据的验证日志拒绝接收（需先提供脱敏副本）。不提供日志内容HTTP接口；页面仅展示路径/hash。检测并不能识别所有秘密，不应把凭据写入批次、错误或证据。恢复blocked为保守终态，后续修复用新的明确授权请求，保留旧失败证据。

真实样例全部位于本执行worktree的 `runs/coordination/demo-workspace/`（本地数据，不提交Git）：`manifest.json`、`result-*.json`、`verification.json`、`cli-transcript.json`、`outputs/`与`evidence/`。状态在 `runs/coordination/state.json`。绝对根路径：`/home/charles/.codex/worktrees/6cca/task-agent/`。工作目录、批次ID和每项请求ID应在新原生批次重新指定，不复用演示ID。

可重现演示（新目录必须不存在，脚本拒绝覆盖旧产物）：

```bash
python scripts/demo_coordination_queue.py --directory /tmp/coord002-new-demo --state /tmp/coord002-new-state.json --batch coord002-new-demo
```

演示脚本仅是COORD-002验收夹具，不是Agent产品固定脚本注册表或通用执行器。页面默认读取启动checkout的runs状态；显式共享状态可用 `python -m task_agent.dashboard --port 8767 --coordination-state /absolute/state.json`。该参数由启动者设置，浏览器不能指定任意文件。
