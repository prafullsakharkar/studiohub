import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { MemoryRouter, Route, Routes, useLocation } from 'react-router-dom';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { AuthContext } from '@/core/auth/AuthContext';
import type { AuthContextValue } from '@/core/auth/AuthContext';
import { tokenStorage } from '@/core/auth/tokenStorage';
import { mockFetch } from '@/test/fetchMock';
import type { MockCall, MockReply } from '@/test/fetchMock';
import { loadSample } from '@/test/samples';
import type { User } from '@/types/identity';
import { ShotWorkspacePage } from '../pages/ShotWorkspacePage';
import { chooseValue, openWithOptions } from '@/test/select';

type Captured = { status: number; body: any };
const flow = loadSample<Record<string, any>>('production/_workspaces_flow.json');
const structure = loadSample<Record<string, Captured>>('production/_structure_flow.json');
const auth = loadSample('identity/_auth_flow.json');
const superuser = auth.me_admin.body as unknown as User;

const ids = flow.ids as { project: string; shot: string; artist: string };
const shot = flow.shot_detail.body as { id: string; code: string; name: string; status: string; project_id: string; assigned_artist_id: string | null };
const members = structure.members_get.body.results as Array<{ user_id: string; name: string; email: string; role: string }>;
const path = (c: MockCall) => new URL(c.url).pathname;
const params = (c: MockCall) => Object.fromEntries(new URL(c.url).searchParams);
const page = (results: unknown[]) => ({ count: results.length, next: null, previous: null, results });
// RP-2: the Notes tab reads the threads that link the shot (C-RP-09), captured in production/_notes_flow.json.
const notesFlow = loadSample<Record<string, Captured>>('production/_notes_flow.json');
// CR-76: reopening an approved shot, captured in production/_status_sync_flow.json.
const syncFlow = loadSample<Record<string, Captured>>('production/_status_sync_flow.json');

const Where: React.FC = () => {
  const location = useLocation();
  return <p>{`at ${location.pathname}${location.search}`}</p>;
};

function mount(route = `/shots/${shot.id}`) {
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false, gcTime: 0 }, mutations: { retry: false } } })}>
      <AuthContext.Provider value={{ user: superuser, refreshUser: vi.fn() } as unknown as AuthContextValue}>
        <MemoryRouter initialEntries={[route]}>
          <Routes>
            <Route path="/shots/:shotId" element={<ShotWorkspacePage />} />
            <Route path="/shots" element={<p>Shots list</p>} />
            <Route path="/tasks/new" element={<Where />} />
            <Route path="/versions/new" element={<Where />} />
          </Routes>
        </MemoryRouter>
      </AuthContext.Provider>
    </QueryClientProvider>
  );
}

const openMore = async () => fireEvent.click(await screen.findByTitle('More Actions'));

beforeEach(() => {
  localStorage.clear();
  tokenStorage.setTokens({ access: 'a', refresh: 'r' });
});
afterEach(() => {
  cleanup();
  tokenStorage.clearTokens();
  vi.unstubAllGlobals();
});

describe('shot workspace', () => {
  let detail: Record<string, unknown>;
  const server = (c: MockCall): MockReply => {
    const p = path(c);
    if (p === `/api/v1/shots/${shot.id}/`) return c.method === 'PATCH' ? { body: { ...detail, ...(c.body as object) } } : { body: detail };
    if (p === `/api/v1/shots/${shot.id}/approve/`) return { body: flow.shot_approve.body };
    if (p === `/api/v1/shots/${shot.id}/reopen/`) return { body: syncFlow.reopen.body };
    if (p === `/api/v1/shots/${shot.id}/archive/`) return { body: flow.shot_archive.body };
    if (p === `/api/organizations/projects/${ids.project}/members/`) return { body: structure.members_get.body };
    if (p === `/api/organizations/projects/${ids.project}/notes/`) {
      if (c.method === 'POST') return { status: 201, body: notesFlow.create_thread.body };
      return { body: notesFlow.list_by_shot.body };
    }
    return { body: page([]) };
  };
  beforeEach(() => {
    detail = { ...flow.shot_detail.body };
  });

  it('shows the shot’s own fields and none of the invented ones', async () => {
    mockFetch(server);
    mount();
    expect(await screen.findByRole('heading', { name: shot.name })).toBeTruthy();
    const grid = screen.getByRole('region', { name: 'Shot' });
    expect(within(grid).getByText('Frame range')).toBeTruthy();
    for (const invented of ['Compositing', 'Elena Rostova', 'Medium', 'v001']) expect(screen.queryByText(invented)).toBeNull();
    for (const gone of ['Assignments', 'Activity']) expect(screen.queryByRole('button', { name: gone })).toBeNull();
  });

  it('offers Approve only from Pending Review, the one state the server approves from', async () => {
    mockFetch(server);
    mount();
    await openMore();
    expect(screen.queryByRole('menuitem', { name: /Approve Shot/ })).toBeNull();
    cleanup();

    detail = { ...flow.shot_detail.body, status: 'Pending Review' };
    const { calls } = mockFetch(server);
    mount();
    await openMore();
    fireEvent.click(await screen.findByRole('menuitem', { name: /Approve Shot/ }));
    fireEvent.click(await screen.findByRole('button', { name: 'Approve' }));
    await waitFor(() => expect(calls.some((c) => path(c) === `/api/v1/shots/${shot.id}/approve/` && c.method === 'POST')).toBe(true));
  });

  it('offers Reopen only on an approved shot, and sends the reason given (CR-76)', async () => {
    mockFetch(server);
    mount();
    await openMore();
    expect(screen.queryByRole('menuitem', { name: /Reopen Shot/ })).toBeNull();
    cleanup();

    detail = { ...flow.shot_detail.body, status: 'Approved' };
    const { calls } = mockFetch(server);
    mount();
    await openMore();
    fireEvent.click(await screen.findByRole('menuitem', { name: /Reopen Shot/ }));
    const dialog = await screen.findByRole('dialog');
    const submit = within(dialog).getByRole('button', { name: 'Reopen shot' });
    expect(submit).toBeDisabled();
    fireEvent.change(within(dialog).getByRole('textbox'), { target: { value: ' Softer landing ' } });
    fireEvent.click(submit);
    await waitFor(() => expect(calls.find((c) => path(c) === `/api/v1/shots/${shot.id}/reopen/`)?.body).toEqual({ reason: 'Softer landing' }));
    await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull());
  });

  it('archives with the archive route (there is no permanent delete) and returns to the shot list', async () => {
    const { calls } = mockFetch(server);
    mount();
    await openMore();
    expect(screen.queryByRole('menuitem', { name: /Permanently/ })).toBeNull();
    fireEvent.click(await screen.findByRole('menuitem', { name: /Archive Shot/ }));
    fireEvent.click(await screen.findByRole('button', { name: 'Archive Shot' }));
    expect(await screen.findByText('Shots list')).toBeTruthy();
    expect(calls.filter((c) => c.method === 'POST' && path(c).endsWith('/archive/')).length).toBe(1);
    expect(calls.some((c) => c.method === 'DELETE')).toBe(false);
  });

  it('assigns a project member as the artist and unassigns with null', async () => {
    const { calls } = mockFetch(server);
    mount();
    fireEvent.click(await screen.findByRole('button', { name: 'Assign Artist' }));
    const select = await screen.findByLabelText('Artist');
    await openWithOptions(select, 2);
    chooseValue(select, members[0].user_id);
    fireEvent.click(screen.getByRole('button', { name: 'Save changes' }));
    await waitFor(() => expect(calls.some((c) => c.method === 'PATCH')).toBe(true));
    expect(calls.find((c) => c.method === 'PATCH')?.body).toEqual({ assigned_artist: members[0].user_id });
  });

  it('shows the server’s reason when it refuses the artist, and keeps the dialog open', async () => {
    mockFetch((c) => (c.method === 'PATCH' ? { status: 400, body: flow.shot_assign_non_member_400.body } : server(c)));
    mount();
    fireEvent.click(await screen.findByRole('button', { name: 'Assign Artist' }));
    const select = await screen.findByLabelText('Artist');
    await openWithOptions(select, 2);
    chooseValue(select, members[0].user_id);
    fireEvent.click(screen.getByRole('button', { name: 'Save changes' }));
    expect(await screen.findByText(/Unknown user/)).toBeTruthy();
    expect(screen.getByLabelText('Artist')).toBeTruthy();
  });

  it('unassigns the artist by sending null', async () => {
    detail = { ...flow.shot_detail.body, assigned_artist_id: members[0].user_id, assigned_artist_name: members[0].name };
    const { calls } = mockFetch(server);
    mount();
    fireEvent.click(await screen.findByRole('button', { name: 'Reassign' }));
    const select = await screen.findByLabelText('Artist');
    await openWithOptions(select, 2);
    chooseValue(select, '');
    fireEvent.click(screen.getByRole('button', { name: 'Save changes' }));
    await waitFor(() => expect(calls.some((c) => c.method === 'PATCH')).toBe(true));
    expect(calls.find((c) => c.method === 'PATCH')?.body).toEqual({ assigned_artist: null });
  });

  it('opens the task and version forms already naming this shot', async () => {
    mockFetch(server);
    mount();
    fireEvent.click(await screen.findByRole('button', { name: 'Add Task' }));
    expect(await screen.findByText(`at /tasks/new?project=${shot.project_id}&entity_type=Shot&entity_id=${shot.id}`)).toBeTruthy();
    cleanup();
    mockFetch(server);
    mount();
    await openMore();
    fireEvent.click(await screen.findByRole('menuitem', { name: /Submit New Version/ }));
    expect(await screen.findByText(`at /versions/new?project=${shot.project_id}&shot=${shot.id}`)).toBeTruthy();
  });

  it('lists the threads that link this shot, asked for by the shot on the server', async () => {
    const { calls } = mockFetch(server);
    mount();
    fireEvent.click(await screen.findByRole('tab', { name: 'Notes' }));
    const row = notesFlow.list_by_shot.body.results[0] as { subject: string };
    expect(await screen.findByText(row.subject)).toBeTruthy();
    const asked = params(calls.find((c) => path(c).endsWith('/notes/')) as MockCall);
    expect(asked).toMatchObject({ entity_type: 'Shot', entity_id: shot.id });
    expect(asked.search).toBeUndefined();
  });

  it('adds a note that names the shot', async () => {
    const { calls } = mockFetch(server);
    mount();
    fireEvent.click(await screen.findByRole('tab', { name: 'Notes' }));
    fireEvent.click(await screen.findByRole('button', { name: 'Add note' }));
    fireEvent.change(await screen.findByLabelText(/^Subject/), { target: { value: 'Match the plate' } });
    fireEvent.click(within(await screen.findByRole('dialog')).getByRole('button', { name: 'Add note' }));
    await waitFor(() => expect(calls.some((c) => c.method === 'POST' && path(c).endsWith('/notes/'))).toBe(true));
    const sent = calls.find((c) => c.method === 'POST')?.body as Record<string, unknown>;
    expect(sent).toMatchObject({ subject: 'Match the plate', category: 'General', links: [{ entity_type: 'Shot', entity_id: shot.id }] });
    // The server writes the record's code and name, and the status (C-RP-07).
    for (const key of ['entity_code', 'entity_name', 'status', 'task_id']) expect(sent).not.toHaveProperty(key);
  });
});

// The current version (D-16) is shown by its code: the shot sends only its number and id, and the number alone does
// not say whose version it is when several departments work on the shot. Captured in production/_review_flow.json.
describe('shot current version', () => {
  const review = loadSample<Record<string, Captured>>('production/_review_flow.json');
  const withVersion = review.shots_detail_current_version.body as { id: string; current_version: string; current_version_id: string };
  const version = review.versions_unpublish.body as { id: string; code: string; version_number: string };
  const label = `${version.code} · ${version.version_number}`;
  const server =
    (versionReply: MockReply) =>
    (c: MockCall): MockReply => {
      const p = path(c);
      if (p === `/api/v1/shots/${withVersion.id}/`) return { body: withVersion };
      if (p === `/api/v1/versions/${version.id}/`) return versionReply;
      return { body: page([]) };
    };

  it('names the current version by its code and number, linked to the version, in the header and the overview', async () => {
    expect(withVersion.current_version_id).toBe(version.id);
    mockFetch(server({ body: version }));
    mount(`/shots/${withVersion.id}`);
    await waitFor(() => expect(screen.getAllByRole('link', { name: label })).toHaveLength(2));
    for (const link of screen.getAllByRole('link', { name: label })) expect(link.getAttribute('href')).toBe(`/versions/${version.id}`);
  });

  it('falls back to the number when the version cannot be read', async () => {
    const { calls } = mockFetch(server({ status: 404, body: { detail: 'Not found.' } }));
    mount(`/shots/${withVersion.id}`);
    await waitFor(() => expect(calls.some((c) => path(c) === `/api/v1/versions/${version.id}/`)).toBe(true));
    await waitFor(() => expect(screen.getAllByRole('link', { name: withVersion.current_version })).toHaveLength(2));
    expect(screen.queryByText(label)).toBeNull();
  });

  it('asks for no version when the shot has none', async () => {
    const { calls } = mockFetch((c) => (path(c) === `/api/v1/shots/${shot.id}/` ? { body: flow.shot_detail.body } : { body: page([]) }));
    mount();
    expect(await screen.findByRole('heading', { name: shot.name })).toBeTruthy();
    expect(calls.some((c) => path(c).startsWith('/api/v1/versions/') && path(c) !== '/api/v1/versions/')).toBe(false);
    expect(screen.queryByRole('link', { name: /v0\d\d/ })).toBeNull();
  });
});
