import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { act, cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import type React from 'react';
import { MemoryRouter } from 'react-router-dom';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import type { Version } from '@/api/production/review';
import type { Task } from '@/api/production/work';
import { AuthContext } from '@/core/auth/AuthContext';
import type { AuthContextValue } from '@/core/auth/AuthContext';
import { tokenStorage } from '@/core/auth/tokenStorage';
import { useProductionStore } from '@/core/production/useProductionStore';
import { mockFetch } from '@/test/fetchMock';
import type { MockCall, MockReply } from '@/test/fetchMock';
import { fakeClock } from '@/test/mediaElement';
import { loadSample } from '@/test/samples';
import type { User } from '@/types/identity';
import { ArtistSelect } from '../ArtistSelect';
import { DailiesPage } from '../DailiesPage';
import { VersionDecision } from '../VersionDecision';

// docs/sync/tools/test_capture_dailies.py
type Captured = { status: number; body: any };
const flow = loadSample<Record<string, Captured>>('production/_dailies_flow.json');
const [supervisor, lead, artist] = ['me_supervisor', 'me_lead', 'me_artist'].map((k) => flow[k].body as User);
const one = flow.queue.body.results[0] as Version;
const two: Version = { ...one, id: 'two', code: 'SECOND', version_number: 'v001', task_id: null, task_title: null };
const parts = flow.tasks_of_shot.body.results as Task[];
const dragon = parts.find((t) => t.code === 'DAY_SH010_ANIM_DRAGON') as Task;
const reply = (c: Captured): MockReply => ({ status: c.status, body: c.body });
const page = (...results: unknown[]): MockReply => ({ status: 200, body: { count: results.length, next: null, previous: null, results } });

function show(user: User, element: React.ReactNode, at = '/dailies') {
  return render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <AuthContext.Provider value={{ user, refreshUser: vi.fn() } as unknown as AuthContextValue}>
        <MemoryRouter initialEntries={[at]}>{element}</MemoryRouter>
      </AuthContext.Provider>
    </QueryClientProvider>
  );
}

function backend({ queue = [one, two], siblings = parts, ofTask = [one], decision = flow.approve }: { queue?: Version[]; siblings?: Task[]; ofTask?: Version[]; decision?: Captured } = {}) {
  return mockFetch((c) => {
    const { pathname, searchParams } = new URL(c.url);
    if (pathname.endsWith('/decision/')) return reply(decision);
    if (pathname === '/api/v1/versions/') return searchParams.has('task_id') ? page(...ofTask) : page(...queue);
    if (pathname.startsWith('/api/v1/versions/')) {
      const found = [...queue, ...ofTask].find((v) => pathname === `/api/v1/versions/${v.id}/`);
      return found ? { status: 200, body: found } : { status: 404, body: {} };
    }
    if (pathname === '/api/v1/tasks/') return page(...siblings);
    if (pathname.endsWith('/status-history/')) return { status: 200, body: [] };
    if (pathname.endsWith('/notes/')) return reply(searchParams.has('task_id') ? flow.notes_of_task : flow.notes_of_version);
    if (pathname.startsWith('/api/v1/playlists/')) return pathname === '/api/v1/playlists/' ? page() : reply(flow.playlist);
    return page();
  });
}
const sent = (calls: MockCall[]) => calls.filter((c) => c.method === 'POST').map((c) => [new URL(c.url).pathname.split('/')[4], c.body]);
const form = (v: Version) => screen.findByRole('region', { name: `Decide on ${v.code} ${v.version_number}` });

beforeEach(() => {
  localStorage.clear();
  tokenStorage.setTokens({ access: 'a', refresh: 'r' });
  // The toolbar's project: Dailies plays its versions.
  useProductionStore.setState({ activeProjectId: 'P1' });
});
afterEach(() => {
  cleanup();
  tokenStorage.clearTokens();
  vi.unstubAllGlobals();
});

describe('Dailies', () => {
  it('asks for the versions waiting for the caller, and opens the next one after each decision', async () => {
    const { calls } = backend({ queue: [one, { ...two, id: 'done', code: 'DONE', status: 'Approved' }, two] }); // a decided one between them is skipped
    show(supervisor, <DailiesPage />);
    fireEvent.click(within(await form(one)).getByRole('button', { name: /Approve/ }));
    fireEvent.click(within(await form(two)).getByRole('button', { name: /Keep going/ }));
    expect(await screen.findByText('All decided.')).toBeTruthy();
    expect(sent(calls)).toEqual([[one.id, { decision: 'approve', note: '' }], ['two', { decision: 'keep_going', note: '' }]]);
    const list = calls.map((c) => new URL(c.url).searchParams).find((p) => p.has('to_review'));
    expect([list?.get('to_review'), list?.get('ordering'), list?.get('project')]).toEqual(['mine', 'created_at', 'P1']);
  });

  it('shows what the artist wrote and the open notes of the last round, the caller’s own too, each once', async () => {
    const [again, before] = flow.versions_of_task.body.results as Version[];
    backend({ queue: [again], ofTask: [again, before] });
    show(supervisor, <DailiesPage />);
    expect(await screen.findByText('Heavier')).toBeTruthy();
    const notes = within(await screen.findByRole('region', { name: 'Open notes' }));
    expect(await notes.findByText(/More weight on impact/)).toBeTruthy();
    expect(notes.getAllByRole('listitem')).toHaveLength(1);
    expect(notes.getByText(/frame 1042/)).toBeTruthy();
  });

  it('a note’s frame takes the player there, to see whether this round fixed it (A4)', async () => {
    const [captured, before] = flow.versions_of_task.body.results as Version[];
    const again = { ...captured, video_url: 'https://cdn.example.com/p/again.mp4', start_frame: 1001 } as Version; // the capture has no movie
    backend({ queue: [again], ofTask: [again, before] });
    show(supervisor, <DailiesPage />);
    const notes = within(await screen.findByRole('region', { name: 'Open notes' }));
    const go = await notes.findByRole('button', { name: 'Go to frame 1042' });
    const video = screen.getByLabelText(`${again.code} video`) as HTMLVideoElement;
    fakeClock(video, 10);
    act(() => {
      fireEvent.loadedMetadata(video);
    });
    fireEvent.click(go);
    expect(screen.getByLabelText('Current frame').textContent).toBe('1042');
  });

  it('without a movie to seek, the frame is only said', async () => {
    const [again, before] = flow.versions_of_task.body.results as Version[];
    backend({ queue: [again], ofTask: [again, before] });
    show(supervisor, <DailiesPage />);
    const notes = within(await screen.findByRole('region', { name: 'Open notes' }));
    expect(await notes.findByText(/frame 1042/)).toBeTruthy();
    expect(notes.queryByRole('button', { name: /Go to frame/ })).toBeNull();
  });

  it('plays a playlist in its order, and says when some of it cannot be opened', async () => {
    const [again] = flow.versions_of_task.body.results as Version[];
    backend({ queue: [], ofTask: [again] });
    show(supervisor, <DailiesPage />, `/dailies?playlist=${flow.playlist.body.id}`);
    expect(await form(again)).toBeTruthy();
    expect(screen.getByText('1 in this playlist cannot be opened.')).toBeTruthy();
  });

  it('with nothing waiting, says so', async () => {
    backend({ queue: [] });
    show(supervisor, <DailiesPage />);
    expect(await screen.findByText('Nothing waits for your review')).toBeTruthy();
  });

  it('A, R and K decide, but not while typing, with a modifier, or after G', async () => {
    const { calls } = backend();
    show(supervisor, <DailiesPage />);
    const note = within(await form(one)).getByLabelText('Note');
    fireEvent.keyDown(note, { key: 'a' });
    fireEvent.keyDown(document.body, { key: 'a', ctrlKey: true });
    fireEvent.keyDown(document.body, { key: 'a', repeat: true });
    fireEvent.keyDown(document.body, { key: 'g' });
    fireEvent.keyDown(document.body, { key: 'a' });
    expect(sent(calls)).toEqual([]);
    fireEvent.keyDown(document.body, { key: 'r' }); // no note yet: goes to the note instead
    expect(document.activeElement).toBe(note);
    expect(sent(calls)).toEqual([]);
    fireEvent.change(note, { target: { value: 'Feet' } });
    fireEvent.keyDown(note, { key: 'Enter', ctrlKey: true });
    await form(two);
    fireEvent.keyDown(document.body, { key: 'k' });
    await waitFor(() => expect(sent(calls)).toEqual([[one.id, { decision: 'retake', note: 'Feet' }], ['two', { decision: 'keep_going', note: '' }]]));
  });
});

describe('Dailies on the toolbar’s project', () => {
  it('asks nothing without one, and follows a switch', async () => {
    useProductionStore.setState({ activeProjectId: null });
    const { calls } = backend();
    show(supervisor, <DailiesPage />);
    const asked = () => calls.map((c) => new URL(c.url)).filter((u) => u.pathname === '/api/v1/versions/' && u.searchParams.has('to_review'));
    await new Promise((r) => setTimeout(r, 20));
    expect(asked()).toEqual([]);
    act(() => useProductionStore.setState({ activeProjectId: 'P2' }));
    await waitFor(() => expect(asked().map((u) => u.searchParams.get('project'))).toContain('P2'));
    // from one project to another, the reel is read again for the new one
    act(() => useProductionStore.setState({ activeProjectId: 'P3' }));
    await waitFor(() => expect(asked().map((u) => u.searchParams.get('project'))).toContain('P3'));
  });
});

describe('a decision', () => {
  it('a retake needs a note, and takes the frame and the parts that were ticked', async () => {
    const { calls } = backend({ decision: flow.retake });
    show(supervisor, <VersionDecision version={one} frame={1042} />);
    fireEvent.click(screen.getByRole('button', { name: 'Retake' }));
    expect(screen.getByRole('alert').textContent).toBe('Say what to fix.');
    fireEvent.change(screen.getByLabelText('Note'), { target: { value: ' More weight ' } });
    fireEvent.click(await screen.findByRole('checkbox', { name: /Animation Dragon/ }));
    fireEvent.click(screen.getByRole('button', { name: 'Retake' }));
    await waitFor(() => expect(sent(calls)).toEqual([[one.id, { decision: 'retake', note: 'More weight', frame_number: 1042, parts: [dragon.id] }]]));
  });

  it('offers only the parts of the same task type, and an approved one only to who may reopen it', async () => {
    const siblings = [...parts.map((t) => (t.id === dragon.id ? { ...t, status: 'Approved' } : t)), { ...dragon, id: 'fx', title: 'Dust', task_type_id: 'fx' } as Task];
    for (const [user, disabled] of [[lead, true], [supervisor, false]] as const) {
      backend({ siblings });
      show(user, <VersionDecision version={one} />);
      expect(((await screen.findByRole('checkbox', { name: /Animation Dragon/ })) as HTMLInputElement).disabled).toBe(disabled);
      expect(screen.queryByRole('checkbox', { name: /Dust/ })).toBeNull();
      cleanup();
    }
  });

  it('a lead sends back and does not approve; nobody approves their own; an artist decides nothing', () => {
    backend();
    const names = (user: User, version = one) => {
      show(user, <VersionDecision version={version} />);
      const found = screen.queryAllByRole('button').map((b) => b.textContent);
      cleanup();
      return found;
    };
    expect(names(supervisor)).toEqual(['Approve', 'Retake', 'Keep going']);
    expect(names(lead)).toEqual(['Pass to supervisor', 'Retake', 'Keep going']); // CR-86: a lead passes it on
    expect(names(supervisor, { ...one, artist_id: supervisor.id })).toEqual(['Retake', 'Keep going']);
    expect(names(artist)).toEqual([]);
    expect(names(supervisor, { ...one, status: 'Retake' })).toEqual([]);
  });

  it('says approving closes the task’s open notes, and reads the notes again after the decision (CR-79)', async () => {
    backend();
    const hint = /Approving closes the task.s open notes/;
    const told = (user: User, version = one) => {
      show(user, <VersionDecision version={version} />);
      const found = screen.queryByText(hint) !== null;
      cleanup();
      return found;
    };
    expect([told(supervisor), told(lead), told(supervisor, { ...one, artist_id: supervisor.id }), told(supervisor, two)]).toEqual([true, false, false, false]);

    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    const invalidated = vi.spyOn(client, 'invalidateQueries');
    render(
      <QueryClientProvider client={client}>
        <AuthContext.Provider value={{ user: supervisor, refreshUser: vi.fn() } as unknown as AuthContextValue}>
          <MemoryRouter>
            <VersionDecision version={one} />
          </MemoryRouter>
        </AuthContext.Provider>
      </QueryClientProvider>
    );
    fireEvent.click(await screen.findByRole('button', { name: /Approve/ }));
    await waitFor(() => expect(invalidated.mock.calls.map(([f]) => f?.queryKey)).toContainEqual(['project-notes', one.project_id]));
  });

  it('an older version says the task stays, and offers no parts', async () => {
    backend({ ofTask: [{ ...one, id: 'newer', version_number: 'v002', version_index: 2 }] });
    show(supervisor, <VersionDecision version={one} />);
    expect(await screen.findByText(/v002 is newer/)).toBeTruthy();
    expect(screen.queryByRole('checkbox')).toBeNull();
  });

  it('a refusal shows the server’s reason', async () => {
    backend({ decision: flow.decided_already_409 });
    const onDecided = vi.fn();
    show(supervisor, <VersionDecision version={one} onDecided={onDecided} />);
    fireEvent.click(screen.getByRole('button', { name: 'Approve' }));
    expect((await screen.findByRole('alert')).textContent).toMatch(/not waiting for review/);
    expect(onDecided).not.toHaveBeenCalled();
  });
});

describe('the artist of a new version', () => {
  const pick = (user: User, projectId: string) => {
    backend();
    const onChange = vi.fn();
    show(user, <ArtistSelect projectId={projectId} value="" onChange={onChange} />);
    return onChange;
  };
  it('is the caller on their own project, and nobody elsewhere', () => {
    expect(pick(artist, one.project_id).mock.calls).toEqual([[artist.id]]);
    cleanup();
    expect(pick(artist, 'elsewhere').mock.calls).toEqual([['']]);
    cleanup();
    expect(pick(artist, '').mock.calls).toEqual([]);
  });
});

describe('Dailies on a queue of My Reviews (CR-93)', () => {
  it('plays the queue it was opened on, from the version clicked', async () => {
    const { calls } = backend({ queue: [one, two] });
    // the toolbar's project, not the address's
    show(supervisor, <DailiesPage />, '/dailies?queue=none&project=ELSEWHERE&start=two');
    expect(await form(two)).toBeTruthy();
    expect(screen.getByText('Waiting with no reviewer, oldest first.')).toBeTruthy();
    const list = calls.map((c) => new URL(c.url).searchParams).find((p) => p.has('to_review'));
    expect([list?.get('to_review'), list?.get('project'), list?.get('ordering')]).toEqual(['none', 'P1', 'created_at']);
  });

  it('plays a department queue by the task department', async () => {
    const { calls } = backend({ queue: [one] });
    show(supervisor, <DailiesPage />, '/dailies?queue=department&department=Lighting');
    expect(await form(one)).toBeTruthy();
    expect(screen.getByText('Waiting in Lighting, oldest first.')).toBeTruthy();
    const list = calls.map((c) => new URL(c.url).searchParams).find((p) => p.has('task_department'));
    expect([list?.get('task_department'), list?.get('status'), list?.has('to_review')]).toEqual(['Lighting', 'Pending Review', false]);
  });

  it('plays only the versions ticked there, in the queue’s order', async () => {
    const three: Version = { ...two, id: 'three', code: 'THIRD' };
    backend({ queue: [one, two, three] });
    show(supervisor, <DailiesPage />, `/dailies?queue=none&only=three%2C${one.id}`);
    expect(await form(one)).toBeTruthy();
    expect(screen.getByText('The versions you ticked in My Reviews, oldest first.')).toBeTruthy();
    const reel = screen.getByRole('list', { name: 'Versions in these dailies' });
    expect(within(reel).getAllByRole('button').map((b) => b.querySelector('span')?.textContent)).toEqual([one.code, 'THIRD']);
  });

  it('says so when nothing ticked still waits in the queue', async () => {
    backend({ queue: [one] });
    show(supervisor, <DailiesPage />, '/dailies?queue=none&only=gone');
    expect(await screen.findByText('The versions you ticked in My Reviews no longer wait in that queue.')).toBeTruthy();
  });

  it('ignores ticks without a queue, and plays its own', async () => {
    backend({ queue: [one, two] });
    show(supervisor, <DailiesPage />, '/dailies?only=two');
    expect(await form(one)).toBeTruthy();
    expect(screen.getByText('Versions waiting for your review, oldest first.')).toBeTruthy();
    expect(within(screen.getByRole('list', { name: 'Versions in these dailies' })).getAllByRole('button')).toHaveLength(2);
  });

  it('falls back to its own queue for a queue it does not know', async () => {
    const { calls } = backend({ queue: [one] });
    show(supervisor, <DailiesPage />, '/dailies?queue=department');
    expect(await form(one)).toBeTruthy();
    const list = calls.map((c) => new URL(c.url).searchParams).find((p) => p.has('to_review'));
    expect([list?.get('to_review'), list?.has('checked')]).toEqual(['mine', false]);
  });
});
