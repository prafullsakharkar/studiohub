import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { act, cleanup, render, screen, waitFor, within } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import type { RenderJob } from '@/api/rendering/jobs';
import { AuthContext } from '@/core/auth/AuthContext';
import type { AuthContextValue } from '@/core/auth/AuthContext';
import { tokenStorage } from '@/core/auth/tokenStorage';
import { ROUTE_PERMISSIONS_REGISTRY } from '@/core/permissions/routePermissionsRegistry';
import { useProductionStore } from '@/core/production/useProductionStore';
import type { Page } from '@/shared/data/listing';
import { mockFetch } from '@/test/fetchMock';
import type { MockCall, MockReply } from '@/test/fetchMock';
import { loadSample } from '@/test/samples';
import { chooseValue } from '@/test/select';
import type { User } from '@/types/identity';
import { FarmPage } from '../pages/FarmPage';

// CR-111, CR-113: the Farm page's answers, captured from the backend (docs/sync/tools/test_capture_render_jobs.py).
type Captured = { status: number; body: Page<RenderJob> };
const flow = loadSample<Record<string, Captured>>('rendering/_render_jobs_flow.json');
const auth = loadSample('identity/_auth_flow.json');
const artist = auth.me_artist.body as unknown as User;
const lead = { ...artist, permissions: [...artist.permissions, 'render.view'] } as User;
const admin = { ...lead, is_superuser: true } as User;

const PROJECT = new URL(flow.farm_lead.request.path, 'http://x').searchParams.get('project') as string;
const JOBS = '/api/v1/rendering/jobs/';
const path = (c: MockCall) => new URL(c.url).pathname;
const params = (c: MockCall) => new URL(c.url).searchParams;
const lists = (calls: MockCall[]) => calls.filter((c) => path(c) === JOBS && params(c).get('page_size') !== '1');
const counts = (calls: MockCall[]) => calls.filter((c) => path(c) === JOBS && params(c).get('page_size') === '1');
const page = (rows: RenderJob[]) => ({ count: rows.length, next: null, previous: null, results: rows });

/** The captured list for the filters asked; the strip's count requests get the captured running count, the rest 0. */
function farm(c: MockCall): MockReply {
  const p = params(c);
  if (p.get('page_size') === '1') return { body: p.get('status') === 'running' ? flow.farm_count_running.body : page([]) };
  if (p.get('status') === 'running') return { body: flow.farm_running.body };
  if (p.get('linked') === 'false') return { body: flow.farm_not_linked.body };
  if (p.get('removed') === 'false') return { body: flow.farm_on_farm.body };
  return { body: flow.farm_lead.body };
}

function mount(user: User) {
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false, gcTime: 0 } } })}>
      <AuthContext.Provider value={{ user, refreshUser: vi.fn() } as unknown as AuthContextValue}>
        <MemoryRouter initialEntries={['/farm']}>
          <FarmPage />
        </MemoryRouter>
      </AuthContext.Provider>
    </QueryClientProvider>
  );
}

beforeEach(() => {
  localStorage.clear();
  tokenStorage.setTokens({ access: 'a', refresh: 'r' });
  useProductionStore.setState({ activeProjectId: PROJECT });
});
afterEach(() => {
  cleanup();
  tokenStorage.clearTokens();
  vi.unstubAllGlobals();
  useProductionStore.setState({ activeProjectId: null });
});

const rowOf = (id: string) => screen.getByText(`job ${id}`, { exact: false }).closest('tr') as HTMLElement;

describe('the Farm page', () => {
  it('lists the toolbar project’s jobs, newest first, with no project filter, column or New button', async () => {
    const { calls } = mockFetch(farm);
    mount(lead);
    await screen.findByText('job 2666300', { exact: false });
    const asked = params(lists(calls)[0]);
    expect([asked.get('project'), asked.get('ordering'), asked.get('page_size')]).toEqual([PROJECT, '-submitted_at', '25']);
    expect(screen.queryByRole('combobox', { name: 'Filter by project' })).toBeNull();
    expect(screen.queryByRole('columnheader', { name: /Project/ })).toBeNull();
    expect(screen.queryByRole('link', { name: /New render/ })).toBeNull();
    expect(screen.getAllByRole('row').slice(1)).toHaveLength(flow.farm_lead.body.count);
  });

  it('links a job to its task’s Renders tab, and names the farm’s shot when no task matches', async () => {
    mockFetch(farm);
    mount(lead);
    await screen.findByText('job 2666300', { exact: false });
    const linked = flow.farm_lead.body.results.find((r) => r.external_id === '2666310') as RenderJob;
    expect(within(rowOf('2666310')).getByRole('link', { name: 'GRO_100_0240_LGT' }).getAttribute('href')).toBe(`/tasks/${linked.task_id}?tab=renders`);
    expect(within(rowOf('2666300')).getByText('130/1040 · not linked')).toBeTruthy();
    expect(within(rowOf('2666209')).getByText('Gone from the farm')).toBeTruthy();
    expect(within(rowOf('2666300')).getByText('Rendering')).toBeTruthy();
  });

  it('counts what the farm still holds by state, for the toolbar’s project', async () => {
    const { calls } = mockFetch(farm);
    mount(lead);
    const strip = await screen.findByLabelText('On the farm now');
    await waitFor(() => expect(within(strip).getByText('Rendering').nextSibling?.textContent).toBe('1'));
    expect(within(strip).getByText('Queued').nextSibling?.textContent).toBe('0');
    const asked = counts(calls).map((c) => [params(c).get('status'), params(c).get('removed'), params(c).get('project')]);
    expect(asked.sort()).toEqual(['completed', 'failed', 'paused', 'queued', 'running'].map((s) => [s, 'false', PROJECT]));
  });

  it.each([
    ['state', 'running', 'status', 'farm_running'],
    ['task', 'false', 'linked', 'farm_not_linked'],
    ['on the farm', 'false', 'removed', 'farm_on_farm'],
  ])('filters by %s', async (label, value, key, sample) => {
    const { calls } = mockFetch(farm);
    mount(lead);
    await screen.findByText('job 2666300', { exact: false });
    chooseValue(screen.getByRole('combobox', { name: `Filter by ${label}` }), value);
    await waitFor(() => expect(lists(calls).some((c) => params(c).get(key) === value)).toBe(true));
    await waitFor(() => expect(screen.getAllByRole('row').slice(1)).toHaveLength(flow[sample].body.count));
  });

  it('says to choose a project, and asks for nothing, before one is chosen', async () => {
    useProductionStore.setState({ activeProjectId: null });
    const { calls } = mockFetch(farm);
    mount(lead);
    expect(await screen.findByText('Choose a project in the toolbar.')).toBeTruthy();
    expect(calls.filter((c) => path(c) === JOBS)).toHaveLength(0);
  });

  it('follows the toolbar when the project changes', async () => {
    const { calls } = mockFetch(farm);
    mount(lead);
    await screen.findByText('job 2666300', { exact: false });
    act(() => useProductionStore.setState({ activeProjectId: 'another-project' }));
    await waitFor(() => expect(lists(calls).some((c) => params(c).get('project') === 'another-project')).toBe(true));
  });

  it('offers no New button even to a superuser: the farm is read only', async () => {
    mockFetch(farm);
    mount(admin);
    await screen.findByText('job 2666300', { exact: false });
    expect(screen.queryByRole('link', { name: /New render/ })).toBeNull();
  });

  it('is a render.view screen', () => {
    expect(ROUTE_PERMISSIONS_REGISTRY['/farm'].permissions).toEqual(['render.view']);
  });
});
