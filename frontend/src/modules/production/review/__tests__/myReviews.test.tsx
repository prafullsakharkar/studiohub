import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { act, cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import type React from 'react';
import { MemoryRouter, Route, Routes, useLocation } from 'react-router-dom';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import type { Version } from '@/api/production/review';
import { AuthContext } from '@/core/auth/AuthContext';
import type { AuthContextValue } from '@/core/auth/AuthContext';
import { tokenStorage } from '@/core/auth/tokenStorage';
import { useProductionStore } from '@/core/production/useProductionStore';
import { mockFetch } from '@/test/fetchMock';
import type { MockCall, MockReply } from '@/test/fetchMock';
import { loadSample } from '@/test/samples';
import { chooseValue, chooseWhenOffered, optionValues } from '@/test/select';
import type { User } from '@/types/identity';
import { MyReviewsPage } from '../MyReviewsPage';
import { dailiesLink, departmentChoices, queueFromSearch, queueParams, waitingDays } from '../reviewQueues';

/**
 * CR-93 My Reviews, served from docs/sync/samples/production/_my_reviews_flow.json
 * (docs/sync/tools/test_capture_my_reviews.py). Project REV has no supervisor and no default reviewer. Sam is the VFX
 * supervisor, Lia the Texturing lead (her membership names Texturing), Leo a lead of the whole project. Five versions
 * wait: SH010 Texturing for Lia, SH020 Texturing passed by Lia to Sam, SH030 Texturing and SH010 Lighting with no
 * reviewer, SH020 Lighting for Sam.
 */
type Captured = { status: number; body: any };
const flow = loadSample<Record<string, Captured>>('production/_my_reviews_flow.json');
const [sam, lia, leo] = ['sam_me', 'lia_me', 'leo_me'].map((k) => flow[k].body as User);
const project = sam.project_memberships?.[0]?.project_id as string;
const rows = (key: string) => flow[key].body.results as Version[];
const byTask = (key: string, task: string) => rows(key).find((v) => v.task_code === task) as Version;
const url = (c: MockCall) => new URL(c.url);
const versionLists = (calls: MockCall[]) => calls.filter((c) => url(c).pathname === '/api/v1/versions/').map((c) => url(c).searchParams);
const asked = (calls: MockCall[]) => versionLists(calls).filter((p) => p.get('page_size') !== '1');

/** The capture's answers, by who asks and what. */
function backend(who: 'sam' | 'lia' | 'leo', { afterPatch, members = flow.leo_members.body }: { afterPatch?: () => void; members?: unknown } = {}) {
  return mockFetch((c) => {
    const { pathname, searchParams: q } = url(c);
    if (c.method === 'PATCH' && pathname.startsWith('/api/v1/tasks/')) {
      afterPatch?.();
      return { status: 200, body: { id: pathname.split('/')[4] } };
    }
    if (pathname.endsWith('/members/')) return { status: 200, body: members };
    if (pathname !== '/api/v1/versions/') return { status: 200, body: { count: 0, next: null, previous: null, results: [] } };
    const key = (() => {
      if (q.get('to_review') === 'mine') return `${who}_${q.get('checked') === 'true' ? 'passed' : 'assigned'}`;
      if (q.get('to_review') === 'none') return `${who}_no_reviewer`;
      const department = q.get('task_department');
      if (department) return who === 'lia' ? 'lia_department' : `leo_department_${department.toLowerCase()}`;
      if (q.get('status') === 'Pending Review') return 'leo_waiting';
      return '';
    })();
    return (flow[key] ? { status: 200, body: flow[key].body } : { status: 200, body: { count: 0, next: null, previous: null, results: [] } }) as MockReply;
  });
}

const Where: React.FC = () => {
  const at = useLocation();
  return <p data-testid="where">{`${at.pathname}${at.search}`}</p>;
};
function show(user: User, at = '/my-reviews') {
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false, gcTime: 0 } } })}>
      <AuthContext.Provider value={{ user, refreshUser: vi.fn() } as unknown as AuthContextValue}>
        <MemoryRouter initialEntries={[at]}>
          <Routes>
            <Route path="/my-reviews" element={<MyReviewsPage />} />
            <Route path="*" element={<Where />} />
          </Routes>
        </MemoryRouter>
      </AuthContext.Provider>
    </QueryClientProvider>
  );
}
const tabs = () => screen.getAllByRole('tab').map((t) => t.textContent);
const table = () => screen.findByRole('table');
const shownRows = async () =>
  within(await table())
    .getAllByRole('row')
    .slice(1)
    .map((r) => r.getAttribute('aria-label'));

beforeEach(() => {
  vi.useFakeTimers({ toFake: ['Date'] });
  vi.setSystemTime(new Date(flow.sam_assigned.body.results[0].created_at));
  localStorage.clear();
  tokenStorage.setTokens({ access: 'a', refresh: 'r' });
  // The toolbar's project: every queue is of it.
  useProductionStore.setState({ activeProjectId: project });
});
afterEach(() => {
  cleanup();
  vi.useRealTimers();
  tokenStorage.clearTokens();
  vi.unstubAllGlobals();
});

describe('My Reviews', () => {
  it('shows a supervisor what is assigned to them, with each queue counted', async () => {
    const { calls } = backend('sam');
    show(sam);
    expect(await shownRows()).toEqual([byTask('sam_assigned', 'REV_SH020_LGT').code]);
    const row = screen.getByRole('row', { name: byTask('sam_assigned', 'REV_SH020_LGT').code });
    expect(within(row).getByText('Sam Example')).toBeTruthy();
    // the task's title, then its department (CR-93's task_department)
    expect(within(row).getAllByRole('cell')[2].textContent).toBe('LightingLighting');
    // supervisors see every queue; My department waits for a department (no membership department)
    await waitFor(() => expect(tabs()).toEqual(['Assigned to me(1)', 'Passed to me(1)', 'My department', 'No reviewer(2)']));
    const mine = asked(calls)[0];
    expect([mine.get('to_review'), mine.get('checked'), mine.get('ordering'), mine.get('project')]).toEqual(['mine', 'false', 'created_at', project]);
    // the toolbar's project, not one of the page's own
    expect(screen.queryByRole('combobox', { name: /Project/ })).toBeNull();
    expect(asked(calls).every((p) => p.get('project') === project)).toBe(true);
  });

  it('follows the toolbar’s project, and an address naming another is ignored', async () => {
    const { calls } = backend('sam');
    show(sam, '/my-reviews?project=elsewhere');
    await shownRows();
    expect(asked(calls).map((p) => p.get('project'))).not.toContain('elsewhere');
    act(() => useProductionStore.setState({ activeProjectId: 'another' }));
    await waitFor(() => expect(asked(calls).some((p) => p.get('project') === 'another')).toBe(true));
  });

  it('lists what a lead passed on, with the check', async () => {
    backend('sam');
    show(sam, '/my-reviews?tab=passed');
    const passed = byTask('sam_passed', 'REV_SH020_TEX');
    expect(await shownRows()).toEqual([passed.code]);
    expect(within(screen.getByRole('row', { name: passed.code })).getByText(/Checked by Lia Example/)).toBeTruthy();
  });

  it('lists the work with no reviewer and sets one from the row', async () => {
    let patched = false;
    const { calls } = backend('sam', { afterPatch: () => (patched = true) });
    show(sam, '/my-reviews?tab=none');
    const nobodys = byTask('sam_no_reviewer', 'REV_SH030_TEX');
    expect((await shownRows()).sort()).toEqual(rows('sam_no_reviewer').map((v) => v.code).sort());
    const row = screen.getByRole('row', { name: nobodys.code });
    expect(within(row).getByText('No reviewer')).toBeTruthy();
    fireEvent.click(within(row).getByRole('button', { name: 'Set reviewer' }));
    const leoId = (flow.leo_members.body.results as Array<{ user_id: string; name: string }>).find((m) => m.name === 'Leo Example')?.user_id as string;
    await chooseWhenOffered(() => within(screen.getByRole('row', { name: nobodys.code })).getByLabelText('Reviewer'), leoId);
    fireEvent.click(within(screen.getByRole('row', { name: nobodys.code })).getByRole('button', { name: 'Save' }));
    await waitFor(() => expect(patched).toBe(true));
    const patch = calls.find((c) => c.method === 'PATCH');
    expect([url(patch as MockCall).pathname, patch?.body]).toEqual([`/api/v1/tasks/${nobodys.task_id}/`, { reviewer: leoId }]);
    // the queue is read again, so the row can leave it
    await waitFor(() => expect(asked(calls).filter((p) => p.get('to_review') === 'none').length).toBeGreaterThan(1));
  });

  it('opens a row in Dailies on the same queue', async () => {
    backend('sam');
    show(sam, '/my-reviews?tab=none');
    const nobodys = byTask('sam_no_reviewer', 'REV_SH030_TEX');
    await table();
    fireEvent.click(within(screen.getByRole('row', { name: nobodys.code })).getByRole('link', { name: 'Review' }));
    expect(screen.getByTestId('where').textContent).toBe(`/dailies?queue=none&start=${nobodys.id}`);
  });

  it('gives a department lead their department, with no picker and no No reviewer tab', async () => {
    const { calls } = backend('lia');
    show(lia, '/my-reviews?tab=department');
    expect((await shownRows()).sort()).toEqual(rows('lia_department').map((v) => v.code).sort());
    expect(screen.queryByLabelText('Department')).toBeNull();
    await waitFor(() => expect(tabs()).toEqual(['Assigned to me(1)', 'Passed to me(0)', 'My department(3)']));
    const department = asked(calls).find((p) => p.has('task_department')) as URLSearchParams;
    expect([department.get('task_department'), department.get('status'), department.get('project'), department.has('checked')]).toEqual(['Texturing', 'Pending Review', project, false]);
    // every version waiting in the department, the one Lia passed on included (Q-93-1 = B)
    expect(screen.getByText(/Checked by Lia Example/)).toBeTruthy();
    // she never asked for the members or the waiting work: her membership names the department
    expect(calls.some((c) => url(c).pathname.endsWith('/members/'))).toBe(false);
  });

  it('lets a lead of the whole project choose from the members and the waiting work', async () => {
    const { calls } = backend('leo');
    show(leo, '/my-reviews?tab=department');
    const field = await screen.findByLabelText('Department');
    await waitFor(() => expect(optionValues(field)).toEqual(['Lighting', 'Texturing']));
    expect(screen.getByText('Choose your department.')).toBeTruthy();
    chooseValue(field, 'Lighting');
    expect((await shownRows()).sort()).toEqual(rows('leo_department_lighting').map((v) => v.code).sort());
    expect(asked(calls).some((p) => p.get('task_department') === 'Lighting')).toBe(true);
  });

  it('shows a reviewer who plans no work only their own queues', async () => {
    backend('lia');
    const reviewer = { ...lia, permissions: (lia.permissions ?? []).filter((code) => code !== 'task.create') } as User;
    show(reviewer);
    await table();
    await waitFor(() => expect(tabs()).toEqual(['Assigned to me(1)', 'Passed to me(0)']));
  });

  it('offers the departments of the waiting work when no member has one yet', async () => {
    const blank = { ...flow.leo_members.body, results: flow.leo_members.body.results.map((m: object) => ({ ...m, department: '' })) };
    backend('leo', { members: blank });
    show(leo, '/my-reviews?tab=department');
    await waitFor(() => expect(optionValues(screen.getByLabelText('Department'))).toEqual(['Lighting', 'Texturing']));
  });

  it('without a toolbar project asks for one and nothing else', async () => {
    useProductionStore.setState({ activeProjectId: null });
    const { calls } = backend('lia');
    show(lia, '/my-reviews?tab=department');
    expect(await screen.findByText('Choose a project in the toolbar.')).toBeTruthy();
    expect(asked(calls)).toEqual([]);
  });

  it('marks work waiting longer than three days', async () => {
    vi.setSystemTime(new Date(new Date(flow.sam_assigned.body.results[0].created_at).getTime() + 5 * 86_400_000));
    backend('sam');
    show(sam);
    const cell = within(screen.getByRole('row', { name: (await shownRows())[0] as string })).getByText('5 days');
    expect(cell.className).toContain('text-amber-300');
  });
});

describe('the waiting mark', () => {
  it('is not on work waiting exactly three days', async () => {
    vi.setSystemTime(new Date(new Date(flow.sam_assigned.body.results[0].created_at).getTime() + 3 * 86_400_000));
    backend('sam');
    show(sam);
    const cell = within(screen.getByRole('row', { name: (await shownRows())[0] as string })).getByText('3 days');
    expect(cell.className).not.toContain('text-amber-300');
  });
});

describe('review queues', () => {
  it('asks for each queue', () => {
    const at = (queue: 'assigned' | 'passed' | 'none' | 'department', department = '') => queueParams({ queue, project: 'P', department });
    expect(at('assigned')).toEqual({ ordering: 'created_at', project: 'P', to_review: 'mine', checked: false });
    expect(at('passed')).toEqual({ ordering: 'created_at', project: 'P', to_review: 'mine', checked: true });
    expect(at('none')).toEqual({ ordering: 'created_at', project: 'P', to_review: 'none' });
    expect(at('department', ' Lighting ')).toEqual({ ordering: 'created_at', project: 'P', status: 'Pending Review', task_department: 'Lighting' });
    expect(at('department')).toBeNull();
    // nothing without the toolbar's project
    expect(queueParams({ queue: 'none', project: null, department: '' })).toBeNull();
  });

  it('reads the queue Dailies was opened on, on the toolbar’s project, and nothing else', () => {
    // the address's project is not read: the toolbar's is
    expect(queueFromSearch(new URLSearchParams('queue=department&project=P&department=FX'), 'T')).toEqual({ queue: 'department', project: 'T', department: 'FX' });
    expect(queueFromSearch(new URLSearchParams('queue=none'), 'T')).toEqual({ queue: 'none', project: 'T', department: '' });
    expect(queueFromSearch(new URLSearchParams('queue=none'), null)).toBeNull();
    expect(queueFromSearch(new URLSearchParams('queue=department'), 'T')).toBeNull();
    expect(queueFromSearch(new URLSearchParams('queue=theirs'), 'T')).toBeNull();
    expect(queueFromSearch(new URLSearchParams(''), 'T')).toBeNull();
    expect(dailiesLink({ queue: 'department', project: 'P', department: 'FX' }, 'v1')).toBe('/dailies?queue=department&department=FX&start=v1');
    expect(dailiesLink({ queue: 'assigned', project: null, department: 'FX' })).toBe('/dailies?queue=assigned');
  });

  it('offers each department once, from the members and the waiting work', () => {
    expect(departmentChoices(['Lighting', ' ', 'lighting'], [{ task_department: 'Texturing' }, { task_department: '' }, { task_department: 'TEXTURING' }])).toEqual(['Lighting', 'Texturing']);
    expect(departmentChoices([], [])).toEqual([]);
  });

  it('counts whole days waiting', () => {
    const made = '2026-12-11T10:00:00Z';
    expect(waitingDays(made, new Date('2026-12-11T23:00:00Z'))).toBe(0);
    expect(waitingDays(made, new Date('2026-12-14T10:00:00Z'))).toBe(3);
    expect(waitingDays(made, new Date('2026-12-10T10:00:00Z'))).toBe(0);
  });
});
