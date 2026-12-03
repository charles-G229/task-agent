# 本地项目可视化第一版交付

2026-12-03（北京时间）。基础版本 dcfb719，执行分支 `codex/project-dashboard`，工作目录 `/home/charles/.codex/worktrees/6cca/task-agent`。实现、自动化及浏览器检查完成，用户体验和统筹集成待验收。总体 PLAN / PROGRESS / TASKS 未修改，由统筹汇总。

## 交付与启动

本地预览 http://127.0.0.1:8765 已在 Codex 面板打开，服务读取本执行 worktree。主仓库 `/home/charles/project/task-agent` 尚待统筹整合，不能将当前预览误认为主仓库运行版本。

标准入口：在目标 checkout 激活其 editable 安装环境，执行 `task-agent-dashboard` 或 `python -m task_agent.dashboard`。本执行 worktree 复用主项目已安装依赖，未更改主项目 editable 绑定，实际启动命令为：

```bash
cd /home/charles/.codex/worktrees/6cca/task-agent
PYTHONPATH=src /home/charles/project/task-agent/.venv/bin/python -m task_agent.dashboard
```

服务仅监听 127.0.0.1，默认 8765，可通过 `--port` 更改。独立命令保留原 Agent/TUI 行为，不需要模型或数据库。

- 前端：`apps/dashboard/`，无新增前端依赖或构建步骤。
- 服务、结构校验与白名单：`src/task_agent/dashboard.py`。
- 持久化记录：`project/records.json`，schema_version=1，纳入 Git。
- 自动化：`tests/test_dashboard.py`。
- 维护说明：`docs/DASHBOARD.md`，README 增加入口。

页面包含目标、里程碑完成条件、下一步、五种任务状态、中文搜索、任务完整详情、每日日期筛选、对话分工、学习理解和成果来源预览。来源文档以纯文本呈现。任务 ID 显示供复制定位，没有未经验证的应用跳转。

## 验证结果

| 验证 | 本次结果 |
| --- | --- |
| Python 完整 unittest | 102 项通过，0 失败、0 跳过；含 4 项真实 PostgreSQL 集成和 6 项看板测试 |
| Ruff check / format --check | 通过 |
| mypy strict | 27 个源码文件通过 |
| 看板 JavaScript | `node --check apps/dashboard/app.js` 通过 |
| 既有 TUI TypeScript | check 通过，5 项协议测试通过 |
| 记录结构 | `python -m task_agent.dashboard --check` 通过 |
| Git diff / 忽略 | diff --check 通过；凭据与执行记录未加入提交 |

复用 `/home/charles/project/task-agent/.venv/bin/python`，以 `PYTHONPATH=src` 保证本 worktree 源码参与测试。仅回归测试进程显式加载主项目已有 `.env`，将 AGENT_DATABASE_URL 赋给 AGENT_TEST_DATABASE_URL；没有打印或复制凭据。完整测试日志在 `/tmp/dashboard-tests.log`（临时本机证据）。TUI 检查使用主项目 Bun 与同锁定版本 node_modules，临时依赖链接已移除。

首次 HTTP 测试因沙箱禁止 socket 而失败，未涉及功能断言；获得本机网络执行权限后完整套件通过。服务正常启动后，浏览器实际核对：

1. 默认桌面布局约 1265×712，中文目标、下一步、统计清晰；390×844 窄屏可读，导航可横向滚动。检查后恢复默认视口。
2. 搜索“原练习”得到 1 条；无匹配词显示空状态；“已完成”筛选得到 2 条；日期 2026-12-02 仅显示对应日志。
3. 任务详情包含目标、范围、验收、负责人、对话 ID、位置、依赖、结果、遗留问题、工程及学习字段。来源打开 PROGRESS 原文；Esc 逐层关闭并恢复焦点。
4. 临时损坏 JSON 后刷新显示 HTTP 503 与旧内容提示；恢复后刷新正常。临时置空五组列表后，各区显示空状态。测试数据随后全部恢复。
5. 将本任务更新为待验收后刷新可见；停止并重新启动服务，再次加载保留任务状态和最新记录。自动化另覆盖原子替换与服务器实例重启。
6. 自动化拒绝 `.env`、api_key、runs、任意源码、路径穿越、符号链接、超大文档和非法 Host，来源白名单正常可读。

## 记录归属与入口证据

初始内容来源为本基线 PLAN、PROGRESS、WORKFLOW 的实际记录；96 项 Python、5 项 TypeScript 等既有结论明确标注历史日期。当前状态时间是本执行任务核对或收到汇报的时间，不代表实时 Codex 状态。

2026-12-03 原讨论任务与统筹向本任务发送正式交接，确认：

- `task-agent｜项目统筹`：01a23c94-450a-7de3-a58c-e3d7b729987c，worktree `/home/charles/.codex/worktrees/4bbe/task-agent`，已初始化并接手进度验收。
- `task-agent｜学习交流`：01a23c94-9242-7e33-b06f-e2d78e86cb79，worktree `/home/charles/.codex/worktrees/20ab/task-agent`，已初始化，等待用户讨论。
- `task-agent｜项目可视化第一版`：01a23c94-e523-7ef0-9529-ea376f58534e，本执行 worktree。
- 原讨论 `规划 Agent 工程学习路径`：01a21343-3707-7653-b5b9-6a4675ea4b45，范围授权与入口信息来源。

JSON 是总记录的页面摘要。统筹维护 PLAN/PROGRESS/TASKS 后，以稳定任务 ID 同步 JSON，填写更新时间、来源和实际结果；执行任务交付摘要供统筹核对。页面不自动回写总文档。跨 worktree 通过 Git 整合，刷新仅重读启动服务所属 checkout，不读取其他 worktree。

## 集成与限制

统筹可将本分支相对 dcfb719 的提交顺序 cherry-pick 到主项目，保留其已有修改；完成后在主项目重新 editable 安装以获得命令，校验记录，再换端口启动或停止旧预览后接管 8765。整合时把本任务置为适当验收状态，并统一总任务卡和 JSON 摘要。`docs/TASKS.md` 已加入文档白名单，文件由统筹提供，本执行版本未伪造内容。

这是本机只读记录视图：不自动查询对话状态、不调用 Agent、不做自动分派或工作流编辑，不提供任意源码或运行产物下载；文档只限白名单且每个不超过 2 MiB。Git 摘要更新是显式交接流程，没有自动同步。临时 `/tmp` 历史运行证据的存在性未重新核对，页面仅展示原文记录。原练习报告修订、真实未完成节点恢复实验、终端体验及学习理解继续保留为既有待办；本次未追加真实模型调用。

用户仍需核对初始记录与中文页面是否便于日常使用，统筹负责主仓库整合与最终验收。
