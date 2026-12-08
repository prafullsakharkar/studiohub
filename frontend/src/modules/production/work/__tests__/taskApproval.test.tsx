import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import type React from 'react';
import { MemoryRouter, Route, Routes } from 'react-router-dom';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import type { Task } from '@/api/production/work';
import { AuthContext } from '@/core/auth/AuthContext';
import type { AuthContextValue } from '@/core/auth/AuthContext';
import { tokenStorage } from '@/core/auth/tokenStorage';
import { mockFetch } from '@/test/fetchMock';
import type { MockCall, MockReply } from '@/test/fetchMock';
import { loadSample } from '@/test/samples';
import { optionValues } from '@/test/select';
import type { User } from '@/types/identity';
import { TaskBoardLanes } from '../TaskBoard';
import { TaskWorkspace } from '../TaskWorkspace';
import { partCode, shareHours, splitProblem, splitRows } from '../splitTask';
import { TypeStatusBadges } from '../typeStatus';

// CR-71: docs/sync/tools/test_capture_task_approval_cr71.py
type Captured = { status: number; body: any };
const flow = loadSample<Record<string, Captured>>('production/_task_approval_cr71.json');
const artist = loadSample('identity/_auth_flow.json').me_artist.body as unknown as User;
const withCodes = (...codes: string[]) => ({ ...artist, permissions: [...artist.permissions.filter((p) => !p.startsWith('task.')), 'task.view', ...codes] }) as User;
/** The seeded roles' task codes. */
const lead = withCodes('task.create', 'task.update');
const supervisor = withCodes('task.create', 'task.update', 'task.approve');

const approved = flow.task_approved.body as Task;
const reopened = flow.task_reopened.body as Task;
const reply = (c: Captured): MockReply => ({ status: c.status, body: c.body });
const path = (c: MockCall) => new URL(c.url).pathname;
const EMPTY: MockReply = { status: 200, body: { count: 0, next: null, previous: null, results: [] } };

function show(user: User, element: React.ReactNode, at = '/x', route = '/x') {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false, gcTime: 0 } } });
  render(
    <QueryClientProvider client={client}>
      <AuthContext.Provider value={{ user, refreshUser: vi.fn() } as unknown as AuthContextValue}>
        <MemoryRouter initialEntries={[at]}>
          <Routes>
            <Route path={route} element={element} />
          </Routes>
        </MemoryRouter>
      </AuthContext.Provider>
    </QueryClientProvider>
  );
}
const openTask = (user: User, task: Task) => show(user, <TaskWorkspace />, `/tasks/${task.id}`, '/tasks/:taskId');

/** Answers the task page; `extra` goes first. */
function taskBackend(task: Task, extra: (c: MockCall) => MockReply | undefined = () => undefined) {
  return mockFetch((c) => {
    const special = extra(c);
    if (special) return special;
    if (path(c) === `/api/v1/tasks/${task.id}/`) return { status: 200, body: task };
    if (path(c).endsWith('/assets/') || path(c).endsWith('/members/') || path(c).endsWith('/members')) return { status: 200, body: [] };
    return EMPTY;
  });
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

describe('approving a task', () => {
  const waiting = { ...reopened, status: 'Pending Review' };

  it.each([
    ['a supervisor', supervisor, true],
    ['a lead', lead, false],
  ])('%s is offered Approved: the menu and the board arrow', async (_who, user, offered) => {
    mockFetch(() => EMPTY);
    show(user, <TaskBoardLanes tasks={[waiting]} />);
    expect(optionValues(screen.getByLabelText(`Status of ${waiting.code}`)).includes('Approved')).toBe(offered);
    expect(Boolean(screen.queryByRole('button', { name: `Move ${waiting.code} to Approved` }))).toBe(offered);
  });

  it('a lead cannot drop a card on Approved; a supervisor can', async () => {
    for (const [user, patches] of [[lead, 0], [supervisor, 1]] as const) {
      const { calls } = mockFetch(() => reply(flow.approve));
      show(user, <TaskBoardLanes tasks={[waiting]} />);
      fireEvent.dragStart(screen.getByRole('article', { name: waiting.code }));
      fireEvent.drop(screen.getByRole('region', { name: 'Approved' }));
      await waitFor(() => expect(calls.filter((c) => c.method === 'PATCH')).toHaveLength(patches));
      cleanup();
    }
  });
});

describe('reopening a task', () => {
  it('sends the reason, which is required', async () => {
    const { calls } = taskBackend(approved, (c) => (path(c).endsWith('/reopen/') ? reply(flow.reopen) : undefined));
    openTask(supervisor, approved);
    fireEvent.click(await screen.findByRole('button', { name: 'Reopen' }));
    const dialog = await screen.findByRole('dialog');
    const submit = within(dialog).getByRole('button', { name: 'Reopen task' }) as HTMLButtonElement;
    expect(submit.disabled).toBe(true);
    fireEvent.change(within(dialog).getByLabelText('Reason *'), { target: { value: ' Client: too soft ' } });
    fireEvent.click(submit);
    await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull());
    const sent = calls.filter((c) => c.method === 'POST');
    expect(sent.map((c) => [path(c), c.body])).toEqual([[`/api/v1/tasks/${approved.id}/reopen/`, { reason: 'Client: too soft' }]]);
  });

  it('is not offered to a lead, nor for a task that is not approved', async () => {
    taskBackend(approved);
    openTask(lead, approved);
    await screen.findByRole('heading', { level: 1 });
    expect(screen.queryByRole('button', { name: 'Reopen' })).toBeNull();
    cleanup();
    taskBackend(reopened);
    openTask(supervisor, reopened);
    await screen.findByRole('button', { name: 'Split task' });
    expect(screen.queryByRole('button', { name: 'Reopen' })).toBeNull();
  });
});

describe('splitting a task', () => {
  const part = { name: 'Dragon', assignee: 'u1' };

  it('names the parts from the task', () => {
    expect(partCode({ code: 'SPL_ANIM' }, ' Dragon (hero) ')).toBe('SPL_ANIM_DRAGON-HERO');
    expect(splitProblem({ code: 'A' }, [{ ...part, name: '!' }])).toBe('Give every part a name.');
    expect(splitProblem({ code: 'A' }, [part, { ...part, name: 'dragon' }])).toBe('Two parts have the same name.');
    expect(splitProblem({ code: 'A'.repeat(45) }, [part])).toContain('longer than 50');
    expect(splitProblem({ code: 'A' }, [{ ...part, hours: '-1' }])).toBe('Hours cannot be below zero.');
    expect(splitProblem({ code: 'A' }, [part])).toBeNull();
  });

  it('shares the estimate without losing any of it', () => {
    expect(shareHours({ estimated_hours: '40.00' }, [part])).toEqual({ main: 20, parts: [20] });
    expect(shareHours({ estimated_hours: '10.00' }, [part, part])).toEqual({ main: 3.34, parts: [3.33, 3.33] });
    expect(shareHours({ estimated_hours: '40.00' }, [{ ...part, hours: '30' }])).toEqual({ main: 10, parts: [30] });
    expect(shareHours({ estimated_hours: '8.00' }, [{ ...part, hours: '30' }])).toEqual({ main: 0, parts: [30] });
  });

  it('a part keeps the link, type and reviewer, and starts over', () => {
    const [row] = splitRows({ ...reopened, reviewer_id: 'r1' }, [part]);
    expect(row.code).toBe(`${reopened.code}_DRAGON`);
    expect(row.data).toMatchObject({ title: 'Animation · Dragon', entity_type: 'Shot', entity_id: reopened.entity_id, task_type_id: reopened.task_type_id, reviewer: 'r1', assignee: 'u1', estimated_hours: 20 });
    expect(row.data).not.toHaveProperty('status');
  });

  async function fill() {
    fireEvent.click(await screen.findByRole('button', { name: 'Split task' }));
    const dialog = await screen.findByRole('dialog');
    fireEvent.change(within(dialog).getByLabelText(/^Part \*/), { target: { value: 'Dragon' } });
    fireEvent.click(within(dialog).getByRole('button', { name: 'Split task' }));
    return dialog;
  }

  it('creates every part or none, then lowers the main estimate', async () => {
    const { calls } = taskBackend(reopened, (c) => (path(c).endsWith('/bulk-create/') ? reply(flow.split) : undefined));
    openTask(lead, reopened);
    await fill();
    await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull());
    const [batch, estimate] = calls.filter((c) => c.method !== 'GET');
    expect(batch.body).toMatchObject({ project_id: reopened.project_id, atomic: true, dry_run: false, items: [{ code: `${reopened.code}_DRAGON` }] });
    expect([estimate.method, estimate.body]).toEqual(['PATCH', { estimated_hours: 20 }]);
  });

  it('a refused batch is shown and the estimate stays', async () => {
    const { calls } = taskBackend(reopened, (c) => (path(c).endsWith('/bulk-create/') ? reply(flow.split_again) : undefined));
    openTask(lead, reopened);
    const dialog = await fill();
    expect((await within(dialog).findByRole('alert')).textContent).toBe(`${reopened.code}_DRAGON: A record with this code already exists.`);
    expect(calls.some((c) => c.method === 'PATCH')).toBe(false);
  });

  it('is not offered on an approved task, nor without task.create', async () => {
    for (const [user, task] of [[supervisor, approved], [withCodes('task.update'), reopened]] as const) {
      taskBackend(task);
      openTask(user, task);
      await screen.findByRole('heading', { level: 1 });
      expect(screen.queryByRole('button', { name: 'Split task' })).toBeNull();
      cleanup();
    }
  });
});

describe('one status per task type', () => {
  const shotId = flow.type_status.body.results[0].entity_id as string;

  it('the rows of a list share one request', async () => {
    const { calls } = mockFetch(() => reply(flow.type_status));
    show(lead, [shotId, 'other'].map((id) => <TypeStatusBadges key={id} type="Shot" id={id} empty={`none for ${id}`} />));
    expect(await screen.findByText('Animation: Retake 0/2')).toBeTruthy();
    expect(screen.getByText('none for other')).toBeTruthy();
    expect(calls.map((c) => [path(c), new URL(c.url).searchParams.get('entity_ids')])).toEqual([['/api/v1/tasks/type-status/', `${shotId},other`]]);
  });

  it('asks for at most 100 at a time', async () => {
    const { calls } = mockFetch(() => reply(flow.type_status));
    show(lead, Array.from({ length: 101 }, (_, i) => <TypeStatusBadges key={i} type="Shot" id={`s${i}`} />));
    await waitFor(() => expect(calls.map((c) => new URL(c.url).searchParams.get('entity_ids')?.split(',').length)).toEqual([100, 1]));
  });

  it('asks nothing without task.view', async () => {
    const { calls } = mockFetch(() => reply(flow.type_status));
    show({ ...artist, permissions: [] } as User, <TypeStatusBadges type="Shot" id={shotId} empty="—" />);
    await Promise.resolve();
    expect(screen.getByText('—')).toBeTruthy();
    expect(calls).toHaveLength(0);
  });
});
