const $ = (selector) => document.querySelector(selector);
import { executionLabels, acceptanceLabels, validationLabels, batchSummary, validCoordination, previewableSource, filterTasks, groupMilestones, taskPlanning, taskMilestone, dimensions, currentLearning, learningCheckedAt, homeTasks, groupLearning, activityDate, sortActivity, recentDeliveries } from "/model.mjs";
let currentView = "home";
let scope = "current";
const completedOpen = new Map();
const scrollPositions = {};
const labels = { home: "当前重点", tasks: "任务", learning: "学习路径", activity: "活动与成果", coordination: "执行批次" };
const tones = { "进行中": "active", "阻塞": "blocked", "待验收": "review", "已完成": "done", "工程成功": "done", "执行中": "active", "失败": "blocked" };
let project = null;
let coordination = null;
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
    ["规划范围", taskPlanning(task)], ["产品里程碑", taskMilestone(task)],
    ["任务编号", task.id], ["状态", badge(task.status)], ["目标", task.goal, true],
    ["需要你参与", value(task.user_action, "无已登记动作"), true], ["暂缓原因", value(task.deferred_reason, "无"), true],
    ["范围", task.scope, true], ["验收条件", list(task.acceptance), true],
    ["负责人", task.owner], ["对应对话 ID", value(task.conversation_id, "待配置")],
    ["依赖", task.dependencies, true], ["执行位置", task.location, true],
    ["最近核对或汇报", time(task.updated_at)], ["记录来源", sourceButton(task.source, task.source)],
    ...dimensionFields(task), ["历史工程记录", task.engineering, true], ["补充来源", sourceRefs(task.source_refs)],
    ["结果", task.result, true], ["遗留问题", task.remaining?.length ? list(task.remaining) : "无已登记遗留问题", true],
  ];
  for (const field of fields) grid.append(detailField(...field));
  $("#detail-content").replaceChildren(grid);
  $("#detail-dialog").showModal();
}
function showDetail(title, content) {
  $("#detail-title").textContent = title;
  $("#detail-content").replaceChildren(content);
  $("#detail-dialog").showModal();
}
function row(title, summary, status, action) {
  const button = el("button", "record-row");
  const text = el("span", "row-text");
  text.append(el("strong", "", title));
  if (summary) text.append(el("span", "row-summary", summary));
  button.append(text);
  if (status) button.append(badge(status));
  button.addEventListener("click", action);
  return button;
}
function taskRow(task, participation = false) {
  const button = row(task.title, participation ? task.user_action : task.goal, task.status, () => openTask(task));
  if (task.deferred_reason?.trim()) button.querySelector(".row-text").append(el("span", "deferred", `暂缓 · ${task.deferred_reason}`));
  return button;
}
function populate(selector, nodes, message = "暂无记录，待阶段交接补充。") {
  $(selector).replaceChildren(...(nodes.length ? nodes : [empty(message)]));
}
function fields(items) {
  const grid = el("div", "detail-grid");
  for (const field of items) grid.append(detailField(...field));
  return grid;
}
function openActivity(item) {
  showDetail(item.title, fields([["类别", item.category], ["记录日期", item.date], ["内容", item.summary], ["来源", sourceButton(item.source, item.source)]]));
}
function sourceRefs(refs = []) {
  const container = el("div", "source-refs");
  for (const reference of refs) container.append(previewableSource(reference) ? sourceButton(reference, reference) : el("p", "source-reference", reference));
  if (!refs.length) container.append(el("p", "muted", "暂无补充来源"));
  return container;
}
function dimensionFields(item, learning = false) {
  const values = dimensions(item, learning);
  return [["实现", values.implementation], ["验证", values.validation], ["体验", values.experience], ["理解", values.understanding]];
}
function learningTitle(item) {
  return item.topic && !item.title.startsWith(item.topic) ? `${item.topic} · ${item.title}` : item.title;
}
function openLearning(item) {
  const checked = learningCheckedAt(item, project.updated_at);
  showDetail(learningTitle(item), fields([["主题编号", value(item.topic, "待归类")], ["学习阶段", item.stage || "待归类"],
    ["课程范围", list(item.curriculum)], ["学习接续", item.summary], ["下一步", value(item.next_step, "待安排")],
    ...dimensionFields(item, true), ["历史工程记录", item.engineering || "待核对"],
    [checked.inherited ? "全局记录核对时间（非学习发生时间）" : "主题记录核对时间（非学习发生时间）", time(checked.time)],
    ["来源", sourceButton(item.source, item.source)], ["补充来源", sourceRefs(item.source_refs)]]));
}
function renderHome() {
  const goal = project.product_goal;
  const panel = el("div", "goal-panel");
  if (goal) {
    panel.append(el("p", "label", `产品里程碑 · ${value(goal.milestone)}`), el("h2", "", goal.title), el("p", "", goal.summary));
    const criteria = el("details", "criteria");
    criteria.append(el("summary", "", "里程碑完成条件与计划"), list(goal.criteria), el("h3", "", "产品下一步"), list(goal.next_steps, true), sourceButton("docs/PLAN.md", "产品计划来源"));
    panel.append(criteria);
  } else panel.append(el("h2", "", "产品目标待配置"), el("p", "", "阶段记录尚未填写产品里程碑，请由项目统筹补充。"));
  $("#goal").replaceChildren(panel);
  const tasks = homeTasks(project.tasks);
  populate("#participation-list", tasks.participation.map(task => taskRow(task, true)), "暂无已登记的用户参与事项。");
  populate("#next-list", tasks.next.map(task => taskRow(task)), "暂无可推进事项，暂缓原因可在任务详情查看。");
  $("#deferred-section").hidden = tasks.deferred.length === 0;
  populate("#deferred-list", tasks.deferred.map(task => taskRow(task)));
  populate("#recent-list", recentDeliveries(project.daily).map(item => row(item.title, "", item.category, () => openActivity(item))), "暂无开发、交付或验证记录。");
  populate("#learning-current", currentLearning(project.learning).map(item => row(learningTitle(item), item.next_step || item.summary, item.status, () => openLearning(item))), "当前学习接续点待配置，可在学习路径查看全部主题。");
}
function renderTasks() {
  if (!project) return;
  const query = $("#search").value;
  const status = $("#status-filter").value;
  const planning = $("#planning-filter").value;
  const milestone = $("#milestone-filter").value;
  const tasks = filterTasks(project.tasks, { scope, query, status, planning, milestone });
  $("#task-total").textContent = `显示 ${tasks.length} 项任务`;
  const nodes = [];
  for (const milestoneGroup of groupMilestones(tasks)) {
    const milestoneSection = el("section", "milestone-group");
    milestoneSection.append(el("h2", "", milestoneGroup.milestone));
    for (const group of milestoneGroup.groups) {
      if (!group.tasks.length) continue;
      const section = el(group.status === "已完成" ? "details" : "section", "task-group");
      if (group.status === "已完成") {
        section.open = completedOpen.get(milestoneGroup.milestone) || Boolean(query.trim()) || status === "已完成";
        section.append(el("summary", "", `已完成 · ${group.tasks.length} 项`));
        section.addEventListener("toggle", () => { if (section.isConnected) completedOpen.set(milestoneGroup.milestone, section.open); });
      } else section.append(el("h3", "", group.status));
      section.append(...group.tasks.map(task => taskRow(task)));
      milestoneSection.append(section);
    }
    nodes.push(milestoneSection);
  }
  populate("#task-list", nodes, "没有匹配的任务。清空筛选或切换全部任务后重试。");
  for (const button of document.querySelectorAll("[data-scope]")) button.setAttribute("aria-pressed", String(button.dataset.scope === scope));
}
function renderLearning() {
  const nodes = [];
  for (const group of groupLearning(project.learning)) {
    if (!group.items.length && group.stage === "待归类") continue;
    const section = el("section", `learning-stage ${group.stage === "当前停留" ? "current" : ""}`);
    section.append(el("h2", "", group.stage));
    if (!group.items.length) section.append(empty("此阶段暂无记录。"));
    for (const item of group.items) {
      const article = el("article", "learning-item");
      article.append(row(learningTitle(item), item.next_step || item.summary, item.status, () => openLearning(item)), el("p", "engineering", `验证 · ${dimensions(item, true).validation}`));
      section.append(article);
    }
    nodes.push(section);
  }
  populate("#learning-list", nodes);
}
function renderDaily() {
  if (!project) return;
  populate("#daily-list", sortActivity(project.daily, $("#date-filter").value).map(item => {
    const article = el("article", "activity-item");
    article.append(el("p", "label muted", item.date), row(item.title, item.summary, item.category, () => openActivity(item)));
    return article;
  }), "该日期暂无活动记录。");
}
function renderActivity() {
  renderDaily();
  populate("#artifact-list", project.artifacts.map(item => row(item.title, item.summary, "文档", () => openDocument(item.path))));
  populate("#conversation-list", project.conversations.map(item => row(item.title, item.role, "", () => {
    showDetail(item.title, fields([["职责", item.role], ["状态", item.status], ["对话 ID", value(item.id, "待配置")], ["最近核对", time(item.checked_at)], ["交接摘要", item.summary], ["来源", sourceButton(item.source, item.source)]]));
  })));
}
function switchView(view) {
  if (!labels[view] || view === currentView) return;
  scrollPositions[currentView] = window.scrollY;
  currentView = view;
  for (const pane of document.querySelectorAll("[data-pane]")) pane.hidden = pane.dataset.pane !== view;
  for (const button of document.querySelectorAll("nav [data-view]")) {
    if (button.dataset.view === view) button.setAttribute("aria-current", "page");
    else button.removeAttribute("aria-current");
  }
  $("#crumb").textContent = labels[view];
  document.title = `Task Agent · ${labels[view]}`;
  window.scrollTo(0, scrollPositions[view] || 0);
  if (document.activeElement?.closest("[hidden]")) $("main").focus({ preventScroll: true });
}
function metadataFiles(files = []) {
  const container = el("div", "queue-files");
  for (const file of files) {
    const entry = el("div");
    entry.append(el("p", "", value(file.path)), el("p", "label muted", `SHA256 · ${value(file.sha256)}`));
    container.append(entry);
  }
  if (!files.length) container.append(el("p", "muted", "无已记录文件"));
  return container;
}
function executionLabel(status) { return executionLabels[status] || value(status); }
function acceptanceLabel(task) {
  if (task.user_acceptance === "pending" && task.status !== "succeeded") return "尚未进入用户验收";
  return acceptanceLabels[task.user_acceptance] || value(task.user_acceptance);
}
function queueResult(result) {
  if (!result) return empty("结果尚未提交。");
  const container = fields([["结果状态", executionLabel(result.status)], ["变更", result.changes],
    ["错误", value(result.error, "无已记录错误")], ["下一步", value(result.next_step, "未记录")],
    ["证据校验时间", time(result.verified_at)], ["提交", result.commits], ["产物元数据", metadataFiles(result.artifacts)]]);
  const checks = el("section", "queue-checks");
  checks.append(el("h3", "", "验证记录"));
  for (const check of result.validation || []) {
    const entry = el("article", "queue-check");
    entry.append(el("h3", "", check.name), fields([["验证状态", validationLabels[check.status] || value(check.status)],
      ["退出码", value(check.exit_code, "未记录")], ["证据元数据", metadataFiles(check.evidence)]]));
    checks.append(entry);
  }
  if (!result.validation?.length) checks.append(empty("无已提交的验证记录；不代表验证通过。"));
  container.append(checks);
  return container;
}
function openQueueTask(batch, task) {
  const content = fields([["批次", `${batch.title} · ${batch.id}`], ["任务 ID", task.id], ["稳定请求 ID", task.request_id],
    ["工程执行状态", executionLabel(task.status)], ["用户验收", acceptanceLabel(task)],
    ["要求用户验收", task.requires_review ? "是" : "否"], ["验收意见", value(task.review_note, "未记录")],
    ["指令", task.instructions], ["依赖", task.depends_on], ["阻塞原因", value(task.blocked_reason, "无已记录原因")],
    ["尝试次数", `${task.attempts.length} / ${task.max_attempts}`], ["允许安全重试", task.retry_safe ? "是" : "否"],
    ["必需产物", task.required_artifacts], ["必需检查", task.required_checks]]);
  content.append(el("h3", "", "尝试历史（按记录顺序）"));
  for (const attempt of task.attempts) {
    const section = el("details", "attempt");
    section.open = true;
    section.append(el("summary", "", `第 ${attempt.number} 次 · ${executionLabel(attempt.status)}`),
      fields([["尝试 ID", attempt.id], ["领取请求 ID", attempt.claim_request_id], ["负责人", attempt.owner],
        ["执行任务 ID", value(attempt.executor_id, "待绑定")], ["开始", time(attempt.started_at)],
        ["结束", value(attempt.ended_at ? time(attempt.ended_at) : null, "未结束")]]), queueResult(attempt.result));
    content.append(section);
  }
  if (!task.attempts.length) content.append(empty("尚未领取执行，无尝试记录。"));
  content.append(el("p", "label muted", "仅展示文件与日志路径、哈希等元数据，不读取或下载日志。"));
  showDetail(task.title, content);
}
function renderCoordination() {
  populate("#batch-list", coordination.batches.map(batch => {
    const section = el("section", "queue-batch");
    const summary = batchSummary(batch);
    section.append(el("h2", "", batch.title), el("p", "label muted", `批次 ${batch.id}`),
      el("p", "", `授权 · ${value(batch.authorization)}`));
    const metadata = el("details", "queue-metadata");
    metadata.append(el("summary", "", "批次记录"), fields([["请求 ID", batch.request_id], ["工作目录", batch.workspace], ["创建时间", time(batch.created_at)]]));
    section.append(metadata, el("p", "queue-summary", Object.entries(summary.counts).map(([status, count]) => `${executionLabel(status)} ${count}`).join(" · ")),
      el("p", "label muted", `累计尝试 ${summary.attempts} · 待用户验收 ${summary.pendingReview.length} · 用户验收未通过 ${summary.rejected.length}`),
      el("p", "", summary.running.length ? `当前执行 · ${summary.running.map(task => task.title).join("、")}` : "当前无执行中任务"));
    const ordered = el("ol", "queue-order");
    for (const task of batch.tasks) {
      const item = el("li");
      item.append(row(task.title, `尝试 ${task.attempts.length}/${task.max_attempts} · ${acceptanceLabel(task)}${task.blocked_reason ? ` · 阻塞：${task.blocked_reason}` : ""}`,
        executionLabel(task.status), () => openQueueTask(batch, task)));
      ordered.append(item);
    }
    section.append(ordered);
    if (!batch.tasks.length) section.append(empty("此批次没有任务。"));
    return section;
  }), "暂无执行批次。统筹登记授权批次后，可在这里查看顺序与结果。");
}
function handoffLabel(value) {
  return ({ pending: "待处理", sending: "发送中，待核对", sent_unconfirmed: "已发送，待回读", confirmed: "已确认", retryable_failure: "未发送，可有限重试", policy_denied: "发送被审批拒绝", held_policy: "受限，未尝试发送", unknown: "送达未知", not_required: "未登记此方向增量", not_applicable: "不适用", complete: "完整交付", partial: "部分交付", blocked: "阻塞", sync: "同步记录", stage: "阶段事件" })[value] || value;
}
async function loadHandoffs() {
  $("#handoff-feedback").replaceChildren();
  try {
    const data = await fetchJSON("/api/handoffs");
    if (data.schema_version !== 1 || !Array.isArray(data.entries)) throw new Error("交付记录格式错误");
    populate("#handoff-list", [...data.entries].reverse().map(entry => {
      const payload = entry.payload;
      const title = entry.kind === "delivery" ? `${payload.kind === "batch_summary" ? "批次总结" : payload.task_id} · 成果第 ${entry.revision} 版` : entry.kind === "sync" ? "双向阶段同步" : `${payload.task_id} · 阶段${entry.stage_completed ? "已处理" : "待处理"}事件`;
      return row(title, `${time(entry.created_at)} · 通知 ${handoffLabel(entry.notification)} · 入站 ${handoffLabel(entry.inbound_status)}`,
        handoffLabel(entry.kind === "delivery" ? payload.scope_result : entry.kind),
        () => {
          const content = el("div", "detail-grid");
          for (const [label, val] of [["记录 ID", entry.id], ["通知目标", entry.target || "无外发"], ["通知状态", handoffLabel(entry.notification)], ["通知限制", entry.notification_note || "无"], ["入站确认", handoffLabel(entry.inbound_status)], ["归并证据", entry.merge_receipt || "尚无"], ["完整交付 / 增量", JSON.stringify(payload, null, 2)], ["通知尝试与回执", JSON.stringify(entry.attempts, null, 2)]]) {
            const text = el("pre", "handoff-detail", val);
            content.append(detailField(label, text, true));
          }
          showDetail(title, content);
        });
    }), "暂无成果发布或同步记录。");
  } catch (error) {
    $("#handoff-feedback").append(el("p", "error", `交付记录读取失败：${error.message}`));
  }
}
async function loadCoordination() {
  await loadHandoffs();
  $("#coordination-feedback").replaceChildren();
  try {
    const data = await fetchJSON("/api/coordination");
    if (!validCoordination(data)) throw new Error("队列记录格式不受支持");
    coordination = data;
    $("#coordination-updated").textContent = `队列记录更新于 ${time(data.updated_at)} · 刷新后读取保存状态`;
    renderCoordination();
  } catch (error) {
    $("#coordination-feedback").append(el("p", "error", `无法读取执行批次：${error.message}。${coordination ? "保留上次读取的批次；" : ""}原项目记录不受影响，请点击“刷新记录”重试。`));
    if (!coordination) $("#coordination-updated").textContent = "队列记录暂不可用";
  }
}
async function loadProject() {
  $("#feedback").replaceChildren();
  try {
    const data = await fetchJSON("/api/project");
    if (data.schema_version !== 1 || !["tasks", "daily", "conversations", "artifacts", "learning"].every(key => Array.isArray(data[key]))) throw new Error("项目记录格式不受支持");
    // Close nested documents before replacing the rows that own their focus targets.
    for (const id of ["#document-dialog", "#detail-dialog"]) if ($(id).open) $(id).close();
    documentRequest++;
    project = data;
    $("#updated").textContent = `记录更新于 ${time(data.updated_at)} · 非实时`;
    $("#record-source").replaceChildren(sourceButton(data.source, "记录来源"));
    const selectedDate = $("#date-filter").value;
    const dates = [...new Set(data.daily.map(activityDate))].sort().reverse();
    $("#date-filter").replaceChildren(new Option("全部日期", ""), ...dates.map(date => new Option(date, date)));
    if (dates.includes(selectedDate)) $("#date-filter").value = selectedDate;
    const selectedMilestone = $("#milestone-filter").value;
    const milestones = [...new Set(data.tasks.map(taskMilestone))];
    $("#milestone-filter").replaceChildren(new Option("全部里程碑", ""), ...milestones.map(name => new Option(name, name)));
    if (milestones.includes(selectedMilestone)) $("#milestone-filter").value = selectedMilestone;
    renderHome(); renderTasks(); renderLearning(); renderActivity();
    $("#feedback").append(el("p", "success", "已读取保存的项目记录"));
  } catch (error) {
    $("#feedback").append(el("p", "error", `无法刷新项目记录：${error.message}。${project ? "当前保留上次成功读取的内容；" : ""}请检查本地服务与记录文件，再点击“刷新记录”重试。`));
    if (!project) $("#updated").textContent = "项目记录暂不可用";
  }
}
async function load() {
  const refresh = $("#refresh");
  refresh.disabled = true;
  refresh.textContent = "正在刷新…";
  // Both sources settle independently: a corrupt queue must not hide project records.
  for (const id of ["#document-dialog", "#detail-dialog"]) if ($(id).open) $(id).close();
  documentRequest++;
  await Promise.allSettled([loadProject(), loadCoordination()]);
  refresh.disabled = false;
  refresh.textContent = "刷新记录";
}
$("#refresh").addEventListener("click", load);
$("#search").addEventListener("input", renderTasks);
$("#status-filter").addEventListener("change", () => { if ($("#status-filter").value === "已完成") scope = "all"; renderTasks(); });
$("#planning-filter").addEventListener("change", () => { if (["后续", "候选"].includes($("#planning-filter").value)) scope = "all"; renderTasks(); });
$("#milestone-filter").addEventListener("change", renderTasks);
$("#date-filter").addEventListener("change", renderDaily);
$("#clear-filters").addEventListener("click", () => { $("#search").value = ""; $("#status-filter").value = ""; $("#planning-filter").value = ""; $("#milestone-filter").value = ""; renderTasks(); });
for (const button of document.querySelectorAll("[data-scope]")) button.addEventListener("click", () => { scope = button.dataset.scope; if (scope === "current") $("#planning-filter").value = ""; if (scope === "current" && $("#status-filter").value === "已完成") $("#status-filter").value = ""; renderTasks(); });
for (const button of document.querySelectorAll("[data-view]")) button.addEventListener("click", () => switchView(button.dataset.view));
$("#close-detail").addEventListener("click", () => $("#detail-dialog").close());
$("#close-document").addEventListener("click", () => $("#document-dialog").close());
for (const dialog of document.querySelectorAll("dialog")) {
  dialog.addEventListener("click", event => { if (event.target === dialog) { const rect = dialog.getBoundingClientRect(); if (event.clientX < rect.left || event.clientX > rect.right || event.clientY < rect.top || event.clientY > rect.bottom) dialog.close(); } });
}
load();
