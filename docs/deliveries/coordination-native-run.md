# COORD-002/003/004 原生自动批次最终交接

2026-12-04，统筹整合；实现负责人01a23c94-e523-7ef0-9529-ea376f58534e，双端交接与原生验收执行负责人01a23cc5-d100-7f71-83da-859130ef037f，Orchestrator子代理orchestrator_fit。实现、交接、试用已按独立worktree/临时目录并行完成；队列验收使用一个执行任务串行避免副作用冲突。

1. **任务ID**：COORD-002、COORD-003、COORD-004。工程交付及本批次处理完成，用户核对待验收。
2. **结果**：显式授权manifest→持久claim/bind→原生任务派发→独立证据核对→submit→继续下一项实际跑通。主页面新增执行批次；交付归档与路线图分离。三项交付结果已持久保存，失败未改为成功。
3. **验证**：执行完整118 Python（PG4、队列8、HTTP14）、前端12、静态/浏览器通过；统筹8队列/14HTTP集成检查通过。首次误用pytest因项目无该模块失败，改正确unittest命令；HTTP受限socket失败，经提升后14项通过。原生heartbeat真实唤醒、实际失败继续、重放拒绝、页面结果与刷新通过，详见下表。没有新增产品真实模型体验或学习通过结论。
4. **阻塞/决定**：没有剩余可执行项。验收F受控失败、D依赖阻塞按设计保留；3项实际交付用户验收pending。Orchestrator部分复用，外部依赖门控/恢复决定边界保留；ChatGPT直接访问本地仓库、远端自动幂等、长期减负效果未验证。
5. **下一步**：用户查看页面和交付；新授权批次需重新登记并启用heartbeat，不自动激活V0.2/V0.3、候选或暂缓Interrupt。临时heartbeat `task-agent` 已PAUSED，运行/待执行均0，不空转。
6. **证据**：主页面 http://127.0.0.1:8766；本地事实源 `/home/charles/project/task-agent/runs/coordination/state.json`；同目录native-verification.json、stop-verification.json及native-evidence备份；三份归档产物与日志在main/runs/coordination-deliveries；Orchestrator脱敏证据main/runs/coord004。完整日志在执行任务或本地文件，不提交runs到Git。

## 真实唤醒和依赖链

原生heartbeat `task-agent` 在 **2026-12-03T16:51:52.336Z**（北京时间12月4日00:51:52）触发本统筹任务。首项A先前于16:45:39Z持久领取并派发，执行任务已结束，未发送统筹通知；此次接续来源是实际heartbeat通知，而非用户追问或执行方消息。统筹读取已保存结果，独立检查精确字节，再submit并领取B，后续在同回合继续。

| 项 | 依赖 | 终态 | 尝试数 | 实际证据 |
| --- | --- | --- | --- | --- |
| A | 无 | succeeded | 1 | 排他创建NATIVE_A_OK加LF，精确字节/哈希核对 |
| B | A工程通过 | succeeded | 1 | A结果submit后才派发，前置字节及B产物通过 |
| F | 无 | failed | 2 | 每次独立Python真实退出7，CONTROLLED_NATIVE_FAILURE及错误/日志/hash保留 |
| D | F | blocked | 0 | CLI依赖检查阻塞，未派发、无产物 |
| C | 无 | succeeded | 1 | F次数耗尽后继续；排他创建/字节通过，A/B哈希未改变 |

每次CLI独立进程重读同一状态；A跨统筹闲置仍只执行一次。最终重复claim-1返回request_replay、dispatch_allowed=false，没有重复派发。新claim返回no_runnable。原生运行5次尝试、3成功/1失败/1阻塞，属于符合预期的混合结果，不声称全部成功。未知外部副作用仍须保守blocked恢复，不能推广为任意外部动作exactly-once。

## 交付归档批次与停止

`coord-deliveries-20261204`按COORD-004、003、002核对报告、实际证据及未验证边界，再保存三个成果副本、检查日志/hash和结果。记录的是当前交付核对/归档执行时间，没有伪造此前实现开始时间。三个结果succeeded，user_acceptance均pending；报告内限制原样保留。

确认两批均无pending/running后，调用原生automation_update暂停task-agent，并读取其automation.toml确认PAUSED，写stop-verification.json。停止方式为同一工具更新该ID，保持其提示词及计划字段；未建立绕过原生机制的后台轮询或系统cron。

主服务只读浏览器抽查由实现负责人完成：2批次、原生5次尝试、F双失败原因/日志路径/hash、D零尝试阻塞、交付3待验收均可定位；刷新保留、无错误，无需代码修复。证据 `/tmp/coordination-main-browser.md`。此前完整浏览器覆盖390px及损坏状态恢复，见coordination-queue交付；此次不重复全部流程。

## 能力边界

当前是原生Codex任务/heartbeat配合项目最小持久CLI，不是独立后台调度平台。原生唤醒依赖所在应用/主机的调度环境，本次已实测，不承诺离线持续执行。当前CLI全局单运行；多个实现负责人的并行与队列执行并发分别表述。页面只读结果，不提供任意日志读取或任务执行入口。

详细实现测试、双端交接、Orchestrator版本/成本/试用边界分别见同目录coordination-queue.md、stage-handoff.md、orchestrator-trial.md。总记录见TASKS与records；本文件为交付证据。
