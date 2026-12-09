import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { afterAll, afterEach, beforeAll, beforeEach, describe, expect, it } from 'vitest';
import { versionsApi } from '@/api/production/review';
import { projectScopedApi, projectsApi, sequencesApi } from '@/api/production/structure';
import { shotsApi, tasksApi } from '@/api/production/work';
import { AuthProvider } from '@/core/auth/AuthProvider';
import { tokenStorage } from '@/core/auth/tokenStorage';
import { authService } from '@/modules/auth/services/AuthService';
import { VersionDecision } from '@/modules/production/review/VersionDecision';
import { freshTotp, live } from './liveBackend';

/**
 * CR-79 against a REAL backend: approving a version from the decision panel approves its task and closes the task's
 * open notes; a thread that only links the version stays open, and reopening the task leaves the closed ones closed.
 */
const uid = `${Date.now().toString(36)}`.toUpperCase();
const fixture = {} as { project: string; shot: string; artist: string };
const T = { timeout: 20000 };

async function signIn(who: 'manager' | 'artist' = 'manager') {
  tokenStorage.clearTokens();
  const outcome = await authService.login(live.users[who]);
  if (who === 'artist') {
    if (outcome.status === 'mfa_required') throw new Error('the artist unexpectedly needs MFA');
    return;
  }
  if (outcome.status !== 'mfa_required') throw new Error('expected an MFA challenge for the manager');
  await authService.completeMfaLogin({ challenge: outcome.challenge, code: await freshTotp(live.manager.secret) });
}

const statusOf = async (noteId: string) => (await projectScopedApi.note(fixture.project, noteId)).status;

beforeEach(() => localStorage.clear());
afterEach(() => cleanup());
afterAll(() => tokenStorage.clearTokens());

describe('approving a task closes its open notes against a live backend (CR-79)', () => {
  beforeAll(async () => {
    await signIn();
    const project = await projectsApi.create({ code: `CN${uid}`, name: 'Live close notes', workflow_type: 'standard' });
    const artist = await projectScopedApi.addMember(project.id, { email: live.users.artist.email, role: 'Artist' });
    const sequence = await sequencesApi.create({ project: project.id, code: `${project.code}_SQ010`, name: 'Opening' });
    const shot = await shotsApi.create({ project: project.id, code: `${project.code}_SH010`, sequence_id: sequence.id, name: 'Landing' });
    Object.assign(fixture, { project: project.id, shot: shot.id, artist: artist.user_id });
  }, 120000);

  it('the decision panel approves, and the task’s notes close while the version’s stays open', async () => {
    await signIn();
    const task = await tasksApi.create({ project: fixture.project, code: `CN${uid}_SH010_COMP`, title: 'Comp', entity_type: 'Shot', entity_id: fixture.shot, assignee: fixture.artist, status: 'In Progress' });
    // The artist makes the version: nobody approves a version they produced.
    await signIn('artist');
    const created = await versionsApi.create({ project: fixture.project, task: task.id, artist: fixture.artist, department: 'Compositing' });
    await signIn();
    await versionsApi.update(created.id, { status: 'Pending Review' });
    const version = await versionsApi.get(created.id);
    expect(version.status).toBe('Pending Review');
    const onTask = await projectScopedApi.addNote(fixture.project, { subject: 'Edges too hard', task_id: task.id });
    const addressed = await projectScopedApi.addNote(fixture.project, { subject: 'Match the grain', task_id: task.id });
    await projectScopedApi.setNoteStatus(fixture.project, addressed.id, 'Addressed');
    const onVersion = await projectScopedApi.addNote(fixture.project, { subject: 'Grain reference', links: [{ entity_type: 'Version', entity_id: version.id }] });

    render(
      <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
        <MemoryRouter>
          <AuthProvider>
            <VersionDecision version={version} />
          </AuthProvider>
        </MemoryRouter>
      </QueryClientProvider>,
    );
    expect(await screen.findByText(/Approving closes the task.s open notes/, {}, T)).toBeTruthy();
    fireEvent.click(await screen.findByRole('button', { name: /Approve/ }, T));
    await waitFor(async () => expect((await tasksApi.get(task.id)).status).toBe('Approved'), T);

    expect([await statusOf(onTask.id), await statusOf(addressed.id), await statusOf(onVersion.id)]).toEqual(['Closed', 'Closed', 'Open']);
    const open = await projectScopedApi.notesPage(fixture.project)({ task_id: task.id, status: 'Open' });
    expect(open.count).toBe(0);

    await tasksApi.reopen(task.id, 'Client asks for more');
    expect([await statusOf(onTask.id), await statusOf(addressed.id)]).toEqual(['Closed', 'Closed']);
  }, 90000);
});
