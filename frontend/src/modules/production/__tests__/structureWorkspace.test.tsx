import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { cleanup, fireEvent, render, renderHook, screen, waitFor, within } from '@testing-library/react';
import type React from 'react';
import { MemoryRouter, Route, Routes, useLocation } from 'react-router-dom';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { AuthContext } from '@/core/auth/AuthContext';
import type { AuthContextValue } from '@/core/auth/AuthContext';
import { tokenStorage } from '@/core/auth/tokenStorage';
import { mockFetch } from '@/test/fetchMock';
import type { MockCall, MockReply } from '@/test/fetchMock';
import { loadSample } from '@/test/samples';
import type { User } from '@/types/identity';
import { EpisodeWorkspacePage, SequenceWorkspacePage } from '../structure/StructureWorkspace';
import { useEpisodesListConfig, useSequencesListConfig } from '../structure/lists';

/** The episode's and the sequence's pages, against responses captured from the backend. */
type Captured = { status: number; body: any };
const episodes = loadSample<Record<string, Captured>>('production/episodes.json');
const sequences = loadSample<Record<string, Captured>>('production/sequences.json');
const shots = loadSample<Record<string, Captured>>('production/shots.json');
const work = loadSample<Record<string, Captured>>('production/_work_flow.json');
const queue = loadSample<Record<string, Captured>>('production/_review_queue_flow.json');
const superuser = loadSample('identity/_auth_flow.json').me_admin.body as unknown as User;

const episode = episodes.detail_admin.body as { id: string; code: string; project_id: string };
const sequence = sequences.detail_admin.body as { id: string; code: string; project_id: string };
const shotRows = shots.list_admin.body.results as Array<{ id: string; code: string }>;
const sequenceRows = sequences.list_admin.body.results as Array<{ id: string; code: string }>;
// A captured version of a shot (entity_type Shot), and the rest of that list, which names no shot.
const versions = queue.versions_all_supervisor.body.results as Array<{ code: string; entity_type: string; entity_id: string }>;
const shotVersion = versions.find((v) => v.entity_type === 'Shot') as { code: string; entity_id: string };

const path = (c: MockCall) => new URL(c.url).pathname;
const params = (c: MockCall) => Object.fromEntries(new URL(c.url).searchParams);
const empty = { count: 0, next: null, previous: null, results: [] };

const Where: React.FC = () => {
  const location = useLocation();
  return <p>{`at ${location.pathname}${location.search}`}</p>;
};

function mount(route: string) {
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false, gcTime: 0 } } })}>
      <AuthContext.Provider value={{ user: superuser, refreshUser: vi.fn() } as unknown as AuthContextValue}>
        <MemoryRouter initialEntries={[route]}>
          <Routes>
            <Route path="/episodes/:id" element={<EpisodeWorkspacePage />} />
            <Route path="/episodes/:id/:tab" element={<EpisodeWorkspacePage />} />
            <Route path="/sequences/:id" element={<SequenceWorkspacePage />} />
            <Route path="/sequences/:id/:tab" element={<SequenceWorkspacePage />} />
            <Route path="*" element={<Where />} />
          </Routes>
        </MemoryRouter>
      </AuthContext.Provider>
    </QueryClientProvider>,
  );
}

/** Details by id; lists answer the captured page; everything else is empty. */
function serve(extra?: (c: MockCall) => MockReply | undefined) {
  return mockFetch((c) => {
    const answer = extra?.(c);
    if (answer) return answer;
    const p = path(c);
    if (p.endsWith(`/episodes/${episode.id}/`)) return { body: episode };
    if (p.endsWith(`/sequences/${sequence.id}/`)) return { body: sequence };
    if (p.endsWith('/shots/')) return { body: shots.list_admin.body };
    if (p.endsWith('/sequences/')) return { body: sequences.list_admin.body };
    if (p.endsWith('/tasks/')) return { body: work.artist_task_list.body };
    return { body: empty };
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

describe('episode page', () => {
  it('shows the episode, with the shot page’s tabs plus its sequences and shots', async () => {
    serve();
    mount(`/episodes/${episode.id}`);
    expect(await screen.findByRole('tab', { name: 'Overview' })).toBeTruthy();
    for (const name of ['Sequences', 'Shots', 'Versions', 'Reviews', 'Notes', 'Media & Files', 'History']) expect(screen.getByRole('tab', { name })).toBeTruthy();
    expect(screen.queryByRole('tab', { name: 'Tasks' })).toBeNull();
    expect(within(screen.getByRole('region', { name: 'Episode' })).getAllByText(episode.code).length).toBeGreaterThan(0);
  });

  it('lists its sequences, asked for by the episode, each linked to its page', async () => {
    const { calls } = serve();
    mount(`/episodes/${episode.id}`);
    fireEvent.click(await screen.findByRole('tab', { name: 'Sequences' }));
    const link = await screen.findByRole('link', { name: sequenceRows[0].code });
    expect(link.getAttribute('href')).toBe(`/sequences/${sequenceRows[0].id}`);
    expect(params(calls.find((c) => path(c).endsWith('/sequences/')) as MockCall)).toMatchObject({ episode_id: episode.id, project_id: episode.project_id });
  });

  it('lists its shots, asked for by the episode', async () => {
    const { calls } = serve();
    mount(`/episodes/${episode.id}/shots`);
    const link = await screen.findByRole('link', { name: shotRows[0].code });
    expect(link.getAttribute('href')).toBe(`/shots/${shotRows[0].id}`);
    expect(params(calls.find((c) => path(c).endsWith('/shots/')) as MockCall)).toMatchObject({ episode_id: episode.id });
  });

  it('asks for the notes that link the episode', async () => {
    const { calls } = serve();
    mount(`/episodes/${episode.id}/notes`);
    await waitFor(() => expect(calls.some((c) => path(c).endsWith('/notes/'))).toBe(true));
    expect(params(calls.find((c) => path(c).endsWith('/notes/')) as MockCall)).toMatchObject({ entity_type: 'Episode', entity_id: episode.id });
  });
});

describe('sequence page', () => {
  it('lists its shots, asked for by the sequence, and its own tasks', async () => {
    const { calls } = serve();
    mount(`/sequences/${sequence.id}`);
    expect(await screen.findByRole('tab', { name: 'Tasks' })).toBeTruthy();
    expect(screen.queryByRole('tab', { name: 'Sequences' })).toBeNull();

    fireEvent.click(screen.getByRole('tab', { name: 'Shots' }));
    expect((await screen.findByRole('link', { name: shotRows[0].code })).getAttribute('href')).toBe(`/shots/${shotRows[0].id}`);
    expect(params(calls.find((c) => path(c).endsWith('/shots/')) as MockCall)).toMatchObject({ sequence_id: sequence.id });

    fireEvent.click(screen.getByRole('tab', { name: 'Tasks' }));
    await screen.findByRole('table', { name: `Tasks on ${sequence.code}` });
    expect(params(calls.find((c) => path(c).endsWith('/tasks/')) as MockCall)).toMatchObject({ sequence_id: sequence.id });
  });

  it('opens the task and shot forms already naming the sequence', async () => {
    serve();
    mount(`/sequences/${sequence.id}`);
    fireEvent.click(await screen.findByRole('button', { name: 'Add Shot' }));
    expect(await screen.findByText(`at /shots/new?project=${sequence.project_id}&sequence_id=${sequence.id}`)).toBeTruthy();
  });

  it('shows the versions of its shots and leaves out the others', async () => {
    const { calls } = serve((c) => {
      // The sequence's shots: the captured page, its first shot being the one the captured version is of.
      if (path(c).endsWith('/shots/')) return { body: { ...shots.list_admin.body, results: [{ ...shotRows[0], id: shotVersion.entity_id }, ...shotRows.slice(1)] } };
      if (path(c).endsWith('/versions/')) return { body: queue.versions_all_supervisor.body };
      return undefined;
    });
    mount(`/sequences/${sequence.id}/versions`);
    const table = await screen.findByRole('region', { name: 'Versions' });
    expect(await within(table).findByText(new RegExp(shotVersion.code))).toBeTruthy();
    expect(within(table).getByText(`Shot ${shotRows[0].code}`)).toBeTruthy();
    for (const other of versions.filter((v) => v !== (shotVersion as unknown))) expect(within(table).queryByText(new RegExp(`^${other.code} `))).toBeNull();
    expect(params(calls.find((c) => path(c).endsWith('/shots/')) as MockCall)).toMatchObject({ sequence_id: sequence.id });
  });
});

describe('the lists open the pages', () => {
  it('an episode row and a sequence row link to their pages, not the edit form', () => {
    expect(useEpisodesListConfig().rowLink?.(episode as never)).toBe(`/episodes/${episode.id}`);
    serve();
    const { result } = renderHook(() => useSequencesListConfig(), {
      wrapper: ({ children }) => (
        <QueryClientProvider client={new QueryClient()}>
          <AuthContext.Provider value={{ user: superuser, refreshUser: vi.fn() } as unknown as AuthContextValue}>{children}</AuthContext.Provider>
        </QueryClientProvider>
      ),
    });
    expect(result.current.rowLink?.(sequence as never)).toBe(`/sequences/${sequence.id}`);
  });
});
