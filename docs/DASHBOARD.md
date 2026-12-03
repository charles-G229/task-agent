# 本地项目看板

网页提供只读的项目协作视图，与 Agent 执行、PostgreSQL 会话和 TUI 独立。原有 `task-agent` 默认入口保持 TUI。看板不需要模型密钥或数据库。

## 启动

从仓库根目录，在现有 Python 环境完成 editable 安装后运行：

```bash
python -m pip install -e '.[dev]'
task-agent-dashboard
# 等价入口（无需重新安装命令脚本）
python -m task_agent.dashboard
```

打开 http://127.0.0.1:8765，使用 `--port 8766` 可避开端口占用。仅绑定 IPv4 loopback。Ctrl+C 停止服务；重新启动后仍读取同一记录文件。安装包需要源码 checkout，页面资产位于 `apps/dashboard/`。

## 维护记录

唯一页面数据源为 `project/records.json`，纳入 Git。总体计划与进度仍以 `docs/PLAN.md`、`docs/PROGRESS.md` 和统筹的 `docs/TASKS.md` 为准；统筹负责汇总，执行任务交付自己的摘要。本记录是显式维护的摘要，不自动推断对话或代码状态。

交接时更新相关任务、每日记录、对话最近核对时间和顶层 `updated_at`，填写 `source` 文档路径。使用带时区 ISO 时间；历史验证在正文注明实际日期，不能用当前更新时间替代历史验证日期。未核实 ID 使用 `null`，文字注明待配置或待核对。任务状态只允许待开始、进行中、阻塞、待验收、已完成；工程验证和学习理解分别填写。

完整结构与字段见 `src/task_agent/dashboard.py` 的 Pydantic 模型。维护后执行：

```bash
python -m task_agent.dashboard --check
```

推荐先写临时文件并校验 JSON，再原子替换 `project/records.json`，最后运行上述结构校验并刷新网页。刷新会读取磁盘，不使用浏览器缓存。服务重启不会覆盖或重新生成记录。记录错误时显示错误和重试入口，不伪造空数据或成功状态。列表可以为空。

## 来源与边界

来源按钮在弹窗内显示白名单文档原文与路径，任务详情展示负责人、对话 ID、位置、验收、结果与遗留问题。ID 可用于 Codex 定位任务；当前不接入实时对话状态。未开放的文件显示明确反馈，仓库内核对其路径。

HTTP 仅提供 `/`、`/index.html`、`/app.js`、`/styles.css`、`/api/project` 与 `/api/document?path=...`。文档白名单写在服务代码中，不能通过项目 JSON 扩大；符号链接、超过 2 MiB 的文件及其他路径均拒绝。不会提供目录索引、`.env`、`api_key`、`runs/` 或任意源码文件下载。渲染内容使用文本节点；不执行 Markdown/HTML。服务只读，无 Agent 调用、自动分派或工作流编辑。无需额外前端依赖或构建步骤。

本地服务适用于个人受控机器，不作为公网服务或多人授权系统。浏览器按 Host 限制本机访问，接口不开放跨域。所有记录都可被本机用户查看，不应录入凭据。

统筹每次变更总任务卡时，同步更新 JSON 中对应稳定任务 ID 的摘要与来源；执行任务只提交交付摘要，由统筹核对合并。JSON 不回写总文档、不独立决定任务完成。不同 worktree 的文件不会实时同步，必须通过 Git 整合；页面读取启动服务所属 checkout 的记录。
