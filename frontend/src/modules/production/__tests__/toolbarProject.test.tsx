import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { act, cleanup, fireEvent, render, renderHook, screen, waitFor } from '@testing-library/react';
import type React from 'react';
import { MemoryRouter, Route, Routes } from 'react-router-dom';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import type { Task } from '@/api/production/work';
import { AuthContext } from '@/core/auth/AuthContext';
import type { AuthContextValue } from '@/core/auth/AuthContext';
import { tokenStorage } from '@/core/auth/tokenStorage';
import { useActiveProjectScope, useToolbarProject } from '@/core/production/useActiveProjectScope';
import { useProductionStore } from '@/core/production/useProductionStore';
import { DirectoryFormPage } from '@/modules/directory/DirectoryFormPage';
import { isRecordProject } from '@/modules/directory/formModel';
import type { DirectoryListConfig, FieldDef } from '@/modules/directory/types';
import { usePublishListConfig } from '@/modules/publishing/jobs';
import { mockFetch } from '@/test/fetchMock';
import type { MockCall } from '@/test/fetchMock';
import { loadSample } from '@/test/samples';
import type { User } from '@/types/identity';
import { useMediaListConfig } from '../review/media';
import { usePlaylistsListConfig } from '../review/playlists';
import { useReviewsListConfig } from '../review/reviews';
import { useVersionsListConfig } from '../review/versions';
import { useWorkflowsListConfig } from '../review/workflows';
import { useEpisodesListConfig, useSequencesListConfig } from '../structure/lists';
import { useAssetsListConfig } from '../work/assets';
import { useShotsListConfig } from '../work/shots';
import { tasksFormConfig, useTasksListConfig } from '../work/tasks';

/**
 * Every production page and list reads its project from the toolbar's project switcher: no Project filter, column or
 * picker of its own, and a record's own project is fixed on its form (owner, 2026-12-12).
 */
type Captured = { status: number; body: any };
const auth = loadSample('identity/_auth_flow.json');
const superuser = auth.me_admin.body as unknown as User;
const work = loadSample<Record<string, Captured>>('production/_work_flow.json');
const saved = work.artist_task_list.body.results[0] as Task;
const P = 'toolbar-project';

function wrapper(user: User, at = '/') {
  return ({ children }: { children: React.ReactNode }) => (
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false, gcTime: 0 } } })}>
      <AuthContext.Provider value={{ user, refreshUser: vi.fn() } as unknown as AuthContextValue}>
        <MemoryRouter initialEntries={[at]}>{children}</MemoryRouter>
      </AuthContext.Provider>
    </QueryClientProvider>
  );
}
const path = (c: MockCall) => new URL(c.url).pathname;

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

describe('the toolbar’s project', () => {
  it('is the switcher’s choice, as a scope too', () => {
    useProductionStore.setState({ activeProjectId: P });
    expect(renderHook(() => [useToolbarProject(), useActiveProjectScope()]).result.current).toEqual([P, { projectId: P }]);
    act(() => useProductionStore.setState({ activeProjectId: null }));
    expect(renderHook(() => [useToolbarProject(), useActiveProjectScope()]).result.current).toEqual([null, undefined]);
  });
});

describe('a list on the toolbar’s project', () => {
  const lists: Array<[string, (scope?: { projectId: string }) => DirectoryListConfig<never>]> = [
    ['Tasks', useTasksListConfig as never],
    ['Shots', useShotsListConfig as never],
    ['Assets', useAssetsListConfig as never],
    ['Versions', useVersionsListConfig as never],
    ['Reviews', useReviewsListConfig as never],
    ['Workflows', useWorkflowsListConfig as never],
    ['Media', useMediaListConfig as never],
    ['Playlists', usePlaylistsListConfig as never],
    ['Episodes', useEpisodesListConfig as never],
    ['Sequences', useSequencesListConfig as never],
    ['Export jobs', usePublishListConfig as never],
  ];
  const projectFilters = (config: DirectoryListConfig<never>) => (config.filters ?? []).filter((f) => f.key === 'project' || f.key === 'project_id').length;
  const projectColumns = (config: DirectoryListConfig<never>) => config.columns.filter((c) => c.header === 'Project').length;

  it.each(lists)('%s: shows that project only, with no Project filter or column', (_name, useConfig) => {
    const scoped = renderHook(() => useConfig({ projectId: P }), { wrapper: wrapper(superuser) }).result.current;
    expect([projectFilters(scoped), projectColumns(scoped)]).toEqual([0, 0]);
    expect(Object.values(scoped.scope ?? {})).toContain(P);
    expect(scoped.createQuery).toMatch(new RegExp(`project(_id)?=${P}$`));
  });

  // Episodes never had one: only Status.
  it.each(lists.filter(([name]) => name !== 'Episodes'))('%s: used without a project (another page’s tab), keeps its Project filter', (_name, useConfig) => {
    const open = renderHook(() => useConfig(undefined), { wrapper: wrapper(superuser) }).result.current;
    expect(projectFilters(open)).toBe(1);
  });
});

describe('a record’s own project on its form', () => {
  const route = (
    <Routes>
      <Route path="/tasks/new" element={<DirectoryFormPage config={tasksFormConfig} />} />
      <Route path="/tasks/:id/edit" element={<DirectoryFormPage config={tasksFormConfig} />} />
      <Route path="*" element={<p>saved</p>} />
    </Routes>
  );
  const backend = () =>
    mockFetch((c) => {
      if (c.method === 'POST') return { status: 201, body: work.tasks_create.body };
      if (c.method === 'PATCH' || path(c) === `/api/v1/tasks/${saved.id}/`) return { status: 200, body: saved };
      return { status: 200, body: { count: 0, next: null, previous: null, results: [] } };
    });
  const fill = () => {
    fireEvent.change(screen.getByLabelText(/^Code/), { target: { value: 'T900' } });
    fireEvent.change(screen.getByLabelText(/^Title/), { target: { value: 'Comp the walk' } });
    fireEvent.click(screen.getByRole('button', { name: /create task/i }));
  };

  it('is a required project or project_id picker, nothing else', () => {
    const entity = (name: string, required: boolean) => ({ kind: 'entity', name, label: 'x', required, render: () => null }) as FieldDef;
    expect([entity('project', true), entity('project_id', true), entity('project', false), entity('vendor', true)].map(isRecordProject)).toEqual([true, true, false, false]);
    expect(isRecordProject({ kind: 'text', name: 'project', label: 'x', required: true } as FieldDef)).toBe(false);
  });

  it('a new record takes the toolbar’s project, shown fixed, and sends it', async () => {
    useProductionStore.setState({ activeProjectId: P });
    const { calls } = backend();
    render(route, { wrapper: wrapper(superuser, '/tasks/new') });
    expect(await screen.findByLabelText(/^Project/)).toBeDisabled();
    fill();
    await waitFor(() => expect(calls.some((c) => c.method === 'POST')).toBe(true));
    expect((calls.find((c) => c.method === 'POST')?.body as Record<string, unknown> | undefined)?.project).toBe(P);
  });

  it('a new record made from a parent record keeps the address’s project over the toolbar’s', async () => {
    useProductionStore.setState({ activeProjectId: P });
    const { calls } = backend();
    render(route, { wrapper: wrapper(superuser, '/tasks/new?project=parents-project') });
    expect(await screen.findByLabelText(/^Project/)).toBeDisabled();
    fill();
    await waitFor(() => expect(calls.some((c) => c.method === 'POST')).toBe(true));
    expect((calls.find((c) => c.method === 'POST')?.body as Record<string, unknown> | undefined)?.project).toBe('parents-project');
  });

  it('a saved record keeps its project: shown fixed, never sent', async () => {
    useProductionStore.setState({ activeProjectId: P });
    const { calls } = backend();
    render(route, { wrapper: wrapper(superuser, `/tasks/${saved.id}/edit`) });
    const title = (await screen.findByLabelText(/^Title/)) as HTMLInputElement;
    await waitFor(() => expect(title.value).toBe(saved.title));
    expect(screen.getByLabelText(/^Project/)).toBeDisabled();
    fireEvent.change(title, { target: { value: 'Renamed' } });
    fireEvent.click(screen.getByRole('button', { name: /save/i }));
    await waitFor(() => expect(calls.some((c) => c.method === 'PATCH')).toBe(true));
    expect(calls.find((c) => c.method === 'PATCH')?.body).toEqual({ title: 'Renamed' });
  });
});
