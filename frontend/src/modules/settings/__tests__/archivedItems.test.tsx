import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import type React from 'react';
import { MemoryRouter } from 'react-router-dom';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { AuthContext } from '@/core/auth/AuthContext';
import type { AuthContextValue } from '@/core/auth/AuthContext';
import { tokenStorage } from '@/core/auth/tokenStorage';
import { mockFetch } from '@/test/fetchMock';
import type { MockCall, MockReply } from '@/test/fetchMock';
import { loadSample } from '@/test/samples';
import { chooseValue } from '@/test/select';
import type { User } from '@/types/identity';
import { ArchivedItemsPage } from '../pages/ArchivedItemsPage';
import { SystemNav } from '../SystemNav';

/** CR-68: Settings → Archived items, against responses captured from the backend. */
type Captured = { status: number; body: any };
const flow = loadSample<Record<string, Captured>>('production/_archive_cr68.json');
const auth = loadSample('identity/_auth_flow.json');
const artist = auth.me_artist.body as unknown as User;
const withCodes = (...codes: string[]) => ({ ...artist, permissions: [...artist.permissions, ...codes] }) as User;
const platformAdmin = withCodes('production.purge');

const reply = (c: Captured): MockReply => ({ status: c.status, body: c.body });
const path = (c: MockCall) => new URL(c.url).pathname;
const params = (c: MockCall) => new URL(c.url).searchParams;
const sequence = flow.list_roots.body.results[0];
const emptyPage = { status: 200, body: { count: 0, next: null, previous: null, results: [] } };

function renderWith(user: User, node: React.ReactNode) {
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false, gcTime: 0 } } })}>
      <AuthContext.Provider value={{ user, refreshUser: vi.fn() } as unknown as AuthContextValue}>
        <MemoryRouter>{node}</MemoryRouter>
      </AuthContext.Provider>
    </QueryClientProvider>
  );
}

/** Lists answer the captured page for the filters asked; writes answer `writes(call)`. */
function serve(writes: (call: MockCall) => MockReply, listAfterWrite?: Captured) {
  let written = false;
  return mockFetch((call) => {
    if (path(call).endsWith('/production/archive/') && call.method === 'GET') {
      if (written && listAfterWrite) return reply(listAfterWrite);
      return reply(params(call).get('archived_with') === 'any' ? flow.list_any : flow.list_roots);
    }
    if (path(call).endsWith('/projects/')) return emptyPage;
    if (call.method === 'POST' && !(call.body as { dry_run?: boolean })?.dry_run) written = true;
    return writes(call);
  });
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

describe('Archived items (CR-68)', () => {
  it('lists the records archived on their own, with their project and who archived them', async () => {
    serve(() => ({ status: 500 }));
    renderWith(platformAdmin, <ArchivedItemsPage />);

    const table = await screen.findByRole('table', { name: 'Archived items' });
    const row = within(table).getByText(sequence.code).closest('tr') as HTMLElement;
    expect(within(row).getByText('Sequence')).toBeTruthy();
    expect(within(row).getByText(sequence.project_code)).toBeTruthy();
    expect(within(row).getByText(sequence.deleted_by_name)).toBeTruthy();
    expect(within(table).queryByText('ARC68_SH010')).toBeNull();
  });

  it('shows the rows a parent took along, and what took them, when asked', async () => {
    const calls = serve(() => ({ status: 500 }));
    renderWith(platformAdmin, <ArchivedItemsPage />);
    await screen.findByText(sequence.code);

    fireEvent.click(screen.getByLabelText('Also show rows archived with a parent'));

    const shot = (await screen.findByText('ARC68_SH010')).closest('tr') as HTMLElement;
    expect(within(shot).getByText(`Sequence ${sequence.code}`)).toBeTruthy();
    expect(calls.calls.some((c) => params(c).get('archived_with') === 'any')).toBe(true);
  });

  it('filters by type', async () => {
    const calls = serve(() => ({ status: 500 }));
    renderWith(platformAdmin, <ArchivedItemsPage />);
    await screen.findByText(sequence.code);

    chooseValue(screen.getByLabelText('Type'), 'task');

    await waitFor(() => expect(calls.calls.some((c) => params(c).get('type') === 'task')).toBe(true));
  });

  it('restores a record and says why the backend refused one', async () => {
    const calls = serve(() => reply(flow.restore_child_refused));
    renderWith(platformAdmin, <ArchivedItemsPage />);
    await screen.findByText(sequence.code);

    fireEvent.click(screen.getByRole('button', { name: `Restore ${sequence.code}` }));
    const dialog = await screen.findByRole('dialog');
    fireEvent.click(within(dialog).getByRole('button', { name: 'Restore' }));

    expect(await within(dialog).findByText(flow.restore_child_refused.body.detail[0])).toBeTruthy();
    const restore = calls.calls.find((c) => path(c).endsWith('/production/archive/restore/'));
    expect(restore?.body).toEqual({ type: 'sequence', id: sequence.id });
  });

  it('deletes for good only after showing the dry run and the typed code', async () => {
    const calls = serve((call) => ((call.body as { dry_run?: boolean }).dry_run ? reply(flow.purge_dry_run) : reply(flow.purge)), flow.list_after_purge);
    renderWith(platformAdmin, <ArchivedItemsPage />);
    await screen.findByText(sequence.code);

    fireEvent.click(screen.getByRole('button', { name: `Delete ${sequence.code} permanently` }));
    const dialog = await screen.findByRole('dialog');
    const counts = await within(dialog).findByRole('list', { name: 'What will be deleted' });
    expect(within(counts).getByText('shots')).toBeTruthy();
    expect(within(counts).getByText('published files')).toBeTruthy();
    expect(within(counts).getByText('tasks').nextSibling?.textContent).toBe('2');

    const purges = () => calls.calls.filter((c) => path(c).endsWith('/production/archive/purge/'));
    fireEvent.click(within(dialog).getByRole('button', { name: 'Delete permanently' }));
    expect(await within(dialog).findByText(`Type ${sequence.code} to confirm.`)).toBeTruthy();
    expect(purges().map((c) => c.body)).toEqual([{ type: 'sequence', id: sequence.id, dry_run: true }]);

    fireEvent.change(within(dialog).getByLabelText(/to confirm/), { target: { value: sequence.code } });
    fireEvent.click(within(dialog).getByRole('button', { name: 'Delete permanently' }));

    await screen.findByText('Nothing archived');
    expect(purges().at(-1)?.body).toEqual({ type: 'sequence', id: sequence.id, dry_run: false });
  });

  it('is in the system sections only for whoever holds production.purge', () => {
    renderWith(withCodes('settings.view'), <SystemNav />);
    expect(screen.queryByRole('link', { name: 'Archived items' })).toBeNull();
    cleanup();

    renderWith(platformAdmin, <SystemNav />);
    expect(screen.getByRole('link', { name: 'Archived items' }).getAttribute('href')).toBe('/settings/system/archive');
  });
});
