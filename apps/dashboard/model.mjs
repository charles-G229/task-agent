export const statuses = ["待验收", "进行中", "阻塞", "待开始", "已完成"];
export const stages = ["已建立基线", "当前停留", "后续主题", "待归类"];
const present = (value) => typeof value === "string" && value.trim().length > 0;

export function filterTasks(tasks, { scope = "current", query = "", status = "", planning = "", milestone = "" } = {}) {
  const term = query.trim().toLocaleLowerCase();
  return tasks.filter((task) =>
    (scope === "all" || (task.status !== "已完成" && taskPlanning(task) === "近期")) &&
    (!planning || taskPlanning(task) === planning) &&
    (!milestone || taskMilestone(task) === milestone) &&
    (!status || task.status === status) &&
    (!term || Object.values(task).flat().join(" ").toLocaleLowerCase().includes(term)));
}
export function groupTasks(tasks) {
  return statuses.map((status) => ({ status, tasks: tasks.filter((task) => task.status === status) }));
}
export function homeTasks(tasks) {
  const active = filterTasks(tasks);
  return {
    participation: active.filter((task) => present(task.user_action) && !present(task.deferred_reason)),
    deferred: active.filter((task) => present(task.deferred_reason)),
    next: active.filter((task) => !present(task.user_action) && !present(task.deferred_reason))
      .sort((a, b) => Number(b.status === "进行中") - Number(a.status === "进行中")),
  };
}
export function groupLearning(items) {
  return stages.map((stage) => ({ stage, items: items.filter((item) =>
    (stages.includes(item.stage) ? item.stage : "待归类") === stage) }));
}
export function activityDate(item) { return String(item.date || "").slice(0, 10); }
export function sortActivity(items, date = "") {
  return items.filter((item) => !date || activityDate(item) === date).slice()
    .sort((a, b) => {
      const delta = Date.parse(b.date) - Date.parse(a.date);
      return Number.isNaN(delta) ? String(b.date).localeCompare(String(a.date)) : delta;
    });
}
export function recentDeliveries(items) {
  return sortActivity(items.filter((item) => ["开发", "交付", "验证"].includes(item.category))).slice(0, 3);
}

export function taskPlanning(task) { return task.planning || "近期"; }
export function taskMilestone(task) { return task.milestone || "未归类"; }
export function groupMilestones(tasks) {
  return [...new Set(tasks.map(taskMilestone))].map(milestone => ({
    milestone, groups: groupTasks(tasks.filter(task => taskMilestone(task) === milestone)),
  }));
}
export function dimensions(item, learning = false) {
  return { implementation: item.implementation || "待核对", validation: item.validation || "待核对",
    experience: item.experience || "待核对", understanding: (learning ? item.status : item.learning) || "待核对" };
}
export function currentLearning(items) {
  return items.filter(item => item.stage === "当前停留").slice(0, 3);
}
export function learningCheckedAt(item, globalTime) {
  return { time: item.checked_at || globalTime, inherited: !item.checked_at };
}

// Keep previews limited to documents explicitly served by the backend.
export function previewableSource(path) {
  return ["README.md", "docs/PLAN.md", "docs/PROGRESS.md", "docs/WORKFLOW.md",
    "docs/CODING_STANDARDS.md", "docs/TUI.md", "docs/TASKS.md", "docs/DASHBOARD.md",
    "docs/ROADMAP_AUDIT.md", "docs/deliveries/dashboard-v1.md",
    "docs/deliveries/dashboard-redesign.md"].includes(path);
}

export const executionLabels = { pending: "待执行", running: "执行中", succeeded: "工程成功", failed: "失败", cancelled: "已取消", blocked: "阻塞" };
export const acceptanceLabels = { pending: "待用户验收", not_required: "不要求用户验收", accepted: "用户已验收", rejected: "用户验收未通过" };
export const validationLabels = { passed: "通过", failed: "失败", skipped: "跳过", not_run: "未运行" };
export function batchSummary(batch) {
  const counts = Object.fromEntries(Object.keys(executionLabels).map(status => [status, 0]));
  for (const task of batch.tasks) if (Object.hasOwn(counts, task.status)) counts[task.status]++;
  return {
    counts,
    running: batch.tasks.filter(task => task.status === "running"),
    pendingReview: batch.tasks.filter(task => task.status === "succeeded" && task.requires_review && task.user_acceptance === "pending"),
    rejected: batch.tasks.filter(task => task.user_acceptance === "rejected"),
    attempts: batch.tasks.reduce((total, task) => total + task.attempts.length, 0),
  };
}
export function validCoordination(data) {
  return data?.schema_version === 1 && Array.isArray(data.batches) && data.batches.every(batch =>
    batch && typeof batch.id === "string" && Array.isArray(batch.tasks) && batch.tasks.every(task =>
      task && typeof task.id === "string" && Array.isArray(task.attempts)));
}
