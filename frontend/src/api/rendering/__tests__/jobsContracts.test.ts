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
  it.each(['task_jobs_first_sync', 'task_jobs_assignee', 'task_jobs_lead', 'task_jobs_on_farm', 'farm_lead', 'farm_running', 'farm_not_linked', 'farm_other_artist', 'shot_jobs_lead', 'shot_jobs_artist', 'my_work_renders_artist', 'my_work_renders_other_artist'])('every row of %s has exactly the typed fields', (name) => {
    expect(flow[name].status).toBe(200);
    expect(flow[name].body.results.length).toBeGreaterThan(0);
    for (const row of flow[name].body.results) expect(keys(row)).toEqual(keys(RENDER_JOB_KEYS));
  });
});

describe('the rules the Farm page relies on', () => {
  it('lists the project’s jobs to a lead, newest submitted first, with a job not linked to any task', () => {
    expect(ids('farm_lead')).toEqual(['2666300', '2666230', '2666209', '2666310', '2666180', '2666150']);
    expect(flow.farm_not_linked.body.results.map((r) => [r.task_id, r.project_code, r.farm_sequence, r.farm_shot])).toEqual([[null, 'GRO', '130', '1040']]);
  });

  it('filters by state, which keeps a job the farm dropped; removed=false leaves it out, as the strip counts', () => {
    expect(ids('farm_running')).toEqual(['2666300', '2666209']);
    expect(ids('farm_on_farm')).not.toContain('2666209');
    expect(flow.farm_count_running.body).toMatchObject({ count: 1 });
    expect(flow.farm_count_running.body.results).toHaveLength(1);
  });

  it('searches the task’s shot and the artist, and sorts by progress', () => {
    expect(ids('farm_search_shot')).toEqual(['2666310']);
    expect(ids('farm_search_artist')).toEqual(['2666310']);
    expect(flow.farm_by_progress.body.results.map((r) => r.progress)).toEqual([100, 100, 62, 37, 12, 0]);
  });

  it('shows an artist without render.view only their own renders and their tasks’', () => {
    expect(ids('farm_other_artist')).toEqual(['2666310']);
    expect(ids('farm_other_artist_mine')).toEqual(['2666310']);
  });
});

describe('the rules My Work’s render chip relies on', () => {
  it('owner=me with removed=false gives the caller’s own renders still on the farm, newest submitted first', () => {
    expect(ids('my_work_renders_artist')).toEqual(['2666300', '2666230', '2666180', '2666150']);
    expect(ids('my_work_renders_other_artist')).toEqual(['2666400', '2666310']);
    // Not the lead's: render.view shows them the project, owner=me only their own.
    expect(flow.my_work_renders_lead.body).toMatchObject({ count: 0, results: [] });
    const submitted = flow.my_work_renders_artist.body.results.map((r) => r.submitted_at as string);
    expect([...submitted].sort().reverse()).toEqual(submitted);
  });
});

describe('the rules the shot page relies on', () => {
  it('lists every task’s renders of the shot to a lead, and only the jobs a person may see to an artist', () => {
    expect(flow.shot_jobs_lead.body.results.map((r) => [r.external_id, r.task_code])).toEqual([
      ['2666400', 'GRO_100_0230_CMP'],
      ['2666230', 'GRO_100_0230_LGT'],
      ['2666209', 'GRO_100_0230_LGT'],
      ['2666180', 'GRO_100_0230_LGT'],
      ['2666150', 'GRO_100_0230_LGT'],
    ]);
    expect(new Set(flow.shot_jobs_lead.body.results.map((r) => r.shot_code))).toEqual(new Set(['GRO_100_0230']));
    expect(ids('shot_jobs_artist')).toEqual(['2666230', '2666209', '2666180', '2666150']);
    expect(ids('shot_jobs_other_artist')).toEqual(['2666400']);
    expect(flow.shot_jobs_none.body).toMatchObject({ count: 0, results: [] });
    expect(flow.shot_jobs_page_1_of_2.body.count).toBe(5);
    expect(flow.shot_jobs_page_1_of_2.body.results).toHaveLength(4);
    expect(flow.shot_jobs_page_1_of_2.body.next).toContain('page=2');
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
