import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { afterAll, afterEach, beforeAll, beforeEach, describe, expect, it } from 'vitest';
import { apiClient } from '@/api/client/ApiClient';
import { projectScopedApi, projectsApi } from '@/api/production/structure';
import type { Project } from '@/api/production/structure';
import { tasksApi } from '@/api/production/work';
import { AuthProvider } from '@/core/auth/AuthProvider';
import { tokenStorage } from '@/core/auth/tokenStorage';
import { authService } from '@/modules/auth/services/AuthService';
import { ProjectReviewersTab } from '@/modules/production/components/project-tabs/ProjectReviewersTab';
import { chooseWhenOffered } from '@/test/select';
import { freshTotp, live } from './liveBackend';

/**
 * CR-75 against a REAL backend: the manager names a reviewer for every task type on the Reviewers tab; a task created
 * afterwards without a reviewer gets them, and a task created before is filled from the tab after a count. The supervisor
 * is a member of the whole project, so the server accepts them.
 */
const uid = `${Date.now().toString(36)}`.toUpperCase();
const fixture = {} as { project: Project; supervisor: string; lead: string; before: string };
const T = { timeout: 20000 };

async function signIn() {
  tokenStorage.clearTokens();
  const outcome = await authService.login(live.users.manager);
  if (outcome.status !== 'mfa_required') throw new Error('expected an MFA challenge for the manager');
  await authService.completeMfaLogin({ challenge: outcome.challenge, code: await freshTotp(live.manager.secret) });
}

function mount() {
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <MemoryRouter>
        <AuthProvider>
          <ProjectReviewersTab project={fixture.project} />
        </AuthProvider>
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

beforeEach(() => localStorage.clear());
afterEach(() => cleanup());
afterAll(() => tokenStorage.clearTokens());

describe('default reviewers against a live backend (CR-75)', () => {
  beforeAll(async () => {
    await signIn();
    const project = await projectsApi.create({ code: `DR${uid}`, name: 'Live default reviewers', workflow_type: 'standard' });
    const add = (email: string, role: string) => apiClient.post(`/api/organizations/projects/${project.id}/members/`, { email, role });
    await add(live.users.supervisor.email, 'VFX Supervisor');
    await add(live.users.lead.email, 'Lead Artist');
    const members = (await projectScopedApi.members(project.id)).results;
    const id = (email: string) => members.find((m) => m.email === email)?.user_id as string;
    const before = await tasksApi.create({ project: project.id, title: 'Comp', code: `${project.code}_COMP_1`, entity_type: 'Shot', assignee: id(live.users.lead.email) });
    expect((await tasksApi.get(before.id)).reviewer_id).toBeFalsy();
    Object.assign(fixture, { project, supervisor: id(live.users.supervisor.email), lead: id(live.users.lead.email), before: before.id });
  }, 120000);

  it('saves a rule for every task type on the tab; a new task takes it', async () => {
    await signIn();
    mount();
    fireEvent.click(await screen.findByRole('button', { name: 'Add a rule' }, T));
    await chooseWhenOffered(() => screen.getByRole('combobox', { name: 'Reviewer, row 1' }), fixture.supervisor, T);
    fireEvent.click(screen.getByRole('button', { name: 'Save' }));
    await waitFor(() => expect(screen.getByRole('button', { name: 'Save' })).toBeDisabled(), T);
    const stored = await projectsApi.defaultReviewers(fixture.project.id);
    expect(stored.rules.map((r) => [r.task_type_id, r.reviewer.id])).toEqual([[null, fixture.supervisor]]);
    const after = await tasksApi.create({ project: fixture.project.id, title: 'Comp', code: `${fixture.project.code}_COMP_2`, entity_type: 'Shot', assignee: fixture.lead });
    expect((await tasksApi.get(after.id)).reviewer_id).toBe(fixture.supervisor);
  }, 60000);

  it('fills the older task after showing the count', async () => {
    await signIn();
    mount();
    fireEvent.click(await screen.findByRole('button', { name: 'Fill empty reviewers…' }, T));
    const dialog = await screen.findByRole('dialog', {}, T);
    expect(dialog).toHaveTextContent('1 open task without a reviewer would get one.');
    expect((await tasksApi.get(fixture.before)).reviewer_id).toBeFalsy();
    fireEvent.click(within(dialog).getByRole('button', { name: 'Fill 1' }));
    await waitFor(async () => expect((await tasksApi.get(fixture.before)).reviewer_id).toBe(fixture.supervisor), T);
  }, 60000);
});
