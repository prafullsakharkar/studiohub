import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { MemoryRouter, Route, Routes } from 'react-router-dom';
import { afterAll, afterEach, beforeAll, beforeEach, describe, expect, it } from 'vitest';
import { projectsApi, sequencesApi } from '@/api/production/structure';
import { shotsApi, tasksApi } from '@/api/production/work';
import type { Task } from '@/api/production/work';
import { AuthProvider } from '@/core/auth/AuthProvider';
import { tokenStorage } from '@/core/auth/tokenStorage';
import { authService } from '@/modules/auth/services/AuthService';
import { TaskWorkspace } from '@/modules/production/work/TaskWorkspace';
import { freshTotp, live } from './liveBackend';

/**
 * CR-78 against a REAL backend: the manager splits a task from its page; the part points to it, the main task's page
 * lists the part, the part's page says which task it came from, and the badges give the typeless task its own status.
 */
const uid = `${Date.now().toString(36)}`.toUpperCase();
const fixture = {} as { project: string; shot: string; main: Task };
const T = { timeout: 20000 };

async function signIn() {
  tokenStorage.clearTokens();
  const outcome = await authService.login(live.users.manager);
  if (outcome.status !== 'mfa_required') throw new Error('expected an MFA challenge for the manager');
  await authService.completeMfaLogin({ challenge: outcome.challenge, code: await freshTotp(live.manager.secret) });
}

function mount(taskId: string) {
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <MemoryRouter initialEntries={[`/tasks/${taskId}`]}>
        <AuthProvider>
          <Routes>
            <Route path="/tasks/:taskId" element={<TaskWorkspace />} />
          </Routes>
        </AuthProvider>
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

beforeEach(() => localStorage.clear());
afterEach(() => cleanup());
afterAll(() => tokenStorage.clearTokens());

describe('the parts of a split task against a live backend (CR-78)', () => {
  beforeAll(async () => {
    await signIn();
    const project = await projectsApi.create({ code: `SP${uid}`, name: 'Live split parts', workflow_type: 'standard' });
    const sequence = await sequencesApi.create({ project: project.id, code: `${project.code}_SQ010`, name: 'Opening' });
    const shot = await shotsApi.create({ project: project.id, code: `${project.code}_SH010`, sequence_id: sequence.id, name: 'Landing' });
    const main = await tasksApi.create({ project: project.id, title: 'Paint', code: `${project.code}_SH010_PAINT`, entity_type: 'Shot', entity_id: shot.id, status: 'In Progress' });
    Object.assign(fixture, { project: project.id, shot: shot.id, main });
  }, 120000);

  it('splits a task from its page, and the part points to it', async () => {
    await signIn();
    mount(fixture.main.id);
    fireEvent.click(await screen.findByRole('button', { name: 'Split task' }, T));
    const dialog = await screen.findByRole('dialog', {}, T);
    fireEvent.change(within(dialog).getByLabelText(/^Part \*/), { target: { value: 'FG' } });
    fireEvent.click(within(dialog).getByRole('button', { name: 'Split task' }));
    await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull(), T);

    const parts = await tasksApi.list({ split_from: fixture.main.id });
    expect(parts.results.map((p) => [p.code, p.split_from_id, p.split_from_code])).toEqual([[`${fixture.main.code}_FG`, fixture.main.id, fixture.main.code]]);
    expect((await tasksApi.get(fixture.main.id)).parts_count).toBe(1);
  }, 60000);

  it('the main task lists its parts, and a part says where it came from', async () => {
    await signIn();
    mount(fixture.main.id);
    const region = await screen.findByRole('region', { name: 'Parts' }, T);
    const link = await within(region).findByRole('link', { name: `${fixture.main.code}_FG` }, T);
    expect(within(region).getByText('0 of 1 approved')).toBeTruthy();
    const partId = (link.getAttribute('href') ?? '').split('/').pop() as string;
    cleanup();

    mount(partId);
    const back = await screen.findByRole('link', { name: fixture.main.code }, T);
    expect(back.getAttribute('href')).toBe(`/tasks/${fixture.main.id}`);
    expect(screen.queryByRole('button', { name: 'Split task' })).toBeNull();
  }, 60000);

  it('the badges give the typeless task and its part one status, named after it', async () => {
    await signIn();
    const { results } = await tasksApi.typeStatus('Shot', [fixture.shot]);
    expect(results[0].types.map((t) => [t.task_type_id, t.group_task_id, t.group_name, t.total])).toEqual([[null, fixture.main.id, 'Paint', 2]]);
  }, 60000);
});
