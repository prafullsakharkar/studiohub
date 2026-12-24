import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { MemoryRouter, Route, Routes } from 'react-router-dom';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { AuthContext } from '@/core/auth/AuthContext';
import type { AuthContextValue } from '@/core/auth/AuthContext';
import { tokenStorage } from '@/core/auth/tokenStorage';
import { mockFetch } from '@/test/fetchMock';
import type { MockCall, MockReply } from '@/test/fetchMock';
import { loadSample } from '@/test/samples';
import type { User } from '@/types/identity';
import { DirectoryFormPage } from '../DirectoryFormPage';
import { DirectoryListPage } from '../DirectoryListPage';
import { officesFormConfig, officesListConfig } from '../entities/offices';
import { positionsFormConfig } from '../entities/positions';
import { clientsFormConfig } from '../entities/clients';
import { DIRECTORY_NAME_HINT, FROM_DIRECTORY, FROM_LOGIN, peopleFormConfig, peopleListConfig } from '../entities/people';
import { teamsFormConfig, teamsListConfig } from '../entities/teams';
import { vendorsFormConfig } from '../entities/vendors';
import { pickEntity } from '@/test/picker';
import { chooseValue, optionLabels, optionValues, selectedValue } from '@/test/select';
import { clientContactsConfig, vendorContactsConfig } from '../entities/partners';
import { AVAILABILITY_OPTIONS, SENIORITY_OPTIONS } from '../entities/people';
import { TIME_ZONES } from '@/shared/utils/timeZones';

type Captured = { status: number; body: any };
const teams = loadSample<Record<string, Captured>>('masterdata/teams.json');
const teamFlow = loadSample<Record<string, Captured>>('masterdata/_team_memberships_flow.json');
const offices = loadSample<Record<string, Captured>>('masterdata/offices.json');
const departments = loadSample<Record<string, Captured>>('masterdata/_departments_flow.json');
const conflicts = loadSample<Record<string, Captured>>('_misc/conflicts_and_pagination.json');
const auth = loadSample('identity/_auth_flow.json');
const superuser = auth.me_admin.body as unknown as User;
const artist = auth.me_artist.body as unknown as User;

const reply = (c: Captured): MockReply => ({ status: c.status, body: c.body });
const path = (c: MockCall) => new URL(c.url).pathname;
const q = (c: MockCall) => Object.fromEntries(new URL(c.url).searchParams);

function renderAt(initial: string, user: User, routes: React.ReactNode) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false, gcTime: 0 } } });
  render(
    <QueryClientProvider client={client}>
      <AuthContext.Provider value={{ user, refreshUser: vi.fn() } as unknown as AuthContextValue}>
        <MemoryRouter initialEntries={[initial]}>
          <Routes>{routes}</Routes>
        </MemoryRouter>
      </AuthContext.Provider>
    </QueryClientProvider>
  );
}

beforeEach(() => {
  localStorage.clear();
  tokenStorage.setTokens({ access: 'a', refresh: 'r' });
});
afterEach(() => {
  cleanup();
  tokenStorage.clearTokens();
  vi.unstubAllGlobals();
});

const teamRows = teams.list_admin.body.results as Array<{ id: string; name: string; code: string }>;

describe('DirectoryListPage (teams)', () => {
  const listRoute = <Route path="/teams" element={<DirectoryListPage config={teamsListConfig} />} />;

  it('loads the first page server-side with the backend’s ordering parameter', async () => {
    const { calls } = mockFetch(() => reply(teams.list_admin));
    renderAt('/teams', superuser, listRoute);
    expect(await screen.findByRole('link', { name: teamRows[0].name })).toBeTruthy();
    expect(path(calls[0])).toBe('/api/v1/teams/');
    expect(q(calls[0])).toEqual({ page: '1', page_size: '25', ordering: 'name' });
    expect(screen.getByText(`${teams.list_admin.body.count} Registered`)).toBeTruthy();
  });

  it('shows each team’s member count, as the API reports it', async () => {
    mockFetch(() => reply(teamFlow.teams_list));
    renderAt('/teams', superuser, listRoute);
    const row = teamFlow.teams_list.body.results[0];
    const cells = (await screen.findByRole('link', { name: row.name })).closest('tr') as HTMLElement;
    const header = screen.getByRole('columnheader', { name: 'Members' });
    const column = within(header.closest('tr') as HTMLElement).getAllByRole('columnheader').indexOf(header);
    expect(within(cells).getAllByRole('cell')[column].textContent).toBe(String(row.member_count));
  });

  it('searches and sorts on the server', async () => {
    const { calls } = mockFetch(() => reply(teams.list_admin));
    renderAt('/teams', superuser, listRoute);
    await screen.findByRole('link', { name: teamRows[0].name });

    fireEvent.change(screen.getByLabelText('Search teams'), { target: { value: 'comp' } });
    await waitFor(() => expect(calls.some((c) => q(c).search === 'comp')).toBe(true));

    fireEvent.click(screen.getByRole('button', { name: 'Code' }));
    await waitFor(() => expect(calls.some((c) => q(c).ordering === 'code')).toBe(true));
  });

  it('hides create/edit/delete from a user without masterdata.directory.manage', async () => {
    mockFetch(() => reply(teams.list_admin));
    renderAt('/teams', artist, listRoute);
    await screen.findByRole('link', { name: teamRows[0].name });
    expect(screen.queryByRole('link', { name: /new team/i })).toBeNull();
    expect(screen.queryByRole('button', { name: /^Delete/ })).toBeNull();
  });

  it('shows the server’s reason when a delete is blocked by references (409 has_dependants)', async () => {
    mockFetch((c) => (c.method === 'DELETE' ? reply(conflicts.department_delete_referenced) : reply(teams.list_admin)));
    renderAt('/teams', superuser, listRoute);
    await screen.findByRole('link', { name: teamRows[0].name });

    fireEvent.click(screen.getByRole('button', { name: `Delete ${teamRows[0].name}` }));
    const dialog = await screen.findByRole('dialog');
    fireEvent.click(within(dialog).getByRole('button', { name: 'Delete' }));
    expect(await within(dialog).findByText(/Still referenced by/i)).toBeTruthy();
  });

  it('offers office filters with the backend’s parameter names', async () => {
    const { calls } = mockFetch(() => reply(offices.list_admin));
    renderAt('/offices', superuser, <Route path="/offices" element={<DirectoryListPage config={officesListConfig} />} />);
    await screen.findByRole('table', { name: 'Offices' });

    chooseValue(screen.getByLabelText('Filter by status'), 'true');
    await waitFor(() => expect(calls.some((c) => q(c).is_active === 'true')).toBe(true));
  });
});

describe('DirectoryFormPage', () => {
  const createRoute = (
    <>
      <Route path="/teams/new" element={<DirectoryFormPage config={teamsFormConfig} />} />
      <Route path="/teams/:id" element={<div>team page</div>} />
    </>
  );

  it('checks required links before sending anything', async () => {
    const { calls } = mockFetch(() => reply(departments.list_default));
    renderAt('/teams/new', superuser, createRoute);

    fireEvent.change(await screen.findByLabelText(/^Name/), { target: { value: 'Layout' } });
    fireEvent.change(screen.getByLabelText('Code *'), { target: { value: 'LAY' } });
    fireEvent.click(screen.getByRole('button', { name: /create team/i }));
    expect(await screen.findByText('Choose a department.')).toBeTruthy();
    expect(calls.some((c) => c.method === 'POST')).toBe(false);
  });

  it('shows the server’s field errors inline (real create_empty_400)', async () => {
    const dept = departments.list_default.body.results[0] as { id: string; name: string };
    mockFetch((c) => (c.method === 'POST' ? reply(teams.create_empty_400) : reply(departments.list_default)));
    renderAt('/teams/new', superuser, createRoute);

    fireEvent.change(await screen.findByLabelText(/^Name/), { target: { value: 'Layout' } });
    fireEvent.change(screen.getByLabelText('Code *'), { target: { value: 'LAY' } });
    await pickEntity(/^Department/, dept.name);
    fireEvent.click(screen.getByRole('button', { name: /create team/i }));

    expect((await screen.findAllByText('This field is required.')).length).toBeGreaterThanOrEqual(3);
  });

  it('creates with the picked department and navigates to the new record', async () => {
    const dept = departments.list_default.body.results[0] as { id: string; name: string };
    const { calls } = mockFetch((c) => {
      if (c.method === 'POST') return { status: 201, body: { ...teamRows[0], id: 'new-team-id' } };
      return reply(departments.list_default);
    });
    renderAt('/teams/new', superuser, createRoute);

    fireEvent.change(await screen.findByLabelText(/^Name/), { target: { value: 'Layout' } });
    fireEvent.change(screen.getByLabelText('Code *'), { target: { value: 'LAY' } });
    await pickEntity(/^Department/, dept.name);
    fireEvent.click(screen.getByRole('button', { name: /create team/i }));

    expect(await screen.findByText('team page')).toBeTruthy();
    const post = calls.find((c) => c.method === 'POST')!;
    expect(post.body).toMatchObject({ name: 'Layout', code: 'TEAM-LAY', department: dept.id });
    expect(post.body).not.toHaveProperty('description'); // untouched optional blanks are not sent
  });

  it('edit sends only the changed fields, and clears an emptied number with null', async () => {
    const office = offices.detail_admin.body as Record<string, any>;
    const { calls } = mockFetch((c) => (c.method === 'PATCH' ? { body: office } : { body: office }));
    renderAt(
      `/offices/${office.id}/edit`,
      superuser,
      <>
        <Route path="/offices/:id/edit" element={<DirectoryFormPage config={officesFormConfig} />} />
        <Route path="/offices/:id" element={<div>office page</div>} />
      </>
    );
    await waitFor(() => expect((screen.getByLabelText(/^Name/) as HTMLInputElement).value).toBe(office.name));

    fireEvent.change(screen.getByLabelText(/^City/), { target: { value: 'Pune' } });
    fireEvent.change(screen.getByLabelText('Workstations'), { target: { value: '' } });
    fireEvent.click(screen.getByRole('button', { name: /save changes/i }));

    await screen.findByText('office page');
    expect(calls.find((c) => c.method === 'PATCH')!.body).toEqual({ city: 'Pune', workstations_count: null });
  });

  it('the edit page leaves an untouched record at once and asks before dropping a change', async () => {
    const office = offices.detail_admin.body as Record<string, any>;
    mockFetch(() => ({ body: office }));
    renderAt(
      `/offices/${office.id}/edit`,
      superuser,
      <>
        <Route path="/offices/:id/edit" element={<DirectoryFormPage config={officesFormConfig} />} />
        <Route path="/offices" element={<div>offices list</div>} />
      </>
    );
    await waitFor(() => expect((screen.getByLabelText(/^Name/) as HTMLInputElement).value).toBe(office.name));
    fireEvent.change(screen.getByLabelText(/^City/), { target: { value: 'Pune' } });
    fireEvent.click(screen.getByRole('link', { name: 'Cancel' }));
    expect(await screen.findByRole('dialog', { name: 'Discard changes?' })).toBeTruthy();
    expect(screen.queryByText('offices list')).toBeNull();
    fireEvent.click(within(screen.getByRole('dialog', { name: 'Discard changes?' })).getByRole('button', { name: 'Discard changes' }));
    expect(await screen.findByText('offices list')).toBeTruthy();
  });

  it('a prefilled edit form is not dirty: Cancel goes straight back', async () => {
    const office = offices.detail_admin.body as Record<string, any>;
    mockFetch(() => ({ body: office }));
    renderAt(
      `/offices/${office.id}/edit`,
      superuser,
      <>
        <Route path="/offices/:id/edit" element={<DirectoryFormPage config={officesFormConfig} />} />
        <Route path="/offices" element={<div>offices list</div>} />
      </>
    );
    await waitFor(() => expect((screen.getByLabelText(/^Name/) as HTMLInputElement).value).toBe(office.name));
    fireEvent.click(screen.getByRole('link', { name: 'Cancel' }));
    expect(await screen.findByText('offices list')).toBeTruthy();
  });
});

describe('clients, vendors and people', () => {
  it('client create sends the flat payload (only what was filled in)', async () => {
    const { calls } = mockFetch((c) => (c.method === 'POST' ? { status: 201, body: { id: 'c1' } } : { body: {} }));
    renderAt(
      '/clients/new',
      superuser,
      <>
        <Route path="/clients/new" element={<DirectoryFormPage config={clientsFormConfig} />} />
        <Route path="/clients/:id" element={<div>client page</div>} />
      </>
    );
    fireEvent.change(await screen.findByLabelText(/^Name/), { target: { value: 'Acme Pictures' } });
    fireEvent.change(screen.getByLabelText('Code *'), { target: { value: 'ACME' } });
    fireEvent.click(screen.getByRole('button', { name: /create client/i }));
    await screen.findByText('client page');
    expect(calls.find((c) => c.method === 'POST')!.body).toMatchObject({ name: 'Acme Pictures', code: 'CLI-ACME', portal_access: false });
  });

  it('a record form looks like the department form: back to the list, titled card, two-column fields', async () => {
    mockFetch(() => ({ body: {} }));
    renderAt('/clients/new', superuser, <Route path="/clients/new" element={<DirectoryFormPage config={clientsFormConfig} />} />);
    const name = await screen.findByLabelText(/^Name/);
    expect(screen.getByRole('link', { name: /Clients/ }).getAttribute('href')).toBe('/clients');
    expect(screen.getByRole('heading', { level: 1, name: 'New client' })).toBeTruthy();
    expect(name.closest('.grid')?.className).toContain('sm:grid-cols-2');
    const footer = within(name.closest('form') as HTMLFormElement).getAllByRole('button').map((b) => b.textContent);
    expect(footer.slice(-2)).toEqual(['Cancel', 'Create client']);
  });

  it('vendor create does not submit while name and code are missing', async () => {
    const { calls } = mockFetch(() => ({ body: {} }));
    renderAt('/vendors/new', superuser, <Route path="/vendors/new" element={<DirectoryFormPage config={vendorsFormConfig} />} />);
    fireEvent.click(await screen.findByRole('button', { name: /create vendor/i }));
    expect(await screen.findAllByText(/^Enter (name|code)\./)).toHaveLength(2);
    expect(calls.some((c) => c.method === 'POST')).toBe(false);
  });

  it('the financial field only exists for callers holding masterdata.client.view_financial', async () => {
    mockFetch(() => ({ body: {} }));
    const withGrant = { ...artist, permissions: [...(artist.permissions ?? []), 'masterdata.client.view_financial'] } as User;
    renderAt('/clients/new', artist, <Route path="/clients/new" element={<DirectoryFormPage config={clientsFormConfig} />} />);
    await screen.findByLabelText(/^Name/);
    expect(screen.queryByLabelText(/Total billed/)).toBeNull();
    cleanup();
    renderAt('/clients/new', withGrant, <Route path="/clients/new" element={<DirectoryFormPage config={clientsFormConfig} />} />);
    expect(await screen.findByLabelText(/Total billed/)).toBeTruthy();
  });

  it('sensitive person fields are hidden without masterdata.person.view_sensitive', async () => {
    mockFetch(() => ({ body: {} }));
    renderAt('/people/new', artist, <Route path="/people/new" element={<DirectoryFormPage config={peopleFormConfig} />} />);
    await screen.findByLabelText(/^Name/);
    for (const label of ['Email', 'Phone', 'Security clearance', 'Date of birth', 'Nationality']) expect(screen.queryByLabelText(label)).toBeNull();
    cleanup();
    renderAt('/people/new', superuser, <Route path="/people/new" element={<DirectoryFormPage config={peopleFormConfig} />} />);
    for (const label of ['Email', 'Security clearance', 'Nationality']) expect(await screen.findByLabelText(label)).toBeTruthy();
  });

  it('people list: lifecycle action follows the status (active → Deactivate) and posts to the action route', async () => {
    const people = loadSample<Record<string, Captured>>('masterdata/people.json');
    const row = people.list_admin.body.results[0] as { id: string; name: string; full_name: string };
    const { calls } = mockFetch((c) => (c.method === 'POST' ? { body: row } : reply(people.list_admin)));
    renderAt('/people', superuser, <Route path="/people" element={<DirectoryListPage config={peopleListConfig} />} />);
    await screen.findByRole('link', { name: row.full_name });

    fireEvent.click(screen.getByRole('button', { name: `Deactivate ${row.full_name}` }));
    const dialog = await screen.findByRole('dialog');
    fireEvent.click(within(dialog).getByRole('button', { name: 'Deactivate' }));
    await waitFor(() => expect(calls.some((c) => c.method === 'POST')).toBe(true));
    expect(path(calls.find((c) => c.method === 'POST')!)).toBe(`/api/v1/people/${row.id}/deactivate/`);
  });
});

describe('DirectoryFormPage refetch safety', () => {
  it('a background refetch of the record does not wipe what the user has typed (found in the live run)', async () => {
    const office = offices.detail_admin.body as Record<string, any>;
    let gets = 0;
    mockFetch((c) => {
      if (c.method === 'GET') gets += 1;
      return { body: { ...office, updated_at: `2030-01-0${gets}T00:00:00Z` } }; // same record, changed on the server between fetches
    });
    const client = new QueryClient({ defaultOptions: { queries: { retry: false, gcTime: 0 } } });
    render(
      <QueryClientProvider client={client}>
        <AuthContext.Provider value={{ user: superuser, refreshUser: vi.fn() } as unknown as AuthContextValue}>
          <MemoryRouter initialEntries={[`/offices/${office.id}/edit`]}>
            <Routes>
              <Route path="/offices/:id/edit" element={<DirectoryFormPage config={officesFormConfig} />} />
            </Routes>
          </MemoryRouter>
        </AuthContext.Provider>
      </QueryClientProvider>
    );
    await waitFor(() => expect((screen.getByLabelText(/^Name/) as HTMLInputElement).value).toBe(office.name));

    fireEvent.change(screen.getByLabelText(/^City/), { target: { value: 'Typed City' } });
    await client.invalidateQueries();
    await waitFor(() => expect(gets).toBeGreaterThan(1));
    await waitFor(() => expect(client.isFetching()).toBe(0));
    await new Promise((resolve) => setTimeout(resolve, 50)); // let the new data reach the component
    expect((screen.getByLabelText(/^City/) as HTMLInputElement).value).toBe('Typed City');
  });
});

describe('studio codes start with their kind’s prefix (DEPT-, TEAM-, POS-, OFF-, CLI-, VEN-)', () => {
  const office = offices.detail_admin.body as Record<string, any>;
  const forms = [
    ['teams', teamsFormConfig, 'TEAM-', 30],
    ['positions', positionsFormConfig, 'POS-', 30],
    ['offices', officesFormConfig, 'OFF-', 30],
    ['clients', clientsFormConfig, 'CLI-', 20],
    ['vendors', vendorsFormConfig, 'VEN-', 20],
  ] as const;

  it.each(forms)('a new %s record shows its prefix beside the code input, which leaves room for it', async (base, config, prefix, max) => {
    mockFetch(() => ({ body: { count: 0, next: null, previous: null, results: [] } }));
    renderAt(`/${base}/new`, superuser, <Route path={`/${base}/new`} element={<DirectoryFormPage config={config as never} />} />);
    expect((await screen.findByLabelText('Code prefix')).textContent).toBe(prefix);
    expect((screen.getByLabelText('Code *') as HTMLInputElement).maxLength).toBe(max - prefix.length);
    expect(screen.getByText((text) => text.startsWith(`${prefix} is added in front of what you type.`))).toBeTruthy();
  });

  it('a code typed with its prefix gets it once, upper case', async () => {
    const { calls } = mockFetch((c) => (c.method === 'POST' ? { status: 201, body: { id: 'v1' } } : { body: { count: 0, next: null, previous: null, results: [] } }));
    renderAt(
      '/vendors/new',
      superuser,
      <>
        <Route path="/vendors/new" element={<DirectoryFormPage config={vendorsFormConfig} />} />
        <Route path="/vendors/:id" element={<div>vendor page</div>} />
      </>
    );
    fireEvent.change(await screen.findByLabelText(/^Name/), { target: { value: 'Pixel Farm' } });
    fireEvent.change(screen.getByLabelText('Code *'), { target: { value: 'ven-pix' } });
    fireEvent.click(screen.getByRole('button', { name: /create vendor/i }));
    await screen.findByText('vendor page');
    expect(calls.find((c) => c.method === 'POST')!.body).toMatchObject({ code: 'VEN-PIX' });
  });

  it('an edit shows the saved code as it is and sends a changed one without a prefix', async () => {
    const { calls } = mockFetch(() => ({ body: office }));
    renderAt(
      `/offices/${office.id}/edit`,
      superuser,
      <>
        <Route path="/offices/:id/edit" element={<DirectoryFormPage config={officesFormConfig} />} />
        <Route path="/offices/:id" element={<div>office page</div>} />
      </>
    );
    await waitFor(() => expect((screen.getByLabelText('Code *') as HTMLInputElement).value).toBe(office.code));
    expect(screen.queryByLabelText('Code prefix')).toBeNull();
    fireEvent.change(screen.getByLabelText('Code *'), { target: { value: 'LDN2' } });
    fireEvent.click(screen.getByRole('button', { name: /save changes/i }));
    await screen.findByText('office page');
    expect(calls.find((c) => c.method === 'PATCH')!.body).toEqual({ code: 'LDN2' });
  });
});

describe('client and vendor status (Active or Inactive) and phone (digits only, at most 10)', () => {
  const clients = loadSample<Record<string, Captured>>('masterdata/clients.json');
  const vendors = loadSample<Record<string, Captured>>('masterdata/vendors.json');
  const newClient = () => {
    const sent = mockFetch((c) => (c.method === 'POST' ? { status: 201, body: { id: 'c1' } } : { body: {} }));
    renderAt(
      '/clients/new',
      superuser,
      <>
        <Route path="/clients/new" element={<DirectoryFormPage config={clientsFormConfig} />} />
        <Route path="/clients/:id" element={<div>client page</div>} />
      </>
    );
    return sent;
  };
  const editRecord = (kind: 'clients' | 'vendors', record: Record<string, any>) => {
    const sent = mockFetch((c) => ({ body: c.method === 'PATCH' ? record : record }));
    renderAt(
      `/${kind}/${record.id}/edit`,
      superuser,
      <>
        <Route path={`/${kind}/:id/edit`} element={<DirectoryFormPage config={kind === 'clients' ? clientsFormConfig : vendorsFormConfig} />} />
        <Route path={`/${kind}/:id`} element={<div>record page</div>} />
      </>
    );
    return sent;
  };

  it('a new client starts Active, chosen from Active and Inactive, and sends it', async () => {
    const { calls } = newClient();
    fireEvent.change(await screen.findByLabelText(/^Name/), { target: { value: 'Acme Pictures' } });
    fireEvent.change(screen.getByLabelText('Code *'), { target: { value: 'ACME' } });
    const status = screen.getByLabelText('Status *');
    expect(selectedValue(status)).toBe('Active');
    expect(optionValues(status).filter(Boolean)).toEqual(['Active', 'Inactive']);
    chooseValue(status, 'Inactive');
    fireEvent.click(screen.getByRole('button', { name: /create client/i }));
    await screen.findByText('client page');
    expect(calls.find((c) => c.method === 'POST')!.body).toMatchObject({ status: 'Inactive' });
  });

  it('the phone box keeps digits only, at most 10, and a pasted number its last 10', async () => {
    const { calls } = newClient();
    fireEvent.change(await screen.findByLabelText(/^Name/), { target: { value: 'Acme Pictures' } });
    fireEvent.change(screen.getByLabelText('Code *'), { target: { value: 'ACME' } });
    const phone = screen.getByLabelText('Phone') as HTMLInputElement;
    expect(phone.inputMode).toBe('numeric');
    expect(phone.maxLength).toBe(10);
    fireEvent.change(phone, { target: { value: '98a76-5' } });
    expect(phone.value).toBe('98765');
    fireEvent.change(phone, { target: { value: '987654321012' } });
    expect(phone.value).toBe('9876543210');
    phone.setSelectionRange(0, phone.value.length);
    fireEvent.paste(phone, { clipboardData: { getData: () => '+91 91234 56789' } });
    expect(phone.value).toBe('9123456789');
    fireEvent.click(screen.getByRole('button', { name: /create client/i }));
    await screen.findByText('client page');
    expect(calls.find((c) => c.method === 'POST')!.body).toMatchObject({ phone: '9123456789', status: 'Active' });
  });

  it('a saved phone that is not 10 digits or fewer is refused on save, with nothing sent', async () => {
    const { calls } = editRecord('clients', { ...(clients.detail_admin.body as Record<string, any>), phone: '+44 20 7946 0000' });
    await waitFor(() => expect((screen.getByLabelText('Phone') as HTMLInputElement).value).toBe('+44 20 7946 0000'));
    fireEvent.change(screen.getByLabelText(/^Main contact/), { target: { value: 'Someone else' } });
    fireEvent.click(screen.getByRole('button', { name: /save changes/i }));
    expect(await screen.findByText('Phone must be digits only, at most 10.')).toBeTruthy();
    expect(calls.some((c) => c.method === 'PATCH')).toBe(false);
  });

  it('a vendor saved as "Approved Partner" keeps it until another status is chosen', async () => {
    const vendor = vendors.detail_admin.body as Record<string, any>;
    expect(vendor.status).toBe('Approved Partner'); // the API's default for a vendor
    const { calls } = editRecord('vendors', vendor);
    const status = await screen.findByLabelText('Status *');
    await waitFor(() => expect(selectedValue(status)).toBe('Approved Partner'));
    expect(optionValues(status).filter(Boolean)).toEqual(['Active', 'Inactive', 'Approved Partner']);
    expect(optionLabels(status)).toContain('Approved Partner (current)');
    fireEvent.change(screen.getByLabelText(/^Location/), { target: { value: 'Pune' } });
    fireEvent.click(screen.getByRole('button', { name: /save changes/i }));
    await screen.findByText('record page');
    expect(calls.find((c) => c.method === 'PATCH')!.body).toEqual({ location: 'Pune' });
  });

  it('a vendor set to Inactive sends it, and the old value can still be chosen back', async () => {
    const vendor = vendors.detail_admin.body as Record<string, any>;
    const { calls } = editRecord('vendors', vendor);
    const status = await screen.findByLabelText('Status *');
    await waitFor(() => expect(selectedValue(status)).toBe('Approved Partner'));
    chooseValue(status, 'Inactive');
    expect(optionValues(status)).toContain('Approved Partner');
    fireEvent.click(screen.getByRole('button', { name: /save changes/i }));
    await screen.findByText('record page');
    expect(calls.find((c) => c.method === 'PATCH')!.body).toEqual({ status: 'Inactive' });
  });

  it('the contacts of clients and vendors take the same phone rule', () => {
    for (const config of [clientContactsConfig, vendorContactsConfig]) expect(config.fields.find((f) => f.name === 'phone')).toMatchObject({ kind: 'tel', digits: 10 });
  });
});

describe('a person’s seniority, availability and time zone are chosen from lists', () => {
  const people = loadSample<Record<string, Captured>>('masterdata/people.json');
  const person = people.detail_admin.body as Record<string, any>;

  const newPerson = () => {
    const sent = mockFetch((c) => ({ body: c.method === 'POST' ? person : {} }));
    renderAt(
      '/people/new',
      superuser,
      <>
        <Route path="/people/new" element={<DirectoryFormPage config={peopleFormConfig} />} />
        <Route path="/people/:id" element={<div>person page</div>} />
      </>
    );
    return sent;
  };
  const editPerson = (record: Record<string, any>) => {
    const sent = mockFetch(() => ({ body: record }));
    renderAt(
      `/people/${record.id}/edit`,
      superuser,
      <>
        <Route path="/people/:id/edit" element={<DirectoryFormPage config={peopleFormConfig} />} />
        <Route path="/people/:id" element={<div>person page</div>} />
      </>
    );
    return sent;
  };

  it('a new person offers the lists, starts with nothing chosen and sends what is chosen', async () => {
    const { calls } = newPerson();
    fireEvent.change(await screen.findByLabelText(/^Name/), { target: { value: 'Asha Rao' } });
    const seniority = screen.getByLabelText('Seniority');
    const availability = screen.getByLabelText('Availability');
    const timezone = screen.getByLabelText('Timezone');
    for (const field of [seniority, availability, timezone]) expect(selectedValue(field)).toBe('');
    expect(optionValues(seniority).filter(Boolean)).toEqual(['Trainee', 'Junior', 'Mid-level', 'Senior', 'Lead', 'Principal']);
    expect(optionValues(availability).filter(Boolean)).toEqual(['Available', 'Partially available', 'Busy', 'On leave', 'Unavailable']);
    expect(optionValues(timezone).filter(Boolean)).toEqual([...TIME_ZONES]);
    chooseValue(seniority, 'Senior');
    chooseValue(availability, 'On leave');
    chooseValue(timezone, 'Asia/Kolkata');
    fireEvent.click(screen.getByRole('button', { name: /create person/i }));
    await screen.findByText('person page');
    expect(calls.find((c) => c.method === 'POST')!.body).toMatchObject({ name: 'Asha Rao', seniority: 'Senior', availability_status: 'On leave', timezone: 'Asia/Kolkata' });
  });

  it('a person saved with values the lists do not hold keeps them until others are chosen', async () => {
    // The API keeps any text for seniority and availability, and older time zone names (Asia/Calcutta).
    const saved = { ...person, seniority: 'lead', availability_status: 'Remote', timezone: 'Asia/Calcutta' };
    const { calls } = editPerson(saved);
    const seniority = await screen.findByLabelText('Seniority');
    await waitFor(() => expect(selectedValue(seniority)).toBe('lead'));
    expect(optionLabels(seniority)).toContain('lead (current)');
    expect(selectedValue(screen.getByLabelText('Availability'))).toBe('Remote');
    expect(optionLabels(screen.getByLabelText('Timezone'))).toContain('Asia/Calcutta (current)');
    chooseValue(screen.getByLabelText('Timezone'), 'Asia/Kolkata');
    fireEvent.click(screen.getByRole('button', { name: /save changes/i }));
    await screen.findByText('person page');
    expect(calls.find((c) => c.method === 'PATCH')!.body).toEqual({ timezone: 'Asia/Kolkata' });
  });

  it('a chosen value can be cleared again, and the empty value is sent', async () => {
    const { calls } = editPerson({ ...person, seniority: 'Senior' });
    const seniority = await screen.findByLabelText('Seniority');
    await waitFor(() => expect(selectedValue(seniority)).toBe('Senior'));
    chooseValue(seniority, '');
    fireEvent.click(screen.getByRole('button', { name: /save changes/i }));
    await screen.findByText('person page');
    expect(calls.find((c) => c.method === 'PATCH')!.body).toEqual({ seniority: '' });
  });

  it('the option lists are the ones the form shows', () => {
    expect(SENIORITY_OPTIONS.every((o) => o.value === o.label && o.value.length <= 32)).toBe(true);
    expect(AVAILABILITY_OPTIONS.every((o) => o.value === o.label && o.value.length <= 32)).toBe(true);
  });
});

describe('TIME_ZONES', () => {
  it('starts with UTC, uses current names, holds each zone once and fits the API’s 50 characters', () => {
    expect(TIME_ZONES[0]).toBe('UTC');
    expect(TIME_ZONES.length).toBe(419);
    expect(new Set(TIME_ZONES).size).toBe(TIME_ZONES.length);
    for (const name of ['Asia/Kolkata', 'Europe/Kyiv', 'Europe/Amsterdam', 'Asia/Dubai', 'America/Los_Angeles']) expect(TIME_ZONES).toContain(name);
    for (const old of ['Asia/Calcutta', 'Europe/Kiev', 'Asia/Saigon']) expect(TIME_ZONES).not.toContain(old);
    expect(TIME_ZONES.every((z) => z.length <= 50)).toBe(true);
    expect([...TIME_ZONES.slice(1)].sort()).toEqual(TIME_ZONES.slice(1));
  });
});

describe('a person’s employee code (CR-105)', () => {
  const flow = loadSample<Record<string, Captured>>('masterdata/_person_employee_code_cr105_flow.json');

  const newPerson = (answer: (c: MockCall) => MockReply) => {
    const sent = mockFetch((c) => (c.method === 'POST' ? answer(c) : { body: {} }));
    renderAt(
      '/people/new',
      superuser,
      <>
        <Route path="/people/new" element={<DirectoryFormPage config={peopleFormConfig} />} />
        <Route path="/people/:id" element={<div>person page</div>} />
      </>
    );
    return sent;
  };

  it('the form sends it with the name', async () => {
    const { calls } = newPerson(() => reply(flow.create));
    fireEvent.change(await screen.findByLabelText(/^Name/), { target: { value: 'Asha Rao' } });
    fireEvent.change(screen.getByLabelText('Employee code'), { target: { value: 'MA0123' } });
    fireEvent.click(screen.getByRole('button', { name: /create person/i }));
    await screen.findByText('person page');
    expect(calls.find((c) => c.method === 'POST')!.body).toMatchObject({ name: 'Asha Rao', employee_code: 'MA0123' });
  });

  it('a code already in use is shown on the field, and the form stays open', async () => {
    newPerson(() => reply(flow.create_duplicate_400));
    fireEvent.change(await screen.findByLabelText(/^Name/), { target: { value: 'Dup' } });
    fireEvent.change(screen.getByLabelText('Employee code'), { target: { value: 'ma0123' } });
    fireEvent.click(screen.getByRole('button', { name: /create person/i }));
    expect(await screen.findByText(flow.create_duplicate_400.body.employee_code[0])).toBeTruthy();
    expect(screen.queryByText('person page')).toBeNull();
  });

  it('the list shows it in its own column and sorts by it', async () => {
    const { calls } = mockFetch(() => reply(flow.list_ordering));
    renderAt('/people', superuser, <Route path="/people" element={<DirectoryListPage config={peopleListConfig} />} />);
    const row = (await screen.findByRole('link', { name: 'Ben Ito' })).closest('tr') as HTMLElement;
    expect(within(row).getByText('MA0007')).toBeTruthy();
    expect(screen.getByPlaceholderText('Search name, employee code or email…')).toBeTruthy();
    fireEvent.click(within(screen.getByRole('columnheader', { name: /Employee code/ })).getByRole('button'));
    await waitFor(() => expect(calls.some((c) => q(c).ordering === 'employee_code')).toBe(true));
  });
});

describe('a person with a login: its first and last name, and e-mail, are the login’s (CR-108, CR-109)', () => {
  const people = loadSample<Record<string, Captured>>('masterdata/people.json');
  const names = loadSample<Record<string, Captured>>('identity/_login_names_cr108_flow.json');
  const emailFlow = loadSample<Record<string, Captured>>('identity/_login_email_flow.json');
  const local = names.person_detail.body as Record<string, any>;
  const login = names.user_detail.body as Record<string, any>;
  const directoryPerson = names.directory_person_detail.body as Record<string, any>;
  const withoutLogin = people.detail_admin.body as Record<string, any>;

  /** The person, and its login as the server answers it (`loginReply`), and what a write answers (`writes`). */
  const serve = (person: Record<string, any>, loginReply: Captured, writes: Partial<Record<'user' | 'person', Captured>> = {}) =>
    mockFetch((c) => {
      const p = new URL(c.url).pathname;
      if (p === `/api/v1/identity/users/${person.user}/`) return c.method === 'PATCH' ? reply(writes.user ?? names.names_patch) : reply(loginReply);
      if (p === `/api/v1/people/${person.id}/`) return c.method === 'PATCH' ? reply(writes.person ?? { status: 200, body: person }) : { body: person };
      return { status: 404, body: {} };
    });
  const reply = (c: Captured) => ({ status: c.status, body: c.body });
  const open = (person: Record<string, any>, as: User = superuser) =>
    renderAt(
      `/people/${person.id}/edit`,
      as,
      <>
        <Route path="/people/:id/edit" element={<DirectoryFormPage config={peopleFormConfig} />} />
        <Route path="/people/:id" element={<div>person page</div>} />
      </>
    );
  const sent = (calls: Array<{ method: string; url: string; body?: unknown }>, method: string, prefix: string) =>
    calls.filter((c) => c.method === method && new URL(c.url).pathname.startsWith(prefix));

  it('offers First name and Last name in place of Name, from the login, and saves them to it', async () => {
    const { calls } = serve(local, names.user_detail);
    open(local);
    const first = (await screen.findByLabelText('First name')) as HTMLInputElement;
    await waitFor(() => expect(first.value).toBe(login.first_name));
    expect((screen.getByLabelText('Last name') as HTMLInputElement).value).toBe(login.last_name);
    expect(screen.queryByLabelText(/^Name/)).toBeNull();
    expect((screen.getByLabelText('Email') as HTMLInputElement).disabled).toBe(false);
    expect(screen.getByText('Their login’s: also the address they sign in with from now on.')).toBeTruthy();
    expect(screen.queryByRole('checkbox')).toBeNull(); // only a directory login goes back to the directory's name

    fireEvent.change(first, { target: { value: 'Sara' } });
    fireEvent.change(screen.getByLabelText('Last name'), { target: { value: 'Jenkins-Rao' } });
    fireEvent.change(screen.getByLabelText('Employee code'), { target: { value: 'MA0123' } });
    fireEvent.click(screen.getByRole('button', { name: /save changes/i }));
    await screen.findByText('person page');
    expect(sent(calls, 'PATCH', '/api/v1/identity/users/').map((c) => c.body)).toEqual([{ first_name: 'Sara', last_name: 'Jenkins-Rao' }]);
    expect(sent(calls, 'PATCH', '/api/v1/people/').map((c) => c.body)).toEqual([{ employee_code: 'MA0123' }]);
  });

  it('sends the e-mail to the login, not the person', async () => {
    const { calls } = serve(local, names.user_detail, { user: emailFlow.user_email });
    open(local);
    const email = (await screen.findByLabelText('Email')) as HTMLInputElement;
    await waitFor(() => expect(email.value).toBe(local.email));
    fireEvent.change(email, { target: { value: 'new.name@example.test' } });
    fireEvent.click(screen.getByRole('button', { name: /save changes/i }));
    await screen.findByText('person page');
    expect(sent(calls, 'PATCH', '/api/v1/identity/users/').map((c) => c.body)).toEqual([{ email: 'new.name@example.test' }]);
    expect(sent(calls, 'PATCH', '/api/v1/people/')).toHaveLength(0);
  });

  it('shows the server’s refusal of both names empty under First name, and stays', async () => {
    serve(local, names.user_detail, { user: names.names_empty_400 });
    open(local);
    const first = (await screen.findByLabelText('First name')) as HTMLInputElement;
    await waitFor(() => expect(first.value).toBe(login.first_name));
    fireEvent.change(first, { target: { value: '' } });
    fireEvent.change(screen.getByLabelText('Last name'), { target: { value: '' } });
    fireEvent.click(screen.getByRole('button', { name: /save changes/i }));
    expect(await screen.findByText(names.names_empty_400.body.first_name[0])).toBeTruthy();
    expect(screen.queryByText('person page')).toBeNull();
  });

  const noUpdate = { ...superuser, is_superuser: false, permissions: (superuser.permissions ?? []).filter((c) => c !== 'identity.user.update') } as User;
  const dirNames = loadSample<Record<string, Captured>>('identity/_directory_names_cr109_flow.json');

  it('a directory login without identity.user.update: Name and Email read-only, from the directory, nothing sent for them', async () => {
    const { calls } = serve(directoryPerson, names.directory_user_detail);
    open(directoryPerson, noUpdate);
    const name = (await screen.findByLabelText(/^Name/)) as HTMLInputElement;
    await waitFor(() => expect(name.value).toBe(directoryPerson.name));
    expect(name.disabled).toBe(true);
    expect(screen.queryByLabelText('Email')).toBeNull(); // a sensitive field: this caller does not see it
    expect(screen.queryByLabelText('First name')).toBeNull();
    expect(screen.queryByRole('checkbox')).toBeNull();
    expect(screen.getByText(FROM_DIRECTORY.name)).toBeTruthy();

    fireEvent.change(name, { target: { value: 'Someone Else' } }); // behind the disabled input: still not sent
    fireEvent.change(screen.getByLabelText('Employee code'), { target: { value: 'MA0124' } });
    fireEvent.click(screen.getByRole('button', { name: /save changes/i }));
    await screen.findByText('person page');
    expect(sent(calls, 'PATCH', '/api/v1/identity/users/')).toHaveLength(0);
    expect(sent(calls, 'PATCH', '/api/v1/people/').map((c) => c.body)).toEqual([{ employee_code: 'MA0124' }]);
  });

  it('a directory login (CR-109): First and Last name saved to the login and kept; Email stays the directory’s', async () => {
    const person = dirNames.person_detail.body as Record<string, any>;
    const { calls } = serve(person, dirNames.user_detail, { user: dirNames.names_patch });
    open(person);
    const first = (await screen.findByLabelText('First name')) as HTMLInputElement;
    await waitFor(() => expect(first.value).toBe(dirNames.user_detail.body.first_name));
    expect(screen.queryByLabelText(/^Name/)).toBeNull();
    expect(screen.getByText(DIRECTORY_NAME_HINT.copied)).toBeTruthy();
    expect(screen.queryByRole('checkbox')).toBeNull(); // nothing to go back from yet
    const email = screen.getByLabelText('Email') as HTMLInputElement;
    expect(email.disabled).toBe(true);
    expect(screen.getByText(FROM_DIRECTORY.email)).toBeTruthy();

    fireEvent.change(first, { target: { value: 'Jon' } });
    fireEvent.change(email, { target: { value: 'elsewhere@example.test' } }); // behind the disabled input: not sent
    fireEvent.click(screen.getByRole('button', { name: /save changes/i }));
    await screen.findByText('person page');
    expect(sent(calls, 'PATCH', '/api/v1/identity/users/').map((c) => c.body)).toEqual([{ first_name: 'Jon' }]);
    expect(sent(calls, 'PATCH', '/api/v1/people/')).toHaveLength(0);
  });

  it('a name set here says so, and the box sends only “use the directory’s name again”', async () => {
    const person = dirNames.person_after_sign_in.body as Record<string, any>;
    const { calls } = serve(person, dirNames.user_after_sign_in, { user: dirNames.back });
    open(person);
    const first = (await screen.findByLabelText('First name')) as HTMLInputElement;
    await waitFor(() => expect(first.value).toBe(dirNames.user_after_sign_in.body.first_name));
    expect(screen.getByText(DIRECTORY_NAME_HINT.kept)).toBeTruthy();

    fireEvent.change(first, { target: { value: 'Typed' } }); // not saved: the box wins
    fireEvent.click(screen.getByRole('checkbox', { name: /directory’s name again/ }));
    fireEvent.click(screen.getByRole('button', { name: /save changes/i }));
    await screen.findByText('person page');
    expect(sent(calls, 'PATCH', '/api/v1/identity/users/').map((c) => c.body)).toEqual([{ name_from_directory: true }]);
  });

  it('without identity.user.update, or when the login cannot be read: read-only, and where to change them', async () => {
    serve(local, names.user_detail);
    open(local, noUpdate);
    expect(((await screen.findByLabelText(/^Name/)) as HTMLInputElement).disabled).toBe(true);
    expect(screen.getByText(FROM_LOGIN.name)).toBeTruthy();
    expect(screen.queryByLabelText('First name')).toBeNull();
    cleanup();

    serve(local, { status: 404, body: { detail: 'No User matches the given query.' } });
    open(local);
    expect(((await screen.findByLabelText(/^Name/)) as HTMLInputElement).disabled).toBe(true);
    expect(screen.queryByLabelText('First name')).toBeNull();
    expect(screen.getByText(FROM_LOGIN.name)).toBeTruthy();
    expect((screen.getByLabelText('Email') as HTMLInputElement).disabled).toBe(true);
    expect(screen.getByText(FROM_LOGIN.email)).toBeTruthy();
  });

  it('a person without a login keeps one Name, and its e-mail stays the person’s', async () => {
    expect(withoutLogin.user).toBeNull();
    const { calls } = serve(withoutLogin, names.user_detail);
    open(withoutLogin);
    const email = (await screen.findByLabelText('Email')) as HTMLInputElement;
    await waitFor(() => expect(email.value).toBe(withoutLogin.email ?? ''));
    expect((screen.getByLabelText(/^Name/) as HTMLInputElement).disabled).toBe(false);
    expect(screen.queryByLabelText('First name')).toBeNull();
    fireEvent.change(email, { target: { value: 'asha.rao@studio.test' } });
    fireEvent.click(screen.getByRole('button', { name: /save changes/i }));
    await screen.findByText('person page');
    expect(sent(calls, 'PATCH', '/api/v1/people/').map((c) => c.body)).toEqual([{ email: 'asha.rao@studio.test' }]);
    expect(sent(calls, 'GET', '/api/v1/identity/users/')).toHaveLength(0);
  });

  it('the captures say what the form relies on', () => {
    expect(names.person_after.body.name).toBe(`${names.names_patch.body.first_name} ${names.names_patch.body.last_name}`);
    expect(dirNames.user_detail.body.name_set_here).toBe(false);
    expect(dirNames.user_after_sign_in.body.name_set_here).toBe(true);
    expect(dirNames.person_after_sign_in.body.name).toBe('Jon Doe-Rao'); // a sign-in left the name set here
    expect(dirNames.back.body.name_set_here).toBe(false);
    expect(dirNames.person_after_back.body.name).toBe('Johnny Doe'); // the next one copied the directory's
    expect(names.directory_user_detail.body.auth_source).toBe('ldap');
    expect(emailFlow.person_email_refused.body.email).toEqual(['Owned by the linked user account; change it there.']);
  });
});
