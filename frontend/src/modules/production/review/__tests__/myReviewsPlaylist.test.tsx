import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import type React from 'react';
import { MemoryRouter, Route, Routes, useLocation } from 'react-router-dom';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import type { Version } from '@/api/production/review';
import { AuthContext } from '@/core/auth/AuthContext';
import type { AuthContextValue } from '@/core/auth/AuthContext';
import { tokenStorage } from '@/core/auth/tokenStorage';
import { useProductionStore } from '@/core/production/useProductionStore';
import { mockFetch } from '@/test/fetchMock';
import type { MockCall, MockReply } from '@/test/fetchMock';
import { pickEntity } from '@/test/picker';
import { loadSample } from '@/test/samples';
import type { User } from '@/types/identity';
import { entryMessage, outcomeSentence } from '../AddToPlaylist';
import { MyReviewsPage } from '../MyReviewsPage';
import { dailiesLink, queueTitle, tickedFromSearch } from '../reviewQueues';

/**
 * My Reviews' ticked rows: Play ticked and Add to playlist, served from
 * docs/sync/samples/production/_my_reviews_playlist_flow.json (docs/sync/tools/test_capture_my_reviews_playlist.py).
 * Project REV: Sam, the VFX supervisor, reviews three lighting versions (SH010, SH020, SH030). Its one playlist,
 * REV_PL001 "Monday dailies", already holds SH010. Lia leads Lighting; Ben is a lighting artist (`playlist.view` only).
 */
type Captured = { status: number; body: any };
const flow = loadSample<Record<string, Captured>>('production/_my_reviews_playlist_flow.json');
const [sam, lia, ben] = ['sam_me', 'lia_me', 'ben_me'].map((k) => flow[k].body as User);
const queue = flow.sam_assigned.body.results as Version[];
const [sh010, sh020, sh030] = ['REV_SH010_LGT', 'REV_SH020_LGT', 'REV_SH030_LGT'].map((code) => queue.find((v) => v.task_code === code) as Version);
const project = sh010.project_id as string;
const existing = flow.sam_existing_detail.body as { id: string; code: string; name: string };
const made = flow.sam_create.body as { id: string; code: string; name: string };
const reply = (c: Captured): MockReply => ({ status: c.status, body: c.body });
const empty: MockReply = { status: 200, body: { count: 0, next: null, previous: null, results: [] } };
const path = (c: MockCall) => new URL(c.url).pathname;
const posts = (calls: MockCall[]) => calls.filter((c) => c.method === 'POST').map((c) => [path(c), c.body]);

/** The capture's answers; `addEntry` and `create` say what each add-entry and the create answer. */
function backend({ addEntry = [flow.sam_add_entry, flow.sam_add_entry_again], create = flow.sam_create }: { addEntry?: Captured[]; create?: Captured } = {}) {
  let added = 0;
  return mockFetch((c) => {
    const at = path(c);
    const q = new URL(c.url).searchParams;
    if (at === '/api/v1/versions/') return q.get('to_review') === 'mine' && q.get('checked') === 'false' ? reply(flow.sam_assigned) : empty;
    if (at === '/api/v1/playlists/' && c.method === 'POST') return reply(create);
    if (at === '/api/v1/playlists/') return reply(flow.sam_playlists);
    if (at === `/api/v1/playlists/${existing.id}/add-entry/`) return reply(addEntry[added++] ?? flow.sam_add_entry_again);
    if (at === `/api/v1/playlists/${existing.id}/`) return reply(flow.sam_existing_detail);
    return empty;
  });
}

const Where: React.FC = () => {
  const at = useLocation();
  return <p data-testid="where">{`${at.pathname}${at.search}`}</p>;
};
function show(user: User = sam, at = '/my-reviews') {
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false, gcTime: 0 } } })}>
      <AuthContext.Provider value={{ user, refreshUser: vi.fn() } as unknown as AuthContextValue}>
        <MemoryRouter initialEntries={[at]}>
          <Routes>
            <Route path="/my-reviews" element={<MyReviewsPage />} />
            <Route path="*" element={<Where />} />
          </Routes>
        </MemoryRouter>
      </AuthContext.Provider>
    </QueryClientProvider>
  );
}
const tick = async (v: Version) => fireEvent.click(await screen.findByRole('checkbox', { name: `Tick ${v.code}` }));
const bar = () => screen.findByRole('toolbar', { name: 'Ticked versions' });
const playTicked = async () => within(await bar()).getByRole('link', { name: 'Play ticked' });
const dialog = () => screen.findByRole('dialog');

beforeEach(() => {
  localStorage.clear();
  tokenStorage.setTokens({ access: 'a', refresh: 'r' });
  useProductionStore.setState({ activeProjectId: project });
});
afterEach(() => {
  cleanup();
  tokenStorage.clearTokens();
  vi.unstubAllGlobals();
});

describe('ticked rows on My Reviews', () => {
  it('plays only the ticked versions in Dailies, in the queue’s order', async () => {
    backend();
    show();
    expect((await playTicked()).getAttribute('aria-disabled')).toBe('true');
    expect(within(await bar()).getByRole('button', { name: 'Add to playlist' })).toHaveProperty('disabled', true);
    await tick(sh030);
    await tick(sh010);
    expect(within(await bar()).getByText('2 versions ticked')).toBeTruthy();
    const link = await playTicked();
    expect(link.getAttribute('aria-disabled')).toBe('false');
    fireEvent.click(link);
    // SH010 before SH030: the queue's order, not the order they were ticked in
    expect(screen.getByTestId('where').textContent).toBe(`/dailies?queue=assigned&only=${sh010.id}%2C${sh030.id}`);
  });

  it('ticks every row at once, untick them all, and clears', async () => {
    backend();
    show();
    const all = await screen.findByRole('checkbox', { name: 'Tick every version shown' });
    fireEvent.click(all);
    expect(within(await bar()).getByText('3 versions ticked')).toBeTruthy();
    expect(all).toHaveProperty('checked', true);
    fireEvent.click(all);
    expect(screen.getAllByRole('checkbox').every((box) => !(box as HTMLInputElement).checked)).toBe(true);
    await tick(sh020);
    fireEvent.click(within(await bar()).getByRole('button', { name: 'Clear ticks' }));
    expect(within(await bar()).getByText(/Tick versions to play them/)).toBeTruthy();
    expect(within(await bar()).queryByRole('button', { name: 'Clear ticks' })).toBeNull();
  });

  it('starts another queue with nothing ticked', async () => {
    backend();
    show();
    await tick(sh010);
    fireEvent.click(screen.getByRole('tab', { name: /Passed to me/ }));
    fireEvent.click(await screen.findByRole('tab', { name: /Assigned to me/ }));
    expect(((await screen.findByRole('checkbox', { name: `Tick ${sh010.code}` })) as HTMLInputElement).checked).toBe(false);
  });

  it('makes a new playlist of the ticked versions in one call, then offers to play it', async () => {
    const { calls } = backend();
    show();
    await tick(sh030);
    await tick(sh020);
    fireEvent.click(within(await bar()).getByRole('button', { name: 'Add to playlist' }));
    const box = await dialog();
    const make = within(box).getByRole('button', { name: 'Make playlist' });
    expect(make).toHaveProperty('disabled', true);
    fireEvent.change(within(box).getByLabelText('Name'), { target: { value: ' Lighting check ' } });
    expect(make).toHaveProperty('disabled', true);
    fireEvent.change(within(box).getByLabelText('Code'), { target: { value: 'REV_PL002' } });
    fireEvent.click(make);
    expect((await within(box).findByRole('status')).textContent).toBe(`Added 2 versions to ${made.code} · ${made.name}.`);
    expect(posts(calls)).toEqual([['/api/v1/playlists/', { project, name: 'Lighting check', code: 'REV_PL002', entries: [{ version_id: sh020.id }, { version_id: sh030.id }] }]]);
    expect(within(box).getByRole('link', { name: 'Play in Dailies' }).getAttribute('href')).toBe(`/dailies?playlist=${made.id}`);
    expect(within(box).getByRole('link', { name: 'Open playlist' }).getAttribute('href')).toBe(`/playlists/${made.id}`);
    // closing after something was added clears the ticks
    fireEvent.click(within(box).getByRole('button', { name: 'Close' }));
    await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull());
    expect(within(await bar()).getByText(/Tick versions to play them/)).toBeTruthy();
  });

  it('adds to a playlist of the project, leaving out what is in it already', async () => {
    const { calls } = backend();
    show();
    fireEvent.click(await screen.findByRole('checkbox', { name: 'Tick every version shown' }));
    fireEvent.click(within(await bar()).getByRole('button', { name: 'Add to playlist' }));
    const box = await dialog();
    fireEvent.click(within(box).getByRole('radio', { name: 'A playlist that exists' }));
    const add = within(box).getByRole('button', { name: 'Add' });
    expect(add).toHaveProperty('disabled', true);
    await pickEntity(/Playlist/, `${existing.code} · ${existing.name}`);
    // only the toolbar project's playlists are offered
    const asked = calls.find((c) => path(c) === '/api/v1/playlists/' && c.method === 'GET');
    expect(new URL(asked?.url ?? '').searchParams.get('project')).toBe(project);
    fireEvent.click(add);
    const said = await within(box).findByRole('status');
    expect([...said.querySelectorAll('p')].map((p) => p.textContent)).toEqual([`Added 2 versions to ${existing.code} · ${existing.name}.`, `Already in it: ${sh010.code}.`]);
    expect(posts(calls)).toEqual([
      [`/api/v1/playlists/${existing.id}/add-entry/`, { version_id: sh020.id }],
      [`/api/v1/playlists/${existing.id}/add-entry/`, { version_id: sh030.id }],
    ]);
  });

  it('a version the server refuses does not stop the rest, and says why', async () => {
    backend({ addEntry: [flow.sam_add_entry_other_project, flow.sam_add_entry_again] });
    show();
    await tick(sh020);
    await tick(sh030);
    fireEvent.click(within(await bar()).getByRole('button', { name: 'Add to playlist' }));
    const box = await dialog();
    fireEvent.click(within(box).getByRole('radio', { name: 'A playlist that exists' }));
    await pickEntity(/Playlist/, `${existing.code} · ${existing.name}`);
    fireEvent.click(within(box).getByRole('button', { name: 'Add' }));
    const said = await within(box).findByRole('status');
    expect([...said.querySelectorAll('p')].map((p) => p.textContent)).toEqual([`Added 1 version to ${existing.code} · ${existing.name}.`, `Not added: ${sh020.code}: Unknown version.`]);
  });

  it('a new playlist the server refuses is not made, and the refused version is named', async () => {
    backend({ create: flow.sam_create_other_project });
    show();
    await tick(sh010);
    await tick(sh020);
    fireEvent.click(within(await bar()).getByRole('button', { name: 'Add to playlist' }));
    const box = await dialog();
    fireEvent.change(within(box).getByLabelText('Name'), { target: { value: 'Mixed' } });
    fireEvent.change(within(box).getByLabelText('Code'), { target: { value: 'REV_PL003' } });
    fireEvent.click(within(box).getByRole('button', { name: 'Make playlist' }));
    // "Entry 2" is the second ticked version
    expect((await within(box).findByRole('alert')).textContent).toBe(`${sh020.code}: Unknown version.`);
    expect(within(box).queryByRole('status')).toBeNull();
    fireEvent.click(within(box).getByRole('button', { name: 'Cancel' }));
    await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull());
    expect(within(await bar()).getByText('2 versions ticked')).toBeTruthy();
  });

  it('offers Add to playlist to a lead, and only Play ticked to an artist', async () => {
    // The rows are Sam's queue; only who looks at them changes.
    backend();
    show(lia);
    await tick(sh010);
    expect(within(await bar()).getByRole('button', { name: 'Add to playlist' })).toHaveProperty('disabled', false);
    cleanup();
    backend();
    show(ben);
    await tick(sh010);
    expect(within(await bar()).queryByRole('button', { name: 'Add to playlist' })).toBeNull();
    expect((await playTicked()).getAttribute('aria-disabled')).toBe('false');
  });
});

describe('ticked rows, the parts', () => {
  it('links Dailies to the ticked versions and reads them back', () => {
    expect(dailiesLink({ queue: 'none', project: 'P', department: '' }, undefined, ['a', 'b'])).toBe('/dailies?queue=none&only=a%2Cb');
    expect(dailiesLink({ queue: 'none', project: 'P', department: '' }, undefined, [])).toBe('/dailies?queue=none');
    expect([...(tickedFromSearch(new URLSearchParams('queue=none&only=a%2Cb')) ?? [])]).toEqual(['a', 'b']);
    expect(tickedFromSearch(new URLSearchParams('queue=none&only='))).toBeNull();
    expect(tickedFromSearch(new URLSearchParams('queue=none'))).toBeNull();
    expect(queueTitle({ queue: 'none', project: 'P', department: '' }, true)).toBe('The versions you ticked in My Reviews, oldest first.');
    expect(queueTitle(null, true)).toBe('Versions waiting for your review, oldest first.');
  });

  it('names a refused entry by its version, and says what adding did', () => {
    const ticked = [sh010, sh020];
    expect(entryMessage('Entry 2: Unknown version.', ticked)).toBe(`${sh020.code}: Unknown version.`);
    expect(entryMessage('Entry 9: Unknown version.', ticked)).toBe('Entry 9: Unknown version.');
    expect(entryMessage('This field is required.', ticked)).toBe('This field is required.');
    expect(outcomeSentence({ playlist: { id: 'p', code: '', name: 'No code' }, added: 1, already: [], failed: [] })).toEqual(['Added 1 version to No code.']);
  });
});
