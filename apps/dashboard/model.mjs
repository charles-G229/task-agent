export const statuses = ["待验收", "进行中", "阻塞", "待开始", "已完成"];
export const stages = ["已建立基线", "当前停留", "后续主题", "待归类"];
const present = (value) => typeof value === "string" && value.trim().length > 0;

export function filterTasks(tasks, { scope = "current", query = "", status = "" } = {}) {
  const term = query.trim().toLocaleLowerCase();
  return tasks.filter((task) =>
    (scope === "all" || task.status !== "已完成") &&
    (!status || task.status === status) &&
    (!term || Object.values(task).flat().join(" ").toLocaleLowerCase().includes(term)));
}
export function groupTasks(tasks) {
  return statuses.map((status) => ({ status, tasks: tasks.filter((task) => task.status === status) }));
}
export function homeTasks(tasks) {
  const active = tasks.filter((task) => task.status !== "已完成");
  return {
    participation: active.filter((task) => present(task.user_action)),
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
