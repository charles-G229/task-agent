# 仓库开发工具

此目录是独立 Python 发行包 `task-agent-devtools`，包含项目看板后端、开发协作队列和交接账本。它不属于 Agent 产品，不导入或依赖 `task_agent`，只依赖 Pydantic。安装根目录的 Agent 包不会安装这些工具。

从仓库根目录按需安装：

```bash
python -m pip install -e ./devtools
task-agent-dashboard --check
task-agent-dashboard --port 8765
task-agent-coordination --help
task-agent-handoffs --help
```

也可以建立专用虚拟环境后只安装 `./devtools`，无需 Agent、模型密钥或 PostgreSQL。三个控制台命令名保持不变。旧 `python -m task_agent.dashboard`、`.coordination`、`.handoffs` 路径已移除，改用 `python -m task_agent_devtools.dashboard`、`.coordination`、`.handoffs`。

看板通过自身 `paths.py` 定位 editable checkout，继续读取根目录 `project/records.json`、`docs/`、`runs/coordination/`，前端仍在 `apps/dashboard/`。不迁移已有账本；队列和交接命令的 `--state` 参数及默认路径不变。看板需要源码 checkout，不将项目数据或前端打入 wheel。

源码在 `src/task_agent_devtools/`，测试在 `tests/`。安装本包后，从仓库根目录验证：

```bash
python -m unittest discover -s devtools/tests
python -m ruff check devtools
python -m ruff format --check devtools
(cd devtools && python -m mypy)
```

Ruff/mypy 可使用根项目的开发依赖环境；纯运行环境不需要它们。Agent 测试继续使用 `python -m unittest discover -s tests`，不要求安装开发工具。前端和运行说明见 [看板文档](../docs/DASHBOARD.md)。
