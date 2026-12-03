# 项目工作台前端

无外部依赖的 HTML、CSS、JavaScript 页面，由项目本地服务提供。启动入口和持久化记录由仓库根目录使用说明定义。不可直接通过 `file://` 打开，也不应把仓库根目录整体作为静态目录。

服务需要映射以下静态资源：

- `/` → `apps/dashboard/index.html`
- `/styles.css` → `apps/dashboard/styles.css`
- `/app.js` → `apps/dashboard/app.js`

接口为 `GET /api/project` 和 `GET /api/document?path=…`。项目记录使用版本 1；来源接口仅返回已登记文档的 `{path, content}`。所有动态内容使用 DOM 文本节点展示，不解析来源文档中的 HTML、脚本或 Markdown。

页面支持任务全文搜索、状态筛选、任务详情、每日日期筛选、对话分工、学习理解与来源文档预览。刷新按钮重新请求保存的记录，保留当前筛选；刷新失败保留上次成功读取的内容并提示重试。任务状态来自阶段记录，页面不推断实时执行状态。`Escape` 可关闭原生详情对话框，关闭后焦点回到入口按钮。

前端语法检查：

```bash
node --check apps/dashboard/app.js
git diff --check
```

浏览器验收应覆盖桌面与窄屏布局、键盘导航、搜索无结果、日期过滤、任务详情、来源打开与失败重试，以及服务端记录变更后刷新和服务重启。页面不调用 Agent、不写回数据，也不自动派发任务。
