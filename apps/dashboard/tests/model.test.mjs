import test from 'node:test';
import assert from 'node:assert/strict';
import { filterTasks, groupTasks, homeTasks, groupLearning, sortActivity, recentDeliveries } from '../model.mjs';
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
  assert.deepEqual(homeTasks([]), { participation: [], next: [] });
  assert.deepEqual(filterTasks([]), []);
});
