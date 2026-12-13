import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { cleanup, createEvent, fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import type React from 'react';
import { MemoryRouter, Route, Routes, useLocation } from 'react-router-dom';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import type { Review, Version } from '@/api/production/review';
import type { Task, TaskRender, TaskRenders } from '@/api/production/work';
import { AuthContext } from '@/core/auth/AuthContext';
import type { AuthContextValue } from '@/core/auth/AuthContext';
import { tokenStorage } from '@/core/auth/tokenStorage';
import { useProductionStore } from '@/core/production/useProductionStore';
import { HomeRedirect } from '@/routes/HomeRedirect';
import { mockFetch } from '@/test/fetchMock';
import type { MockCall, MockReply } from '@/test/fetchMock';
import { TASKRENDER_KEYS, TASKRENDERS_KEYS } from '@/api/production/workRowKeys';
import { loadSample } from '@/test/samples';
import { chooseValue } from '@/test/select';
import { useTimerStore } from '@/shared/stores/useTimerStore';
import type { User } from '@/types/identity';
import { notify } from '@/core/notifications/notify';
import { distinct, fromHistory, fromReviews } from '../feedback';
import { todayIso } from '../format';
import { MyWorkPage } from '../MyWorkPage';
import { isUnfinished } from '../newestVersion';
import { SubmitReviewButton } from '../SubmitReview';

// docs/sync/tools/test_capture_submit_review.py
type Captured = { status: number; body: any };
const flow = loadSample<Record<string, Captured>>('production/_submit_review_flow.json');
// docs/sync/tools/test_capture_dailies.py
const dailies = loadSample<Record<string, Captured>>('production/_dailies_flow.json');
// docs/sync/tools/test_capture_submit_sources.py (CR-77)
const sources = loadSample<Record<string, Captured>>('production/_submit_sources_flow.json');
// CR-84: the renders in a task's folder
const found = loadSample<Record<string, Captured>>('production/_newest_render_flow.json');
// CR-85: a day with nothing to say leaves My Work's Today card out
const quietDay = loadSample<Record<string, Captured>>('notifications/_daily_summary_flow.json');
const artist = flow.me_artist.body as User;
const supervisor = flow.me_supervisor.body as User;
const working = (flow.mine_in_progress.body.results as Task[]).find((t) => t.code === 'SUB_SH010_ANIM') as Task;
const waiting = flow.mine_waiting.body.results[0] as Task;
const first = (name: string) => flow[name].body.results[0] as Version;
const reply = (c: Captured): MockReply => ({ status: c.status, body: c.body });
const url = (c: MockCall) => new URL(c.url);
const page = (...results: unknown[]): MockReply => ({ status: 200, body: { count: results.length, next: null, previous: null, results } });

function show(user: User, element: React.ReactNode, at = '/') {
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false, gcTime: 0 } } })}>
      <AuthContext.Provider value={{ user, refreshUser: vi.fn() } as unknown as AuthContextValue}>
        <MemoryRouter initialEntries={[at]}>
          <Routes>
            <Route path="/" element={element} />
            <Route path="*" element={<Where />} />
          </Routes>
        </MemoryRouter>
      </AuthContext.Provider>
    </QueryClientProvider>
  );
}
const Where: React.FC = () => <p data-testid="where">{useLocation().pathname}</p>;

/** The caller's tasks by status, their newest version, and the captured feedback. */
function backend(tasks: Record<string, Task[]>, newest?: Version, extra: (c: MockCall) => MockReply | undefined = () => undefined) {
  return mockFetch((c) => {
    const special = extra(c);
    if (special) return special;
    const { pathname, searchParams } = url(c);
    if (pathname === '/api/v1/tasks/') return page(...(tasks[searchParams.get('status') ?? ''] ?? []));
    if (pathname === '/api/v1/versions/' && c.method === 'GET') return newest ? page(newest) : page();
    if (pathname === '/api/v1/reviews/') return reply(flow.reviews_of_version);
    if (pathname.endsWith('/notes/')) return reply(searchParams.has('task_id') ? flow.notes_of_task : flow.notes_of_version);
    if (pathname.endsWith('/status-history/')) return { status: 200, body: flow.task_history.body.items };
    if (pathname.endsWith('/renders/')) return reply(found.artist_task_renders_no_render_folder);
    if (pathname === '/api/v1/notifications/summary/') return reply(quietDay.lead_summary_quiet);
    return page();
  });
}

beforeEach(() => {
  localStorage.clear();
  tokenStorage.setTokens({ access: 'a', refresh: 'r' });
  // The toolbar's project: My Work shows the caller's tasks on it.
  useProductionStore.setState({ activeProjectId: working.project_id });
});
afterEach(() => {
  cleanup();
  tokenStorage.clearTokens();
  vi.unstubAllGlobals();
});

describe('where a person starts', () => {
  const lead = { ...artist, permissions: [...artist.permissions, 'task.create', 'version.update', 'version.publish', 'shot.approve'] } as User;
  it.each([
    ['an artist', artist, '/my-work'],
    ['a lead', lead, '/my-team'],
    ['a supervisor', supervisor, '/dashboard'],
    ['a superuser', { ...artist, is_superuser: true } as User, '/dashboard'],
    ['a coordinator who moves tasks but makes no versions', { ...artist, permissions: artist.permissions.filter((p) => p !== 'version.create') } as User, '/dashboard'],
    ['someone who may only look', { ...artist, permissions: ['task.view', 'version.view'] } as User, '/dashboard'],
  ])('%s', (_who, user, path) => {
    show(user, <HomeRedirect />);
    expect(screen.getByTestId('where').textContent).toBe(path);
  });
});

describe('My Work', () => {
  it('asks for the caller’s tasks on the toolbar’s project and sorts them into sections', async () => {
    const next = { ...working, id: 'next', code: 'NEXT', status: 'Not Started', due_date: '2020-01-01' };
    const { calls } = backend({ 'In Progress': [working], 'Not Started': [next], 'Pending Review': [waiting] }, first('newest_with_job'));
    show(artist, <MyWorkPage />);
    expect(within(await screen.findByRole('region', { name: 'Working on' })).getByRole('listitem', { name: working.code })).toBeTruthy();
    expect(within(screen.getByRole('region', { name: 'Up next' })).getByText(/Overdue/)).toBeTruthy();
    const sent = screen.getByRole('region', { name: 'Waiting for review' });
    expect(await within(sent).findByText(/making the review copy/)).toBeTruthy();
    expect(within(sent).queryByRole('button', { name: /Submit/ })).toBeNull();
    expect(screen.queryByRole('region', { name: 'Fix first' })).toBeNull();
    const lists = calls.map(url).filter((u) => u.pathname === '/api/v1/tasks/');
    expect(lists).toHaveLength(4);
    for (const u of lists) expect([u.searchParams.get('assignee_id'), u.searchParams.get('ordering'), u.searchParams.get('project_id')]).toEqual([artist.id, 'due_date', working.project_id]);
  });

  it('follows the toolbar’s project, and asks for nothing without one', async () => {
    const { calls } = backend({ 'In Progress': [working] });
    useProductionStore.setState({ activeProjectId: null });
    show(artist, <MyWorkPage />);
    expect(await screen.findByText('Choose a project in the toolbar.')).toBeTruthy();
    expect(calls.filter((c) => url(c).pathname === '/api/v1/tasks/')).toHaveLength(0);
    const summaries = () => calls.filter((c) => url(c).pathname === '/api/v1/notifications/summary/').map((c) => url(c).searchParams.get('project'));
    expect(summaries()).toEqual([]); // CR-95: the Today card is the toolbar project's too
    useProductionStore.setState({ activeProjectId: 'other-project' });
    await waitFor(() => expect(calls.filter((c) => url(c).pathname === '/api/v1/tasks/').map((c) => url(c).searchParams.get('project_id'))).toEqual(Array(4).fill('other-project')));
    await waitFor(() => expect(summaries()).toEqual(['other-project']));
    expect(screen.queryByText('Choose a project in the toolbar.')).toBeNull();
    expect(screen.queryByRole('combobox', { name: /Project/ })).toBeNull();
  });

  it('a retake shows what the supervisor said', async () => {
    backend({ Retake: [flow.mine_retake.body.results[0]] }, first('newest_retake'));
    show(artist, <MyWorkPage />);
    const fix = await screen.findByRole('region', { name: 'Fix first' });
    expect(await within(fix).findByText('The left foot slides')).toBeTruthy();
    const newest = flow.newest_retake.body.results[0];
    const at = within(fix).getByRole('link', { name: `Watch frame 1042 of ${newest.code}` });
    expect(at.getAttribute('href')).toBe(`/versions/${newest.id}?tab=compare&frame=1042`); // A4: beside the version before
    expect(within(fix).getByText('Landing: More weight on impact')).toBeTruthy();
    expect(within(fix).getByRole('link', { name: 'Watch v001' })).toBeTruthy();
  });

  it('a waiting version whose frames stopped says so and offers Submit again (CR-77)', async () => {
    const stopped = { ...(sources.newest_while_uploading.body as { results: Version[] }).results[0], artist_id: artist.id };
    backend({ 'Pending Review': [waiting] }, stopped);
    show(artist, <MyWorkPage />);
    const sent = await screen.findByRole('region', { name: 'Waiting for review' });
    expect(await within(sent).findByText(/not every frame arrived, submit it again/)).toBeTruthy();
    expect(within(sent).getByRole('button', { name: `Submit ${waiting.code} for review` })).toBeTruthy();
  });

  it('a version sent back while its task still waits is work to fix', async () => {
    backend({ 'Pending Review': [waiting] }, first('newest_retake'));
    show(artist, <MyWorkPage />);
    expect(await screen.findByRole('region', { name: 'Fix first' })).toBeTruthy();
    expect(screen.queryByRole('region', { name: 'Waiting for review' })).toBeNull();
  });

  it('says when some notes could not be loaded, and keeps the rest', async () => {
    backend({ Retake: [{ ...waiting, status: 'Retake' }] }, first('newest_retake'), (c) => (url(c).pathname === '/api/v1/reviews/' ? { status: 403, body: {} } : undefined));
    show(artist, <MyWorkPage />);
    expect(await screen.findByText('Some notes could not be loaded.')).toBeTruthy();
    expect(screen.getByText('Landing: More weight on impact')).toBeTruthy();
  });

  it('does not ask for project notes as a member of one department: the server answers 404', async () => {
    const member = { ...artist, project_memberships: [{ project_id: waiting.project_id, status: 'active', department: 'Animation' }] } as unknown as User;
    const { calls } = backend({ Retake: [{ ...waiting, status: 'Retake' }] }, first('newest_retake'));
    show(member, <MyWorkPage />);
    expect(await screen.findByText('The left foot slides')).toBeTruthy();
    expect(calls.some((c) => url(c).pathname.endsWith('/notes/'))).toBe(false);
  });

  it('starting the timer on a task up next moves it to Working on', async () => {
    // docs/sync/tools/test_capture_artist_timer.py
    const timer = loadSample<Record<string, Captured>>('production/_artist_timer_flow.json');
    const before = { ...timer.mine_not_started.body.results[0], assignee_id: artist.id } as Task;
    const after = { ...timer.mine_in_progress.body.results[0], assignee_id: artist.id } as Task;
    let moved = false;
    const { calls } = backend({}, undefined, (c) => {
      if (c.method === 'PATCH') {
        moved = true;
        return reply(timer.task_to_in_progress);
      }
      const status = url(c).searchParams.get('status');
      if (url(c).pathname === '/api/v1/tasks/' && status === 'Not Started') return moved ? page() : page(before);
      if (url(c).pathname === '/api/v1/tasks/' && status === 'In Progress') return moved ? page(after) : page();
      return undefined;
    });
    show(artist, <MyWorkPage />);
    const next = await screen.findByRole('region', { name: 'Up next' });
    fireEvent.click(within(next).getByRole('button', { name: `Start timer on ${before.code}` }));
    const working = await screen.findByRole('region', { name: 'Working on' });
    expect(within(working).getByRole('listitem', { name: before.code })).toBeTruthy();
    expect(within(working).getByText(/Timer running/)).toBeTruthy();
    expect(screen.queryByRole('region', { name: 'Up next' })).toBeNull();
    expect(calls.filter((c) => c.method === 'PATCH').map((c) => c.body)).toEqual([{ status: 'In Progress' }]);
    useTimerStore.getState().resetTimer();
  });

  it('the status menu needs task.update (CR-81: the caller’s own tasks only, which are all My Work lists)', async () => {
    backend({ 'In Progress': [working] });
    show({ ...artist, permissions: artist.permissions.filter((p) => p !== 'task.update') } as User, <MyWorkPage />);
    await screen.findByRole('region', { name: 'Working on' });
    expect(screen.queryByLabelText(`Status of ${working.code}`)).toBeNull();
    cleanup();
    backend({ 'In Progress': [working] });
    show(artist, <MyWorkPage />);
    expect(await screen.findByLabelText(`Status of ${working.code}`)).toBeTruthy();
  });

  it('with no tasks, says so', async () => {
    backend({});
    show(artist, <MyWorkPage />);
    expect(await screen.findByText('Nothing assigned to you')).toBeTruthy();
  });
});

describe('searching and the views of My Work', () => {
  it('a search goes to the server with every section’s request; one that finds nothing says so', async () => {
    const { calls } = backend({ 'In Progress': [working], 'Pending Review': [waiting] }, undefined, (c) => (url(c).searchParams.get('search') === 'zzz' ? page() : undefined));
    show(artist, <MyWorkPage />);
    await screen.findByRole('region', { name: 'Working on' });
    expect(calls.some((c) => url(c).searchParams.has('search'))).toBe(false);
    fireEvent.change(screen.getByLabelText('Search my tasks'), { target: { value: '  zzz ' } });
    expect(await screen.findByText('No tasks match')).toBeTruthy();
    const searched = calls.filter((c) => url(c).pathname === '/api/v1/tasks/' && url(c).searchParams.get('search') === 'zzz');
    expect(searched.map((c) => url(c).searchParams.get('status')).sort()).toEqual(['In Progress', 'Not Started', 'Pending Review', 'Retake']);
    expect(searched.every((c) => url(c).searchParams.get('assignee_id') === artist.id)).toBe(true);
    // the box stays, so the search can be cleared
    fireEvent.change(screen.getByLabelText('Search my tasks'), { target: { value: '' } });
    expect(await screen.findByRole('region', { name: 'Working on' })).toBeTruthy();
  });

  it('starts on cards; the table keeps the sections, with the status menu and Submit', async () => {
    backend({ 'In Progress': [working] });
    show(artist, <MyWorkPage />);
    await screen.findByRole('region', { name: 'Working on' });
    expect(screen.getByRole('button', { name: 'Card view' }).getAttribute('aria-pressed')).toBe('true');
    expect(screen.queryByRole('table')).toBeNull();
    fireEvent.click(screen.getByRole('button', { name: 'Table view' }));
    const table = screen.getByRole('table', { name: 'Working on' });
    const row = within(table).getByRole('link', { name: `${working.code} · ${working.title}` }).closest('tr') as HTMLElement;
    expect(within(row).getByLabelText(`Status of ${working.code}`)).toBeTruthy();
    expect(within(row).getByRole('button', { name: `Submit ${working.code} for review` })).toBeTruthy();
    expect(localStorage.getItem('studiohub.listView:/my-work')).toBe('table');
  });

  it('a card is the Tasks page’s card: the task, then link, priority, due date, hours, status and time, in a grid; the project is the toolbar’s', async () => {
    backend({ 'In Progress': [working] });
    show(artist, <MyWorkPage />);
    const grid = await screen.findByRole('list', { name: 'Working on' });
    expect(grid.className).toContain('grid');
    const card = within(grid).getByRole('listitem', { name: working.code });
    expect(within(card).getByRole('heading').textContent).toBe(`${working.code} · ${working.title}`);
    expect(within(card).getAllByRole('term').map((t) => t.textContent)).toEqual(['For', 'Priority', 'Due', 'Hours', 'Status', 'Time']);
    const value = (label: string) => within(card).getByText(label, { selector: 'dt' }).nextElementSibling as HTMLElement;
    expect(value('Priority').textContent).toBe(working.priority);
    expect(within(value('Status')).getByLabelText(`Status of ${working.code}`)).toBeTruthy();
    expect(within(card).getByRole('button', { name: `Submit ${working.code} for review` })).toBeTruthy();
    // A3: the way to what the task's shot holds
    expect(within(card).getByRole('link', { name: `What you need for ${working.code}` }).getAttribute('href')).toBe(`/tasks/${working.id}?tab=context`);
    fireEvent.click(screen.getByRole('button', { name: 'Table view' }));
    expect(within(screen.getByRole('table', { name: 'Working on' })).getByRole('link', { name: `What you need for ${working.code}` }).getAttribute('href')).toBe(`/tasks/${working.id}?tab=context`);
  });

  it('sorts like the Tasks page: Sort by and its direction on cards, the headers in the table; every section asks the server', async () => {
    const { calls } = backend({ 'In Progress': [working] });
    show(artist, <MyWorkPage />);
    await screen.findByRole('region', { name: 'Working on' });
    const orderings = () => [...new Set(calls.filter((c) => url(c).pathname === '/api/v1/tasks/').slice(-4).map((c) => url(c).searchParams.get('ordering')))];
    expect(orderings()).toEqual(['due_date']); // the default: what is due first
    chooseValue(screen.getByLabelText('Sort by'), 'priority');
    await waitFor(() => expect(orderings()).toEqual(['priority']));
    expect(calls.filter((c) => url(c).searchParams.get('ordering') === 'priority').map((c) => url(c).searchParams.get('status')).sort()).toEqual(['In Progress', 'Not Started', 'Pending Review', 'Retake']);
    fireEvent.click(screen.getByRole('button', { name: 'Ascending, switch to descending' }));
    await waitFor(() => expect(orderings()).toEqual(['-priority']));

    fireEvent.click(screen.getByRole('button', { name: 'Table view' }));
    expect(screen.queryByLabelText('Sort by')).toBeNull();
    const header = (name: string) => within(screen.getByRole('table', { name: 'Working on' })).getByRole('columnheader', { name: new RegExp(`^${name}`) });
    expect(header('Priority').getAttribute('aria-sort')).toBe('descending');
    fireEvent.click(within(header('Task')).getByRole('button'));
    await waitFor(() => expect(orderings()).toEqual(['code']));
    expect(header('Task').getAttribute('aria-sort')).toBe('ascending');
    fireEvent.click(within(header('Task')).getByRole('button'));
    await waitFor(() => expect(orderings()).toEqual(['-code']));
    fireEvent.click(within(header('Task')).getByRole('button'));
    await waitFor(() => expect(orderings()).toEqual(['due_date'])); // a third click: the default again
    expect(within(screen.getByRole('table', { name: 'Working on' })).queryByRole('columnheader', { name: /^Project/ })).toBeNull();
  });

  it('the board’s lanes are the sections, with no Approved or Retake lane, and the choice is remembered', async () => {
    // the captured retake, as another task (the capture moved one task through every status)
    const retake = { ...flow.mine_retake.body.results[0], id: 'retake-1', code: 'SUB_RETAKE' } as Task;
    const waits = { ...waiting, id: 'waiting-1', code: 'SUB_WAITING' } as Task; // likewise
    backend({ Retake: [retake], 'In Progress': [working], 'Pending Review': [waits] });
    show(artist, <MyWorkPage />);
    await screen.findByRole('region', { name: 'Working on' });
    fireEvent.click(screen.getByRole('button', { name: 'Board view' }));
    const lanes = screen.getAllByRole('region').map((r) => r.getAttribute('aria-label'));
    expect(lanes).toEqual(['Fix first', 'Working on', 'Up next', 'Waiting for review']);
    expect(within(screen.getByRole('region', { name: 'Fix first' })).getByRole('article', { name: retake.code })).toBeTruthy();
    expect(within(screen.getByRole('region', { name: 'Working on' })).getByRole('article', { name: working.code })).toBeTruthy();
    expect(within(screen.getByRole('region', { name: 'Waiting for review' })).getByRole('article', { name: waits.code })).toBeTruthy();
    // Submit for review on the card, as in the other views; a waiting task with a finished version has none
    expect(within(screen.getByRole('article', { name: working.code })).getByRole('button', { name: `Submit ${working.code} for review` })).toBeTruthy();
    expect(within(screen.getByRole('article', { name: waits.code })).queryByRole('button', { name: /^Submit / })).toBeNull();
    cleanup();
    backend({ 'In Progress': [working] });
    show(artist, <MyWorkPage />);
    expect(await screen.findByRole('article', { name: working.code })).toBeTruthy(); // a card: the board again
    expect(screen.getByRole('button', { name: 'Board view' }).getAttribute('aria-pressed')).toBe('true');
  });

  it('a card dropped on a lane takes its status; nothing is dropped on Fix first', async () => {
    const dnd = { setData: vi.fn(), getData: vi.fn(), effectAllowed: '', dropEffect: '' };
    const drag = (card: HTMLElement, lane: HTMLElement) => {
      fireEvent.dragStart(card, { dataTransfer: dnd });
      const over = createEvent.dragOver(lane, { dataTransfer: dnd });
      fireEvent(lane, over);
      fireEvent.drop(lane, { dataTransfer: dnd });
      return over.defaultPrevented;
    };
    const { calls } = backend({ 'In Progress': [working] }, undefined, (c) => (c.method === 'PATCH' ? reply(flow.task_to_retake) : undefined));
    localStorage.setItem('studiohub.listView:/my-work', 'board');
    show(artist, <MyWorkPage />);
    const card = await screen.findByRole('article', { name: working.code });
    expect(drag(card, screen.getByRole('region', { name: 'Fix first' }))).toBe(false);
    expect(calls.some((c) => c.method === 'PATCH')).toBe(false);
    expect(drag(card, screen.getByRole('region', { name: 'Up next' }))).toBe(true);
    await waitFor(() => expect(calls.find((c) => c.method === 'PATCH')?.body).toEqual({ status: 'Not Started' }));
    expect(url(calls.find((c) => c.method === 'PATCH') as MockCall).pathname).toBe(`/api/v1/tasks/${working.id}/`);
  });

  it('a card dropped on Waiting for review opens Submit for review, and nothing moves until it is sent', async () => {
    const dnd = { setData: vi.fn(), getData: vi.fn(), effectAllowed: '', dropEffect: '' };
    const { calls } = backend({ 'In Progress': [working] });
    localStorage.setItem('studiohub.listView:/my-work', 'board');
    show(artist, <MyWorkPage />);
    const card = await screen.findByRole('article', { name: working.code });
    fireEvent.dragStart(card, { dataTransfer: dnd });
    const lane = screen.getByRole('region', { name: 'Waiting for review' });
    const over = createEvent.dragOver(lane, { dataTransfer: dnd });
    fireEvent(lane, over);
    expect(over.defaultPrevented).toBe(true); // it may go there
    fireEvent.drop(lane, { dataTransfer: dnd });
    const dialog = await screen.findByRole('dialog');
    expect(within(dialog).getByText(new RegExp(working.code))).toBeTruthy();
    expect(calls.some((c) => c.method === 'PATCH')).toBe(false);
    fireEvent.click(within(dialog).getByRole('button', { name: /cancel/i }));
    await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull());
    expect(calls.some((c) => c.method !== 'GET')).toBe(false);
  });

  it('the arrow and the status menu to Pending Review open Submit for review too', async () => {
    const { calls } = backend({ 'In Progress': [working] });
    localStorage.setItem('studiohub.listView:/my-work', 'board');
    show(artist, <MyWorkPage />);
    const card = within(await screen.findByRole('article', { name: working.code }));
    fireEvent.click(card.getByRole('button', { name: `Move ${working.code} to Pending Review` }));
    expect(await screen.findByRole('dialog')).toBeTruthy();
    fireEvent.click(within(screen.getByRole('dialog')).getByRole('button', { name: /cancel/i }));
    await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull());
    chooseValue(card.getByLabelText(new RegExp(`status of ${working.code}`, 'i')), 'Pending Review');
    expect(await screen.findByRole('dialog')).toBeTruthy();
    expect(calls.some((c) => c.method === 'PATCH')).toBe(false);
  });

  it('not even a lead who may send work back drops a card on Fix first: My Work is their own work', async () => {
    const dnd = { setData: vi.fn(), getData: vi.fn(), effectAllowed: '', dropEffect: '' };
    const { calls } = backend({ 'Pending Review': [waiting] });
    localStorage.setItem('studiohub.listView:/my-work', 'board');
    show({ ...artist, permissions: [...artist.permissions, 'task.create', 'version.update'] } as User, <MyWorkPage />);
    const card = await screen.findByRole('article', { name: waiting.code });
    fireEvent.dragStart(card, { dataTransfer: dnd });
    const lane = screen.getByRole('region', { name: 'Fix first' });
    const over = createEvent.dragOver(lane, { dataTransfer: dnd });
    fireEvent(lane, over);
    expect(over.defaultPrevented).toBe(false);
    expect(calls.some((c) => c.method === 'PATCH')).toBe(false);
  });

  it('the board says when it shows only some of the tasks', async () => {
    mockFetch((c) => (url(c).pathname === '/api/v1/tasks/' ? { status: 200, body: { count: url(c).searchParams.get('status') === 'In Progress' ? 80 : 0, next: null, previous: null, results: url(c).searchParams.get('status') === 'In Progress' ? [working] : [] } } : url(c).pathname === '/api/v1/notifications/summary/' ? reply(quietDay.lead_summary_quiet) : page()));
    localStorage.setItem('studiohub.listView:/my-work', 'board');
    show(artist, <MyWorkPage />);
    expect(await screen.findByText(/Showing 1 of 80 tasks/)).toBeTruthy();
  });
});

describe('what counts as feedback', () => {
  const review = flow.reviews_of_version.body.results[0] as Review;
  const version = first('newest_retake').id;
  const other = { ...review.versions[0], id: 'other' };
  const loose = { ...review, comments: [{ ...review.comments[0], version_id: null }] };

  it('a comment on the whole review counts only when the review shows just this version', () => {
    expect(fromReviews([loose], version, artist.id)).toHaveLength(1);
    expect(fromReviews([{ ...loose, versions: [...review.versions, other] }], version, artist.id)).toEqual([]);
  });

  it('leaves out resolved comments and the caller’s own', () => {
    expect(fromReviews([{ ...review, comments: [{ ...review.comments[0], is_resolved: true }] }], version, artist.id)).toEqual([]);
    expect(fromReviews([review], version, supervisor.id)).toEqual([]);
  });

  it('takes the reason of the latest move only, and only into Retake', () => {
    const [row] = flow.task_history.body.items;
    const retake = { ...row, reason: 'Too soft' };
    expect(fromHistory([retake], artist.id).map((i) => i.text)).toEqual(['Too soft']);
    expect(fromHistory([{ ...row, to_status: 'In Progress', reason: 'x' }, retake], artist.id)).toEqual([]);
  });
});

describe('the same note from several places', () => {
  const item = (id: string, text: string, who = 'Sam') => ({ id, who, text, frame: null, at: '2026-12-08T10:00:00Z' });

  it('is shown once: a decision’s note over the reason in the history, and over its copies on other parts', () => {
    const rows = [item('history', 'More weight'), item('note', 'Retake: SH010: More weight'), item('copy', 'Retake: SH010: More weight')];
    expect(distinct(rows).map((r) => r.text)).toEqual(['Retake: SH010: More weight']);
    expect(distinct([item('a', 'More weight'), item('b', 'Retake: SH010: More weight', 'Ana')])).toHaveLength(2);
  });
});

describe('Submit for review', () => {
  const movie = new File(['x'], 'landing.MOV');
  const sends = (calls: MockCall[]) => calls.filter((c) => c.method !== 'GET').map((c) => `${c.method} ${url(c).pathname}`);
  const SUBMIT = `POST /api/v1/tasks/${working.id}/submit/`;
  const UPLOAD = `POST /api/v1/versions/${first('newest_without_movie').id}/review-media/`;
  const MOVE = `PATCH /api/v1/tasks/${working.id}/`;

  const server = (answers: Captured[]) => (c: MockCall) => (c.method === 'GET' ? undefined : reply(answers.shift() as Captured));
  async function open(task: Task) {
    show(artist, <SubmitReviewButton task={task} />);
    fireEvent.click(screen.getByRole('button', { name: `Submit ${task.code} for review` }));
    return within(await screen.findByRole('dialog'));
  }
  async function submit(dialog: ReturnType<typeof within>, file = movie) {
    fireEvent.change(dialog.getByLabelText('Movie or image'), { target: { files: [file] } });
    const button = dialog.getByRole('button', { name: 'Submit for review' }) as HTMLButtonElement;
    await waitFor(() => expect(button.disabled).toBe(false));
    fireEvent.click(button);
  }

  it('sends the movie and the note in one request', async () => {
    const { calls } = backend({}, undefined, server([dailies.submit_202]));
    const dialog = await open(working);
    expect((dialog.getByRole('button', { name: 'Submit for review' }) as HTMLButtonElement).disabled).toBe(true);
    fireEvent.change(dialog.getByLabelText('Note'), { target: { value: ' Softer landing ' } });
    const append = vi.spyOn(FormData.prototype, 'append');
    await submit(dialog);
    await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull());
    expect(sends(calls)).toEqual([SUBMIT]);
    expect(append.mock.calls).toEqual([['file', movie], ['notes', 'Softer landing']]);
    append.mockRestore();
  });

  it('a refused movie can be tried again: nothing was made', async () => {
    const { calls } = backend({}, undefined, server([dailies.submit_refused_400, dailies.submit_202]));
    const dialog = await open(working);
    await submit(dialog);
    expect((await dialog.findByRole('alert')).textContent).toMatch(/Upload a movie or a still/);
    await submit(dialog);
    await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull());
    expect(sends(calls)).toEqual([SUBMIT, SUBMIT]);
  });

  it('puts a new movie on a version whose movie never worked', async () => {
    const { calls } = backend({}, first('newest_without_movie'), server([flow.upload_202, flow.task_to_review]));
    const dialog = await open(working);
    expect(await dialog.findByText(/v001 has no movie yet/)).toBeTruthy();
    await submit(dialog);
    await waitFor(() => expect(sends(calls)).toEqual([UPLOAD, MOVE]));
  });

  it('refuses another kind of file before anything is sent', async () => {
    const { calls } = backend({});
    const dialog = await open(working);
    fireEvent.change(dialog.getByLabelText('Movie or image'), { target: { files: [new File(['x'], 'scene.ma')] } });
    expect(dialog.getByRole('alert').textContent).toMatch(/scene\.ma is not a movie or an image/);
    expect((dialog.getByRole('button', { name: 'Submit for review' }) as HTMLButtonElement).disabled).toBe(true);
    expect(sends(calls)).toEqual([]);
  });

  describe('an image sequence or a render on studio storage (CR-77)', () => {
    const made = sources.submit_sequence_202.body as Version;
    const row = made.review_media_job?.id as string;
    const frame = (n: number) => new File(['x'], `sub_sh010_comp_v001.${n}.exr`);
    const tab = (dialog: ReturnType<typeof within>, name: string) => fireEvent.click(dialog.getByRole('tab', { name }));
    const go = async (dialog: ReturnType<typeof within>) => {
      const button = dialog.getByRole('button', { name: 'Submit for review' }) as HTMLButtonElement;
      await waitFor(() => expect(button.disabled).toBe(false));
      fireEvent.click(button);
    };

    it('sends the sequence with the submit, then its frames on the row it opened, then completes it', async () => {
      const { calls } = backend({}, undefined, server([sources.submit_sequence_202, sources.frames, sources.complete]));
      const dialog = await open(working);
      tab(dialog, 'Image sequence');
      fireEvent.change(dialog.getByLabelText('Folder of frames'), { target: { files: [frame(1003), frame(1001), frame(1002), new File(['x'], '.DS_Store')] } });
      expect(dialog.getByText(/frames 1001–1003 · 3 frames/)).toBeTruthy();
      fireEvent.change(dialog.getByLabelText('Note'), { target: { value: 'Comp v1' } });
      const append = vi.spyOn(FormData.prototype, 'append');
      await go(dialog);
      await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull());
      expect(sends(calls)).toEqual([SUBMIT, `POST /api/v1/review-media/${row}/frames/`, `POST /api/v1/review-media/${row}/complete/`]);
      expect(append.mock.calls.slice(0, 5)).toEqual([['name', 'sub_sh010_comp_v001'], ['extension', 'exr'], ['first_frame', '1001'], ['last_frame', '1003'], ['notes', 'Comp v1']]);
      expect(append.mock.calls.slice(5).map(([, f]) => (f as File).name)).toEqual(['sub_sh010_comp_v001.1001.exr', 'sub_sh010_comp_v001.1002.exr', 'sub_sh010_comp_v001.1003.exr']);
      append.mockRestore();
    });

    it('refuses a folder with a missing frame before anything is sent', async () => {
      const { calls } = backend({});
      const dialog = await open(working);
      tab(dialog, 'Image sequence');
      fireEvent.change(dialog.getByLabelText('Frames'), { target: { files: [frame(1001), frame(1003)] } });
      expect(dialog.getByRole('alert').textContent).toMatch(/1 frame is missing between 1001 and 1003/);
      expect((dialog.getByRole('button', { name: 'Submit for review' }) as HTMLButtonElement).disabled).toBe(true);
      expect(sends(calls)).toEqual([]);
    });

    it('says the version was made when the frames stop, and the next submit starts them again on it', async () => {
      const first = backend({}, undefined, server([sources.submit_sequence_202, sources.frames_again_400]));
      let dialog = await open(working);
      tab(dialog, 'Image sequence');
      fireEvent.change(dialog.getByLabelText('Frames'), { target: { files: [frame(1001), frame(1002), frame(1003)] } });
      await go(dialog);
      expect((await dialog.findByRole('alert')).textContent).toMatch(/^v001 was made, but not every frame arrived: .*already sent.* Submit again to send them\.$/);
      expect(sends(first.calls)).toEqual([SUBMIT, `POST /api/v1/review-media/${row}/frames/`]);
      cleanup();

      // the captured version, made by this file's artist (another capture, another id)
      const waiting = { ...(sources.newest_while_uploading.body as { results: Version[] }).results[0], artist_id: artist.id };
      const again = sources.open_sequence_on_version.body as { id: string };
      const second = backend({}, waiting, server([sources.cancel_upload, sources.open_sequence_on_version, sources.frames, sources.complete, flow.task_to_review]));
      dialog = await open({ ...working, status: 'In Progress' });
      expect(await dialog.findByText(/v001 has no movie yet/)).toBeTruthy();
      tab(dialog, 'Image sequence');
      fireEvent.change(dialog.getByLabelText('Frames'), { target: { files: [frame(1001), frame(1002), frame(1003)] } });
      await go(dialog);
      await waitFor(() =>
        expect(sends(second.calls)).toEqual([
          `DELETE /api/v1/review-media/${row}/`,
          `POST /api/v1/versions/${waiting.id}/review-media/sequence/`,
          `POST /api/v1/review-media/${again.id}/frames/`,
          `POST /api/v1/review-media/${again.id}/complete/`,
          MOVE,
        ])
      );
    });

    it('puts a render on studio storage on a version whose movie never worked', async () => {
      // docs/sync/tools/test_capture_review_folder.py: a movie read from the project's review folder
      const folder = loadSample<Record<string, Captured>>('production/_review_folder_flow.json');
      const empty = first('newest_without_movie');
      const { calls } = backend({}, empty, server([folder.from_storage_movie_202, flow.task_to_review]));
      const dialog = await open(working);
      expect(await dialog.findByText(/v001 has no movie yet/)).toBeTruthy();
      tab(dialog, 'On studio storage');
      fireEvent.change(dialog.getByLabelText("Path in the project's review folder"), { target: { value: 'sh010/comp/v003/sh010_comp_v003.mov' } });
      await go(dialog);
      await waitFor(() => expect(sends(calls)).toEqual([`POST /api/v1/versions/${empty.id}/review-media/from-storage/`, MOVE]));
      expect(calls.find((c) => c.method === 'POST')?.body).toEqual({ path: 'sh010/comp/v003/sh010_comp_v003.mov' });
    });

    it('sends a render on studio storage by its path and range, and shows the server’s refusal', async () => {
      const { calls } = backend({}, undefined, server([sources.submit_path_outside_folder_400, sources.submit_storage_202]));
      const dialog = await open(working);
      tab(dialog, 'On studio storage');
      const path = dialog.getByLabelText("Path in the project's review folder");
      fireEvent.change(path, { target: { value: '../other/sh010.mov' } });
      expect(dialog.queryByLabelText('First frame')).toBeNull();
      await go(dialog);
      expect((await dialog.findByRole('alert')).textContent).toMatch(/'\.' or '\.\.' segments/);

      fireEvent.change(path, { target: { value: ' sh010/light/sh010_light_v001.%04d.exr ' } });
      fireEvent.change(dialog.getByLabelText('First frame'), { target: { value: '1001' } });
      const append = vi.spyOn(FormData.prototype, 'append');
      fireEvent.change(dialog.getByLabelText('Last frame'), { target: { value: '1000' } });
      await go(dialog);
      expect((await dialog.findByRole('alert')).textContent).toMatch(/runs from the first frame up to the last/);
      fireEvent.change(dialog.getByLabelText('Last frame'), { target: { value: '1048' } });
      await go(dialog);
      await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull());
      expect(sends(calls)).toEqual([SUBMIT, SUBMIT]);
      expect(append.mock.calls).toEqual([['path', 'sh010/light/sh010_light_v001.%04d.exr'], ['first_frame', '1001'], ['last_frame', '1048']]);
      append.mockRestore();
    });

    describe('the newest render on studio storage (CR-84)', () => {
      const listed = found.artist_task_renders.body as TaskRenders;
      const [sequence, movie] = listed.renders as [TaskRender, TaskRender];
      const RENDERS = `/api/v1/tasks/${working.id}/renders/`;
      const pathField = (dialog: ReturnType<typeof within>) => dialog.getByLabelText("Path in the project's review folder") as HTMLInputElement;
      const answering = (answer: MockReply, then: (c: MockCall) => MockReply | undefined = () => undefined) => (c: MockCall) => (url(c).pathname === RENDERS ? answer : then(c));

      it('the captured answer has exactly the pinned keys, and the folder is shown only beside the review folder', () => {
        const sorted = (o: object) => Object.keys(o).sort();
        expect(sorted(listed)).toEqual(sorted(TASKRENDERS_KEYS));
        for (const render of listed.renders) expect(sorted(render)).toEqual(sorted(TASKRENDER_KEYS));
        expect(found.artist_task_renders_no_render_folder.body).toEqual({ available: false, truncated: false, renders: [] });
        expect(found.producer_render_folder.body.render_folder).toBe('{sequence}/{shot}/{department}');
        expect(found.artist_project_detail.body).not.toHaveProperty('render_folder');
        expect(found.producer_render_folder_version_token_400.status).toBe(400);
        expect(found.other_artist_task_renders_403.body.error.code).toBe('not_your_task');
      });

      it('opens with the newest render filled in, and the others to pick', async () => {
        const { calls } = backend({}, undefined, answering(reply(found.artist_task_renders), server([sources.submit_storage_202])));
        const dialog = await open(working);
        expect(calls.some((c) => url(c).pathname === RENDERS)).toBe(false); // asked only for the storage tab
        tab(dialog, 'On studio storage');
        expect(await dialog.findByText('Your renders, the newest first')).toBeTruthy();
        await waitFor(() => expect(pathField(dialog).value).toBe(sequence.path));
        expect((dialog.getByLabelText('First frame') as HTMLInputElement).value).toBe('1001');
        expect((dialog.getByLabelText('Last frame') as HTMLInputElement).value).toBe('1048');
        const newest = dialog.getByRole('button', { name: /wrk_sh0010_comp_v002/ });
        expect(newest.getAttribute('aria-pressed')).toBe('true');
        expect(newest.textContent).toMatch(/Frames 1.?001–1.?048/);

        const older = dialog.getByRole('button', { name: /wrk_sh0010_comp_v001/ });
        expect(older.textContent).toMatch(/Movie/);
        fireEvent.click(older);
        expect(pathField(dialog).value).toBe(movie.path);
        expect(older.getAttribute('aria-pressed')).toBe('true');
        expect(dialog.queryByLabelText('First frame')).toBeNull();
        const append = vi.spyOn(FormData.prototype, 'append');
        await go(dialog);
        await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull());
        expect(sends(calls)).toEqual([SUBMIT]);
        expect(append.mock.calls).toEqual([['path', movie.path]]);
        append.mockRestore();
      });

      it('keeps a path typed before the list arrives', async () => {
        backend({}, undefined, answering({ ...reply(found.artist_task_renders), delayMs: 150 }));
        const dialog = await open(working);
        tab(dialog, 'On studio storage');
        fireEvent.change(pathField(dialog), { target: { value: 'mine/typed.mov' } });
        expect(await dialog.findByText('Your renders, the newest first')).toBeTruthy();
        expect(pathField(dialog).value).toBe('mine/typed.mov');
      });

      it('fills the newest in once: a cleared path stays cleared', async () => {
        backend({}, undefined, answering(reply(found.artist_task_renders)));
        const dialog = await open(working);
        tab(dialog, 'On studio storage');
        await waitFor(() => expect(pathField(dialog).value).toBe(sequence.path));
        fireEvent.change(pathField(dialog), { target: { value: '' } });
        tab(dialog, 'File');
        tab(dialog, 'On studio storage');
        await dialog.findByText('Your renders, the newest first');
        expect(pathField(dialog).value).toBe('');
      });

      it('adds nothing without a render folder, and says so when the list is refused', async () => {
        const { calls } = backend({});
        const dialog = await open(working);
        tab(dialog, 'On studio storage');
        await waitFor(() => expect(calls.some((c) => url(c).pathname === RENDERS)).toBe(true));
        await waitFor(() => expect(dialog.queryByText('Looking for your renders…')).toBeNull());
        expect(dialog.queryByText(/Your renders|No render/)).toBeNull();
        expect(pathField(dialog).value).toBe('');
        cleanup();

        backend({}, undefined, answering(reply(found.other_artist_task_renders_403)));
        const refused = await open(working);
        tab(refused, 'On studio storage');
        expect(await refused.findByText('Your renders could not be listed. Type the path instead.')).toBeTruthy();
      });

      it('says when the folder is empty, when frames are missing and when the folder was cut short', async () => {
        backend({}, undefined, answering({ status: 200, body: { ...listed, renders: [] } }));
        const empty = await open(working);
        tab(empty, 'On studio storage');
        expect(await empty.findByText("No render in this task's folder yet. Type the path, or render first.")).toBeTruthy();
        cleanup();

        backend({}, undefined, answering({ status: 200, body: { ...listed, truncated: true, renders: [{ ...sequence, frames: 45, missing: 3 }] } }));
        const gaps = await open(working);
        tab(gaps, 'On studio storage');
        expect((await gaps.findByRole('button', { name: /wrk_sh0010_comp_v002/ })).textContent).toMatch(/Frames 1.?001–1.?048, 3 missing/);
        expect(gaps.getByText(/a render deeper in it is not listed/)).toBeTruthy();
      });
    });
  });

  it('is offered to the assignee only, until the task is approved', () => {
    mockFetch(() => page());
    show(supervisor, <SubmitReviewButton task={working} />);
    expect(screen.queryByRole('button')).toBeNull();
    cleanup();
    show(artist, <SubmitReviewButton task={{ ...working, status: 'Approved' }} />);
    expect(screen.queryByRole('button')).toBeNull();
  });

  it('only the caller’s own waiting version without a picture is unfinished', () => {
    const empty = first('newest_without_movie');
    expect(isUnfinished(empty, artist.id)).toBe(true);
    expect(isUnfinished(empty, supervisor.id)).toBe(false);
    expect(isUnfinished({ ...empty, status: 'Not Started' }, artist.id)).toBe(false);
    expect(isUnfinished(first('newest_with_job'), artist.id)).toBe(false);
    expect(isUnfinished({ ...empty, review_media_job: { ...first('newest_with_job').review_media_job!, status: 'failed' } }, artist.id)).toBe(true);
    // CR-77: frames that stopped before the last
    expect(isUnfinished({ ...empty, review_media_job: { ...first('newest_with_job').review_media_job!, status: 'uploading' } }, artist.id)).toBe(true);
    expect(isUnfinished({ ...empty, review_media_job: { ...first('newest_with_job').review_media_job!, status: 'queued' } }, artist.id)).toBe(false);
  });
});

/**
 * Submitting can log the time in the same dialog: the stopwatch's when it runs on the task, or hours typed in. The log
 * is made after the submit worked, and the stopwatch stops only once the log is saved
 * (docs/sync/tools/test_capture_artist_timer.py).
 */
describe('Submit for review logs the time', () => {
  const timer = loadSample<Record<string, Captured>>('production/_artist_timer_flow.json');
  const movie = new File(['x'], 'landing.MOV');
  const sends = (calls: MockCall[]) => calls.filter((c) => c.method !== 'GET').map((c) => `${c.method} ${url(c).pathname}`);
  const SUBMIT = `POST /api/v1/tasks/${working.id}/submit/`;
  const LOG = 'POST /api/v1/timelogs/';
  const logBody = (calls: MockCall[]) => calls.find((c) => c.method === 'POST' && url(c).pathname === '/api/v1/timelogs/')?.body;
  const server = (answers: Captured[]) => (c: MockCall) => (c.method === 'GET' ? undefined : reply(answers.shift() as Captured));
  const version = dailies.submit_202.body.version_number as string;

  /** The stopwatch at 1 h 45 min on the task, not billable. */
  const timing = () =>
    useTimerStore.setState({ isRunning: true, activeTaskId: working.id, activeTaskCode: working.code, startTime: Date.now() - 6_300_000, elapsedSeconds: 0, isBillable: false });

  afterEach(() => {
    useTimerStore.getState().resetTimer();
    vi.restoreAllMocks();
  });

  async function open(user: User = artist) {
    show(user, <SubmitReviewButton task={working} />);
    fireEvent.click(screen.getByRole('button', { name: `Submit ${working.code} for review` }));
    return within(await screen.findByRole('dialog'));
  }
  async function submit(dialog: ReturnType<typeof within>) {
    fireEvent.change(dialog.getByLabelText('Movie or image'), { target: { files: [movie] } });
    const button = dialog.getByRole('button', { name: 'Submit for review' }) as HTMLButtonElement;
    await waitFor(() => expect(button.disabled).toBe(false));
    fireEvent.click(button);
  }

  it('logs the timer’s time after the submit, then stops the timer', async () => {
    timing();
    const success = vi.spyOn(notify, 'success').mockImplementation(() => undefined);
    const { calls } = backend({}, undefined, server([dailies.submit_202, timer.timelog_after_submit]));
    const dialog = await open();
    const box = dialog.getByRole('checkbox', { name: /Log the timer’s time and stop it|Log the timer's time and stop it/ }) as HTMLInputElement;
    expect(box.checked).toBe(true);
    expect((dialog.getByLabelText('Hours') as HTMLInputElement).value).toBe('1.75');
    fireEvent.change(dialog.getByLabelText('Note'), { target: { value: 'Softer landing' } });
    await submit(dialog);
    await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull());
    expect(sends(calls)).toEqual([SUBMIT, LOG]);
    expect(logBody(calls)).toEqual({ task_id: working.id, duration_hours: '1.75', date: todayIso(), notes: 'Softer landing', billable: false });
    expect(useTimerStore.getState().activeTaskId).toBeNull();
    expect(success.mock.calls[0][0]).toMatch(/, 1\.75 h logged\.$/);
  });

  it('logs nothing when the box is cleared, and the timer keeps running', async () => {
    timing();
    const { calls } = backend({}, undefined, server([dailies.submit_202]));
    const dialog = await open();
    fireEvent.click(dialog.getByRole('checkbox'));
    expect(dialog.queryByLabelText('Hours')).toBeNull();
    await submit(dialog);
    await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull());
    expect(sends(calls)).toEqual([SUBMIT]);
    expect(useTimerStore.getState().isRunning).toBe(true);
  });

  it('without a timer, logs typed hours only when asked, named after the version when there is no note', async () => {
    const { calls } = backend({}, undefined, server([dailies.submit_202, timer.timelog_after_submit]));
    const dialog = await open();
    const box = dialog.getByRole('checkbox', { name: 'Also log time on this task' }) as HTMLInputElement;
    expect(box.checked).toBe(false);
    fireEvent.click(box);
    await submit(dialog);
    expect((await dialog.findByRole('alert')).textContent).toBe('Hours must be greater than zero.');
    expect(sends(calls)).toEqual([]);
    fireEvent.change(dialog.getByLabelText('Hours'), { target: { value: '2' } });
    fireEvent.click(dialog.getByRole('button', { name: 'Submit for review' }));
    await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull());
    expect(sends(calls)).toEqual([SUBMIT, LOG]);
    expect(logBody(calls)).toEqual({ task_id: working.id, duration_hours: '2', date: todayIso(), notes: `${version} submitted for review`, billable: true });
  });

  it('a refused log leaves the version submitted and the timer running, and says so', async () => {
    timing();
    const error = vi.spyOn(notify, 'error').mockImplementation(() => undefined);
    const { calls } = backend({}, undefined, server([dailies.submit_202, timer.timelog_zero_400]));
    const dialog = await open();
    await submit(dialog);
    await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull());
    expect(sends(calls)).toEqual([SUBMIT, LOG]);
    expect(error.mock.calls[0][0]).toMatch(new RegExp(`^${version} was submitted, but the time was not logged: .*Hours must be greater than zero.* The timer is still running\\.$`));
    expect(useTimerStore.getState().activeTaskId).toBe(working.id);
  });

  it('a refused submit logs nothing', async () => {
    timing();
    const { calls } = backend({}, undefined, server([dailies.submit_refused_400]));
    const dialog = await open();
    await submit(dialog);
    expect(await dialog.findByRole('alert')).toBeTruthy();
    expect(sends(calls)).toEqual([SUBMIT]);
    expect(useTimerStore.getState().activeTaskId).toBe(working.id);
  });

  it('leaves another person’s stopwatch on the task alone', async () => {
    useTimerStore.setState({ isRunning: true, ownerId: 'someone-else', activeTaskId: working.id, activeTaskCode: working.code, startTime: Date.now() - 6_300_000, elapsedSeconds: 0 });
    const { calls } = backend({}, undefined, server([dailies.submit_202]));
    const dialog = await open();
    expect((dialog.getByRole('checkbox', { name: 'Also log time on this task' }) as HTMLInputElement).checked).toBe(false);
    await submit(dialog);
    await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull());
    expect(sends(calls)).toEqual([SUBMIT]);
    expect(useTimerStore.getState().ownerId).toBe('someone-else');
  });

  it('is not offered without timelog.create, and nothing is logged', async () => {
    timing();
    const { calls } = backend({}, undefined, server([dailies.submit_202]));
    const dialog = await open({ ...artist, permissions: artist.permissions.filter((p) => p !== 'timelog.create') } as User);
    expect(dialog.queryByRole('group', { name: 'Time' })).toBeNull();
    expect(dialog.queryByRole('checkbox')).toBeNull();
    await submit(dialog);
    await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull());
    expect(sends(calls)).toEqual([SUBMIT]);
    expect(useTimerStore.getState().isRunning).toBe(true);
  });
});
