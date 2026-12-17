import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { MemoryRouter, Route, Routes } from 'react-router-dom';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { AuthContext } from '@/core/auth/AuthContext';
import type { AuthContextValue } from '@/core/auth/AuthContext';
import { tokenStorage } from '@/core/auth/tokenStorage';
import { notify } from '@/core/notifications/notify';
import { mockFetch } from '@/test/fetchMock';
import type { MockCall, MockReply } from '@/test/fetchMock';
import { loadSample } from '@/test/samples';
import { chooseOption } from '@/test/select';
import type { User } from '@/types/identity';
import { parseUsernames } from '../components/AddFromDirectoryDialog';
import { PeopleAccessPage } from '../pages/PeopleAccessPage';
import { assistantAccess, matchesRole, opensAssistant, rolesByUser } from '../peopleAccess';

type Captured = { status: number; body: any };
const flow = loadSample<Record<string, Captured>>('identity/_identity_admin_flow.json');
const added = loadSample<Record<string, Captured>>('identity/_directory_add_cr96_flow.json');
const auth = loadSample('identity/_auth_flow.json');
const superuser = auth.me_admin.body as unknown as User;
const artist = auth.me_artist.body as unknown as User;

const path = (c: MockCall) => new URL(c.url).pathname;

// The captured rows, renamed into one small studio: Ana already holds Reviewer (the captured holder), Ben holds nothing
// directly but is in the captured Lighting crew group, which carries Reviewer; the superuser is the signed-in caller.
const holding = flow.roles_users_get.body.items[0];
const reviewer = holding.role as { id: string; name: string; code: string };
const userRow = flow.users_list.body.items[0];
const ana = { ...userRow, id: holding.user.id, email: 'ana@example.test', display_name: 'Ana Lima', full_name: 'Ana Lima', is_active: true };
const ben = { ...userRow, id: 'b0000000-0000-4000-8000-000000000001', email: 'ben@example.test', display_name: 'Ben Ito', full_name: 'Ben Ito', is_active: true };
const cy = { ...userRow, id: 'c0000000-0000-4000-8000-000000000002', email: 'cy@example.test', display_name: 'Cy Old', full_name: 'Cy Old', is_active: false };
const me = { ...userRow, id: superuser.id, email: 'admin@example.test', display_name: 'Admin', full_name: 'Admin', is_active: true };
const reviewerRow = { ...flow.roles_list.body.results[0], id: reviewer.id, name: reviewer.name, code: reviewer.code, is_system: false, is_active: true };
const lead = added.add.body.role as { id: string; name: string; code: string };
const leadRow = { ...reviewerRow, id: lead.id, name: lead.name, code: lead.code, is_system: true };
const group = flow.groups_list_with_row.body.results[0];
const groupMember = { ...flow.groups_members_get.body.items[0], user: { id: ben.id, email: ben.email, is_active: true } };

const ADD = '/api/v1/identity/directory/add/';

function server(refuse?: string, adding: Record<'check' | 'add', Captured> = { check: added.add_check, add: added.add }) {
  return (call: MockCall): MockReply => {
    const p = path(call);
    if (p === ADD) {
      const c = (call.body as { dry_run: boolean }).dry_run ? adding.check : adding.add;
      return { status: c.status, body: c.body };
    }
    if (call.method === 'POST') {
      const body = (call.body ?? {}) as { user_id: string };
      if (body.user_id === refuse) return { status: 403, body: { detail: 'System records may only be modified by a superuser.' } };
      return { status: flow.roles_users_assign.status, body: flow.roles_users_assign.body };
    }
    if (call.method === 'DELETE') return { status: flow.roles_users_unassign.status, body: flow.roles_users_unassign.body };
    if (p === '/api/v1/identity/users/') return { body: [ana, ben, cy, me] };
    if (p === '/api/v1/roles/') return { body: { ...flow.roles_list.body, count: 1, next: null, results: [reviewerRow, leadRow] } };
    if (p === `/api/v1/roles/${reviewer.id}/users/`) return { body: flow.roles_users_get.body.items };
    if (p === `/api/v1/roles/${lead.id}/users/`) return { body: [] };
    if (p === '/api/v1/groups/') return { body: flow.groups_list_with_row.body };
    if (p === `/api/v1/groups/${group.id}/members/`) return { body: [groupMember] };
    if (p === `/api/v1/groups/${group.id}/roles/`) return { body: flow.groups_roles_get.body.items };
    return { status: 404, body: { detail: 'Not found.' } };
  };
}

function renderPage(user: User) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false, gcTime: 0 } } });
  const refreshUser = vi.fn().mockResolvedValue(undefined);
  render(
    <QueryClientProvider client={client}>
      <AuthContext.Provider value={{ user, refreshUser } as unknown as AuthContextValue}>
        <MemoryRouter initialEntries={['/access/people']}>
          <Routes>
            <Route path="/access/people" element={<PeopleAccessPage />} />
          </Routes>
        </MemoryRouter>
      </AuthContext.Provider>
    </QueryClientProvider>
  );
  return { refreshUser };
}

const table = () => screen.getByRole('table', { name: 'People and their roles' });
const rowOf = (name: string) => screen.getByText(name).closest('tr') as HTMLElement;

beforeEach(() => {
  localStorage.clear();
  tokenStorage.setTokens({ access: 'a1', refresh: 'r1' });
});
afterEach(() => {
  cleanup();
  tokenStorage.clearTokens();
  vi.unstubAllGlobals();
});

describe('rolesByUser', () => {
  it('collects direct roles and roles through groups, and the role filter reads both', () => {
    const role = { id: 'r1', name: 'Lead', code: 'lead' };
    const g = { id: 'g1', name: 'Comp', code: 'comp' };
    const map = rolesByUser([{ role, userIds: ['u1'] }], [{ group: g, memberIds: ['u2'], roles: [role] }]);
    expect(map.get('u1')?.direct).toEqual([role]);
    expect(map.get('u2')?.viaGroups).toEqual([{ role, group: g }]);
    expect(matchesRole(map.get('u2') ?? { direct: [], viaGroups: [] }, { kind: 'role', roleId: 'r1' })).toBe(true);
    expect(matchesRole({ direct: [], viaGroups: [] }, { kind: 'none' })).toBe(true);
  });
});

describe('Access → People', () => {
  it('lists the active people with their direct roles and the roles their groups give', async () => {
    mockFetch(server());
    renderPage(superuser);

    await waitFor(() => expect(within(rowOf('Ana Lima')).getByText(reviewer.name)).toBeTruthy());
    expect(within(rowOf('Ben Ito')).getByText(`${reviewer.name} · ${group.name}`)).toBeTruthy();
    expect(within(rowOf('Admin')).getByText('No role')).toBeTruthy();
    expect(within(table()).queryByText('Cy Old')).toBeNull();

    fireEvent.click(screen.getByLabelText('Show inactive accounts'));
    expect(within(table()).getByText('Cy Old')).toBeTruthy();
  });

  it('filters by role, counting a role that comes through a group', async () => {
    mockFetch(server());
    renderPage(superuser);
    await waitFor(() => expect(within(rowOf('Ana Lima')).getByText(reviewer.name)).toBeTruthy());

    chooseOption(screen.getByLabelText('Filter by role'), reviewer.name);
    expect(within(table()).getByText('Ana Lima')).toBeTruthy();
    expect(within(table()).getByText('Ben Ito')).toBeTruthy();
    expect(within(table()).queryByText('Admin')).toBeNull();

    chooseOption(screen.getByLabelText('Filter by role'), 'No role');
    expect(within(table()).getByText('Admin')).toBeTruthy();
    expect(within(table()).queryByText('Ana Lima')).toBeNull();
  });

  it('gives a role to every ticked person in one action, skipping who has it and the caller', async () => {
    const { calls } = mockFetch(server());
    const { refreshUser } = renderPage(superuser);
    await waitFor(() => expect(within(rowOf('Ana Lima')).getByText(reviewer.name)).toBeTruthy());

    for (const name of ['Ana Lima', 'Ben Ito', 'Admin']) fireEvent.click(screen.getByLabelText(`Tick ${name}`));
    expect(screen.getByText('3 people ticked')).toBeTruthy();
    fireEvent.click(screen.getByRole('button', { name: /Give role/ }));
    const dialog = await screen.findByRole('dialog');
    chooseOption(within(dialog).getByLabelText('Role'), reviewer.name);
    fireEvent.click(within(dialog).getByRole('button', { name: 'Give role' }));

    const status = await within(dialog).findByRole('status');
    // Ben holds Reviewer only through his group, so he gets it directly; Ana already had it; the caller is left alone.
    expect(status.textContent).toContain(`Gave ${reviewer.name} to 1 person.`);
    expect(status.textContent).toContain('Already had it: Ana Lima.');
    expect(status.textContent).toContain('Your own roles were left alone');
    const posts = calls.filter((c) => c.method === 'POST');
    expect(posts.map((c) => [path(c), c.body])).toEqual([[`/api/v1/roles/${reviewer.id}/users/`, { user_id: ben.id }]]);
    expect(refreshUser).toHaveBeenCalled();

    fireEvent.click(within(dialog).getByRole('button', { name: 'Close' }));
    expect(screen.getByText('Tick people to give or remove a role for all of them.')).toBeTruthy();
  });

  it('keeps going when the server refuses one person, and says why', async () => {
    mockFetch(server(ben.id));
    renderPage(superuser);
    await waitFor(() => expect(within(rowOf('Ana Lima')).getByText(reviewer.name)).toBeTruthy());

    fireEvent.click(screen.getByLabelText('Show inactive accounts'));
    for (const name of ['Ben Ito', 'Cy Old']) fireEvent.click(screen.getByLabelText(`Tick ${name}`));
    fireEvent.click(screen.getByRole('button', { name: /Give role/ }));
    const dialog = await screen.findByRole('dialog');
    chooseOption(within(dialog).getByLabelText('Role'), reviewer.name);
    fireEvent.click(within(dialog).getByRole('button', { name: 'Give role' }));

    const status = await within(dialog).findByRole('status');
    expect(status.textContent).toContain(`Gave ${reviewer.name} to 1 person.`);
    expect(status.textContent).toContain('Not changed: Ben Ito: System records may only be modified by a superuser.');
  });

  it('removes only a role given directly, and offers only roles a ticked person holds', async () => {
    const { calls } = mockFetch(server());
    renderPage(superuser);
    await waitFor(() => expect(within(rowOf('Ana Lima')).getByText(reviewer.name)).toBeTruthy());

    fireEvent.click(screen.getByLabelText('Tick Ben Ito'));
    fireEvent.click(screen.getByRole('button', { name: /Remove role/ }));
    let dialog = await screen.findByRole('dialog');
    expect(within(dialog).getByText(/None of the ticked people holds a role directly/)).toBeTruthy();
    fireEvent.click(within(dialog).getByRole('button', { name: 'Cancel' }));

    fireEvent.click(screen.getByLabelText('Tick Ana Lima'));
    fireEvent.click(screen.getByRole('button', { name: /Remove role/ }));
    dialog = await screen.findByRole('dialog');
    chooseOption(within(dialog).getByLabelText('Role'), reviewer.name);
    fireEvent.click(within(dialog).getByRole('button', { name: 'Remove role' }));

    const status = await within(dialog).findByRole('status');
    expect(status.textContent).toContain(`Removed ${reviewer.name} from 1 person.`);
    expect(status.textContent).toContain('Did not hold it directly: Ben Ito.');
    const deletes = calls.filter((c) => c.method === 'DELETE');
    expect(deletes.map((c) => c.body)).toEqual([{ user_id: ana.id }]);
  });

  it('a person without the user and role permissions is told what they need and nothing is asked', async () => {
    const { calls } = mockFetch(server());
    renderPage(artist);
    expect(await screen.findByRole('note')).toBeTruthy();
    expect(calls).toHaveLength(0);
    expect(screen.queryByRole('toolbar')).toBeNull();
  });
});

describe('Access → People → AI Assistant (CR-103)', () => {
  const assistant = { id: 'a0000000-0000-4000-8000-000000000103', name: 'AI Assistant', code: 'ai-assistant' };
  const captured = flow.roles_permissions_get.body.items[0];
  const grant = { ...captured, granted: true, expires_at: null, permission: { ...captured.permission, code: 'assistant.use' } };
  const assistantRow = { ...leadRow, ...assistant };
  const check = (name: string) => screen.getByLabelText(`AI Assistant for ${name}`) as HTMLInputElement;

  /** The studio above with the seeded role: `holders` have it now, and `opening` are the roles that open the assistant. */
  function withAssistant(holders: string[], opening: string[] = [assistant.id], refuse?: string) {
    const held = new Set(holders);
    const rest = server(refuse);
    return (call: MockCall): MockReply => {
      const p = path(call);
      const users = `/api/v1/roles/${assistant.id}/users/`;
      if (p === '/api/v1/roles/' && call.method === 'GET') return { body: { ...flow.roles_list.body, count: 3, next: null, results: [reviewerRow, leadRow, assistantRow] } };
      if (p.endsWith('/permissions/')) return { body: opening.some((id) => p.includes(id)) ? [grant] : flow.roles_permissions_get.body.items };
      if (p !== users) return rest(call);
      if (call.method === 'GET') return { body: [...held].map((id) => ({ ...holding, role: assistant, user: { ...holding.user, id } })) };
      const reply = rest(call);
      const { user_id } = call.body as { user_id: string };
      if ((reply.status ?? 200) < 300) call.method === 'POST' ? held.add(user_id) : held.delete(user_id);
      return reply;
    };
  }

  it('a tick gives the role to that person only, and clearing it removes it', async () => {
    const { calls } = mockFetch(withAssistant([ana.id]));
    renderPage(superuser);
    await waitFor(() => expect(check('Ana Lima').checked).toBe(true));
    expect(check('Ben Ito').checked).toBe(false);

    fireEvent.click(check('Ben Ito'));
    await waitFor(() => expect([check('Ben Ito').checked, check('Ben Ito').disabled]).toEqual([true, false]));
    expect(within(rowOf('Ben Ito')).getByText('AI Assistant')).toBeTruthy();
    fireEvent.click(check('Ana Lima'));
    await waitFor(() => expect([check('Ana Lima').checked, check('Ana Lima').disabled]).toEqual([false, false]));

    const changes = calls.filter((c) => c.method !== 'GET').map((c) => [c.method, path(c), c.body]);
    expect(changes).toEqual([
      ['POST', `/api/v1/roles/${assistant.id}/users/`, { user_id: ben.id }],
      ['DELETE', `/api/v1/roles/${assistant.id}/users/`, { user_id: ana.id }],
    ]);
  });

  it('goes back and says why when the server refuses', async () => {
    const said = vi.spyOn(notify, 'error').mockImplementation(() => undefined as never);
    mockFetch(withAssistant([], [assistant.id], ben.id));
    renderPage(superuser);
    await waitFor(() => expect(check('Ben Ito').disabled).toBe(false));
    fireEvent.click(check('Ben Ito'));
    await waitFor(() => expect(said).toHaveBeenCalledWith('Ben Ito: System records may only be modified by a superuser.'));
    await waitFor(() => expect([check('Ben Ito').checked, check('Ben Ito').disabled]).toEqual([false, false]));
    said.mockRestore();
  });

  it('is on and locked for who has it through another role or a group, and locked on your own row', async () => {
    mockFetch(withAssistant([], [assistant.id, reviewer.id]));
    renderPage(superuser);
    await waitFor(() => expect(check('Ana Lima').checked).toBe(true));
    expect([check('Ana Lima').disabled, check('Ana Lima').title]).toEqual([true, `Has it through the role ${reviewer.name}`]);
    expect([check('Ben Ito').checked, check('Ben Ito').title]).toEqual([true, `Has it through the group ${group.name}`]);
    expect([check('Admin').disabled, check('Admin').title]).toEqual([true, 'Your own roles: someone else must change them']);
  });

  it('only a superuser may change it: the server refuses a seeded role to anybody else', async () => {
    mockFetch(withAssistant([ana.id]));
    renderPage({ ...superuser, is_superuser: false, permissions: ['identity.user.view', 'identity.role.view', 'identity.role.update'] } as User);
    await waitFor(() => expect(check('Ana Lima').checked).toBe(true));
    expect([check('Ben Ito').disabled, check('Ben Ito').title]).toEqual([true, 'Only a superuser can change it']);
  });

  it('a server without the role shows no check and reads no grants', async () => {
    const { calls } = mockFetch(server());
    renderPage(superuser);
    await waitFor(() => expect(within(rowOf('Ana Lima')).getByText(reviewer.name)).toBeTruthy());
    expect(screen.queryByRole('columnheader', { name: 'AI Assistant' })).toBeNull();
    expect(calls.filter((c) => path(c).endsWith('/permissions/'))).toHaveLength(0);
  });

  it('an expired or withdrawn grant opens nothing, and a tick beside another way in stays locked', () => {
    expect(opensAssistant([grant])).toBe(true);
    expect(opensAssistant([{ ...grant, expires_at: '2020-01-01T00:00:00Z' }])).toBe(false);
    expect(opensAssistant([{ ...grant, granted: false }])).toBe(false);
    const both = { direct: [assistant, reviewer], viaGroups: [] };
    expect(assistantAccess(both, new Set([assistant.id, reviewer.id]))).toEqual({ kind: 'through', name: `the role ${reviewer.name}` });
    expect(assistantAccess(both, new Set([assistant.id]))).toEqual({ kind: 'ticked' });
  });
});

describe('Access → People → Add from directory (CR-96)', () => {
  it('reads pasted usernames: commas, spaces and lines, duplicates dropped', () => {
    expect(parseUsernames(' jdoe, sam\nghost;;JDOE  twin ')).toEqual(['jdoe', 'sam', 'ghost', 'twin']);
  });

  async function openDialog() {
    await waitFor(() => expect(within(rowOf('Ana Lima')).getByText(reviewer.name)).toBeTruthy());
    fireEvent.click(screen.getByRole('button', { name: /Add from directory/ }));
    return screen.findByRole('dialog');
  }

  it('checks first, then adds exactly what was checked, with the chosen role', async () => {
    const { calls } = mockFetch(server());
    const { refreshUser } = renderPage(superuser);
    const dialog = await openDialog();

    const add = () => within(dialog).getByRole('button', { name: /^Add/ }) as HTMLButtonElement;
    expect(add().disabled).toBe(true);
    fireEvent.change(within(dialog).getByLabelText('Directory usernames'), { target: { value: 'jdoe, sam ghost\nnomail taken twin jdoe' } });
    chooseOption(within(dialog).getByLabelText('Role'), lead.name);
    fireEvent.click(within(dialog).getByRole('button', { name: 'Check' }));

    const status = await within(dialog).findByRole('status');
    expect(status.textContent).toContain(`1 person will be added as ${lead.name}; 1 person with an account will hold ${lead.name}.`);
    const checkRows = within(status).getByRole('list', { name: 'What adding would do' });
    expect(within(checkRows).getByText('Will be added')).toBeTruthy();
    expect(within(checkRows).getByText('Not in the directory')).toBeTruthy();
    expect(within(checkRows).getByText(/belongs to another account/)).toBeTruthy();
    const posts = () => calls.filter((c) => path(c) === ADD).map((c) => c.body);
    expect(posts()).toEqual([{ usernames: ['jdoe', 'sam', 'ghost', 'nomail', 'taken', 'twin'], role_id: lead.id, dry_run: true }]);

    fireEvent.click(add());
    await within(dialog).findByText(`Added 1 person as ${lead.name}; 1 person with an account now holds ${lead.name}.`);
    expect(posts()[1]).toEqual({ usernames: ['jdoe', 'sam', 'ghost', 'nomail', 'taken', 'twin'], role_id: lead.id, dry_run: false });
    expect(within(dialog).getByRole('list', { name: 'What was done' })).toBeTruthy();
    expect(refreshUser).toHaveBeenCalled();
  });

  it('an edit after the check asks for a new check before adding', async () => {
    mockFetch(server());
    renderPage(superuser);
    const dialog = await openDialog();
    const names = within(dialog).getByLabelText('Directory usernames');
    fireEvent.change(names, { target: { value: 'jdoe' } });
    fireEvent.click(within(dialog).getByRole('button', { name: 'Check' }));
    await within(dialog).findByRole('status');
    expect((within(dialog).getByRole('button', { name: /^Add/ }) as HTMLButtonElement).disabled).toBe(false);

    fireEvent.change(names, { target: { value: 'jdoe kim' } });
    expect(within(dialog).queryByRole('status')).toBeNull();
    expect((within(dialog).getByRole('button', { name: /^Add/ }) as HTMLButtonElement).disabled).toBe(true);
  });

  it("shows the server's refusal and adds nothing", async () => {
    const { calls } = mockFetch(server(undefined, { check: added.add_system_role_not_superuser, add: added.add }));
    renderPage(superuser);
    const dialog = await openDialog();
    fireEvent.change(within(dialog).getByLabelText('Directory usernames'), { target: { value: 'jdoe' } });
    chooseOption(within(dialog).getByLabelText('Role'), lead.name);
    fireEvent.click(within(dialog).getByRole('button', { name: 'Check' }));

    expect((await within(dialog).findByRole('alert')).textContent).toBe(added.add_system_role_not_superuser.body.detail);
    expect((within(dialog).getByRole('button', { name: /^Add/ }) as HTMLButtonElement).disabled).toBe(true);
    expect(calls.filter((c) => path(c) === ADD)).toHaveLength(1);
  });

  it('refuses more than 200 names before asking', async () => {
    const { calls } = mockFetch(server());
    renderPage(superuser);
    const dialog = await openDialog();
    fireEvent.change(within(dialog).getByLabelText('Directory usernames'), { target: { value: Array.from({ length: 201 }, (_, i) => `u${i}`).join(' ') } });

    expect(within(dialog).getByText('That is 201: add at most 200 at a time.')).toBeTruthy();
    expect((within(dialog).getByRole('button', { name: 'Check' }) as HTMLButtonElement).disabled).toBe(true);
    expect(calls.filter((c) => path(c) === ADD)).toHaveLength(0);
  });
});
