import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import type React from 'react';
import { MemoryRouter, Route, Routes } from 'react-router-dom';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { AuthContext } from '@/core/auth/AuthContext';
import type { AuthContextValue } from '@/core/auth/AuthContext';
import { tokenStorage } from '@/core/auth/tokenStorage';
import { DirectoryFormPage } from '@/modules/directory/DirectoryFormPage';
import { projectsFormConfig } from '@/modules/production/structure/configs';
import { mockFetch } from '@/test/fetchMock';
import type { MockCall, MockReply } from '@/test/fetchMock';
import { loadSample } from '@/test/samples';
import { chooseValue, openWithOptions, selectedValue } from '@/test/select';
import type { User } from '@/types/identity';

/**
 * The project edit form's VFX supervisor, CG supervisor and coordinator (CR-94's people, also on the Reviewers tab),
 * served from docs/sync/samples/production/_project_form_people_flow.json (test_capture_project_form_people.py).
 * Project PFP: Sam (VFX supervisor), Mei (lead) and Cora (artist) are its members.
 */
type Captured = { status: number; body: any };
const flow = loadSample<Record<string, Captured>>('production/_project_form_people_flow.json');
const [admin, cora] = ['admin_me', 'cora_me'].map((k) => flow[k].body as User);
const project = flow.project_before.body as { id: string };
const members = flow.members.body.results as Array<{ user_id: string; name: string }>;
const idOf = (name: string) => (members.find((m) => m.name === `${name} Example`) as { user_id: string }).user_id;
const empty: MockReply = { status: 200, body: { count: 0, next: null, previous: null, results: [] } };
const path = (c: MockCall) => new URL(c.url).pathname;
const reply = (c: Captured): MockReply => ({ status: c.status, body: c.body });

/** The capture's answers: the project as `read` holds it, the members, and `patch` for the save. */
function backend({ read = flow.project_before, patch = flow.name_people }: { read?: Captured; patch?: Captured } = {}) {
  return mockFetch((c) => {
    if (path(c) === `/api/v1/projects/${project.id}/`) return reply(c.method === 'PATCH' ? patch : read);
    if (path(c) === `/api/organizations/projects/${project.id}/members/`) return reply(flow.members);
    return empty;
  });
}
function mount(user: User = admin, at = `/projects/${project.id}/edit`) {
  render(
    <MemoryRouter initialEntries={[at]}>
      <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false, gcTime: 0 } } })}>
        <AuthContext.Provider value={{ user, refreshUser: vi.fn() } as unknown as AuthContextValue}>
          <Routes>
            <Route path="/projects/new" element={<DirectoryFormPage config={projectsFormConfig} />} />
            <Route path="/projects/:id/edit" element={<DirectoryFormPage config={projectsFormConfig} />} />
            <Route path="/projects/:id" element={<div>opened</div>} />
          </Routes>
        </AuthContext.Provider>
      </QueryClientProvider>
    </MemoryRouter>,
  );
}
const field = (name: string) => screen.findByRole('combobox', { name });
const patched = (calls: MockCall[]) => calls.find((c) => c.method === 'PATCH')?.body;
const save = () => fireEvent.click(screen.getByRole('button', { name: /save changes/i }));

beforeEach(() => tokenStorage.setTokens({ access: 'a', refresh: 'r' }));
afterEach(() => {
  cleanup();
  tokenStorage.clearTokens();
  vi.unstubAllGlobals();
});

describe('who approves, on the project edit form', () => {
  it('picks the three from the project’s own members and sends them together', async () => {
    const { calls } = backend();
    mount();
    const vfx = await field('VFX supervisor');
    await openWithOptions(vfx, members.length);
    // the members of this project, asked for by its id
    expect(calls.some((c) => path(c) === `/api/organizations/projects/${project.id}/members/`)).toBe(true);
    chooseValue(vfx, idOf('Sam'));
    const cg = await field('CG supervisor');
    await openWithOptions(cg, members.length);
    chooseValue(cg, idOf('Mei'));
    const coordinator = await field('Coordinator');
    await openWithOptions(coordinator, members.length);
    chooseValue(coordinator, idOf('Cora'));
    save();
    expect(await screen.findByText('opened')).toBeTruthy();
    expect(patched(calls)).toEqual({ supervisor: idOf('Sam'), cg_supervisor: idOf('Mei'), coordinator: idOf('Cora') });
    // the capture took the same three fields
    expect(Object.keys((flow.name_people as unknown as { request: { body: object } }).request.body).sort()).toEqual(['cg_supervisor', 'coordinator', 'supervisor']);
  });

  it('shows who is named, sends only a change, and clears one with null', async () => {
    const { calls } = backend({ read: flow.project_named, patch: flow.clear_coordinator });
    mount();
    const vfx = await field('VFX supervisor');
    await waitFor(() => expect(selectedValue(vfx)).toBe(idOf('Sam')));
    expect(selectedValue(await field('CG supervisor'))).toBe(idOf('Mei'));
    const coordinator = await field('Coordinator');
    expect(selectedValue(coordinator)).toBe(idOf('Cora'));
    await openWithOptions(coordinator, members.length);
    chooseValue(coordinator, '');
    save();
    expect(await screen.findByText('opened')).toBeTruthy();
    expect(patched(calls)).toEqual({ coordinator: null });
  });

  it('shows the server’s refusal under the field', async () => {
    backend({ patch: flow.unknown_person });
    mount();
    const vfx = await field('VFX supervisor');
    await openWithOptions(vfx, members.length);
    chooseValue(vfx, idOf('Sam'));
    save();
    expect(await screen.findByText(flow.unknown_person.body.supervisor[0])).toBeTruthy();
    expect(screen.queryByText('opened')).toBeNull();
  });

  it('is not offered to someone without project.update, nor on a new project', async () => {
    backend({ read: flow.project_named });
    mount(cora);
    expect(await screen.findByLabelText(/^Name/)).toBeTruthy();
    expect(screen.queryByRole('combobox', { name: 'VFX supervisor' })).toBeNull();
    cleanup();
    backend();
    mount(admin, '/projects/new');
    expect(await screen.findByLabelText(/^Name/)).toBeTruthy();
    expect(screen.queryByRole('combobox', { name: 'VFX supervisor' })).toBeNull();
    expect(screen.queryByRole('combobox', { name: 'Coordinator' })).toBeNull();
  });
});
