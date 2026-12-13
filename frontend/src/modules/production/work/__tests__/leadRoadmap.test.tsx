import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { act, cleanup, render, renderHook, screen, waitFor, within } from '@testing-library/react';
import type React from 'react';
import { MemoryRouter } from 'react-router-dom';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import type { NotificationSummary } from '@/api/notifications/notifications';
import type { Attention } from '@/api/production/structure';
import type { BulkApproveResult } from '@/api/production/work';
import { AuthContext } from '@/core/auth/AuthContext';
import type { AuthContextValue } from '@/core/auth/AuthContext';
import { tokenStorage } from '@/core/auth/tokenStorage';
import { useProductionStore } from '@/core/production/useProductionStore';
import { mockFetch } from '@/test/fetchMock';
import type { MockReply } from '@/test/fetchMock';
import { loadSample } from '@/test/samples';
import { chooseOption } from '@/test/select';
import type { User } from '@/types/identity';
import { AttentionPage, milestoneLine } from '../AttentionPage';
import { TodaySummary, isQuiet } from '../TodaySummary';
import { approveTimeAction, bulkApproveSentence, mondayOf, useTimelogsListConfig } from '../timelogs';

// docs/sync/tools/test_capture_lead_roadmap_flow.py (CR-88, CR-89, CR-91)
type Captured = { status: number; body: any };
const flow = loadSample<Record<string, Captured>>('production/_lead_roadmap_flow.json');
const [lead, supervisor, ana] = ['me_lead', 'me_supervisor', 'me_ana'].map((k) => flow[k].body as User);
const attention = flow.attention.body as Attention;
const reply = (c: Captured): MockReply => ({ status: c.status, body: c.body });

function wrap(user: User, at = '/') {
  return ({ children }: { children: React.ReactNode }) => (
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <AuthContext.Provider value={{ user, refreshUser: vi.fn() } as unknown as AuthContextValue}>
        <MemoryRouter initialEntries={[at]}>{children}</MemoryRouter>
      </AuthContext.Provider>
    </QueryClientProvider>
  );
}
const show = (user: User, element: React.ReactNode) => render(element, { wrapper: wrap(user) });

beforeEach(() => {
  localStorage.clear();
  tokenStorage.setTokens({ access: 'a', refresh: 'r' });
});
afterEach(() => {
  cleanup();
  tokenStorage.clearTokens();
  vi.unstubAllGlobals();
  vi.useRealTimers();
  useProductionStore.setState({ activeProjectId: null });
});

describe('approving time in one action (CR-88)', () => {
  it('says how many were approved and why the rest were skipped', () => {
    const captured = flow.bulk_approve.body as BulkApproveResult;
    expect(bulkApproveSentence(captured)).toBe('6 approved, 1 skipped (1 your own time).');
    expect(bulkApproveSentence({ approved: ['a'], skipped: [] })).toBe('1 approved.');
    const many: BulkApproveResult = { approved: [], skipped: [{ id: 'a', reason: 'not_submitted' }, { id: 'b', reason: 'not_found' }, { id: 'c', reason: 'not_submitted' }] };
    expect(bulkApproveSentence(many)).toBe('0 approved, 3 skipped (2 not waiting for approval, 1 not found).');
  });

  it('sends the ticked ids in one request', async () => {
    const { calls } = mockFetch(() => reply(flow.bulk_approve));
    expect(await approveTimeAction.run(['x', 'y'])).toBe('6 approved, 1 skipped (1 your own time).');
    expect(calls.map((c) => [c.method, new URL(c.url).pathname, c.body])).toEqual([['POST', '/api/v1/timelogs/bulk-approve/', { ids: ['x', 'y'] }]]);
  });

  it('is offered to who may approve time, not to an artist', () => {
    expect(renderHook(() => useTimelogsListConfig(), { wrapper: wrap(lead) }).result.current.bulk?.actions.map((a) => a.label)).toEqual(['Approve']);
    expect(renderHook(() => useTimelogsListConfig(), { wrapper: wrap(ana) }).result.current.bulk).toBeUndefined();
  });

  it('the week starts on Monday', () => {
    expect(mondayOf(new Date(2026, 11, 16))).toBe('2026-12-14');
    expect(mondayOf(new Date(2026, 11, 20))).toBe('2026-12-14'); // Sunday
    expect(mondayOf(new Date(2026, 11, 14))).toBe('2026-12-14');
    expect(mondayOf(new Date(2026, 11, 16), 1)).toBe('2026-12-07');
    const filter = renderHook(() => useTimelogsListConfig(), { wrapper: wrap(lead) }).result.current.filters?.find((f) => f.key === 'start_date');
    expect(filter?.options?.map((o) => o.label)).toEqual(['This week', 'Since last week']);
  });

  it('the server answers as the request says', () => {
    expect(flow.bulk_approve_repeated_400.status).toBe(400);
    expect(flow.bulk_approve_artist_403.status).toBe(403);
    expect(flow.ana_inbox_time.body.results[0].data).toEqual({ count: 3, hours: '24.00' });
  });
});

describe('Needs attention (CR-89)', () => {
  function backend(answer: Captured = flow.attention) {
    return mockFetch((c) => (new URL(c.url).pathname.endsWith('/attention/') ? reply(answer) : { status: 200, body: { count: 0, next: null, previous: null, results: [] } }));
  }
  const projectId = flow.ana_inbox_time.body.results[0].project.id as string;

  it('lists the three kinds of work at risk with the next milestone', async () => {
    // the countdown is from today: pin the clock to the day the sample was captured, which put the milestone four days on
    const [y, m, d] = (attention.next_milestone?.due_date ?? '').split('-').map(Number);
    vi.useFakeTimers({ toFake: ['Date'] });
    vi.setSystemTime(new Date(y, m - 1, d - 4, 12));
    useProductionStore.setState({ activeProjectId: projectId });
    const { calls } = backend();
    show(supervisor, <AttentionPage />);
    const waiting = await screen.findByRole('region', { name: 'Waiting for review more than 3 days' });
    const [row] = attention.waiting.results;
    expect(within(waiting).getByRole('row', { name: row.code }).textContent).toContain('5 days');
    const retakes = screen.getByRole('region', { name: 'Sent back 3 times or more' });
    expect(within(retakes).getByText('3 retakes')).toBeTruthy();
    const overdue = screen.getByRole('region', { name: 'Overdue' });
    expect(within(overdue).getByRole('row', { name: attention.overdue.results[0].code }).textContent).toContain('3 days late');
    expect(screen.getByLabelText('Next milestone').textContent).toMatch(/^Turnover in 4 days/);
    const asked = new URL(calls.find((c) => c.url.includes('/attention/'))?.url ?? '');
    expect([asked.pathname, asked.searchParams.get('waiting_days'), asked.searchParams.get('retakes')]).toEqual([`/api/v1/projects/${projectId}/attention/`, '3', '3']);
  });

  it('reads the toolbar’s project only: no picker, an address naming another is ignored, a switch is followed', async () => {
    useProductionStore.setState({ activeProjectId: projectId });
    const { calls } = backend();
    render(<AttentionPage />, { wrapper: wrap(supervisor, '/attention?project=another') });
    await screen.findByRole('region', { name: 'Overdue' });
    expect(screen.queryByRole('combobox', { name: /Project/ })).toBeNull();
    const asked = () => calls.filter((c) => c.url.includes('/attention/')).map((c) => new URL(c.url).pathname);
    expect(asked()).toEqual([`/api/v1/projects/${projectId}/attention/`]);
    act(() => useProductionStore.setState({ activeProjectId: 'another' }));
    await waitFor(() => expect(asked()).toContain('/api/v1/projects/another/attention/'));
  });

  it('without a toolbar project asks nothing', () => {
    const { calls } = backend();
    show(supervisor, <AttentionPage />);
    expect(screen.getByText('Choose a project in the toolbar.')).toBeTruthy();
    expect(calls.filter((c) => c.url.includes('/attention/'))).toEqual([]);
  });

  it('asks again with the chosen limits', async () => {
    useProductionStore.setState({ activeProjectId: projectId });
    const { calls } = backend();
    show(supervisor, <AttentionPage />);
    await screen.findByRole('region', { name: 'Overdue' });
    chooseOption(screen.getByLabelText('Waiting more than'), '1 day');
    await waitFor(() => expect(calls.some((c) => new URL(c.url).searchParams.get('waiting_days') === '1')).toBe(true));
  });

  it('says when a list is empty or cut short', async () => {
    useProductionStore.setState({ activeProjectId: projectId });
    const empty = { ...attention, retakes: { total: 0, results: [] }, overdue: { total: 70, results: attention.overdue.results } };
    backend({ status: 200, body: empty });
    show(supervisor, <AttentionPage />);
    expect(await screen.findByText('No task was sent back that often.')).toBeTruthy();
    expect(screen.getByText(`The first ${attention.overdue.results.length} of 70.`)).toBeTruthy();
  });

  it('the milestone line', () => {
    const today = new Date(2026, 11, 11);
    expect(milestoneLine(null, today)).toBe('No milestone ahead.');
    expect(milestoneLine({ id: 'm', name: 'Lock', due_date: '2026-12-11' }, today)).toMatch(/^Lock today/);
    expect(milestoneLine({ id: 'm', name: 'Lock', due_date: '2026-12-12' }, today)).toMatch(/^Lock in 1 day /);
  });

  it('the server answers as the request says', () => {
    expect(flow.attention_one_day.body.waiting_days).toBe(1);
    expect(flow.attention_one_day.body.retakes.total).toBe(0); // three retakes, at least four asked
    expect(flow.attention_out_of_bounds_400.status).toBe(400);
    expect(flow.attention_artist.status).toBe(200); // anyone who may read the tasks, in their reach
  });
});

describe('Today for leads and reviewers (CR-91)', () => {
  const summaryOf = (key: string) => flow[key].body as NotificationSummary;

  it('a lead sees the team’s late work with names', async () => {
    mockFetch(() => reply(flow.summary_lead));
    show(lead, <TodaySummary project="P1" />);
    const team = await screen.findByRole('list', { name: 'Late in your team' });
    const [late] = summaryOf('summary_lead').team_overdue.results;
    expect(within(team).getByRole('link', { name: late.code })).toBeTruthy();
    expect(team.textContent).toContain('Ben');
    expect(screen.getByText('1 late in your team')).toBeTruthy();
  });

  it('a reviewer sees how long the queue has waited', async () => {
    mockFetch(() => reply(flow.summary_supervisor));
    show(supervisor, <TodaySummary project="P1" />);
    const line = await screen.findByLabelText('Review queue');
    expect(line.textContent).toMatch(/^Waiting for your review since .*, 1 version for more than 2 days$/);
  });

  it('a team section alone is worth showing', () => {
    const quiet: NotificationSummary = { ...summaryOf('summary_ana'), came_back: [], due: [], notes: 0, to_review: 0, team_overdue: { total: 0, results: [] } };
    expect(isQuiet(quiet)).toBe(true);
    expect(isQuiet({ ...quiet, team_overdue: summaryOf('summary_lead').team_overdue })).toBe(false);
    expect(summaryOf('summary_ana').team_overdue).toEqual({ total: 0, results: [] });
  });
});
