import test from 'node:test';
import assert from 'node:assert/strict';
import { previewableSource, filterTasks, groupTasks, groupMilestones, dimensions, currentLearning, learningCheckedAt, homeTasks, groupLearning, sortActivity, recentDeliveries } from '../model.mjs';
const tasks = [
  { id: 'a', title: '报告', status: '待开始', user_action: '', deferred_reason: '' },
  { id: 'b', title: '恢复', status: '已完成', owner: 'Alice' },
  { id: 'c', title: '实验', status: '待开始', deferred_reason: '等待专题接续' },
  { id: 'd', title: '看板', status: '待验收', user_action: '体验确认' },
  { id: 'e', title: '接入', status: '进行中' },
];
test('当前与全部范围、状态与搜索组合保持明确', () => {
  assert.equal(filterTasks(tasks).length, 4);
  assert.deepEqual(filterTasks(tasks, { scope: 'all', status: '已完成', query: ' ALICE ' }).map(t => t.id), ['b']);
  assert.deepEqual(filterTasks(tasks, { status: '已完成' }), []);
  assert.deepEqual(filterTasks(tasks, { query: '不存在' }), []);
  assert.equal(groupTasks(filterTasks(tasks, { scope: 'all' })).flatMap(g => g.tasks).length, tasks.length);
});
test('暂缓仍在任务中可达，首页推进不包含暂缓及用户参与，进行中优先', () => {
  const home = homeTasks(tasks);
  assert.deepEqual(home.participation.map(t => t.id), ['d']);
  assert.deepEqual(home.next.map(t => t.id), ['e', 'a']);
  assert.deepEqual(filterTasks(tasks, { query: '等待专题' }).map(t => t.id), ['c']);
  assert.equal(homeTasks([{ status: '已完成', user_action: '历史动作' }]).participation.length, 0);
});
test('学习阶段按独立字段，不依据工程通过或正文猜测', () => {
  const items = [{ title: 'A', stage: '当前停留', engineering: '已完成' }, { title: 'B', status: '已完成' }];
  const groups = groupLearning(items);
  assert.equal(groups.find(g => g.stage === '已建立基线').items.length, 0);
  assert.equal(groups.find(g => g.stage === '当前停留').items[0].title, 'A');
  assert.equal(groups.find(g => g.stage === '待归类').items[0].title, 'B');
});
test('活动日期过滤、倒序及最近交付分类不会修改输入', () => {
  const rows = [{ date: '2026-12-03T08:00:00', category: '开发' }, { date: '2026-12-04', category: '决定' }, { date: '2026-12-03T09:00:00', category: '验证' }];
  assert.equal(sortActivity(rows)[0].category, '决定');
  assert.deepEqual(sortActivity(rows, '2026-12-03').map(r => r.category), ['验证', '开发']);
  assert.deepEqual(recentDeliveries(rows).map(r => r.category), ['验证', '开发']);
  assert.equal(rows[0].category, '开发');
  assert.deepEqual(sortActivity(rows, '2026-01-01'), []);
});

test('时间排序考虑时区、最近交付最多三项，空记录安全', () => {
  const rows = [
    { date: '2026-12-04T09:00:00+08:00', category: '交付' },
    { date: '2026-12-04T02:00:00Z', category: '开发' },
    { date: '2026-12-03', category: '验证' },
    { date: '2026-12-02', category: '验证' },
  ];
  assert.equal(sortActivity(rows)[0].category, '开发');
  assert.equal(recentDeliveries(rows).length, 3);
  assert.deepEqual(homeTasks([]), { participation: [], deferred: [], next: [] });
  assert.deepEqual(filterTasks([]), []);
});

test('旧任务默认近期未归类，规划与里程碑筛选能找到后续候选', () => {
  const rows = [...tasks, { id: 'f', status: '进行中', planning: '后续', milestone: 'V0.2' }, { id: 'g', status: '待开始', planning: '候选', milestone: 'V0.3' }];
  assert.equal(filterTasks(rows).length, 4);
  assert.deepEqual(filterTasks(rows, { scope: 'all', planning: '后续', milestone: 'V0.2', status: '进行中' }).map(t => t.id), ['f']);
  assert.deepEqual(filterTasks(rows, { scope: 'all', planning: '候选', milestone: 'V0.2' }), []);
  const groups = groupMilestones(rows);
  assert.deepEqual(groups.map(g => g.milestone), ['未归类', 'V0.2', 'V0.3']);
  assert.equal(groups.flatMap(g => g.groups.flatMap(s => s.tasks)).length, rows.length);
});
test('未来事项不进入首页，近期暂缓与参与分离', () => {
  const home = homeTasks([
    { id: 'future', status: '进行中', planning: '后续', user_action: '未来体验' },
    { id: 'candidate', status: '待开始', planning: '候选' },
    { id: 'paused', status: '待开始', user_action: '等待用户', deferred_reason: '暂缓' },
    { id: 'active', status: '进行中' },
  ]);
  assert.deepEqual(home.participation, []);
  assert.deepEqual(home.deferred.map(t => t.id), ['paused']);
  assert.deepEqual(home.next.map(t => t.id), ['active']);
});
test('实现验证体验理解独立，历史工程通过不推断新字段', () => {
  assert.deepEqual(dimensions({ engineering: '已通过', learning: '待理解' }), { implementation: '待核对', validation: '待核对', experience: '待核对', understanding: '待理解' });
  const learning = { implementation: '完成', validation: '通过', experience: '待体验', status: '待验收', stage: '当前停留' };
  assert.equal(dimensions(learning, true).understanding, '待验收');
  assert.equal(dimensions(learning, true).experience, '待体验');
  assert.equal(groupLearning([learning]).find(g => g.stage === '已建立基线').items.length, 0);
});
test('当前学习最多三条，主题核对时间优先且标明全局fallback', () => {
  const rows = Array.from({length: 5}, (_, i) => ({ topic: '03', title: String(i), stage: '当前停留' }));
  assert.equal(currentLearning(rows).length, 3);
  assert.equal(rows.length, 5);
  assert.deepEqual(learningCheckedAt({checked_at: 'topic-date'}, 'global-date'), { time: 'topic-date', inherited: false });
  assert.deepEqual(learningCheckedAt({}, 'global-date'), { time: 'global-date', inherited: true });
});

test('补充来源只为白名单文档提供预览，保留外部链接和交接文字', () => {
  assert.equal(previewableSource('docs/ROADMAP_AUDIT.md'), true);
  for (const ref of ['https://chatgpt.com/c/example', '学习交流交接：task-id', '../.env', 'docs/PLAN.md#topic']) {
    assert.equal(previewableSource(ref), false);
  }
});

test('队列汇总分别保留工程状态、用户验收与尝试数', async () => {
  const { batchSummary } = await import('../model.mjs');
  const batch = { tasks: [
    { id: 'one', status: 'succeeded', requires_review: true, user_acceptance: 'pending', attempts: [{}, {}] },
    { id: 'two', status: 'failed', requires_review: false, user_acceptance: 'not_required', attempts: [{}] },
    { id: 'three', status: 'running', requires_review: true, user_acceptance: 'pending', attempts: [{}] },
    { id: 'four', status: 'blocked', requires_review: true, user_acceptance: 'rejected', attempts: [] },
    { id: 'five', status: 'cancelled', requires_review: false, user_acceptance: 'not_required', attempts: [{}] },
  ] };
  const summary = batchSummary(batch);
  assert.equal(summary.counts.succeeded, 1);
  assert.equal(summary.counts.failed, 1);
  assert.equal(summary.counts.blocked, 1);
  assert.equal(summary.counts.cancelled, 1);
  assert.deepEqual(summary.running.map(task => task.id), ['three']);
  assert.deepEqual(summary.pendingReview.map(task => task.id), ['one', 'three']);
  assert.deepEqual(summary.rejected.map(task => task.id), ['four']);
  assert.equal(summary.attempts, 5);
  assert.equal(batch.tasks[0].status, 'succeeded');
});
test('空队列合法，损坏结构拒绝，未运行与跳过不映射为通过', async () => {
  const { batchSummary, validCoordination, validationLabels } = await import('../model.mjs');
  assert.equal(validCoordination({ schema_version: 1, batches: [] }), true);
  assert.equal(validCoordination({ schema_version: 2, batches: [] }), false);
  assert.equal(validCoordination({ schema_version: 1, batches: [{ id: 'a', tasks: [{}] }] }), false);
  assert.equal(validCoordination(null), false);
  assert.deepEqual(batchSummary({tasks: []}).running, []);
  assert.equal(batchSummary({tasks: []}).attempts, 0);
  assert.equal(validationLabels.failed, '失败');
  assert.equal(validationLabels.skipped, '跳过');
  assert.equal(validationLabels.not_run, '未运行');
});
