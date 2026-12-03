const $ = (selector) => document.querySelector(selector);
const statuses = ["待开始", "进行中", "阻塞", "待验收", "已完成"];
const tones = { "进行中": "active", "阻塞": "blocked", "待验收": "review", "已完成": "done" };
let project = null;
let documentRequest = 0;

function el(tag, className = "", text = "") {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== "") node.textContent = String(text);
  return node;
}
function value(item, fallback = "待核对") {
  if (item === null || item === undefined || item === "") return fallback;
  if (Array.isArray(item)) return item.length ? item.join("；") : "无";
  return String(item);
}
function time(raw) {
  if (!raw) return "待核对";
  const date = new Date(raw);
  return Number.isNaN(date.getTime()) ? String(raw) : new Intl.DateTimeFormat("zh-CN", { dateStyle: "medium", timeStyle: "short", timeZone: "Asia/Shanghai" }).format(date) + "（北京时间）";
}
function badge(status) { return el("span", `badge ${tones[status] || ""}`, value(status)); }
function empty(message) { return el("div", "empty", message); }
function sourceButton(path, label = "查看来源") {
  if (!path) return el("span", "muted", "来源待核对");
  const button = el("button", "source-button", label);
  button.type = "button";
  button.title = path;
  button.addEventListener("click", () => openDocument(path));
  return button;
}
function list(items, ordered = false) {
  const node = el(ordered ? "ol" : "ul");
  for (const item of items || []) node.append(el("li", "", item));
  if (!node.children.length) node.append(el("li", "muted", "暂无记录"));
  return node;
}
async function fetchJSON(url) {
  const response = await fetch(url, { cache: "no-store", signal: AbortSignal.timeout(10000) });
  if (!response.ok) throw new Error(`请求失败（HTTP ${response.status}）`);
  return response.json();
}
async function openDocument(path) {
  const serial = ++documentRequest;
  const dialog = $("#document-dialog");
  $("#document-title").textContent = "来源文档";
  $("#document-content").replaceChildren(el("p", "muted", path), el("p", "", "正在读取文档…"));
  if (!dialog.open) dialog.showModal();
  try {
    const data = await fetchJSON(`/api/document?path=${encodeURIComponent(path)}`);
    if (serial !== documentRequest) return;
    if (typeof data.content !== "string") throw new Error("文档返回格式不正确");
    $("#document-content").replaceChildren(el("p", "muted", data.path || path), el("pre", "document-text", data.content));
  } catch (error) {
    if (serial !== documentRequest) return;
    const retry = el("button", "secondary", "重新读取");
    retry.addEventListener("click", () => openDocument(path));
    $("#document-content").replaceChildren(el("p", "muted", path), el("p", "error", `无法读取来源：${error.message}。仅支持已登记的项目文档。`), retry);
  }
}
function detailField(title, content, wide = false) {
  const node = el("div", `detail-field${wide ? " wide" : ""}`);
  node.append(el("h3", "", title));
  node.append(content instanceof Node ? content : el("p", "", value(content)));
  return node;
}
function openTask(task) {
  $("#detail-title").textContent = task.title;
  const grid = el("div", "detail-grid");
  const fields = [
    ["任务编号", task.id], ["状态", badge(task.status)], ["目标", task.goal, true],
    ["范围", task.scope, true], ["验收条件", list(task.acceptance), true],
    ["负责人", task.owner], ["对应对话 ID", value(task.conversation_id, "待配置")],
    ["依赖", task.dependencies, true], ["执行位置", task.location, true],
    ["最近核对或汇报", time(task.updated_at)], ["记录来源", sourceButton(task.source, task.source)],
    ["工程验证", task.engineering, true], ["学习理解", task.learning, true],
    ["结果", task.result, true], ["遗留问题", task.remaining?.length ? list(task.remaining) : "无已登记遗留问题", true],
  ];
  for (const field of fields) grid.append(detailField(...field));
  $("#detail-content").replaceChildren(grid);
  $("#detail-dialog").showModal();
}
function renderGoal() {
  const goal = project.goal;
  const panel = el("div", "goal-panel");
  const main = el("div", "goal-main");
  main.append(el("span", "milestone", `当前里程碑 · ${value(goal.milestone)}`), el("h2", "", goal.title), el("p", "", goal.summary));
  const criteria = el("details", "criteria");
  criteria.append(el("summary", "", "查看里程碑完成条件"), list(goal.criteria));
  main.append(criteria);
  const next = el("div", "goal-next");
  next.append(el("p", "eyebrow", "NEXT STEPS"), el("h3", "", "接下来做什么"), list(goal.next_steps, true));
  panel.append(main, next);
  $("#goal").replaceChildren(panel);
  $("#stats").replaceChildren(...statuses.map((status) => {
    const button = el("button", "stat");
    const count = project.tasks.filter((task) => task.status === status).length;
    button.append(el("span", "", status), el("strong", "", count));
    button.setAttribute("aria-label", `筛选${status}任务，共 ${count} 项`);
    button.addEventListener("click", () => { $("#status-filter").value = status; renderTasks(); $("#tasks").scrollIntoView({ behavior: "smooth" }); });
    return button;
  }));
}
function renderTasks() {
  if (!project) return;
  const query = $("#search").value.trim().toLocaleLowerCase();
  const status = $("#status-filter").value;
  const tasks = project.tasks.filter((task) => (!status || task.status === status) && JSON.stringify(task).toLocaleLowerCase().includes(query));
  $("#task-total").textContent = `${tasks.length} / ${project.tasks.length}`;
  $("#task-list").replaceChildren(...tasks.map((task) => {
    const card = el("button", "task-card");
    card.type = "button";
    const body = el("div");
    const title = el("div", "task-title");
    title.append(badge(task.status), el("h3", "", task.title));
    const meta = el("div", "task-meta");
    meta.append(el("span", "", `负责人 · ${value(task.owner)}`), el("span", "", `更新 · ${time(task.updated_at)}`));
    body.append(title, el("p", "", value(task.goal)), meta);
    card.append(body, el("span", "task-arrow", "详情"));
    card.addEventListener("click", () => openTask(task));
    return card;
  }));
  if (!tasks.length) $("#task-list").append(empty("没有匹配的任务。试试其他关键词或切换为全部状态。"));
}
function renderDaily() {
  if (!project) return;
  const date = $("#date-filter").value;
  const rows = project.daily.filter((item) => !date || item.date === date).slice().sort((a, b) => b.date.localeCompare(a.date));
  $("#daily-list").replaceChildren(...rows.map((item) => {
    const row = el("article", "daily-row");
    const body = el("div");
    body.append(badge(item.category), el("h3", "", item.title), el("p", "", item.summary), sourceButton(item.source));
    row.append(el("p", "daily-date", item.date), body);
    return row;
  }));
  if (!rows.length) $("#daily-list").append(empty("该日期暂无记录。阶段交接后会在这里显示更新。"));
}
function renderCards() {
  $("#conversation-list").replaceChildren(...project.conversations.map((item) => {
    const card = el("article", "card");
    card.append(el("p", "eyebrow", item.role), el("h3", "", item.title), badge(item.status), el("p", "", item.summary), el("div", "conversation-id", `对话 ID · ${value(item.id, "待配置")}`), el("p", "timestamp", `最近核对 · ${time(item.checked_at)}`), sourceButton(item.source));
    return card;
  }));
  $("#learning-list").replaceChildren(...project.learning.map((item) => {
    const card = el("article", "card");
    card.append(badge(item.status), el("h3", "", item.title), el("p", "", item.summary), sourceButton(item.source));
    return card;
  }));
  $("#artifact-list").replaceChildren(...project.artifacts.map((item) => {
    const card = el("article", "card artifact");
    card.append(el("p", "eyebrow", "DOCUMENT"), el("h3", "", item.title), el("p", "", item.summary), sourceButton(item.path, item.path));
    return card;
  }));
  for (const selector of ["#conversation-list", "#learning-list", "#artifact-list"]) {
    if (!$(selector).children.length) $(selector).append(empty("暂无记录，待阶段交接补充。"));
  }
}
async function load() {
  const refresh = $("#refresh");
  refresh.disabled = true;
  refresh.textContent = "正在刷新…";
  $("#feedback").replaceChildren();
  try {
    const data = await fetchJSON("/api/project");
    if (data.schema_version !== 1 || !data.goal || !["tasks", "daily", "conversations", "artifacts", "learning"].every((key) => Array.isArray(data[key]))) throw new Error("项目记录格式不受支持");
    project = data;
    $("#updated").textContent = `记录更新于 ${time(data.updated_at)}`;
    $("#record-source").replaceChildren(sourceButton(data.source, `记录来源 · ${data.source}`));
    const selectedDate = $("#date-filter").value;
    const dates = [...new Set(data.daily.map((item) => item.date))].sort().reverse();
    $("#date-filter").replaceChildren(new Option("全部日期", ""), ...dates.map((date) => new Option(date, date)));
    if (dates.includes(selectedDate)) $("#date-filter").value = selectedDate;
    renderGoal(); renderTasks(); renderDaily(); renderCards();
    $("#feedback").append(el("p", "success", "已读取保存的项目记录"));
  } catch (error) {
    $("#feedback").append(el("p", "error", `无法刷新项目记录：${error.message}。${project ? "当前保留上次成功读取的内容；" : ""}请检查本地服务与记录文件，然后点击“刷新记录”重试。`));
    if (!project) $("#updated").textContent = "项目记录暂不可用";
  } finally { refresh.disabled = false; refresh.textContent = "↻ 刷新记录"; }
}
$("#refresh").addEventListener("click", load);
$("#search").addEventListener("input", renderTasks);
$("#status-filter").addEventListener("change", renderTasks);
$("#date-filter").addEventListener("change", renderDaily);
$("#close-detail").addEventListener("click", () => $("#detail-dialog").close());
$("#close-document").addEventListener("click", () => $("#document-dialog").close());
for (const dialog of document.querySelectorAll("dialog")) {
  dialog.addEventListener("click", (event) => { if (event.target === dialog) { const rect = dialog.getBoundingClientRect(); if (event.clientX < rect.left || event.clientX > rect.right || event.clientY < rect.top || event.clientY > rect.bottom) dialog.close(); } });
}
const observer = new IntersectionObserver((entries) => {
  for (const entry of entries) if (entry.isIntersecting) {
    for (const link of document.querySelectorAll("nav a")) { const active = link.hash === `#${entry.target.id}`; link.classList.toggle("active", active); if (active) link.setAttribute("aria-current", "location"); else link.removeAttribute("aria-current"); }
  }
}, { rootMargin: "-5% 0px -65% 0px" });
for (const section of document.querySelectorAll("main section")) observer.observe(section);
load();
