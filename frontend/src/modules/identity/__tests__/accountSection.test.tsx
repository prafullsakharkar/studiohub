import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { AuthContext } from '@/core/auth/AuthContext';
import type { AuthContextValue } from '@/core/auth/AuthContext';
import { tokenStorage } from '@/core/auth/tokenStorage';
import { mockFetch } from '@/test/fetchMock';
import type { MockCall, MockReply } from '@/test/fetchMock';
import { loadSample } from '@/test/samples';
import type { User } from '@/types/identity';
import { AccountSection } from '../components/AccountSection';
import { notify } from '@/core/notifications/notify';
import { chooseOption, optionLabels } from '@/test/select';

type Captured = { status: number; body: any };
const flow = loadSample<Record<string, Captured>>('identity/_identity_admin_flow.json');
const peopleSample = loadSample<Record<string, Captured>>('masterdata/people.json');
const auth = loadSample('identity/_auth_flow.json');
const superuser = auth.me_admin.body as unknown as User;
const artist = auth.me_artist.body as unknown as User;

const setFlow = loadSample<Record<string, Captured>>('identity/_user_set_password_cr106_flow.json');
const emailFlow = loadSample<Record<string, Captured>>('identity/_login_email_flow.json');
const reply = (c: Captured): MockReply => ({ status: c.status, body: c.body });
const bare = (c: Captured): MockReply => ({ status: c.status, body: c.body.items ?? c.body });
const path = (c: MockCall) => new URL(c.url).pathname;

// The captured users all carry one e-mail address; real logins never share one, and the link form compares e-mails.
const logins = (flow.users_list.body.items as Array<{ id: string; email: string }>).map((u, i) => ({ ...u, email: `login${i}@studio.test` }));

const PERSON = 'ea087ae9-cfee-4f5b-95b8-d1a9bb86e9c4';
const target = flow.users_detail.body as { id: string; email: string };

// roles_list was captured before the "Reviewer" role existed; add it (from the role embedded in the
// captured role-members response) so the login's held role is part of the catalog.
const heldRef = flow.roles_users_get.body.items[0].role as { id: string; name: string; code: string };
const rolesWithHeld = {
  ...flow.roles_list.body,
  count: flow.roles_list.body.results.length + 1,
  next: null,
  results: [...flow.roles_list.body.results, { ...flow.roles_list.body.results[0], ...heldRef, is_system: false }],
};

function renderSection(user: User, props: { userId: string | null }, refreshUser = vi.fn().mockResolvedValue(undefined)) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false, gcTime: 0 } } });
  render(
    <QueryClientProvider client={client}>
      <AuthContext.Provider value={{ user, refreshUser } as unknown as AuthContextValue}>
        <MemoryRouter>
          <AccountSection personId={PERSON} personName="Linda Linker" personEmail="linda@studio.test" userId={props.userId} />
        </MemoryRouter>
      </AuthContext.Provider>
    </QueryClientProvider>
  );
  return { refreshUser };
}

/**
 * The person as the server answers it: unlinked (a captured Person) until the login is created, then linked to it, as when the
 * server adopts the person by e-mail (DOM-MD-PER-10). `adopts: false` keeps it unlinked.
 */
const unlinkedPerson = { ...flow.people_unlink_user.body, id: PERSON, user: null, email: 'linda@studio.test' };
const linkedPerson = { ...flow.people_link_user.body, id: PERSON, user: flow.users_create.body.id, email: 'linda@studio.test' };
const people = { adopts: true, created: false, email: 'linda@studio.test' as string | null, owners: [] as string[], strangers: [] as string[], blankEmails: false };
const personReply = (): MockReply => ({ body: people.adopts && people.created ? { ...linkedPerson, email: people.email } : { ...unlinkedPerson, email: people.email } });

const server = (call: MockCall): MockReply => {
  const p = path(call);
  if (p === `/api/v1/people/${PERSON}/` && call.method === 'PATCH') {
    people.email = (call.body as { email: string }).email;
    return personReply();
  }
  if (p === `/api/v1/people/${PERSON}/`) return personReply();
  if (p === '/api/v1/people/') return { body: { ...peopleSample.list_admin.body, next: null, count: people.owners.length + people.strangers.length, results: [...people.owners.map((user, i) => ({ ...peopleSample.list_admin.body.results[0], id: `person-${i}`, user, email: people.blankEmails ? '' : logins.find((u) => u.id === user)?.email })), ...people.strangers.map((email, i) => ({ ...peopleSample.list_admin.body.results[0], id: `stranger-${i}`, user: null, email }))] } };
  if (p === '/api/v1/identity/users/' && call.method === 'POST') {
    people.created = true;
    return reply(flow.users_create);
  }
  if (p === '/api/v1/identity/users/') return { body: logins };
  if (p === `/api/v1/identity/users/${target.id}/` && call.method === 'PATCH') return reply(emailReply.next);
  if (p === `/api/v1/identity/users/${target.id}/`) return reply(flow.users_detail);
  if (p.endsWith('/activate/')) return reply(flow.users_activate);
  if (p.endsWith('/reset-password/')) return reply(flow.users_reset_password);
  if (p.endsWith('/set-password/')) return reply(setPasswordReply.next);
  if (p.endsWith('/link-user/')) return reply(flow.people_link_user);
  if (p.includes('/sessions/admin/')) return bare(flow.sessions_admin_list);
  if (p.includes('/mfa/admin/reset/')) return reply(flow.mfa_admin_reset_other);
  if (p.endsWith('/unlink-user/')) return reply(flow.people_unlink_user);
  if (p === '/api/v1/roles/') return { body: rolesWithHeld };
  if (/\/api\/v1\/roles\/[^/]+\/users\/$/.test(p)) {
    if (call.method === 'POST') return reply(flow.roles_users_assign);
    return p.includes(flow.roles_users_get.body.items[0].role.id) ? bare(flow.roles_users_get) : { body: [] };
  }
  return { status: 404, body: {} };
};

/** What `set-password/` answers next (captured, CR-106). */
const setPasswordReply = { next: setFlow.set };
/** What a login `PATCH` answers next (captured). */
const emailReply = { next: emailFlow.user_email };

beforeEach(() => {
  setPasswordReply.next = setFlow.set;
  emailReply.next = emailFlow.user_email;
  Object.assign(people, { adopts: true, created: false, email: 'linda@studio.test', owners: [], strangers: [], blankEmails: false });
  localStorage.clear();
  tokenStorage.setTokens({ access: 'a1', refresh: 'r1' });
});
afterEach(() => {
  cleanup();
  tokenStorage.clearTokens();
  vi.unstubAllGlobals();
});

describe('person account: no login yet', () => {
  it('creates the login and lets the server link the person it adopts by e-mail: no link call', async () => {
    const { calls } = mockFetch(server);
    renderSection(superuser, { userId: null });

    fireEvent.change(await screen.findByLabelText('Initial password'), { target: { value: 'correct-horse-battery' } });
    expect((screen.getByLabelText('Email') as HTMLInputElement).value).toBe('linda@studio.test');
    fireEvent.click(screen.getByRole('button', { name: 'Create login' }));

    await waitFor(() => expect(calls.filter((c) => path(c) === `/api/v1/people/${PERSON}/`).length).toBeGreaterThanOrEqual(2)); // read before, read after
    const writes = calls.filter((c) => c.method !== 'GET');
    expect(writes.map((c) => `${c.method} ${path(c)}`)).toEqual(['POST /api/v1/identity/users/']); // the e-mail already matched; the server linked the person
    expect(writes[0].body).toEqual({ email: 'linda@studio.test', password: 'correct-horse-battery' });
    expect(screen.queryByRole('button', { name: 'Retry link' })).toBeNull();
  });

  it('gives the person the login’s e-mail first when they differ, so the server adopts it instead of making a second person', async () => {
    people.email = 'old@studio.test';
    const { calls } = mockFetch(server);
    renderSection(superuser, { userId: null });

    fireEvent.change(await screen.findByLabelText('Initial password'), { target: { value: 'correct-horse-battery' } });
    fireEvent.click(screen.getByRole('button', { name: 'Create login' }));

    await waitFor(() => expect(calls.some((c) => c.method === 'POST')).toBe(true));
    await waitFor(() => expect(calls.filter((c) => path(c) === `/api/v1/people/${PERSON}/`).length).toBeGreaterThanOrEqual(3));
    expect(calls.filter((c) => c.method !== 'GET').map((c) => `${c.method} ${path(c)}`)).toEqual([`PATCH /api/v1/people/${PERSON}/`, 'POST /api/v1/identity/users/']);
    expect(calls.find((c) => c.method === 'PATCH')!.body).toEqual({ email: 'linda@studio.test' });
  });

  it('puts the person’s e-mail back when the login is refused', async () => {
    people.email = 'old@studio.test';
    const { calls } = mockFetch((c) => (c.method === 'POST' && path(c) === '/api/v1/identity/users/' ? reply(flow.users_create_weak) : server(c)));
    renderSection(superuser, { userId: null });

    fireEvent.change(await screen.findByLabelText('Initial password'), { target: { value: 'short' } });
    fireEvent.click(screen.getByRole('button', { name: 'Create login' }));

    expect(await screen.findByText(/at least 12 characters/i)).toBeTruthy();
    await waitFor(() => expect(calls.filter((c) => c.method === 'PATCH').map((c) => c.body)).toEqual([{ email: 'linda@studio.test' }, { email: 'old@studio.test' }]));
  });

  it('when the server did not link the new login, offers a retry that does NOT create the user again', async () => {
    people.adopts = false;
    let linkAttempts = 0;
    const { calls } = mockFetch((c) => {
      if (path(c).endsWith('/link-user/')) {
        linkAttempts += 1;
        return linkAttempts === 1 ? reply(flow.people_link_user_already_linked) : reply(flow.people_link_user);
      }
      return server(c);
    });
    renderSection(superuser, { userId: null });

    fireEvent.change(await screen.findByLabelText('Initial password'), { target: { value: 'correct-horse-battery' } });
    fireEvent.click(screen.getByRole('button', { name: 'Create login' }));

    expect(await screen.findByText(/already linked to another person/i)).toBeTruthy();
    const alert = screen.getByRole('alert');
    fireEvent.click(within(alert).getByRole('button', { name: 'Retry link' }));

    await waitFor(() => expect(linkAttempts).toBe(2));
    const creates = calls.filter((c) => c.method === 'POST' && path(c) === '/api/v1/identity/users/');
    expect(creates).toHaveLength(1); // a second create would fail as a duplicate email
    expect(calls.filter((c) => path(c).endsWith('/link-user/')).map((c) => c.body)).toEqual([{ user: flow.users_create.body.id }, { user: flow.users_create.body.id }]);
  });

  const ownerName = peopleSample.list_admin.body.results[0].name as string;

  it('offers every login, says who has the ones that belong to a person, and links a free one as it is', async () => {
    const free = logins[logins.length - 1];
    people.owners = logins.slice(0, -1).map((u) => u.id);
    people.blankEmails = true;
    const { calls } = mockFetch(server);
    renderSection(superuser, { userId: null });

    const select = await screen.findByLabelText('User');
    expect(optionLabels(select)).toEqual(['Choose a user…', `${logins[0].email} (now ${ownerName})`, `${logins[1].email} (now ${ownerName})`, free.email]);
    chooseOption(select, free.email);
    fireEvent.click(screen.getByRole('button', { name: 'Link login' }));
    await waitFor(() => expect(calls.some((c) => path(c) === `/api/v1/people/${PERSON}/link-user/`)).toBe(true));
    expect(calls.find((c) => path(c).endsWith('/link-user/'))!.body).toEqual({ user: free.id }); // no move
    expect(screen.queryByRole('dialog')).toBeNull();
  });

  it('moving a login that belongs to another person asks first, then sends move', async () => {
    people.owners = [logins[0].id];
    const { calls } = mockFetch(server);
    renderSection(superuser, { userId: null });

    chooseOption(await screen.findByLabelText('User'), (name) => name.startsWith(logins[0].email));
    fireEvent.click(screen.getByRole('button', { name: 'Link login' }));
    const ask = await screen.findByRole('dialog', { name: 'Move this login?' });
    expect(ask.textContent).toContain(logins[0].email);
    expect(ask.textContent).toContain(`leaves ${ownerName} without a login and without an e-mail address`);
    expect(calls.some((c) => path(c).endsWith('/link-user/'))).toBe(false);

    fireEvent.click(within(ask).getByRole('button', { name: 'Cancel' }));
    await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull());
    expect(calls.some((c) => path(c).endsWith('/link-user/'))).toBe(false); // cancelling sends nothing

    fireEvent.click(screen.getByRole('button', { name: 'Link login' }));
    fireEvent.click(within(await screen.findByRole('dialog', { name: 'Move this login?' })).getByRole('button', { name: 'Move login' }));
    await waitFor(() => expect(calls.some((c) => path(c).endsWith('/link-user/'))).toBe(true));
    expect(calls.find((c) => path(c).endsWith('/link-user/'))!.body).toEqual({ user: logins[0].id, move: true });
  });

  it('shows why the server refused a move, in the dialog', async () => {
    people.owners = [logins[0].id];
    mockFetch((c) => (path(c).endsWith('/link-user/') ? reply(flow.people_link_user_already_linked) : server(c)));
    renderSection(superuser, { userId: null });

    chooseOption(await screen.findByLabelText('User'), (name) => name.startsWith(logins[0].email));
    fireEvent.click(screen.getByRole('button', { name: 'Link login' }));
    fireEvent.click(within(await screen.findByRole('dialog', { name: 'Move this login?' })).getByRole('button', { name: 'Move login' }));
    expect(await within(screen.getByRole('dialog', { name: 'Move this login?' })).findByText(/already linked to another person/i)).toBeTruthy();
  });

  it('does not offer a login whose e-mail a person without a login still holds (the person it was unlinked from)', async () => {
    people.owners = [logins[0].id];
    people.strangers = [logins[1].email.toUpperCase()]; // unlinked, holding the e-mail: compared without case
    mockFetch(server);
    renderSection(superuser, { userId: null });

    expect(optionLabels(await screen.findByLabelText('User'))).toEqual(['Choose a user…', `${logins[0].email} (now ${ownerName})`, logins[2].email]);
  });

  it('says so, and offers no form, when no login can be linked', async () => {
    people.strangers = logins.map((u) => u.email);
    mockFetch(server);
    renderSection(superuser, { userId: null });

    expect(await screen.findByText(/No existing login can be linked to this person/)).toBeTruthy();
    expect(screen.queryByRole('button', { name: 'Link login' })).toBeNull();
    expect(screen.queryByLabelText('User')).toBeNull();
  });

  it('shows the server’s validation message for a weak initial password', async () => {
    mockFetch((c) => (c.method === 'POST' && path(c) === '/api/v1/identity/users/' ? reply(flow.users_create_weak) : server(c)));
    renderSection(superuser, { userId: null });

    fireEvent.change(await screen.findByLabelText('Initial password'), { target: { value: 'short' } });
    fireEvent.click(screen.getByRole('button', { name: 'Create login' }));
    expect(await screen.findByText(/at least 12 characters/i)).toBeTruthy();
  });

  it('offers no create/link controls to a user without the permissions', async () => {
    mockFetch(server);
    renderSection(artist, { userId: null });
    expect(await screen.findByText(/do not have permission to create or link/i)).toBeTruthy();
    expect(screen.queryByRole('button', { name: 'Create login' })).toBeNull();
  });
});

describe('person account: linked login', () => {
  it('shows the login state and runs a lifecycle action after confirmation', async () => {
    const { calls } = mockFetch(server);
    renderSection(superuser, { userId: target.id });

    expect(await screen.findByText(target.email)).toBeTruthy();
    fireEvent.click(await screen.findByRole('button', { name: 'Reset password' }));
    const dialog = await screen.findByRole('dialog');
    fireEvent.click(within(dialog).getByRole('button', { name: 'Reset password' }));

    await waitFor(() => expect(calls.some((c) => path(c).endsWith('/reset-password/'))).toBe(true));
    expect(calls.find((c) => path(c).endsWith('/reset-password/'))!.method).toBe('POST');
  });

  it('will not deactivate, suspend or archive the signed-in user’s own login (Q-08)', async () => {
    mockFetch(server);
    renderSection({ ...superuser, id: target.id }, { userId: target.id });
    await screen.findByText(target.email);

    for (const name of ['Deactivate', 'Suspend', 'Archive']) {
      expect((screen.getByRole('button', { name }) as HTMLButtonElement).disabled).toBe(true);
    }
    expect((screen.getByRole('button', { name: 'Reset password' }) as HTMLButtonElement).disabled).toBe(false);
  });

  it('lists the roles the login holds and assigns another, then refreshes /auth/me', async () => {
    const { calls } = mockFetch(server);
    const { refreshUser } = renderSection(superuser, { userId: flow.roles_users_get.body.items[0].user.id });
    const heldRole = flow.roles_users_get.body.items[0].role as { id: string; name: string };

    expect(await screen.findByRole('button', { name: `Remove role ${heldRole.name}` })).toBeTruthy();

    const other = (flow.roles_list.body.results as Array<{ id: string; name: string }>).find((r) => r.id !== heldRole.id)!;
    chooseOption(screen.getByLabelText('Assign role'), other.name);
    fireEvent.click(screen.getByRole('button', { name: 'Assign' }));

    await waitFor(() => expect(calls.some((c) => c.method === 'POST' && path(c) === `/api/v1/roles/${other.id}/users/`)).toBe(true));
    expect(calls.find((c) => c.method === 'POST' && path(c) === `/api/v1/roles/${other.id}/users/`)!.body).toEqual({ user_id: flow.roles_users_get.body.items[0].user.id });
    await waitFor(() => expect(refreshUser).toHaveBeenCalled());
  });

  it('unlinks the login after confirmation', async () => {
    const { calls } = mockFetch(server);
    renderSection(superuser, { userId: target.id });
    await screen.findByText(target.email);

    fireEvent.click(screen.getByRole('button', { name: /unlink login from this person/i }));
    const dialog = await screen.findByRole('dialog');
    fireEvent.click(within(dialog).getByRole('button', { name: 'Unlink' }));
    await waitFor(() => expect(calls.some((c) => path(c) === `/api/v1/people/${PERSON}/unlink-user/`)).toBe(true));
  });

  it('superuser sees the login’s sessions and can reset its two-factor authentication', async () => {
    const { calls } = mockFetch(server);
    renderSection({ ...superuser, is_superuser: true }, { userId: target.id });
    expect(await screen.findByLabelText('Active sessions')).toBeTruthy();
    expect(calls.some((c) => path(c) === `/api/v1/identity/sessions/admin/${target.id}/`)).toBe(true);

    fireEvent.click(screen.getByRole('button', { name: 'Reset two-factor authentication' }));
    fireEvent.click(within(await screen.findByRole('dialog')).getByRole('button', { name: 'Reset' }));
    await waitFor(() => expect(calls.some((c) => path(c) === `/api/v1/identity/mfa/admin/reset/${target.id}/`)).toBe(true));
  });

  it('a non-superuser never sees those controls (the API refuses them)', async () => {
    mockFetch(server);
    renderSection({ ...superuser, is_superuser: false, permissions: [...(superuser.permissions ?? [])] } as User, { userId: target.id });
    await screen.findByText(target.email);
    expect(screen.queryByRole('button', { name: 'Reset two-factor authentication' })).toBeNull();
  });
});

describe('person account: Set password (CR-106)', () => {
  const open = async () => {
    fireEvent.click(await screen.findByRole('button', { name: 'Set password' }));
    return screen.findByRole('dialog');
  };
  const type = (dialog: HTMLElement, label: string, value: string) => fireEvent.change(within(dialog).getByLabelText(label), { target: { value } });
  const fill = (dialog: HTMLElement, password: string, again = password) => {
    type(dialog, 'New password', password);
    type(dialog, 'New password again', again);
  };
  const sent = (calls: MockCall[]) => calls.filter((c) => path(c) === `/api/v1/identity/users/${target.id}/set-password/`);

  it('sends the new password twice with "choose their own" ticked, and says what the server said', async () => {
    const success = vi.spyOn(notify, 'success');
    const { calls } = mockFetch(server);
    renderSection(superuser, { userId: target.id });
    const dialog = await open();
    expect((within(dialog).getByLabelText('Ask them to choose their own at next sign-in') as HTMLInputElement).checked).toBe(true);

    fill(dialog, 'Brand-New-Pass-42!');
    fireEvent.click(within(dialog).getByRole('button', { name: 'Set password' }));

    await waitFor(() => expect(sent(calls)).toHaveLength(1));
    expect(sent(calls)[0].method).toBe('POST');
    expect(sent(calls)[0].body).toEqual({ new_password: 'Brand-New-Pass-42!', confirm_password: 'Brand-New-Pass-42!', must_change: true });
    await waitFor(() => expect(success).toHaveBeenCalledWith(setFlow.set.body.detail));
    await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull());
    success.mockRestore();
  });

  it('unticked, sends must_change false', async () => {
    setPasswordReply.next = setFlow.set_keep;
    const { calls } = mockFetch(server);
    renderSection(superuser, { userId: target.id });
    const dialog = await open();

    fill(dialog, 'Another-Fresh-Pass-7!');
    fireEvent.click(within(dialog).getByLabelText('Ask them to choose their own at next sign-in'));
    fireEvent.click(within(dialog).getByRole('button', { name: 'Set password' }));

    await waitFor(() => expect(sent(calls)).toHaveLength(1));
    expect((sent(calls)[0].body as { must_change: boolean }).must_change).toBe(false);
  });

  it('refuses two passwords that differ without asking the server', async () => {
    const { calls } = mockFetch(server);
    renderSection(superuser, { userId: target.id });
    const dialog = await open();

    fill(dialog, 'Brand-New-Pass-42!', 'Something-Else-42!');
    fireEvent.click(within(dialog).getByRole('button', { name: 'Set password' }));

    expect(await within(dialog).findByText('Passwords do not match.')).toBeTruthy();
    expect(sent(calls)).toHaveLength(0);
  });

  it.each([
    ['the policy', 'policy_400'],
    ['the history', 'current_400'],
  ])('shows the server’s message from %s under the new password, and stays open', async (_what, key) => {
    setPasswordReply.next = setFlow[key];
    mockFetch(server);
    renderSection(superuser, { userId: target.id });
    const dialog = await open();

    fill(dialog, 'Whatever-it-was-1A');
    fireEvent.click(within(dialog).getByRole('button', { name: 'Set password' }));

    expect(await within(dialog).findByText(setFlow[key].body.new_password[0])).toBeTruthy();
    expect(screen.getByRole('dialog')).toBeTruthy();
  });

  it('shows a refusal that names no field in the dialog', async () => {
    setPasswordReply.next = setFlow.directory_400;
    mockFetch(server);
    renderSection(superuser, { userId: target.id });
    const dialog = await open();

    fill(dialog, 'Brand-New-Pass-42!');
    fireEvent.click(within(dialog).getByRole('button', { name: 'Set password' }));

    expect(await within(dialog).findByText(setFlow.directory_400.body.detail)).toBeTruthy();
  });

  it('is not offered for a directory login, for one’s own login, or without identity.user.reset_password', async () => {
    const directory = (call: MockCall): MockReply =>
      path(call) === `/api/v1/identity/users/${target.id}/` ? { body: { ...flow.users_detail.body, auth_source: 'ldap' } } : server(call);
    mockFetch(directory);
    renderSection(superuser, { userId: target.id });
    expect(await screen.findByText('Directory (LDAP)')).toBeTruthy();
    expect(screen.queryByRole('button', { name: 'Set password' })).toBeNull();
    cleanup();

    mockFetch(server);
    renderSection({ ...superuser, id: target.id }, { userId: target.id });
    await screen.findByText(target.email);
    expect(screen.queryByRole('button', { name: 'Set password' })).toBeNull();
    cleanup();

    mockFetch(server);
    renderSection({ ...superuser, is_superuser: false, permissions: (superuser.permissions ?? []).filter((c) => c !== 'identity.user.reset_password') } as User, { userId: target.id });
    await screen.findByText(target.email);
    expect(screen.queryByRole('button', { name: 'Set password' })).toBeNull();
    expect(screen.queryByRole('button', { name: 'Reset password' })).toBeNull();
  });
});

describe('person account: Change e-mail', () => {
  const open = async () => {
    fireEvent.click(await screen.findByRole('button', { name: 'Change e-mail' }));
    return screen.findByRole('dialog');
  };
  const patches = (calls: MockCall[]) => calls.filter((c) => c.method === 'PATCH' && path(c) === `/api/v1/identity/users/${target.id}/`);

  it('starts from the login’s e-mail, sends only the new one, and refreshes the person', async () => {
    const success = vi.spyOn(notify, 'success').mockImplementation(() => undefined);
    const { calls } = mockFetch(server);
    renderSection(superuser, { userId: target.id });
    const dialog = await open();
    const field = within(dialog).getByLabelText('New e-mail') as HTMLInputElement;
    expect(field.value).toBe(target.email);

    fireEvent.change(field, { target: { value: 'new.name@example.test' } });
    fireEvent.click(within(dialog).getByRole('button', { name: 'Change e-mail' }));

    await waitFor(() => expect(patches(calls)).toHaveLength(1));
    expect(patches(calls)[0].body).toEqual({ email: 'new.name@example.test' });
    await waitFor(() => expect(success).toHaveBeenCalledWith(`The login now signs in as ${emailFlow.user_email.body.email}.`));
    await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull());
    // the person (whose e-mail follows the login's) is read again
    expect(calls.filter((c) => c.method === 'GET' && path(c) === `/api/v1/identity/users/${target.id}/`).length).toBeGreaterThan(1);
    success.mockRestore();
  });

  it('shows the server’s message under the field for an address another login has', async () => {
    emailReply.next = emailFlow.user_email_taken;
    mockFetch(server);
    renderSection(superuser, { userId: target.id });
    const dialog = await open();

    fireEvent.change(within(dialog).getByLabelText('New e-mail'), { target: { value: 'root@example.test' } });
    fireEvent.click(within(dialog).getByRole('button', { name: 'Change e-mail' }));

    expect(await within(dialog).findByText(emailFlow.user_email_taken.body.email[0])).toBeTruthy();
  });

  it('sends nothing when the address is unchanged, or not an address', async () => {
    const { calls } = mockFetch(server);
    renderSection(superuser, { userId: target.id });
    const dialog = await open();
    fireEvent.change(within(dialog).getByLabelText('New e-mail'), { target: { value: 'not an address' } });
    fireEvent.click(within(dialog).getByRole('button', { name: 'Change e-mail' }));
    expect(await within(dialog).findByText('Enter a valid email address')).toBeTruthy();

    fireEvent.change(within(dialog).getByLabelText('New e-mail'), { target: { value: target.email.toUpperCase() } });
    fireEvent.click(within(dialog).getByRole('button', { name: 'Change e-mail' }));
    await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull());
    expect(patches(calls)).toHaveLength(0);
  });

  it('is not offered for a directory login, or without identity.user.update', async () => {
    const directory = (call: MockCall): MockReply =>
      path(call) === `/api/v1/identity/users/${target.id}/` ? { body: { ...flow.users_detail.body, auth_source: 'ldap' } } : server(call);
    mockFetch(directory);
    renderSection(superuser, { userId: target.id });
    expect(await screen.findByText('Directory (LDAP)')).toBeTruthy();
    expect(screen.queryByRole('button', { name: 'Change e-mail' })).toBeNull();
    cleanup();

    mockFetch(server);
    renderSection({ ...superuser, is_superuser: false, permissions: (superuser.permissions ?? []).filter((c) => c !== 'identity.user.update') } as User, { userId: target.id });
    await screen.findByText(target.email);
    expect(screen.queryByRole('button', { name: 'Change e-mail' })).toBeNull();
  });
});

describe('person account: deleted and archived logins (CR-114)', () => {
  const cr114 = loadSample<Record<string, Captured>>('identity/_restore_logins_cr114_flow.json');
  const gone = cr114.deleted_detail.body as { id: string; email: string };
  const shelved = cr114.archived_detail.body as { id: string; email: string };
  const serve =
    (extra: (c: MockCall) => MockReply | undefined) =>
    (c: MockCall): MockReply =>
      extra(c) ?? server(c);

  it('shows a deleted login as deleted and offers only Restore, which brings it back', async () => {
    let restored = false;
    const { calls } = mockFetch(
      serve((c) => {
        if (path(c) === `/api/v1/identity/users/${gone.id}/restore/`) {
          restored = true;
          return reply(cr114.restore);
        }
        if (path(c) === `/api/v1/identity/users/${gone.id}/`) return reply(restored ? cr114.restored_detail : cr114.deleted_detail);
        return undefined;
      })
    );
    renderSection(superuser, { userId: gone.id });

    expect(await screen.findByText('Deleted')).toBeTruthy();
    expect(screen.getByText(/This login was deleted/)).toBeTruthy();
    for (const name of ['Activate', 'Deactivate', 'Archive', 'Suspend', 'Reset password', 'Set password', 'Change e-mail', 'Sign out everywhere']) {
      expect(screen.queryByRole('button', { name })).toBeNull();
    }
    expect(screen.queryByLabelText('Require two-factor sign-in for this login')).toBeNull();
    expect(screen.queryByLabelText('Assign role')).toBeNull();

    fireEvent.click(screen.getByRole('button', { name: 'Restore' }));
    const dialog = await screen.findByRole('dialog');
    expect(within(dialog).getByText('Restore this login so the person can sign in again?')).toBeTruthy();
    fireEvent.click(within(dialog).getByRole('button', { name: 'Restore' }));

    await waitFor(() => expect(screen.queryByText('Deleted')).toBeNull());
    expect(calls.filter((c) => c.method === 'POST').map(path)).toEqual([`/api/v1/identity/users/${gone.id}/restore/`]);
    expect(await screen.findByRole('button', { name: 'Deactivate' })).toBeTruthy();
    expect(screen.queryByRole('button', { name: 'Restore' })).toBeNull();
  });

  it('offers Restore for an archived login, not Deactivate or Archive', async () => {
    mockFetch(serve((c) => (path(c) === `/api/v1/identity/users/${shelved.id}/` ? reply(cr114.archived_detail) : undefined)));
    renderSection(superuser, { userId: shelved.id });

    expect(await screen.findByText(shelved.email)).toBeTruthy();
    expect(screen.getByRole('button', { name: 'Restore' })).toBeTruthy();
    expect(screen.queryByRole('button', { name: 'Deactivate' })).toBeNull();
    expect(screen.queryByRole('button', { name: 'Archive' })).toBeNull();
    expect(screen.queryByText('Deleted')).toBeNull();
  });

  it('offers no Restore for an active login', async () => {
    mockFetch(server);
    renderSection(superuser, { userId: target.id });

    expect(await screen.findByRole('button', { name: 'Deactivate' })).toBeTruthy();
    expect(screen.queryByRole('button', { name: 'Restore' })).toBeNull();
  });

  it('when a deleted login holds the e-mail, offers to restore that login and links it to this person', async () => {
    // The list matches part of an address: a longer one comes back too and must not be the one restored.
    const near = { ...cr114.deleted_list.body[0], id: 'aaaaaaaa-0000-4000-8000-000000000000', email: `old.${gone.email}` };
    const { calls } = mockFetch(
      serve((c) => {
        if (c.method === 'POST' && path(c) === '/api/v1/identity/users/') return reply(cr114.create_refused);
        if (path(c) === '/api/v1/identity/users/' && new URL(c.url).searchParams.get('deleted') === 'true') return { body: [near, ...cr114.deleted_list.body] };
        if (path(c) === `/api/v1/identity/users/${gone.id}/restore/`) return reply(cr114.restore);
        return undefined;
      })
    );
    renderSection(superuser, { userId: null });

    fireEvent.change(await screen.findByLabelText('Email'), { target: { value: gone.email.toUpperCase() } });
    fireEvent.change(screen.getByLabelText('Initial password'), { target: { value: 'correct-horse-battery' } });
    fireEvent.click(screen.getByRole('button', { name: 'Create login' }));

    expect(await screen.findByText(/Restore that login instead of making a new one/)).toBeTruthy();
    fireEvent.click(await screen.findByRole('button', { name: 'Restore that login' }));

    await waitFor(() => expect(calls.some((c) => path(c).endsWith('/link-user/'))).toBe(true));
    const lookup = calls.find((c) => new URL(c.url).searchParams.get('deleted') === 'true')!;
    expect(new URL(lookup.url).searchParams.get('email')).toBe(gone.email.toUpperCase());
    expect(calls.filter((c) => c.method === 'POST').map(path)).toEqual([
      '/api/v1/identity/users/',
      `/api/v1/identity/users/${gone.id}/restore/`,
      `/api/v1/people/${PERSON}/link-user/`,
    ]);
    expect(calls.find((c) => path(c).endsWith('/link-user/'))!.body).toMatchObject({ user: gone.id });
    await waitFor(() => expect(screen.queryByRole('button', { name: 'Restore that login' })).toBeNull());
  });

  it('does not offer it for any other refusal', async () => {
    mockFetch((c) => (c.method === 'POST' && path(c) === '/api/v1/identity/users/' ? reply(flow.users_create_weak) : server(c)));
    renderSection(superuser, { userId: null });

    fireEvent.change(await screen.findByLabelText('Initial password'), { target: { value: 'short' } });
    fireEvent.click(screen.getByRole('button', { name: 'Create login' }));
    expect(await screen.findByText(/at least 12 characters/i)).toBeTruthy();
    expect(screen.queryByRole('button', { name: 'Restore that login' })).toBeNull();
  });
});
