import { describe, expect, it } from 'vitest';
import { loadSample } from '@/test/samples';
import type { Page } from '@/shared/data/listing';
import type { RenderJob } from '../jobs';
import { RENDER_JOB_KEYS } from '../jobsRowKeys';

// CR-111: one task's render jobs, captured from the backend (docs/sync/tools/test_capture_render_jobs.py).
type Captured = { status: number; body: Page<RenderJob> };
const flow = loadSample<Record<string, Captured>>('rendering/_render_jobs_flow.json');
const keys = (o: object) => Object.keys(o).sort();
const ids = (name: string) => flow[name].body.results.map((r) => r.external_id);

describe('render job type matches the captured responses', () => {
  it.each(['task_jobs_first_sync', 'task_jobs_assignee', 'task_jobs_lead', 'task_jobs_on_farm'])('every row of %s has exactly the typed fields', (name) => {
    expect(flow[name].status).toBe(200);
    expect(flow[name].body.results.length).toBeGreaterThan(0);
    for (const row of flow[name].body.results) expect(keys(row)).toEqual(keys(RENDER_JOB_KEYS));
  });
});

describe('the rules the Renders tab relies on', () => {
  it('pages (CR-113), newest submitted first across the pages', () => {
    expect(keys(flow.task_jobs_assignee.body)).toEqual(['count', 'next', 'previous', 'results']);
    expect(ids('task_jobs_assignee')).toEqual(['2666230', '2666209', '2666180', '2666150']);
    const [one, two] = [flow.task_jobs_page_1_of_2.body, flow.task_jobs_page_2_of_2.body];
    expect([one.count, two.count]).toEqual([4, 4]);
    expect(new URL(one.next as string).searchParams.get('page')).toBe('2');
    expect([one.previous, two.next]).toEqual([null, null]);
    expect([...ids('task_jobs_page_1_of_2'), ...ids('task_jobs_page_2_of_2')]).toEqual(ids('task_jobs_assignee'));
  });

  it('maps every farm state the tab shows', () => {
    expect(flow.task_jobs_first_sync.body.results.map((r) => [r.status, r.farm_status])).toEqual([
      ['paused', 'idle, paused'],
      ['running', 'in progress'],
      ['failed', 'completed, errors'],
      ['completed', 'completed'],
    ]);
  });

  it('keeps a job the farm dropped, with removed_at and the state it last had; removed=false leaves it out', () => {
    const dropped = flow.task_jobs_assignee.body.results.find((r) => r.external_id === '2666209') as RenderJob;
    expect(dropped.removed_at).toEqual(expect.any(String));
    expect(dropped.status).toBe('running');
    expect(ids('task_jobs_on_farm')).toEqual(['2666230', '2666180', '2666150']);
  });

  it('gives finished_at to finished jobs only, and frames from the job', () => {
    const rows = flow.task_jobs_first_sync.body.results;
    expect(rows.map((r) => r.finished_at !== null)).toEqual([false, false, true, true]);
    expect(rows.every((r) => r.first_frame === 1001 && r.last_frame === 1052)).toBe(true);
  });

  it('names the artist by their account when one matches the job name', () => {
    expect(flow.task_jobs_assignee.body.results[0]).toMatchObject({ owner_name: 'first.last', owner_display_name: 'first.last@example.test' });
  });

  it('shows the task to its assignee and a lead, and nothing to another artist on the project', () => {
    expect(ids('task_jobs_lead')).toEqual(ids('task_jobs_assignee'));
    expect(flow.task_jobs_other_artist).toMatchObject({ status: 200, body: { count: 0, results: [] } });
  });
});
