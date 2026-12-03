# COORD-004：Agent Orchestrator 小范围试用

## 1. 任务与结论

固定官方版本 **v0.15.9**，commit `b9504148a7f87ec8e3f1ba7284870dfe63bfe406`，CLI build `2026-12-02T17:39:51Z`。建议**部分复用**：现有环境可运行，隔离工作目录、Codex会话持久化及恢复均有真实证据；项目授权清单、依赖门控和工程验收仍需外部协调。此次没有迁移平台或实现复杂调度器。

## 2. 结果与改动

在 Linux x64 下载官方 AppImage，仅解包至 `/tmp/coord004-runtime`；源码固定在 `/tmp/coord004-agent-orchestrator`。未安装系统软件、购买订阅、增加凭据或修改主项目。

复用已有 Codex CLI 0.153.4、ChatGPT登录、default权限、默认模型。官方包自带tmux；doctor通过。GitHub/GitLab凭据未配置，本次本地试用无需使用。源码构建需要Go 1.27.4，本次直接使用发布二进制。

项目 `/tmp/coord004-sample`，三个独立会话 `coord004-sample-1/2/3`，工作目录位于 `/tmp/coord004-state/data/worktrees/coord004-sample/`。A生成精确文本，B在外部验收A后生成文本，C先受控失败，后在原会话恢复并生成文本。没有PR或产品代码提交。

## 3. 验证

| 场景 | 实测结果 | 边界 |
| --- | --- | --- |
| 连续三任务无遗漏/重复 | 持久会话恰好3个，A/B/C各一项；三个最终产物独立精确字节检查通过 | 证明本次派发与重启没有重复会话；未证明重复spawn请求幂等 |
| B依赖A验收 | 外部执行者先验证A字节，再派发B，未提前运行B | `spawn --depends-on`实际报unknown flag；检查spawn flags与Automation结构未发现dependsOn字段。此门控不是已验证的原生DAG能力，也不推断所有内部接口都不支持 |
| 受控失败及重启接续 | C执行一次assert失败，exit=1，标记COORD004_CONTROLLED_FAILURE；重启后失败记录保留，resume-agent返回native；一次明确恢复指令后成功 | 工具负责持久化及原生恢复；外部执行者负责定位、重启、恢复决定与指令，未验证自动重试 |
| 自述完成与工程验收区分 | C失败时也处于idle/ready；失败exit1持续保留，最终文件另行独立验收 | idle或Agent自述不等于验收通过；本次未进行产品级代码审查 |

C恢复使用稳定 `client-message-id=coord004-recovery-1`，产物采用排他创建。随后查询同一投递回执返回已接受、状态不变，没有再派发turn。此举验证回执查询，不等同网络故障下副作用exactly-once。首次查询漏传`--steer`导致本地参数错误，纠正后成功，没有模型执行。

**实际用户介入或搬运消息：0次。** 外部执行协调仍承担A验收/B放行、C恢复操作、最终产物检查。没有把这些操作归功于工具自动调度。

## 4. 限制与待决定

官方在线CLI文档与该固定发布版存在差异：实测`serve`、`task`命令不存在，使用`daemon`成功启动。集成应锁定版本并使用实际`--help`。

本地许可Apache-2.0；模型消耗取决于现有账号。A工具返回usage总量39745（input 39501、cached 19584、output 244）；其余会话usage保留于脱敏摘要。**实际货币成本未知**，没有把usage换算为账单，也未购买额度。

无需把该工具判为不可用，也不足以直接认定原生自动依赖队列满足全部要求。建议当前轻量持久队列与原生heartbeat继续承担已授权批次；未来扩大复用前补充原生依赖接口与重复请求、网络故障的专项试验。

## 5. 启动、停止与下一步

隔离配置与命令（已实际采用）：

```sh
export AO_DATA_DIR=/tmp/coord004-state/data
export AO_RUN_FILE=/tmp/coord004-state/running.json
export AO_PORT=18766
export AO_TELEMETRY_EVENTS=off
export AO_TELEMETRY_REMOTE=off
AO=/tmp/coord004-runtime/squashfs-root/resources/daemon/ao
$AO daemon
# 另一个终端使用相同配置：
$AO project add --id coord004-sample --path /tmp/coord004-sample --default-branch main --worker-agent codex
$AO spawn --project coord004-sample --name '<任务名>' --agent codex --mode chat --permission default --prompt '<限定任务>'
$AO session get '<会话ID>' --json --transcript 4 --cap 500
$AO session exit-agent '<会话ID>' --json
$AO stop --json
```

首次受限环境禁止本地socket，批准升级后才成功启动；没有绕过权限。最终所有试用Agent已退出、daemon状态stopped；未创建任何Orchestrator周期自动化。临时状态和产物仅保留供归档。

下一步由统筹归档结果并在页面展示，不自动扩展试用范围。

## 6. 证据

脱敏证据目录 `/tmp/coord004-evidence/`，供统筹归档至 `runs/coord004/`：

- `verification.json`：真实检查与限制，所有列出的检查通过。
- `doctor-summary.json`：安装、认证可用性与环境检查摘要。
- `session-summary.json`：会话ID、状态、命令退出码、失败标记与usage，不含完整对话。
- `artifacts.json`：精确字节检查、大小及SHA-256。
- `command-results.json`：实际命令不支持记录、回执与停止状态。

未复制完整原始transcript、密钥、隐藏配置或账号资料。

官方依据：[固定版本发布](https://github.com/OrchestratorInc/agent-orchestrator/releases/tag/v0.15.9)、[安装](https://docs.orchestrator.inc/installation/)、[CLI](https://docs.orchestrator.inc/cli/)、[Codex接入](https://docs.orchestrator.inc/plugins/agents/codex/)、[许可与费用](https://docs.orchestrator.inc/faq/)。源码核对：固定commit下`backend/internal/cli/spawn.go`、`backend/internal/domain/automation.go`、`backend/internal/service/automation/scheduler.go`；最后一处有completion evidence判断，不能把产品描述成一律按idle成功。
