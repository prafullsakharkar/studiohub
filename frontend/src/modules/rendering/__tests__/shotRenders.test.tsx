import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import type React from 'react';
import { MemoryRouter, Route, Routes, useLocation } from 'react-router-dom';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import type { RenderJob } from '@/api/rendering/jobs';
import { AuthContext } from '@/core/auth/AuthContext';
import type { AuthContextValue } from '@/core/auth/AuthContext';
import { tokenStorage } from '@/core/auth/tokenStorage';
import { ShotWorkspacePage } from '@/modules/shots';
import type { Page } from '@/shared/data/listing';
import { mockFetch } from '@/test/fetchMock';
import type { MockCall } from '@/test/fetchMock';
import { loadSample } from '@/test/samples';
import { chooseValue } from '@/test/select';
import type { User } from '@/types/identity';
import { ShotRenders } from '../components/RenderJobs';

// CR-111: one shot's render jobs across its tasks, captured from the backend (docs/sync/tools/test_capture_render_jobs.py).
type Captured<T = unknown> = { status: number; body: T };
const flow = loadSample<Record<string, Captured<Page<RenderJob>>>>('rendering/_render_jobs_flow.json');
// A shot and a superuser from the workspaces capture, to open the shot page.
const workspaces = loadSample<Record<string, Captured>>('production/_workspaces_flow.json');
const shot = workspaces.shot_detail.body as { id: string };
const superuser = loadSample<Record<string, Captured>>('identity/_auth_flow.json').me_admin.body as User;

const path = (c: MockCall) => new URL(c.url).pathname;
const JOBS = '/api/v1/rendering/jobs/';

const Where: React.FC = () => {
  const location = useLocation();
  return <p>{`at ${location.pathname}${location.search}`}</p>;
};

function mount(ui: React.ReactNode, initial = '/') {
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false, gcTime: 0 } } })}>
      <AuthContext.Provider value={{ user: superuser, refreshUser: vi.fn() } as unknown as AuthContextValue}>
        <MemoryRouter initialEntries={[initial]}>
          <Routes>
            <Route path="/" element={ui} />
            <Route path="/shots/:shotId" element={<ShotWorkspacePage />} />
            <Route path="/tasks/:taskId" element={<Where />} />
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
const jobIds = () =>
  screen
    .getAllByRole('row')
    .slice(1)
    .map((r) => within(r).getAllByRole('cell')[0].textContent?.match(/job (\d+)/)?.[1]);

describe('the shot page’s Renders tab', () => {
  it('asks for the shot’s jobs and lists every task’s renders, newest first, each with its task', async () => {
    const { calls } = mockFetch(() => ({ body: flow.shot_jobs_lead.body }));
    mount(<ShotRenders shotId="shot-1" />);
    const table = await screen.findByRole('table', { name: 'Renders of this shot' });
    const asked = new URL((calls.find((c) => path(c) === JOBS) as MockCall).url).searchParams;
    expect([asked.get('shot'), asked.get('task'), asked.get('page'), asked.get('page_size')]).toEqual(['shot-1', null, '1', '25']);
    expect(within(table).getByRole('columnheader', { name: 'Task' })).toBeTruthy();
    expect(jobIds()).toEqual(['2666400', '2666230', '2666209', '2666180', '2666150']);
    expect(within(rowOf('2666400')).getByRole('link', { name: 'GRO_100_0230_CMP' })).toBeTruthy();
    expect(within(rowOf('2666400')).getByText('other.artist@example.test')).toBeTruthy();
    expect(within(rowOf('2666150')).getByRole('link', { name: 'GRO_100_0230_LGT' })).toBeTruthy();
    expect(within(rowOf('2666209')).getByText('Gone from the farm')).toBeTruthy();
  });

  it('opens the task’s own Renders tab from its code', async () => {
    mockFetch(() => ({ body: flow.shot_jobs_lead.body }));
    mount(<ShotRenders shotId="shot-1" />);
    await screen.findByRole('table', { name: 'Renders of this shot' });
    const cmp = flow.shot_jobs_lead.body.results.find((r) => r.external_id === '2666400') as RenderJob;
    fireEvent.click(within(rowOf('2666400')).getByRole('link', { name: 'GRO_100_0230_CMP' }));
    expect(await screen.findByText(`at /tasks/${cmp.task_id}?tab=renders`)).toBeTruthy();
  });

  it('shows an artist only what the server gives them: their own task’s renders', async () => {
    mockFetch(() => ({ body: flow.shot_jobs_artist.body }));
    mount(<ShotRenders shotId="shot-1" />);
    await screen.findByRole('table', { name: 'Renders of this shot' });
    expect(jobIds()).toEqual(['2666230', '2666209', '2666180', '2666150']);
    expect(screen.queryByText('GRO_100_0230_CMP')).toBeNull();
  });

  it('says so when no task of the shot has rendered', async () => {
    mockFetch(() => ({ body: flow.shot_jobs_none.body }));
    mount(<ShotRenders shotId="shot-1" />);
    expect(await screen.findByText('No renders')).toBeTruthy();
    expect(screen.getByText(/tasks on the farm show here about a minute after they are submitted/)).toBeTruthy();
  });

  it('shows the server’s count, not the rows of one page, and asks again with the page size chosen', async () => {
    const { calls } = mockFetch(() => ({ body: flow.shot_jobs_page_1_of_2.body }));
    mount(<ShotRenders shotId="shot-1" />);
    await screen.findByRole('table', { name: 'Renders of this shot' });
    expect(jobIds()).toHaveLength(4);
    const bar = screen.getByLabelText('Pagination');
    expect(bar.textContent).toContain('of 5 renders');
    chooseValue(within(bar).getByLabelText('Items per page'), '10');
    await waitFor(() => expect(calls.some((c) => path(c) === JOBS && new URL(c.url).searchParams.get('page_size') === '10')).toBe(true));
  });

  it('is a tab of the shot page, after Versions, asking with the shot’s id', async () => {
    const { calls } = mockFetch((c) => {
      const p = path(c);
      if (p === `/api/v1/shots/${shot.id}/`) return { body: workspaces.shot_detail.body };
      if (p === JOBS) return { body: flow.shot_jobs_lead.body };
      return { body: { count: 0, next: null, previous: null, results: [] } };
    });
    mount(null, `/shots/${shot.id}?tab=renders`);
    await screen.findByRole('table', { name: 'Renders of this shot' });
    const tabs = screen.getAllByRole('tab').map((t) => t.textContent?.trim());
    expect(tabs.slice(tabs.indexOf('Versions'), tabs.indexOf('Versions') + 2)).toEqual(['Versions', 'Renders']);
    const asked = calls.filter((c) => path(c) === JOBS).map((c) => new URL(c.url).searchParams.get('shot'));
    expect(asked).toEqual([shot.id]);
  });
});
