import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import type React from 'react';
import { MemoryRouter, Route, Routes } from 'react-router-dom';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import type { RenderJob } from '@/api/rendering/jobs';
import type { Page } from '@/shared/data/listing';
import type { Task } from '@/api/production/work';
import { AuthContext } from '@/core/auth/AuthContext';
import type { AuthContextValue } from '@/core/auth/AuthContext';
import { tokenStorage } from '@/core/auth/tokenStorage';
import { TaskWorkspace } from '@/modules/production/work/TaskWorkspace';
import { mockFetch } from '@/test/fetchMock';
import type { MockCall, MockReply } from '@/test/fetchMock';
import { loadSample } from '@/test/samples';
import type { User } from '@/types/identity';
import { RENDER_REFRESH_MS, isLive, refreshEvery } from '../components/jobParts';
import { TaskRenders } from '../components/RenderJobs';

// CR-111: one task's render jobs, captured from the backend (docs/sync/tools/test_capture_render_jobs.py).
type Captured<T = unknown> = { status: number; body: T };
const flow = loadSample<Record<string, Captured<Page<RenderJob>>>>('rendering/_render_jobs_flow.json');
const first = flow.task_jobs_first_sync.body.results;
const after = flow.task_jobs_assignee.body.results;
// A task and a user from RP-26's capture, to open the task page.
const versions = loadSample<Record<string, Captured>>('production/_version_task_list_flow.json');
const supervisor = versions.me_supervisor.body as User;
const task = versions.task_as_supervisor.body as Task;

const path = (c: MockCall) => new URL(c.url).pathname;
const JOBS = '/api/v1/rendering/jobs/';
const job = (rows: RenderJob[], id: string) => rows.find((r) => r.external_id === id) as RenderJob;

function mount(ui: React.ReactNode, initial = '/') {
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false, gcTime: 0 } } })}>
      <AuthContext.Provider value={{ user: supervisor, refreshUser: vi.fn() } as unknown as AuthContextValue}>
        <MemoryRouter initialEntries={[initial]}>
          <Routes>
            <Route path="/" element={ui} />
            <Route path="/tasks/:taskId" element={<TaskWorkspace />} />
          </Routes>
        </MemoryRouter>
      </AuthContext.Provider>
    </QueryClientProvider>
  );
}

beforeEach(() => {
  localStorage.clear();
  tokenStorage.setTokens({ access: 'a', refresh: 'r' });
});
afterEach(() => {
  cleanup();
  tokenStorage.clearTokens();
  vi.unstubAllGlobals();
});

const rowOf = (id: string) => screen.getByText(`job ${id}`, { exact: false }).closest('tr') as HTMLElement;

describe('the Renders tab', () => {
  it('asks for the task’s jobs and lists them newest first, with state, progress, frames and artist', async () => {
    const { calls } = mockFetch(() => ({ body: flow.task_jobs_first_sync.body }));
    mount(<TaskRenders taskId="task-1" />);
    await screen.findByRole('table', { name: 'Renders of this task' });
    const asked = new URL((calls.find((c) => path(c) === JOBS) as MockCall).url).searchParams;
    // Every row is this task's: no Task column (the shot page's tab has one).
    expect(screen.queryByRole('columnheader', { name: 'Task' })).toBeNull();
    expect([asked.get('task'), asked.get('page'), asked.get('page_size')]).toEqual(['task-1', '1', '25']);
    const names = screen.getAllByRole('row').slice(1).map((r) => within(r).getAllByRole('cell')[0].textContent);
    expect(names.map((n) => n?.match(/job (\d+)/)?.[1])).toEqual(['2666230', '2666209', '2666180', '2666150']);
    expect(within(rowOf('2666209')).getByText('Rendering')).toBeTruthy();
    expect(within(rowOf('2666209')).getByText('62%')).toBeTruthy();
    expect(within(rowOf('2666230')).getByText('Paused')).toBeTruthy();
    expect(within(rowOf('2666180')).getByText('Failed')).toBeTruthy();
    expect(within(rowOf('2666150')).getByText('Done')).toBeTruthy();
    expect(within(rowOf('2666150')).getByText('1001–1052')).toBeTruthy();
    expect(within(rowOf('2666150')).getByText('first.last@example.test')).toBeTruthy();
    expect(within(rowOf('2666150')).getByText(job(first, '2666150').scene_file)).toBeTruthy();
    // The farm's own words are the state's tooltip.
    expect(within(rowOf('2666180')).getByTitle('completed, errors')).toBeTruthy();
  });

  it('shows a job the farm dropped as gone, never as still rendering', async () => {
    mockFetch(() => ({ body: flow.task_jobs_assignee.body }));
    mount(<TaskRenders taskId="task-1" />);
    await screen.findByRole('table', { name: 'Renders of this task' });
    const dropped = rowOf('2666209');
    expect(within(dropped).getByText('Gone from the farm')).toBeTruthy();
    expect(within(dropped).queryByText('Rendering')).toBeNull();
  });

  it('says so when the task has no renders (as another artist sees it)', async () => {
    mockFetch(() => ({ body: flow.task_jobs_other_artist.body }));
    mount(<TaskRenders taskId="task-1" />);
    expect(await screen.findByText('No renders')).toBeTruthy();
  });

  it.each([
    ['a render is still going', 'task_jobs_first_sync', 2],
    ['none can change any more', 'task_jobs_other_artist', 1],
  ])('asks the farm list again after a minute only while %s', async (_, sample, times) => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    try {
      const { calls } = mockFetch(() => ({ body: flow[sample].body }));
      mount(<TaskRenders taskId="task-1" />);
      await waitFor(() => expect(calls.filter((c) => path(c) === JOBS)).toHaveLength(1));
      await vi.advanceTimersByTimeAsync(RENDER_REFRESH_MS + 1000);
      expect(calls.filter((c) => path(c) === JOBS)).toHaveLength(times);
    } finally {
      vi.useRealTimers();
    }
  });

  it('asks again every minute while a job can still change, and stops once none can', () => {
    expect(first.filter(isLive).map((r) => r.external_id)).toEqual(['2666230', '2666209']);
    expect(refreshEvery(first)).toBe(RENDER_REFRESH_MS);
    expect(after.filter(isLive).map((r) => r.external_id)).toEqual(['2666230']);
    const settled = after.filter((r) => r.external_id !== '2666230');
    expect(refreshEvery(settled)).toBe(false);
    expect(refreshEvery([])).toBe(false);
  });
});

describe('the task page', () => {
  it('has a Renders tab, after Versions, that lists the task’s jobs', async () => {
    const { calls } = mockFetch((c): MockReply => {
      if (path(c) === JOBS) return { body: flow.task_jobs_first_sync.body };
      if (path(c) === `/api/v1/tasks/${task.id}/`) return { body: task };
      return { body: { count: 0, next: null, previous: null, results: [] } };
    });
    mount(null, `/tasks/${task.id}`);
    const tabs = (await screen.findByRole('tablist', { name: 'Task sections' })).textContent;
    expect(tabs).toMatch(/Versions.*Renders.*Attachments/);
    expect(calls.some((c) => path(c) === JOBS)).toBe(false); // nothing asked until the tab is opened
    fireEvent.click(screen.getByRole('tab', { name: 'Renders' }));
    await screen.findByRole('table', { name: 'Renders of this task' });
    const asked = calls.find((c) => path(c) === JOBS) as MockCall;
    expect(new URL(asked.url).searchParams.get('task')).toBe(task.id);
  });
});
