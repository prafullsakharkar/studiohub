import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import type { Shot, Task } from '@/api/production/work';
import { AuthContext } from '@/core/auth/AuthContext';
import type { AuthContextValue } from '@/core/auth/AuthContext';
import { tokenStorage } from '@/core/auth/tokenStorage';
import { useProductionStore } from '@/core/production/useProductionStore';
import { mockFetch } from '@/test/fetchMock';
import type { MockReply } from '@/test/fetchMock';
import { loadSample } from '@/test/samples';
import type { User } from '@/types/identity';
import { SignOffPage } from '../SignOffPage';
import { columnOf, columnsOf, readiness, signOffState } from '../signOff';

// docs/sync/tools/test_capture_signoff_workload.py
type Captured = { status: number; body: any };
const flow = loadSample<Record<string, Captured>>('production/_signoff_workload_flow.json');
const [supervisor, lead] = ['me_supervisor', 'me_lead'].map((k) => flow[k].body as User);
const shots = flow.shots_of_sequence.body.results as Shot[];
const [sh010, sh020, sh030, sh040] = shots;
const tasksOf: Record<string, Task[]> = Object.fromEntries(
  [sh010, sh020, sh030, sh040].map((s, i) => [s.id, flow[`tasks_of_sh0${i + 1}0`].body.results as Task[]])
);
const reply = (c: Captured): MockReply => ({ status: c.status, body: c.body });
const page = (...results: unknown[]): MockReply => ({ status: 200, body: { count: results.length, next: null, previous: null, results } });

function backend(approve: (id: string) => MockReply = () => reply(flow.approve_sh010)) {
  return mockFetch((c) => {
    const { pathname, searchParams } = new URL(c.url);
    if (pathname.endsWith('/approve/')) return approve(pathname.split('/')[4]);
    if (c.method === 'PATCH' && pathname.startsWith('/api/v1/shots/')) return reply(flow.sh030_to_pending_review);
    if (pathname === '/api/v1/sequences/') return reply(flow.sequences);
    if (pathname === '/api/v1/shots/') return page(...shots);
    if (pathname === '/api/v1/tasks/') return page(...(tasksOf[searchParams.get('shot_id') ?? ''] ?? []));
    return page();
  });
}

function show(user: User) {
  useProductionStore.setState({ activeProjectId: sh010.project_id });
  return render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <AuthContext.Provider value={{ user, refreshUser: vi.fn() } as unknown as AuthContextValue}>
        <MemoryRouter initialEntries={['/sign-off']}>
          <SignOffPage />
        </MemoryRouter>
      </AuthContext.Provider>
    </QueryClientProvider>
  );
}
const row = async (code: string) => within(await screen.findByRole('row', { name: code }));
const sent = (calls: { method: string; url: string; body: unknown }[]) => calls.filter((c) => c.method !== 'GET').map((c) => [c.method, new URL(c.url).pathname, c.body]);

beforeEach(() => {
  localStorage.clear();
  tokenStorage.setTokens({ access: 'a', refresh: 'r' });
});
afterEach(() => {
  cleanup();
  tokenStorage.clearTokens();
  vi.unstubAllGlobals();
  useProductionStore.setState({ activeProjectId: null });
});

describe('the sign-off rules (CR-87)', () => {
  it('a shot is ready once every live task is approved; archived tasks do not count', () => {
    expect(readiness(tasksOf[sh010.id]).ready).toBe(true);
    expect(readiness(tasksOf[sh020.id]).open.map((t) => t.code)).toEqual(['SGN_OPEN_1', 'SGN_OPEN_2', 'SGN_SH020_COMP']);
    expect(readiness(tasksOf[sh030.id]).ready).toBe(true); // its Lighting task is archived and not listed
    expect(readiness([]).ready).toBe(true);
    expect(readiness([{ ...tasksOf[sh020.id][0], status: 'Archived' }]).ready).toBe(true);
    expect(signOffState(sh040, tasksOf[sh040.id])).toBe('approved');
    expect(signOffState({ status: 'Approved' }, tasksOf[sh020.id])).toBe('approved');
    expect(signOffState(sh020, tasksOf[sh020.id])).toBe('waiting');
  });

  it('the columns are the task types or titles of the sequence, once each', () => {
    expect(columnsOf(Object.values(tasksOf))).toEqual(['Animation', 'Compositing', 'Fx']); // the captured tasks have no type
    const typed = { ...tasksOf[sh010.id][1], task_type_name: 'Comp', title: 'Comp: fix the edge' };
    expect(columnOf(typed)).toBe('Comp');
  });

  it('the server agrees: an open task holds the shot back, naming it', () => {
    expect(flow.approve_sh020_tasks_open_409.body.detail).toBe('Approve these tasks first: SGN_OPEN_1, SGN_OPEN_2, SGN_SH020_COMP.');
    expect(flow.approve_sh030.status).toBe(200);
    expect(flow.lead_approve_403.status).toBe(403);
  });
});

describe('Shot sign-off', () => {
  it('reads the toolbar’s project only: no project picker, nothing asked without one', async () => {
    const { calls } = backend();
    show(supervisor);
    await screen.findByRole('row', { name: sh010.code });
    expect(screen.queryByRole('combobox', { name: /Project/ })).toBeNull();
    expect(calls.filter((c) => new URL(c.url).pathname === '/api/v1/sequences/').map((c) => new URL(c.url).searchParams.get('project'))).toEqual([sh010.project_id]);
    cleanup();
    const quiet = backend();
    useProductionStore.setState({ activeProjectId: null });
    render(
      <QueryClientProvider client={new QueryClient()}>
        <AuthContext.Provider value={{ user: supervisor, refreshUser: vi.fn() } as unknown as AuthContextValue}>
          <MemoryRouter>
            <SignOffPage />
          </MemoryRouter>
        </AuthContext.Provider>
      </QueryClientProvider>
    );
    expect(screen.getByText('Choose a project in the toolbar.')).toBeTruthy();
    expect(quiet.calls).toEqual([]);
  });

  it('lists the sequence’s shots with their tasks, newest version and where each stands', async () => {
    const { calls } = backend();
    show(supervisor);
    expect((await row('SGN_SH010')).getByRole('button', { name: 'Approve' })).toBeTruthy();
    expect((await row('SGN_SH010')).getByRole('link', { name: shots[0].current_version })).toBeTruthy();
    expect((await row('SGN_SH020')).getByText('Waiting for SGN_OPEN_1, SGN_OPEN_2, SGN_SH020_COMP')).toBeTruthy();
    expect((await row('SGN_SH020')).queryByRole('button', { name: 'Approve' })).toBeNull();
    expect((await row('SGN_SH030')).getByRole('button', { name: 'Approve' })).toBeTruthy();
    expect((await row('SGN_SH040')).getAllByRole('cell').at(-1)?.textContent).toBe('Approved');
    expect(screen.getByLabelText('Sign-off summary').textContent).toBe('4 shots · 2 ready to approve · 1 approved · 1 waiting for tasks');
    const asked = calls.map((c) => new URL(c.url)).filter((u) => u.pathname === '/api/v1/shots/')[0];
    expect([asked.searchParams.get('project'), asked.searchParams.get('sequence_id')]).toEqual([sh010.project_id, sh010.sequence_id]);
  });

  it('approves a shot in Pending Review straight away', async () => {
    const { calls } = backend();
    show(supervisor);
    fireEvent.click((await row('SGN_SH010')).getByRole('button', { name: 'Approve' }));
    await waitFor(() => expect(sent(calls)).toEqual([['POST', `/api/v1/shots/${sh010.id}/approve/`, {}]]));
  });

  it('moves a ready shot to Pending Review first, as the server approves only from there', async () => {
    const { calls } = backend(() => reply(flow.approve_sh030));
    show(supervisor);
    fireEvent.click((await row('SGN_SH030')).getByRole('button', { name: 'Approve' }));
    await waitFor(() => expect(sent(calls)).toHaveLength(2));
    expect(sent(calls)).toEqual([
      ['PATCH', `/api/v1/shots/${sh030.id}/`, { status: 'Pending Review' }],
      ['POST', `/api/v1/shots/${sh030.id}/approve/`, {}],
    ]);
  });

  it('only the ready ones, when asked', async () => {
    backend();
    show(supervisor);
    await row('SGN_SH010');
    fireEvent.click(screen.getByLabelText('Only ready to approve'));
    expect(screen.queryByRole('row', { name: 'SGN_SH020' })).toBeNull();
    expect(screen.queryByRole('row', { name: 'SGN_SH040' })).toBeNull();
    expect(screen.getByRole('row', { name: 'SGN_SH030' })).toBeTruthy();
  });

  it('an archived shot is not offered, even with its tasks approved', async () => {
    const archived = { ...sh010, status: 'Archived' };
    mockFetch((c) => {
      const { pathname, searchParams } = new URL(c.url);
      if (pathname === '/api/v1/sequences/') return reply(flow.sequences);
      if (pathname === '/api/v1/shots/') return page(archived);
      if (pathname === '/api/v1/tasks/') return page(...(tasksOf[searchParams.get('shot_id') ?? ''] ?? []));
      return page();
    });
    show(supervisor);
    expect((await row('SGN_SH010')).getAllByRole('cell').at(-1)?.textContent).toBe('Ready');
    expect(screen.queryByRole('button', { name: 'Approve' })).toBeNull();
  });

  it('without shot.approve a ready shot is only said to be ready', async () => {
    backend();
    show(lead);
    expect((await row('SGN_SH010')).getByText('Ready')).toBeTruthy();
    expect(screen.queryByRole('button', { name: 'Approve' })).toBeNull();
  });
});
