import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { act, cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import type React from 'react';
import { MemoryRouter, Route, Routes, useLocation } from 'react-router-dom';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import type { Notification } from '@/api/notifications/notifications';
import { AuthContext } from '@/core/auth/AuthContext';
import type { AuthContextValue } from '@/core/auth/AuthContext';
import { tokenStorage } from '@/core/auth/tokenStorage';
import { mockFetch } from '@/test/fetchMock';
import type { MockCall, MockReply } from '@/test/fetchMock';
import { loadSample } from '@/test/samples';
import type { User } from '@/types/identity';
import { describeNotification } from '../describe';
import { DesktopNotices, DesktopNoticesSwitch } from '../DesktopNotices';
import { announced, cameBack, desktopNotices, noticeOf, toReview } from '../desktopNotices';

/**
 * B6a: desktop notices when work is sent back or approved, served from
 * docs/sync/samples/notifications/_desktop_notices_flow.json (docs/sync/tools/test_capture_desktop_notices.py) and the
 * mixed inbox of _notifications_flow.json; R1: the reviewer's row of _copy_to_review_flow.json
 * (docs/sync/tools/test_capture_copy_to_review.py).
 */
type Captured = { status: number; body: any };
const flow = loadSample<Record<string, Captured>>('notifications/_desktop_notices_flow.json');
const mixed = loadSample<Record<string, Captured>>('notifications/_notifications_flow.json');
const reviews = loadSample<Record<string, Captured>>('notifications/_review_notifications_flow.json');
const copies = loadSample<Record<string, Captured>>('notifications/_copy_to_review_flow.json');
// CR-86: a lead passes checked work on to the supervisor (docs/sync/tools/test_capture_version_check.py)
const checks = loadSample<Record<string, Captured>>('production/_version_check_flow.json');
const checked = (checks.supervisor_inbox.body.results as Notification[]).find((n) => n.kind === 'version_checked') as Notification;
const ready = (copies.supervisor_list.body.results as Notification[]).find((n) => n.kind === 'review_media_to_review') as Notification;
const artist = flow.artist_me.body as User;
const lead = flow.lead_me.body as User;
const [approved, retake] = flow.artist_unread.body.results as [Notification, Notification];
const [part] = flow.lead_unread.body.results as [Notification];
const page = (results: Notification[]): MockReply => ({ body: { count: results.length, next: null, previous: null, results } });
const path = (c: MockCall) => new URL(c.url).pathname;
const asksInbox = (c: MockCall) => path(c) === '/api/v1/notifications/' && c.method === 'GET';

class FakeNotice {
  static permission: NotificationPermission = 'granted';
  static answer: NotificationPermission = 'granted';
  static requestPermission = vi.fn(async () => FakeNotice.answer);
  static shown: FakeNotice[] = [];
  onclick: (() => void) | null = null;
  close = vi.fn();
  constructor(
    public title: string,
    public options: NotificationOptions,
  ) {
    FakeNotice.shown.push(this);
  }
}

const Where: React.FC = () => <p aria-label="Location">{useLocation().pathname}</p>;

function mount(user: User, node: React.ReactNode) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false, gcTime: 0 } } });
  render(
    <QueryClientProvider client={client}>
      <AuthContext.Provider value={{ user, refreshUser: vi.fn() } as unknown as AuthContextValue}>
        <MemoryRouter>
          {node}
          <Routes>
            <Route path="*" element={<Where />} />
          </Routes>
        </MemoryRouter>
      </AuthContext.Provider>
    </QueryClientProvider>,
  );
  return client;
}

function inbox(...answers: Notification[][]) {
  return mockFetch((c) => {
    if (asksInbox(c)) return page(answers.length > 1 ? (answers.shift() as Notification[]) : answers[0]);
    if (path(c).endsWith('/read/')) return { body: { ...approved, read_at: approved.created_at } };
    if (path(c).endsWith('/unread-count/')) return { body: { count: 1 } };
    return { status: 404, body: {} };
  });
}

beforeEach(() => {
  localStorage.clear();
  tokenStorage.setTokens({ access: 'a', refresh: 'r' });
  FakeNotice.permission = 'granted';
  FakeNotice.answer = 'granted';
  FakeNotice.shown = [];
  FakeNotice.requestPermission.mockClear();
  vi.stubGlobal('Notification', FakeNotice);
});
afterEach(() => {
  cleanup();
  tokenStorage.clearTokens();
  vi.unstubAllGlobals();
});

describe('which rows make a notice, and what it says', () => {
  it('a task or a version sent back or approved; nothing else in a real inbox', () => {
    expect([approved, retake, part].every(cameBack)).toBe(true);
    const others = (mixed.artist_list.body.results as Notification[]).filter((n) => !cameBack(n));
    expect(others.map((n) => n.kind)).toEqual(expect.arrayContaining(['task_status', 'task_assigned']));
    expect(others.find((n) => n.kind === 'task_status')?.data.to_status).toBe('Pending Review');
    // a review decided Approved is the review's own row, not the artist's work coming back
    const decided = reviews.artist_list_kind_review_decision.body.results[0] as Notification;
    expect(decided.data.to_status).toBe('Approved');
    expect(cameBack(decided)).toBe(false);
  });

  it('names the move and the record, then says who did it and where', () => {
    expect(noticeOf(approved)).toEqual({ title: 'Approved: DSK_SH010_V002', body: `${describeNotification(approved)} (DSK)`, tag: `studiohub-notice-${approved.id}` });
    expect(noticeOf(retake).title).toBe('Sent back: DSK_SH010_V001');
    expect(noticeOf(part).title).toBe('Sent back: DSK_SH010_ANIM_DRAGON');
    expect(noticeOf(part).body).toMatch(/moved your task DSK_SH010_ANIM_DRAGON In Progress → Retake \(DSK\)$/);
  });
});

describe('work ready to review (R1)', () => {
  it('a lead passing checked work on tells the supervisor on the desktop (CR-86)', () => {
    expect(toReview(checked)).toBe(true);
    expect(announced(checked)).toBe(true);
    expect(cameBack(checked)).toBe(false);
    expect(noticeOf(checked).title).toBe(`To review: ${checked.target.code || checked.target.name}`);
  });

  it('the reviewer\'s row makes a notice; the artist\'s own copy-ready row does not', () => {
    expect(toReview(ready)).toBe(true);
    expect(announced(ready)).toBe(true);
    expect(cameBack(ready)).toBe(false);
    const own = Object.values(copies)
      .flatMap((c) => (c.body && Array.isArray(c.body.results) ? (c.body.results as Notification[]) : []))
      .filter((n) => n.kind === 'review_media_ready');
    expect(own.length).toBeGreaterThan(0);
    expect(own.some(announced)).toBe(false);
  });

  it('says it is to review, names the version and the project', () => {
    expect(noticeOf(ready)).toEqual({ title: 'To review: RPR_SH010_COMP_V003', body: `${describeNotification(ready)} (RPR)`, tag: `studiohub-notice-${ready.id}` });
    expect(noticeOf(ready).body).toBe('RPR_SH010_COMP_V003 is ready for you to review (RPR)');
  });

  it('a click opens the version\'s Media tab and marks the row read', async () => {
    desktopNotices.setOn(lead.id, true);
    desktopNotices.setSeen(lead.id, '');
    const { calls } = inbox([ready]);
    mount(lead, <DesktopNotices />);
    await waitFor(() => expect(FakeNotice.shown.map((n) => n.title)).toEqual(['To review: RPR_SH010_COMP_V003']));
    const focus = vi.spyOn(window, 'focus').mockImplementation(() => undefined);
    act(() => FakeNotice.shown[0].onclick?.());
    expect(screen.getByLabelText('Location').textContent).toBe(`/versions/${ready.target.id}`);
    await waitFor(() => expect(calls.some((c) => c.method === 'POST' && path(c) === `/api/v1/notifications/${ready.id}/read/`)).toBe(true));
    focus.mockRestore();
  });
});

describe('the watcher', () => {
  it('only marks where to start on its first answer: rows already waiting are not announced', async () => {
    desktopNotices.setOn(artist.id, true);
    const { calls } = inbox([approved, retake]);
    mount(artist, <DesktopNotices />);
    await waitFor(() => expect(desktopNotices.seen(artist.id)).toBe(approved.created_at));
    expect(FakeNotice.shown).toEqual([]);
    expect(new URL(calls.find(asksInbox)?.url ?? '').searchParams.toString()).toBe('unread=true&page_size=20');
  });

  it('keeps asking every minute while the tab is hidden, unlike the bell', async () => {
    desktopNotices.setOn(artist.id, true);
    inbox([approved]);
    const client = mount(artist, <DesktopNotices />);
    await waitFor(() => expect(desktopNotices.seen(artist.id)).toBe(approved.created_at));
    const [query] = client.getQueryCache().findAll({ queryKey: ['notifications', 'list', 'desktop'], exact: false });
    expect(query?.options).toMatchObject({ refetchInterval: 60_000, refetchIntervalInBackground: true });
  });

  it('announces each row written since, and keeps asking', async () => {
    desktopNotices.setOn(artist.id, true);
    inbox([retake], [approved, retake]);
    const client = mount(artist, <DesktopNotices />);
    await waitFor(() => expect(desktopNotices.seen(artist.id)).toBe(retake.created_at));
    await client.invalidateQueries();
    await waitFor(() => expect(FakeNotice.shown.map((n) => n.title)).toEqual(['Approved: DSK_SH010_V002']));
    expect(FakeNotice.shown[0].options).toEqual({ body: noticeOf(approved).body, tag: noticeOf(approved).tag });
    expect(desktopNotices.seen(artist.id)).toBe(approved.created_at);
  });

  it('a click opens the record, marks the row read and closes the notice', async () => {
    desktopNotices.setOn(lead.id, true);
    desktopNotices.setSeen(lead.id, '');
    const { calls } = inbox([part]);
    mount(lead, <DesktopNotices />);
    await waitFor(() => expect(FakeNotice.shown).toHaveLength(1));
    const focus = vi.spyOn(window, 'focus').mockImplementation(() => undefined);
    act(() => FakeNotice.shown[0].onclick?.());
    expect(screen.getByLabelText('Location').textContent).toBe(`/tasks/${part.target.id}`);
    await waitFor(() => expect(calls.some((c) => c.method === 'POST' && path(c) === `/api/v1/notifications/${part.id}/read/`)).toBe(true));
    expect(FakeNotice.shown[0].close).toHaveBeenCalled();
    expect(focus).toHaveBeenCalled();
    focus.mockRestore();
  });

  it('ignores the other kinds of a real inbox', async () => {
    desktopNotices.setOn(artist.id, true);
    desktopNotices.setSeen(artist.id, '');
    inbox(mixed.artist_list.body.results as Notification[]);
    mount(artist, <DesktopNotices />);
    await waitFor(() => expect(desktopNotices.seen(artist.id)).not.toBe(''));
    expect(FakeNotice.shown.map((n) => n.title)).toEqual([noticeOf(mixed.artist_list_kind_version_status.body.results[0]).title]);
  });

  it('shows the newest three of many, and counts the rest in one more', async () => {
    desktopNotices.setOn(artist.id, true);
    desktopNotices.setSeen(artist.id, '');
    const many = [1, 2, 3, 4, 5].map((i) => ({ ...retake, id: `${retake.id.slice(0, -1)}${i}`, created_at: `2026-12-10T15:0${i}:00Z`, target: { ...retake.target, code: `DSK_SH010_V00${i}` } }));
    inbox(many);
    mount(artist, <DesktopNotices />);
    await waitFor(() => expect(FakeNotice.shown).toHaveLength(4));
    expect(FakeNotice.shown.map((n) => n.title)).toEqual(['Sent back: DSK_SH010_V003', 'Sent back: DSK_SH010_V004', 'Sent back: DSK_SH010_V005', '2 more for you']);
    vi.spyOn(window, 'focus').mockImplementation(() => undefined);
    act(() => FakeNotice.shown[3].onclick?.());
    expect(screen.getByLabelText('Location').textContent).toBe('/notifications');
  });

  it('asks nothing while turned off, or while the browser does not allow notices', async () => {
    const { calls } = inbox([approved]);
    mount(artist, <DesktopNotices />);
    cleanup();
    desktopNotices.setOn(artist.id, true);
    FakeNotice.permission = 'denied';
    mount(artist, <DesktopNotices />);
    await new Promise((r) => setTimeout(r, 20));
    expect(calls.filter(asksInbox)).toEqual([]);
  });
});

describe('the switch on the notifications page', () => {
  const box = () => screen.getByRole('checkbox', { name: 'Tell me on the desktop when my work is sent back or approved, or work is ready for me to review' }) as HTMLInputElement;

  it('asks the browser the first time, and is on once allowed', async () => {
    FakeNotice.permission = 'default';
    desktopNotices.setSeen(artist.id, approved.created_at); // from an earlier time it was on
    mount(artist, <DesktopNoticesSwitch />);
    expect(box().checked).toBe(false);
    fireEvent.click(box());
    await waitFor(() => expect(box().checked).toBe(true));
    expect(FakeNotice.requestPermission).toHaveBeenCalledTimes(1);
    expect(desktopNotices.isOn(artist.id)).toBe(true);
    expect(desktopNotices.seen(artist.id)).toBeNull();

    fireEvent.click(box());
    await waitFor(() => expect(box().checked).toBe(false));
    expect(desktopNotices.isOn(artist.id)).toBe(false);
  });

  it('stays off when the browser is refused, and says how to allow it', async () => {
    FakeNotice.permission = 'default';
    FakeNotice.answer = 'denied';
    mount(artist, <DesktopNoticesSwitch />);
    fireEvent.click(box());
    expect((await screen.findByRole('status')).textContent).toMatch(/blocks notices from StudioHub/);
    expect(box().checked).toBe(false);
    expect(desktopNotices.isOn(artist.id)).toBe(false);
  });

  it('a browser that has none says so and cannot be switched on', () => {
    vi.unstubAllGlobals();
    mount(artist, <DesktopNoticesSwitch />);
    expect(box().disabled).toBe(true);
    expect(screen.getByRole('status').textContent).toBe('This browser cannot show desktop notices.');
  });

  it('is per person: another person in the same browser starts off', () => {
    desktopNotices.setOn(artist.id, true);
    mount(lead, <DesktopNoticesSwitch />);
    expect(box().checked).toBe(false);
  });
});
