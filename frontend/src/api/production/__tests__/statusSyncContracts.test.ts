import { describe, expect, it } from 'vitest';
import { loadSample } from '@/test/samples';
import type { Shot, Task } from '../work';

/**
 * Statuses stay in step (CR-76, docs/production/CONTRACTS.md C-103 to C-105), pinned to the capture made on the pytest
 * test database: docs/sync/samples/production/_status_sync_flow.json.
 */
type Captured = { status: number; body: unknown };
type HistoryRow = { from_status: string; to_status: string; reason: string };
/** `status-history/` answers a bare list; the capture tool stores one as `{_bare_list, items}`. */
type History = { items: HistoryRow[] };
const flow = loadSample<Record<string, Captured>>('production/_status_sync_flow.json');
const shot = (key: string) => flow[key].body as Shot;
const task = (key: string) => flow[key].body as Task;
const rows = (key: string) => (flow[key].body as History).items;
const text = (key: string) => JSON.stringify(flow[key].body);

describe('C-103: reopening a shot', () => {
  it('answers the shot in Retake, no longer signed off by the supervisor, with the reason in its history', () => {
    expect(flow.reopen.status).toBe(200);
    expect(shot('reopen')).toMatchObject({ status: 'Retake', supervisor_approved: false });
    expect(rows('shot_history_after_reopen').map((r) => [r.from_status, r.to_status, r.reason])).toContainEqual(['Approved', 'Retake', 'Client wants a softer landing']);
  });

  it('refuses a shot that is not approved, a missing reason and someone without shot.approve', () => {
    expect(flow.reopen_not_approved_400.status).toBe(400);
    expect(text('reopen_not_approved_400')).toContain('Only an approved shot can be reopened.');
    expect(flow.reopen_without_reason_400.status).toBe(400);
    expect(Object.keys(flow.reopen_without_reason_400.body as object)).toContain('reason');
    expect(flow.reopen_by_artist_403.status).toBe(403);
  });
});

describe('C-104: a shot follows its reopened task', () => {
  it('goes back to Retake, naming the task', () => {
    expect(flow.task_reopen.status).toBe(200);
    expect(task('task_reopen').status).toBe('Retake');
    expect(shot('shot_after_task_reopen')).toMatchObject({ status: 'Retake', supervisor_approved: false });
    const code = task('task_reopen').code;
    expect(rows('shot_history_after_task_reopen').map((r) => r.reason)).toContain(`Task ${code} reopened`);
  });
});

describe('C-105: the version menu on a task’s newest version waiting for review', () => {
  it('refuses a lead’s approval, naming task.approve', () => {
    expect(flow.menu_lead_approves_403.status).toBe(403);
    expect(text('menu_lead_approves_403')).toContain('task.approve');
  });

  it('moves the task with the version', () => {
    expect((flow.menu_retake.body as { status: string }).status).toBe('Retake');
    expect(task('task_after_menu_retake').status).toBe('Retake');
    expect((flow.menu_approve.body as { status: string }).status).toBe('Approved');
    expect(task('task_after_menu_approve').status).toBe('Approved');
  });
});
