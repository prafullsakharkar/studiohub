import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import type { Notification } from '@/api/notifications/notifications';
import type { Version } from '@/api/production/review';
import { AuthContext } from '@/core/auth/AuthContext';
import type { AuthContextValue } from '@/core/auth/AuthContext';
import { tokenStorage } from '@/core/auth/tokenStorage';
import { NotificationRow } from '@/modules/notifications/NotificationBell';
import { cameBack, noticeOf } from '@/modules/notifications/desktopNotices';
import { decisionsCounted, describeNotification, notificationPath } from '@/modules/notifications/describe';
import { mockFetch } from '@/test/fetchMock';
import type { MockCall, MockReply } from '@/test/fetchMock';
import { loadSample } from '@/test/samples';
import type { User } from '@/types/identity';
import { DailiesPage } from '../DailiesPage';

// docs/sync/tools/test_capture_lead_roadmap_flow.py (CR-90)
type Captured = { status: number; body: any };
const flow = loadSample<Record<string, Captured>>('production/_lead_roadmap_flow.json');
const [supervisor, ana] = ['me_supervisor', 'me_ana'].map((k) => flow[k].body as User);
const versions = ['anim', 'layout', 'fx'].map((k) => flow[`session_version_${k}`].body as Version);
const playlistId = flow.playlist_before.body.id as string;
const notes = flow.ana_inbox_after_session.body.results[0] as Notification;
const reply = (c: Captured): MockReply => ({ status: c.status, body: c.body });
const page = (...results: unknown[]): MockReply => ({ status: 200, body: { count: results.length, next: null, previous: null, results } });

function backend(waiting: Captured = flow.playlist_detail) {
  let sentNotes = false;
  const mock = mockFetch((c) => {
    const { pathname } = new URL(c.url);
    if (pathname.endsWith('/decision/')) return reply(flow.session_approve);
    if (pathname.endsWith('/send-notes/')) {
      sentNotes = true;
      return reply(flow.send_notes);
    }
    if (pathname === `/api/v1/playlists/${playlistId}/`) return reply(sentNotes ? flow.playlist_detail_after : waiting);
    const found = versions.find((v) => pathname === `/api/v1/versions/${v.id}/`);
    if (found) return { status: 200, body: found };
    if (pathname.endsWith('/status-history/')) return { status: 200, body: [] };
    return page();
  });
  return mock;
}
function show(user: User) {
  return render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <AuthContext.Provider value={{ user, refreshUser: vi.fn() } as unknown as AuthContextValue}>
        <MemoryRouter initialEntries={[`/dailies?playlist=${playlistId}`]}>
          <DailiesPage />
        </MemoryRouter>
      </AuthContext.Provider>
    </QueryClientProvider>
  );
}
const posts = (calls: MockCall[]) => calls.filter((c) => c.method === 'POST').map((c) => [new URL(c.url).pathname, c.body]);

beforeEach(() => {
  localStorage.clear();
  tokenStorage.setTokens({ access: 'a', refresh: 'r' });
});
afterEach(() => {
  cleanup();
  tokenStorage.clearTokens();
  vi.unstubAllGlobals();
});

describe('a Dailies session (CR-90)', () => {
  it('a decision made from a playlist names it', async () => {
    const { calls } = backend(flow.playlist_before);
    show(supervisor);
    const form = await screen.findByRole('region', { name: `Decide on ${versions[0].code} ${versions[0].version_number}` });
    fireEvent.click(within(form).getByRole('button', { name: /Keep going/ }));
    await waitFor(() => expect(posts(calls)).toHaveLength(1));
    expect(posts(calls)[0]).toEqual([`/api/v1/versions/${versions[0].id}/decision/`, { decision: 'keep_going', note: '', playlist_id: playlistId }]);
  });

  it('offers Send notes with the count waiting, and sends them', async () => {
    const { calls } = backend();
    show(supervisor);
    const send = await screen.findByRole('button', { name: 'Send notes to artists (3)' });
    fireEvent.click(send);
    await waitFor(() => expect(posts(calls)).toEqual([[`/api/v1/playlists/${playlistId}/send-notes/`, {}]]));
    await waitFor(() => expect(screen.queryByRole('button', { name: /Send notes/ })).toBeNull());
  });

  it('nothing to send, no button; an artist is not asked', async () => {
    backend(flow.playlist_before);
    show(supervisor);
    await screen.findByRole('region', { name: `Decide on ${versions[0].code} ${versions[0].version_number}` });
    expect(screen.queryByRole('button', { name: /Send notes/ })).toBeNull();
    cleanup();
    const { calls } = backend();
    show(ana);
    await screen.findByText(versions[0].code, { exact: false });
    expect(screen.queryByRole('button', { name: /Send notes/ })).toBeNull();
    // the reel and the picker's name, not the session's count
    expect(calls.filter((c) => c.url.includes(`/playlists/${playlistId}/`)).length).toBe(2);
  });

  it('the server holds the notices and sends one row', () => {
    expect(flow.ana_inbox_during_session.body.count).toBe(0);
    expect(flow.session_not_listed_400.status).toBe(400);
    expect(flow.send_notes_artist_403.status).toBe(403);
    expect(flow.send_notes.body).toEqual({ decisions: 3, people: 1 });
    expect(flow.send_notes_again.body).toEqual({ decisions: 0, people: 0 });
    expect(flow.playlist_detail_after.body.notes_waiting).toBe(0);
  });
});

describe('the session’s row in the inbox', () => {
  it('says what was decided, in order, and lists each decision with its note and frame', () => {
    expect(notes.kind).toBe('dailies_notes');
    expect(describeNotification(notes)).toBe('Supervisor\'s notes from Dailies “Thursday”: 1 Retake, 1 Approved, 1 Keep going');
    expect(decisionsCounted([...(notes.data.items ?? []), ...(notes.data.items ?? []).slice(0, 1)])).toBe('2 Retake, 1 Approved, 1 Keep going');
    render(
      <MemoryRouter>
        <NotificationRow n={notes} onOpen={vi.fn()} />
      </MemoryRouter>
    );
    const items = within(screen.getByRole('list', { name: 'Decisions' })).getAllByRole('listitem').map((li) => li.textContent);
    expect(items).toEqual([`${versions[0].code} · Retake: Heavier landing (frame 1012)`, `${versions[1].code} · Approved`, `${versions[2].code} · Keep going: More dust`]);
  });

  it('opens the newest decision’s task and is announced on the desktop', () => {
    expect(notificationPath(notes)).toBe(`/tasks/${notes.target.id}`);
    expect(cameBack(notes)).toBe(true);
    expect(noticeOf(notes).title).toBe('Notes from Dailies: Thursday');
  });

  it('time approved: its words and its page', () => {
    const time = flow.ana_inbox_time.body.results[0] as Notification;
    expect(describeNotification(time)).toBe('Lead approved 3 of your time logs (24 h)');
    expect(notificationPath(time)).toBe('/timelogs');
    expect(cameBack(time)).toBe(false);
  });
});
