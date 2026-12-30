import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { act, cleanup, fireEvent, render, screen, within } from '@testing-library/react';
import type React from 'react';
import { MemoryRouter, Route, Routes, useLocation } from 'react-router-dom';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import type { Task } from '@/api/production/work';
import type { RenderJob } from '@/api/rendering/jobs';
import { AuthContext } from '@/core/auth/AuthContext';
import type { AuthContextValue } from '@/core/auth/AuthContext';
import { tokenStorage } from '@/core/auth/tokenStorage';
import { useProductionStore } from '@/core/production/useProductionStore';
import { MyWorkPage } from '@/modules/production/work/MyWorkPage';
import type { Page } from '@/shared/data/listing';
import { mockFetch } from '@/test/fetchMock';
import type { MockCall, MockReply } from '@/test/fetchMock';
import { loadSample } from '@/test/samples';
import type { User } from '@/types/identity';
import { RENDER_REFRESH_MS } from '../components/jobParts';
import { DONE_SHOWN_MS, RenderChip, showsChip } from '../components/MyRenders';

// CR-111: the caller's own renders still on the farm and the tasks My Work lists beside them, from one capture
// (docs/sync/tools/test_capture_render_jobs.py), so every render's task is one of the listed tasks.
type Captured<T = unknown> = { status: number; body: T };
const flow = loadSample<Record<string, Captured<Page<RenderJob> & Page<Task>>>>('rendering/_render_jobs_flow.json');
const renders = (name: string) => flow[name].body.results as RenderJob[];
const tasks = (name: string) => flow[name].body.results as Task[];
const job = (name: string, id: string) => renders(name).find((r) => r.external_id === id) as RenderJob;
// A signed-in user for the page; the server below answers by path, so their id only shapes the requests.
const artist = loadSample<Record<string, Captured>>('production/_submit_review_flow.json').me_artist.body as User;
const project = tasks('my_work_tasks_artist')[0].project_id;
// CR-85: a day with nothing to say leaves My Work's Today card out.
const quietDay = loadSample<Record<string, Captured>>('notifications/_daily_summary_flow.json');
// The captured renders finished on 2026-12-30 (UTC): the same day, and three days later.
const SAME_DAY = new Date('2026-12-30T12:00:00Z');
const LATER = new Date('2027-01-02T12:00:00Z');

const path = (c: MockCall) => new URL(c.url).pathname;
const JOBS = '/api/v1/rendering/jobs/';
const Where: React.FC = () => <p>{`at ${useLocation().pathname}${useLocation().search}`}</p>;

function backend(who: 'artist' | 'other_artist') {
  return mockFetch((c): MockReply => {
    const { pathname, searchParams } = new URL(c.url);
    if (pathname === JOBS) return { body: flow[`my_work_renders_${who}`].body };
    if (pathname === '/api/v1/tasks/' && searchParams.get('status') === 'Not Started') return { body: flow[`my_work_tasks_${who}`].body };
    if (pathname === '/api/v1/notifications/summary/') return { body: quietDay.lead_summary_quiet.body };
    return { body: { count: 0, next: null, previous: null, results: [] } };
  });
}

function show() {
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false, gcTime: 0 } } })}>
      <AuthContext.Provider value={{ user: artist, refreshUser: vi.fn() } as unknown as AuthContextValue}>
        <MemoryRouter initialEntries={['/']}>
          <Routes>
            <Route path="/" element={<MyWorkPage />} />
            <Route path="*" element={<Where />} />
          </Routes>
        </MemoryRouter>
      </AuthContext.Provider>
    </QueryClientProvider>
  );
}

beforeEach(() => {
  localStorage.clear();
  tokenStorage.setTokens({ access: 'a', refresh: 'r' });
  useProductionStore.setState({ activeProjectId: project });
});
afterEach(() => {
  cleanup();
  tokenStorage.clearTokens();
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

describe('My Work’s render chip', () => {
  it('asks once for the caller’s own renders still on the farm, on the toolbar’s project, newest first', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true, now: SAME_DAY });
    const { calls } = backend('other_artist');
    show();
    await screen.findByRole('listitem', { name: 'GRO_100_0230_CMP' });
    const asked = calls.filter((c) => path(c) === JOBS).map((c) => Object.fromEntries(new URL(c.url).searchParams));
    expect(asked).toEqual([{ project, owner: 'me', removed: 'false', ordering: '-submitted_at', page_size: '500' }]);
  });

  it('shows a render done today on its task, linking to the task’s Renders tab', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true, now: SAME_DAY });
    backend('other_artist');
    show();
    const cmp = await screen.findByRole('listitem', { name: 'GRO_100_0230_CMP' });
    const chip = await within(cmp).findByRole('link', { name: /^Rendered: / });
    fireEvent.click(chip);
    expect(await screen.findByText(`at /tasks/${job('my_work_renders_other_artist', '2666400').task_id}?tab=renders`)).toBeTruthy();
  });

  it('shows the task’s newest render only: paused, not the failed or done ones before it; a render no task matches shows nowhere', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true, now: SAME_DAY });
    backend('artist');
    show();
    const lgt = await screen.findByRole('listitem', { name: 'GRO_100_0230_LGT' });
    expect(await within(lgt).findByRole('link', { name: /^Render paused: / })).toBeTruthy();
    expect(within(lgt).queryByText('Render failed')).toBeNull();
    expect(within(lgt).queryByText('Rendered')).toBeNull();
    // 2666300 is rendering on a shot StudioHub does not have: no task, so no chip.
    expect(screen.queryByText(/^Rendering/)).toBeNull();
  });

  it('asks again every minute while a render is still on its way', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true, now: SAME_DAY });
    const { calls } = backend('artist');
    show();
    await within(await screen.findByRole('listitem', { name: 'GRO_100_0230_LGT' })).findByRole('link', { name: /^Render paused: / });
    const before = calls.filter((c) => path(c) === JOBS).length;
    await act(() => vi.advanceTimersByTimeAsync(RENDER_REFRESH_MS + 1000));
    expect(calls.filter((c) => path(c) === JOBS).length).toBeGreaterThan(before);
  });

  it('drops a done render’s chip a day after it finished, and stops asking when nothing can change', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true, now: LATER });
    const { calls } = backend('other_artist');
    show();
    const cmp = await screen.findByRole('listitem', { name: 'GRO_100_0230_CMP' });
    await screen.findByRole('listitem', { name: 'GRO_100_0240_LGT' });
    expect(within(cmp).queryByText('Render')).toBeNull();
    expect(screen.queryByRole('link', { name: /^Rendered: / })).toBeNull();
    const before = calls.filter((c) => path(c) === JOBS).length;
    await act(() => vi.advanceTimersByTimeAsync(RENDER_REFRESH_MS + 1000));
    expect(calls.filter((c) => path(c) === JOBS).length).toBe(before);
  });

  it('is in the Table view’s Render column and on the board’s cards', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true, now: SAME_DAY });
    backend('artist');
    show();
    await screen.findByRole('listitem', { name: 'GRO_100_0230_LGT' });
    fireEvent.click(screen.getByRole('button', { name: 'Table view' }));
    const table = await screen.findByRole('table', { name: 'Up next' });
    expect(within(table).getByRole('columnheader', { name: 'Render' })).toBeTruthy();
    expect(await within(table).findByRole('link', { name: /^Render paused: / })).toBeTruthy();
    fireEvent.click(screen.getByRole('button', { name: 'Board view' }));
    expect(await screen.findByRole('link', { name: /^Render paused: / })).toBeTruthy();
    expect(screen.queryByRole('table', { name: 'Up next' })).toBeNull();
  });
});

describe('the chip of a render still going', () => {
  it('says how far it got, from the task’s render captured while it rendered', () => {
    const running = job('task_jobs_first_sync', '2666209');
    render(
      <MemoryRouter>
        <RenderChip job={running} now={SAME_DAY.getTime()} />
      </MemoryRouter>
    );
    expect(screen.getByRole('link', { name: `Rendering 62%: ${running.name}` }).getAttribute('href')).toBe(`/tasks/${running.task_id}?tab=renders`);
  });
});

describe('which render earns a chip', () => {
  const at = (name: string, id: string) => job(name, id);
  const finished = Date.parse(at('my_work_renders_other_artist', '2666400').finished_at as string);

  it('one that can still change, and one that failed, whenever', () => {
    for (const id of ['2666300', '2666230', '2666180']) expect(showsChip(at('my_work_renders_artist', id), LATER.getTime())).toBe(true);
  });

  it('a done one for a day after it finished', () => {
    const done = at('my_work_renders_other_artist', '2666400');
    expect(showsChip(done, finished + DONE_SHOWN_MS - 1)).toBe(true);
    expect(showsChip(done, finished + DONE_SHOWN_MS)).toBe(false);
    expect(showsChip({ ...done, finished_at: null }, finished)).toBe(false);
  });
});

