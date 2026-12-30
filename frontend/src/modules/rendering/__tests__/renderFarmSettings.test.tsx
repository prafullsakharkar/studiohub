import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import type React from 'react';
import { MemoryRouter } from 'react-router-dom';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { AuthContext } from '@/core/auth/AuthContext';
import type { AuthContextValue } from '@/core/auth/AuthContext';
import { tokenStorage } from '@/core/auth/tokenStorage';
import { SystemNav } from '@/modules/settings';
import { mockFetch } from '@/test/fetchMock';
import type { MockCall, MockReply } from '@/test/fetchMock';
import { loadSample } from '@/test/samples';
import type { User } from '@/types/identity';
import { RenderFarmSettingsPage, projectCodes } from '../pages/RenderFarmSettingsPage';

// CR-111: every reply below was captured from the backend (docs/sync/tools/test_capture_render_farm.py).
type Captured = { status: number; body: any };
const flow = loadSample<Record<string, Captured>>('rendering/_render_farm_settings_flow.json');
const auth = loadSample('identity/_auth_flow.json');
const artist = auth.me_artist.body as unknown as User;
const withCodes = (...codes: string[]) => ({ ...artist, permissions: [...artist.permissions, ...codes] }) as User;
const admin = withCodes('render.farm.manage');

const reply = (c: Captured): MockReply => ({ status: c.status, body: c.body });
const path = (c: MockCall) => new URL(c.url).pathname;
const writes = (calls: MockCall[]) => calls.filter((c) => c.method !== 'GET');
const SETTINGS = '/api/v1/rendering/settings/';

function renderWith(user: User, ui: React.ReactNode) {
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false, gcTime: 0 } } })}>
      <AuthContext.Provider value={{ user, refreshUser: vi.fn() } as unknown as AuthContextValue}>
        <MemoryRouter>{ui}</MemoryRouter>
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

const change = (label: RegExp | string, value: string) => fireEvent.change(screen.getByLabelText(label), { target: { value } });
const status = () => screen.getByRole('region', { name: 'Farm sync' });

describe('render farm settings page', () => {
  it('shows a new setup: off, never tested or synced, no password', async () => {
    mockFetch(() => reply(flow.settings_initial));
    renderWith(admin, <RenderFarmSettingsPage />);
    expect(((await screen.findByLabelText('Web server address')) as HTMLInputElement).value).toBe('');
    expect(screen.getByText('No password is saved.')).toBeTruthy();
    expect(screen.queryByLabelText('Remove the saved password')).toBeNull();
    expect(within(status()).getByText('Off')).toBeTruthy();
    expect(within(status()).getByText('never (or the connection changed since)')).toBeTruthy();
    expect(within(status()).getByText('never')).toBeTruthy();
  });

  it('saves the connection with the typed password and the projects as a list; an untouched password is left out', async () => {
    const { calls } = mockFetch((call) => (call.method === 'PATCH' ? reply(flow.settings_save) : reply(flow.settings_initial)));
    renderWith(admin, <RenderFarmSettingsPage />);
    await screen.findByLabelText('Web server address');
    change('Web server address', 'http://192.168.1.33:9890/');
    change('Muster username', 'studiohub');
    change('Muster password', 's3cret!');
    change('Timeout (seconds)', '15');
    change('Farm project codes', 'gro,  GRO ');
    fireEvent.click(screen.getByRole('button', { name: 'Save settings' }));
    await screen.findByText(/A password is saved/);
    const [first] = writes(calls);
    expect(path(first)).toBe(SETTINGS);
    expect(first.body).toEqual({ base_url: 'http://192.168.1.33:9890/', ca_certificate: '', username: 'studiohub', password: 's3cret!', timeout_seconds: 15, projects: ['gro', 'GRO'] });
    // The server's answer: one upper-cased project, the address without its slash.
    await waitFor(() => expect((screen.getByLabelText('Farm project codes') as HTMLInputElement).value).toBe('GRO'));
    expect((screen.getByLabelText('Muster password') as HTMLInputElement).value).toBe('');

    fireEvent.click(screen.getByRole('button', { name: 'Save settings' }));
    await waitFor(() => expect(writes(calls)).toHaveLength(2));
    expect(writes(calls)[1].body).not.toHaveProperty('password');
  });

  it('"Remove the saved password" sends an empty password', async () => {
    const { calls } = mockFetch((call) => (call.method === 'PATCH' ? reply(flow.settings_password_cleared) : reply(flow.settings_save)));
    renderWith(admin, <RenderFarmSettingsPage />);
    fireEvent.click(await screen.findByLabelText('Remove the saved password'));
    fireEvent.click(screen.getByRole('button', { name: 'Save settings' }));
    await waitFor(() => expect(writes(calls)).toHaveLength(1));
    expect(writes(calls)[0].body).toMatchObject({ password: '' });
    expect(await screen.findByText('No password is saved.')).toBeTruthy();
  });

  it.each([
    ['settings_http_name_400', 'base_url'],
    ['settings_bad_project_400', 'projects'],
  ])('puts the refusal %s on its field', async (name, field) => {
    mockFetch((call) => (call.method === 'PATCH' ? reply(flow[name]) : reply(flow.settings_initial)));
    renderWith(admin, <RenderFarmSettingsPage />);
    await screen.findByLabelText('Web server address');
    fireEvent.click(screen.getByRole('button', { name: 'Save settings' }));
    expect(await screen.findByText(flow[name].body[field][0])).toBeTruthy();
  });

  it('says why a connection change is refused while the sync is on', async () => {
    mockFetch((call) => (call.method === 'PATCH' ? reply(flow.settings_connection_while_on_400) : reply(flow.settings_enable)));
    renderWith(admin, <RenderFarmSettingsPage />);
    await screen.findByLabelText('Web server address');
    change('Web server address', 'http://192.168.1.34:9890');
    fireEvent.click(screen.getByRole('button', { name: 'Save settings' }));
    expect(await screen.findByText(/turn it off, save, test, then turn it on/)).toBeTruthy();
  });

  it('shows a failed test with its sentence, then a passing one, and reads the settings again', async () => {
    let answer = flow.test_refused;
    const { calls } = mockFetch((call) => (call.method === 'POST' ? reply(answer) : reply(flow.settings_save)));
    renderWith(admin, <RenderFarmSettingsPage />);
    fireEvent.click(await screen.findByRole('button', { name: 'Test connection' }));
    expect(await screen.findByText('Muster refused the username or password.')).toBeTruthy();
    answer = flow.test_passed;
    fireEvent.click(screen.getByRole('button', { name: 'Test connection' }));
    expect(await screen.findByText('Signed in and read the queue.')).toBeTruthy();
    expect(path(writes(calls)[0])).toBe(`${SETTINGS}test/`);
    await waitFor(() => expect(calls.filter((c) => c.method === 'GET').length).toBeGreaterThanOrEqual(3));
  });

  it('turns the sync on with enabled alone; a refusal says why', async () => {
    let answer = flow.settings_enable_untested_400;
    const { calls } = mockFetch((call) => (call.method === 'PATCH' ? reply(answer) : reply(flow.settings_save)));
    renderWith(admin, <RenderFarmSettingsPage />);
    fireEvent.click(await screen.findByRole('button', { name: 'Turn the farm sync on' }));
    expect(await screen.findByText(flow.settings_enable_untested_400.body.enabled[0])).toBeTruthy();
    expect(writes(calls)[0].body).toEqual({ enabled: true });

    answer = flow.settings_enable;
    fireEvent.click(screen.getByRole('button', { name: 'Turn the farm sync on' }));
    expect(await screen.findByRole('button', { name: 'Turn the farm sync off' })).toBeTruthy();
    expect(within(status()).getByText('On')).toBeTruthy();
  });

  it('shows when the last sync ran, and the last sync error', async () => {
    mockFetch(() => reply(flow.settings_after_sync));
    renderWith(admin, <RenderFarmSettingsPage />);
    await screen.findByLabelText('Web server address');
    expect(within(status()).queryByText('never')).toBeNull();
    expect(within(status()).queryByRole('alert')).toBeNull();
    cleanup();
    const failed = { ...flow.settings_after_sync.body, last_sync_error: 'Muster refused the username or password.' };
    mockFetch(() => ({ body: failed }));
    renderWith(admin, <RenderFarmSettingsPage />);
    expect(await screen.findByText('The last sync failed: Muster refused the username or password.')).toBeTruthy();
  });

  it('warns when the server has no encryption key', async () => {
    mockFetch(() => ({ body: { ...flow.settings_initial.body, encryption_key_set: false } }));
    renderWith(admin, <RenderFarmSettingsPage />);
    expect(await screen.findByText(/no RENDER_FARM_ENCRYPTION_KEY/)).toBeTruthy();
  });
});

describe('project codes from the field', () => {
  it('splits on commas and spaces and drops blanks', () => {
    expect(projectCodes(' GRO, abc  XYZ,,')).toEqual(['GRO', 'abc', 'XYZ']);
    expect(projectCodes('   ')).toEqual([]);
  });
});

describe('the system settings tabs', () => {
  it('show Render farm to render.farm.manage only', () => {
    renderWith(admin, <SystemNav />);
    expect(screen.getByRole('link', { name: 'Render farm' }).getAttribute('href')).toBe('/settings/system/render-farm');
    cleanup();
    renderWith(withCodes('settings.view'), <SystemNav />);
    expect(screen.queryByRole('link', { name: 'Render farm' })).toBeNull();
  });
});
