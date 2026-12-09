import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { MemoryRouter, Route, Routes } from 'react-router-dom';
import { afterAll, afterEach, beforeAll, beforeEach, describe, expect, it } from 'vitest';
import { projectsApi, sequencesApi } from '@/api/production/structure';
import { shotsApi, tasksApi } from '@/api/production/work';
import { AuthProvider } from '@/core/auth/AuthProvider';
import { tokenStorage } from '@/core/auth/tokenStorage';
import { authService } from '@/modules/auth/services/AuthService';
import { ShotWorkspacePage } from '@/modules/shots/pages/ShotWorkspacePage';
import { freshTotp, live } from './liveBackend';

/**
 * CR-76 against a REAL backend: the manager reopens an approved shot from its page, with a reason; and reopening an
 * approved task on an approved shot sends the shot back to Retake too.
 */
const uid = `${Date.now().toString(36)}`.toUpperCase();
const fixture = {} as { project: string; sequence: string };
const T = { timeout: 20000 };

async function signIn() {
  tokenStorage.clearTokens();
  const outcome = await authService.login(live.users.manager);
  if (outcome.status !== 'mfa_required') throw new Error('expected an MFA challenge for the manager');
  await authService.completeMfaLogin({ challenge: outcome.challenge, code: await freshTotp(live.manager.secret) });
}

async function approvedShot(code: string) {
  const shot = await shotsApi.create({ project: fixture.project, code: `${code}`, sequence_id: fixture.sequence, name: code });
  await shotsApi.update(shot.id, { status: 'Pending Review' });
  await shotsApi.approve(shot.id);
  return shot;
}

function mount(shotId: string) {
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <MemoryRouter initialEntries={[`/shots/${shotId}`]}>
        <AuthProvider>
          <Routes>
            <Route path="/shots/:shotId" element={<ShotWorkspacePage />} />
          </Routes>
        </AuthProvider>
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

beforeEach(() => localStorage.clear());
afterEach(() => cleanup());
afterAll(() => tokenStorage.clearTokens());

describe('statuses stay in step against a live backend (CR-76)', () => {
  beforeAll(async () => {
    await signIn();
    const project = await projectsApi.create({ code: `SS${uid}`, name: 'Live status sync', workflow_type: 'standard' });
    const sequence = await sequencesApi.create({ project: project.id, code: `${project.code}_SQ010`, name: 'Opening' });
    Object.assign(fixture, { project: project.id, sequence: sequence.id });
  }, 120000);

  it('reopens an approved shot from its page, with the reason', async () => {
    await signIn();
    const shot = await approvedShot(`SS${uid}_SH010`);
    expect((await shotsApi.get(shot.id)).status).toBe('Approved');
    mount(shot.id);
    fireEvent.click(await screen.findByTitle('More Actions', {}, T));
    fireEvent.click(await screen.findByRole('menuitem', { name: /Reopen Shot/ }, T));
    const dialog = await screen.findByRole('dialog', {}, T);
    fireEvent.change(within(dialog).getByRole('textbox'), { target: { value: 'Client wants a softer landing' } });
    fireEvent.click(within(dialog).getByRole('button', { name: 'Reopen shot' }));
    await waitFor(async () => expect((await shotsApi.get(shot.id)).status).toBe('Retake'), T);
    expect((await shotsApi.get(shot.id)).supervisor_approved).toBe(false);
  }, 60000);

  it('a reopened task sends its approved shot back to Retake', async () => {
    await signIn();
    const shot = await approvedShot(`SS${uid}_SH020`);
    const task = await tasksApi.create({ project: fixture.project, title: 'Comp', code: `SS${uid}_SH020_COMP`, entity_type: 'Shot', entity_id: shot.id, status: 'Pending Review' });
    await tasksApi.update(task.id, { status: 'Approved' });
    await tasksApi.reopen(task.id, 'Edge flicker');
    expect((await tasksApi.get(task.id)).status).toBe('Retake');
    expect((await shotsApi.get(shot.id)).status).toBe('Retake');
  }, 60000);
});
