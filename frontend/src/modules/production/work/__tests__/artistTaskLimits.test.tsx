import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { cleanup, render, screen, within } from '@testing-library/react';
import type React from 'react';
import { MemoryRouter, Route, Routes } from 'react-router-dom';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import type { Task } from '@/api/production/work';
import { AuthContext } from '@/core/auth/AuthContext';
import type { AuthContextValue } from '@/core/auth/AuthContext';
import { tokenStorage } from '@/core/auth/tokenStorage';
import { DirectoryListPage } from '@/modules/directory/DirectoryListPage';
import { mockFetch } from '@/test/fetchMock';
import type { MockCall, MockReply } from '@/test/fetchMock';
import { loadSample } from '@/test/samples';
import { chooseValue, optionValues } from '@/test/select';
import type { User } from '@/types/identity';
import { TaskWorkspace } from '../TaskWorkspace';
import { useTasksListConfig } from '../tasks';

/**
 * CR-81 (D-57): an artist (`task.update` alone) moves only the status of their own tasks and never sends one back;
 * editing, splitting, archiving and restoring belong to whoever plans tasks (`task.create`); Retake needs
 * `version.update`. Answers from docs/sync/tools/test_capture_artist_task_limits.py and the CR-71 task sample.
 */
type Captured = { status: number; body: any };
const limits = loadSample<Record<string, Captured>>('production/_artist_task_limits_cr81.json');
const cr71 = loadSample<Record<string, Captured>>('production/_task_approval_cr71.json');
const work = loadSample<Record<string, Captured>>('production/_work_flow.json');
const artist = loadSample('identity/_auth_flow.json').me_artist.body as unknown as User;
const lead = { ...artist, permissions: [...artist.permissions, 'task.create', 'version.update', 'version.publish'] } as User;

const base = cr71.task_reopened.body as Task;
const waitingMine = { ...base, status: 'Pending Review', assignee_id: artist.id, split_from_id: null } as Task;
const theirs = { ...waitingMine, assignee_id: 'someone-else' } as Task;
const path = (c: MockCall) => new URL(c.url).pathname;
const EMPTY: MockReply = { status: 200, body: { count: 0, next: null, previous: null, results: [] } };

function show(user: User, element: React.ReactNode, at: string, route: string) {
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false, gcTime: 0 } } })}>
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

function openTask(user: User, task: Task) {
  mockFetch((c) => {
    if (path(c) === `/api/v1/tasks/${task.id}/`) return { status: 200, body: task };
    if (path(c).endsWith('/assets/') || path(c).endsWith('/members/') || path(c).endsWith('/members')) return { status: 200, body: [] };
    return EMPTY;
  });
  show(user, <TaskWorkspace />, `/tasks/${task.id}`, '/tasks/:taskId');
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

describe('the captured refusals', () => {
  it('name what was refused, so the screens can say it in words', () => {
    expect(limits.artist_other_due_date.body.error.code).toBe('not_your_task');
    expect(limits.artist_own_status_and_title_403.body.error.code).toBe('status_only');
    expect(limits.artist_own_archive_403.body.error.code).toBe('planning_only');
    expect(limits.artist_own_to_retake.body.error.code).toBe('transition_not_permitted');
    expect(limits.artist_own_to_in_progress.status).toBe(200);
  });
});

describe('the task page', () => {
  it('an artist moves their own task, without Retake, Edit or Split', async () => {
    openTask(artist, waitingMine);
    const menu = await screen.findByLabelText(`Status of ${waitingMine.code}`);
    expect(optionValues(menu)).toEqual(['Pending Review', 'Not Started', 'In Progress']);
    expect(screen.queryByRole('link', { name: 'Edit' })).toBeNull();
    expect(screen.queryByRole('button', { name: 'Edit' })).toBeNull();
    expect(screen.queryByRole('button', { name: 'Split task' })).toBeNull();
  });

  it('an artist only sees the status of another person’s task', async () => {
    openTask(artist, theirs);
    expect(await screen.findByRole('heading', { name: new RegExp(theirs.code) })).toBeTruthy();
    expect(screen.queryByLabelText(`Status of ${theirs.code}`)).toBeNull();
  });

  it('a lead may send it back, edit and split it', async () => {
    openTask(lead, theirs);
    const menu = await screen.findByLabelText(`Status of ${theirs.code}`);
    expect(optionValues(menu)).toContain('Retake');
    expect(screen.getByRole('button', { name: 'Edit' })).toBeTruthy();
    expect(screen.getByRole('button', { name: 'Split task' })).toBeTruthy();
  });
});

describe('the Archived view of the task list', () => {
  function ListPage() {
    return <DirectoryListPage config={useTasksListConfig()} />;
  }
  const archived = work.tasks_archived.body.results as Array<{ code: string }>;

  it.each([
    ['an artist is offered no Restore', artist, false],
    ['a lead is', lead, true],
  ])('%s', async (_who, user, offered) => {
    mockFetch((c) => ({ status: 200, body: path(c).endsWith('/archived/') ? work.tasks_archived.body : work.tasks_list.body }));
    show(user, <ListPage />, '/tasks', '/tasks');
    await screen.findByRole('table', { name: 'Tasks' });
    chooseValue(screen.getByLabelText('Show'), 'archived');
    const row = await screen.findByRole('row', { name: new RegExp(archived[0].code) });
    expect(Boolean(within(row).queryByRole('button', { name: `Restore ${archived[0].code}` }))).toBe(offered);
  });
});
