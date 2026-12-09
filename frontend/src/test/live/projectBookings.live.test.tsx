import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { MemoryRouter, Route, Routes } from 'react-router-dom';
import { afterAll, afterEach, beforeEach, describe, expect, it } from 'vitest';
import { projectsApi } from '@/api/production/structure';
import { tasksApi } from '@/api/production/work';
import { bookingsApi, resourcesApi } from '@/api/scheduling/scheduling';
import { AuthProvider } from '@/core/auth/AuthProvider';
import { tokenStorage } from '@/core/auth/tokenStorage';
import { authService } from '@/modules/auth/services/AuthService';
import { DirectoryListPage } from '@/modules/directory/DirectoryListPage';
import { projectsListConfig } from '@/modules/production/structure/configs';
import { freshTotp, live } from './liveBackend';

/**
 * CR-80 against a REAL backend: a person booked on a show tomorrow is free again once the show is archived from the
 * project list (the dialog says so), and can be booked on another show in that time; restoring the show leaves out the
 * booking whose time was taken and brings back the other.
 */
const uid = `${Date.now().toString(36)}`.toUpperCase();
const T = { timeout: 20000 };

async function signIn() {
  tokenStorage.clearTokens();
  const outcome = await authService.login(live.users.manager);
  if (outcome.status !== 'mfa_required') throw new Error('expected an MFA challenge for the manager');
  await authService.completeMfaLogin({ challenge: outcome.challenge, code: await freshTotp(live.manager.secret) });
}

const at = (days: number, hours = 8) => {
  const start = new Date();
  start.setUTCDate(start.getUTCDate() + days);
  start.setUTCHours(9, 0, 0, 0);
  return { start_time: start.toISOString(), end_time: new Date(start.getTime() + hours * 3600_000).toISOString() };
};

beforeEach(() => localStorage.clear());
afterEach(() => cleanup());
afterAll(() => tokenStorage.clearTokens());

describe('deleting a project frees the people booked on it, against a live backend (CR-80)', () => {
  it('archiving the show from the list frees tomorrow; restoring it brings back what is still free', async () => {
    await signIn();
    const show = await projectsApi.create({ code: `PB${uid}`, name: `Live bookings ${uid}`, workflow_type: 'standard' });
    const other = await projectsApi.create({ code: `PO${uid}`, name: `Live other ${uid}`, workflow_type: 'standard' });
    const comp = await tasksApi.create({ project: show.id, code: `PB${uid}_COMP`, title: 'Comp', status: 'In Progress' });
    const roto = await tasksApi.create({ project: other.id, code: `PO${uid}_ROTO`, title: 'Roto', status: 'In Progress' });
    const person = await resourcesApi.create({ name: `Ana ${uid}`, code: `RA${uid}`, resource_type: 'Person', capacity_hours_per_week: 40 });
    const tomorrow = await bookingsApi.create({ resource: person.id, task: comp.id, status: 'Booked', ...at(1) });
    const later = await bookingsApi.create({ resource: person.id, task: comp.id, status: 'Booked', ...at(2) });
    await expect(bookingsApi.create({ resource: person.id, task: roto.id, status: 'Booked', ...at(1) })).rejects.toMatchObject({ status: 409 });

    render(
      <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
        <MemoryRouter initialEntries={[`/projects?search=PB${uid}`]}>
          <AuthProvider>
            <Routes>
              <Route path="/projects" element={<DirectoryListPage config={projectsListConfig} />} />
            </Routes>
          </AuthProvider>
        </MemoryRouter>
      </QueryClientProvider>,
    );
    fireEvent.click(await screen.findByRole('button', { name: `Archive ${show.name}` }, T));
    const dialog = within(await screen.findByRole('dialog', {}, T));
    expect(dialog.getByText(/the people booked on it are free again/)).toBeTruthy();
    fireEvent.click(dialog.getByRole('button', { name: 'Archive' }));
    await waitFor(async () => expect((await projectsApi.archived({ search: show.code })).results.map((p) => p.id)).toEqual([show.id]), T);

    const ids = async () => (await bookingsApi.list({ resource: person.id })).results.map((b) => b.id).sort();
    expect(await ids()).toEqual([]);
    const taken = await bookingsApi.create({ resource: person.id, task: roto.id, status: 'Booked', ...at(1) });

    await projectsApi.restore(show.id);
    expect(await ids()).toEqual([taken.id, later.id].sort());
    expect((await ids()).includes(tomorrow.id)).toBe(false);
  }, 120000);
});
