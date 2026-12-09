import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import type React from 'react';
import { MemoryRouter, Route, Routes } from 'react-router-dom';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import type { Task, TaskTypeStatus } from '@/api/production/work';
import { AuthContext } from '@/core/auth/AuthContext';
import type { AuthContextValue } from '@/core/auth/AuthContext';
import { tokenStorage } from '@/core/auth/tokenStorage';
import { mockFetch } from '@/test/fetchMock';
import type { MockCall, MockReply } from '@/test/fetchMock';
import { loadSample } from '@/test/samples';
import type { User } from '@/types/identity';
import { TaskWorkspace } from '../TaskWorkspace';
import { splitRows } from '../splitTask';
import { TypeStatusBadges } from '../typeStatus';

// CR-78: docs/sync/tools/test_capture_split_parts.py
type Captured = { status: number; body: any };
const flow = loadSample<Record<string, Captured>>('production/_split_parts_flow.json');
const artist = loadSample('identity/_auth_flow.json').me_artist.body as unknown as User;
const lead = { ...artist, permissions: [...artist.permissions.filter((p) => !p.startsWith('task.')), 'task.view', 'task.create', 'task.update'] } as User;

const main = flow.task_main.body as Task;
const part = flow.task_part.body as Task;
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
const openTask = (task: Task) => show(lead, <TaskWorkspace />, `/tasks/${task.id}`, '/tasks/:taskId');

/** Answers the task page: the task, its parts on `?split_from=`, and nothing else. */
function taskBackend(task: Task) {
  return mockFetch((c) => {
    if (path(c) === `/api/v1/tasks/${task.id}/`) return { status: 200, body: task };
    if (path(c) === '/api/v1/tasks/' && new URL(c.url).searchParams.get('split_from') === task.id) return reply(flow.parts_list);
    if (path(c).endsWith('/assets/') || path(c).endsWith('/members/')) return { status: 200, body: [] };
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

describe('the captured split', () => {
  it('the parts point to the main task, which counts them', () => {
    expect(flow.split_bulk_create.body.committed).toBe(true);
    expect([main.split_from_id, main.split_from_code, main.parts_count]).toEqual([null, null, 2]);
    expect([part.split_from_id, part.split_from_code, part.parts_count]).toEqual([main.id, main.code, 0]);
    const listed = flow.parts_list.body.results as Task[];
    expect(listed.map((t) => t.code)).toEqual(['SPL_SH010_COMP_BG', 'SPL_SH010_COMP_FG']);
    expect(new Set(listed.map((t) => t.split_from_id))).toEqual(new Set([main.id]));
    expect(flow.parts_list_malformed.body.count).toBe(0);
  });

  it('the refusals name the field', () => {
    expect(flow.split_part_of_part_refused.body.committed).toBe(false);
    expect(flow.split_part_of_part_refused.body.errors[0].message).toContain('is a part of another task');
    expect(flow.create_part_on_another_shot_400.body.split_from[0]).toContain('on the same shot, asset or sequence');
    expect(flow.create_part_unknown_400.body.split_from).toEqual(['Unknown task.']);
    expect(flow.update_link_another_shot_400.body.split_from[0]).toContain('of the same task type');
    expect(flow.update_type_with_parts_400.body.task_type_id[0]).toContain('This task has parts');
    expect([flow.update_clear.body.split_from_id, flow.update_link.body.split_from_id]).toEqual([null, main.id]);
  });
});

describe('splitting links the parts', () => {
  it('every part sends the task it was split from', () => {
    const rows = splitRows(main, [
      { name: 'FG', assignee: '' },
      { name: 'BG', assignee: '' },
    ]);
    expect(rows.map((r) => r.data.split_from)).toEqual([main.id, main.id]);
  });

  it('a part is not offered Split task: a part has no parts', async () => {
    taskBackend(part);
    openTask(part);
    await screen.findByRole('heading', { level: 1 });
    expect(screen.queryByRole('button', { name: 'Split task' })).toBeNull();
    cleanup();
    taskBackend(main);
    openTask(main);
    expect(await screen.findByRole('button', { name: 'Split task' })).toBeTruthy();
  });
});

describe('the task page', () => {
  it('a part says which task it came from, linked', async () => {
    taskBackend(part);
    openTask(part);
    const link = await screen.findByRole('link', { name: main.code });
    expect(link.getAttribute('href')).toBe(`/tasks/${main.id}`);
    expect(link.parentElement?.textContent).toBe(`Part of ${main.code}`);
    expect(screen.queryByRole('region', { name: 'Parts' })).toBeNull();
  });

  it('the main task lists its parts, with how many are approved', async () => {
    const { calls } = taskBackend(main);
    openTask(main);
    const parts = await screen.findByRole('region', { name: 'Parts' });
    const table = await within(parts).findByRole('table', { name: 'Parts of this task' });
    const listed = flow.parts_list.body.results as Task[];
    expect(within(table).getAllByRole('link').map((a) => [a.textContent, a.getAttribute('href')])).toEqual(listed.map((t) => [t.code, `/tasks/${t.id}`]));
    const approved = listed.filter((t) => t.status === 'Approved').length;
    expect(within(parts).getByText(`${approved} of ${flow.parts_list.body.count} approved`)).toBeTruthy();
    const asked = calls.find((c) => new URL(c.url).searchParams.has('split_from'));
    expect(asked && new URL(asked.url).searchParams.get('split_from')).toBe(main.id);
  });

  it('a task without parts asks for none', async () => {
    const loose = { ...main, parts_count: 0 };
    const { calls } = taskBackend(loose);
    openTask(loose);
    await screen.findByRole('heading', { level: 1 });
    await waitFor(() => expect(calls.some((c) => path(c) === `/api/v1/tasks/${loose.id}/`)).toBe(true));
    expect(calls.some((c) => new URL(c.url).searchParams.has('split_from'))).toBe(false);
    expect(screen.queryByRole('region', { name: 'Parts' })).toBeNull();
  });
});

describe('the badges', () => {
  const shotId = flow.type_status.body.results[0].entity_id as string;
  const types = flow.type_status.body.results[0].types as TaskTypeStatus[];

  it('each typeless main task has its own badge, named after it', async () => {
    expect(types.map((t) => [t.task_type_name, t.group_name])).toEqual([
      [types[0].task_type_name, null],
      [null, 'Paint'],
    ]);
    mockFetch(() => reply(flow.type_status));
    show(lead, <TypeStatusBadges type="Shot" id={shotId} />);
    const paint = types[1];
    expect(await screen.findByText(`Paint: ${paint.status} ${paint.approved}/${paint.total}`)).toBeTruthy();
    expect(screen.queryByText(/^No type/)).toBeNull();
  });
});

describe('opening the split dialog', () => {
  it('sends split_from in every row', async () => {
    const { calls } = mockFetch((c) => {
      if (path(c).endsWith('/bulk-create/')) return reply(flow.split_bulk_create);
      if (path(c) === `/api/v1/tasks/${main.id}/`) return { status: 200, body: { ...main, parts_count: 0 } };
      if (path(c).endsWith('/assets/') || path(c).endsWith('/members/')) return { status: 200, body: [] };
      return EMPTY;
    });
    openTask({ ...main, parts_count: 0 });
    fireEvent.click(await screen.findByRole('button', { name: 'Split task' }));
    const dialog = await screen.findByRole('dialog');
    fireEvent.change(within(dialog).getByLabelText(/^Part \*/), { target: { value: 'Dragon' } });
    fireEvent.click(within(dialog).getByRole('button', { name: 'Split task' }));
    await waitFor(() => expect(calls.some((c) => path(c).endsWith('/bulk-create/'))).toBe(true));
    const batch = calls.find((c) => path(c).endsWith('/bulk-create/'))?.body as { items: Array<{ data: { split_from: string } }> } | undefined;
    expect(batch?.items.map((i) => i.data.split_from)).toEqual([main.id]);
  });
});
