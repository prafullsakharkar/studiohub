import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import type React from 'react';
import { MemoryRouter, Route, Routes, useLocation } from 'react-router-dom';
import { afterEach, beforeEach, describe, expect, it } from 'vitest';
import type { NotificationPreferences, NotificationSummary } from '@/api/notifications/notifications';
import { NOTIFICATIONPREFERENCES_KEYS, NOTIFICATIONSUMMARY_KEYS, SUMMARYCAMEBACK_KEYS, SUMMARYDUE_KEYS } from '@/api/notifications/notificationsRowKeys';
import { tokenStorage } from '@/core/auth/tokenStorage';
import { formatDate } from '@/core/locale/studioLocale';
import { mockFetch } from '@/test/fetchMock';
import type { MockReply } from '@/test/fetchMock';
import { loadSample } from '@/test/samples';
import { DailySummarySwitch } from '@/modules/notifications/DailySummarySwitch';
import { isQuiet, TodaySummary } from '../TodaySummary';

/**
 * CR-85: My Work's Today card and the daily summary switch, served from
 * docs/sync/samples/notifications/_daily_summary_flow.json (docs/sync/tools/test_capture_daily_summary.py).
 */
type Captured = { status: number; body: any };
const flow = loadSample<Record<string, Captured>>('notifications/_daily_summary_flow.json');
const artist = flow.artist_summary.body as NotificationSummary;
const supervisor = flow.supervisor_summary.body as NotificationSummary;
const quiet = flow.lead_summary_quiet.body as NotificationSummary;
const keys = (o: object) => Object.keys(o).sort();

const Where: React.FC = () => <p aria-label="Location">{useLocation().pathname}</p>;

function mount(node: React.ReactNode) {
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false, gcTime: 0 }, mutations: { retry: false } } })}>
      <MemoryRouter>
        {node}
        <Routes>
          <Route path="*" element={<Where />} />
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

const serve = (answer: MockReply) => mockFetch((c) => (new URL(c.url).pathname === '/api/v1/notifications/summary/' ? answer : { status: 404, body: {} }));

beforeEach(() => tokenStorage.setTokens({ access: 'a', refresh: 'r' }));
afterEach(() => {
  cleanup();
  tokenStorage.clearTokens();
});

describe('the captured answers (C-117)', () => {
  it('have exactly the pinned keys', () => {
    expect(keys(artist)).toEqual(keys(NOTIFICATIONSUMMARY_KEYS));
    expect(keys(artist.came_back[0])).toEqual(keys(SUMMARYCAMEBACK_KEYS));
    expect(keys(artist.due[0])).toEqual(keys(SUMMARYDUE_KEYS));
    expect(keys(flow.artist_preferences.body)).toEqual(keys(NOTIFICATIONPREFERENCES_KEYS));
    expect(flow.artist_preferences.body.daily_summary).toBe(false);
    expect(flow.artist_turns_summary_on.body.daily_summary).toBe(true);
    expect(flow.artist_empty_change_400.status).toBe(400);
  });

  it('the e-mail names codes, statuses and dates, nothing more', () => {
    const email = flow.email_to_artist?.body as { subject: string; body: string } | undefined;
    if (!email) return; // captured on a weekend: no e-mail step
    expect(email.subject).toBe('StudioHub: 1 back, 1 due today');
    expect(email.body).toContain(`- ${artist.came_back[0].code} (${artist.came_back[0].project_code}): Retake`);
    expect(email.body).toContain(`- ${artist.due[0].code} (${artist.due[0].project_code}): due today, In Progress`);
  });
});

describe("My Work's Today card", () => {
  it('counts what came back and what is due, and links what came back to its record', async () => {
    serve({ body: artist });
    mount(<TodaySummary project="P1" />);
    const card = within(await screen.findByRole('region', { name: 'Today' }));
    expect(card.getByText('1 came back')).toBeTruthy();
    expect(card.getByText('1 due today')).toBeTruthy();
    expect(card.queryByText(/overdue|to review|unread/)).toBeNull();
    const back = within(card.getByRole('list', { name: 'Came back' }));
    expect(back.getByText('Sent back')).toBeTruthy();
    fireEvent.click(back.getByRole('link', { name: artist.came_back[0].code }));
    expect(screen.getByLabelText('Location').textContent).toBe(`/versions/${artist.came_back[0].id}`);
  });

  it('lists what is overdue with its date and links it; an approval says so; a task opens its page', async () => {
    const late = { ...artist.due[0], due_date: '2026-12-01' };
    serve({ body: { ...artist, came_back: [{ ...artist.came_back[0], type: 'task', status: 'Approved' }], due: [late] } });
    mount(<TodaySummary project="P1" />);
    const card = within(await screen.findByRole('region', { name: 'Today' }));
    expect(card.getByText('1 overdue')).toBeTruthy();
    expect(card.queryByText(/due today/)).toBeNull();
    const overdue = within(card.getByRole('list', { name: 'Overdue' }));
    expect(overdue.getByText(`due ${formatDate(new Date(2026, 11, 1))}`)).toBeTruthy();
    expect(overdue.getByRole('link', { name: late.code }).getAttribute('href')).toBe(`/tasks/${late.id}`);
    const back = within(card.getByRole('list', { name: 'Came back' }));
    expect(back.getByText('Approved')).toBeTruthy();
    expect(back.getByRole('link').getAttribute('href')).toBe(`/tasks/${artist.came_back[0].id}`);
  });

  it('versions to review open Dailies, unread notes the inbox', async () => {
    serve({ body: { ...supervisor, notes: 2 } });
    mount(<TodaySummary project="P1" />);
    const card = within(await screen.findByRole('region', { name: 'Today' }));
    expect(card.getByRole('link', { name: '1 to review' }).getAttribute('href')).toBe('/dailies');
    expect(card.getByRole('link', { name: '2 unread notes' }).getAttribute('href')).toBe('/notifications');
  });

  it('is left out on a quiet day, or when it cannot be read', async () => {
    expect(isQuiet(quiet)).toBe(true);
    expect(isQuiet(artist)).toBe(false);
    const { calls } = serve({ body: quiet });
    mount(<TodaySummary project="P1" />);
    await waitFor(() => expect(calls).toHaveLength(1));
    expect(screen.queryByRole('region', { name: 'Today' })).toBeNull();
    cleanup();
    const refused = serve({ status: 500, body: {} });
    mount(<TodaySummary project="P1" />);
    await waitFor(() => expect(refused.calls).toHaveLength(1));
    expect(screen.queryByRole('region', { name: 'Today' })).toBeNull();
  });
});

describe("CR-95: the toolbar's project (C-127)", () => {
  // docs/sync/samples/notifications/_summary_project_flow.json (docs/sync/tools/test_capture_summary_project.py): an
  // artist with a task due today on Alpha and on Bravo, and a version sent back on Alpha.
  const byProject = loadSample<Record<string, Captured>>('notifications/_summary_project_flow.json');
  const alpha = byProject.artist_summary_alpha.body as NotificationSummary;
  const bravo = byProject.artist_summary_bravo.body as NotificationSummary;
  const every = byProject.artist_summary_every_project.body as NotificationSummary;

  it('the captured answers keep the pinned keys, one project at a time; one not theirs is empty; a bad value is 400', () => {
    for (const body of [alpha, bravo, every, byProject.artist_summary_not_their_project.body]) expect(keys(body)).toEqual(keys(NOTIFICATIONSUMMARY_KEYS));
    expect(alpha.due.map((t) => t.project_code)).toEqual(['ALP']);
    expect(bravo.due.map((t) => t.project_code)).toEqual(['BRV']);
    expect(every.due.map((t) => t.project_code).sort()).toEqual(['ALP', 'BRV']);
    expect(isQuiet(byProject.artist_summary_not_their_project.body)).toBe(true);
    expect(byProject.artist_summary_bad_project_400.status).toBe(400);
  });

  it('asks for the project it is given, and asks again for another', async () => {
    const { calls } = mockFetch((c) => {
      const u = new URL(c.url);
      if (u.pathname !== '/api/v1/notifications/summary/') return { status: 404, body: {} };
      return { body: u.searchParams.get('project') === 'bravo' ? bravo : alpha };
    });
    const client = new QueryClient({ defaultOptions: { queries: { retry: false, gcTime: 0 } } });
    const at = (project: string) => (
      <QueryClientProvider client={client}>
        <MemoryRouter>
          <TodaySummary project={project} />
        </MemoryRouter>
      </QueryClientProvider>
    );
    const { rerender } = render(at('alpha'));
    const card = () => within(screen.getByRole('region', { name: 'Today' }));
    await waitFor(() => expect(card().getByRole('link', { name: alpha.came_back[0].code })).toBeTruthy());
    expect(card().getByText('1 came back')).toBeTruthy();
    expect(card().getByText('1 due today')).toBeTruthy();
    rerender(at('bravo'));
    await waitFor(() => expect(card().queryByText(/came back/)).toBeNull());
    expect(card().queryByRole('link', { name: alpha.came_back[0].code })).toBeNull();
    expect(card().getByText('1 due today')).toBeTruthy();
    expect(calls.map((c) => new URL(c.url).searchParams.get('project'))).toEqual(['alpha', 'bravo']);
  });
});

describe('the daily summary switch', () => {
  const box = () => screen.getByRole('checkbox', { name: 'E-mail me a summary on working days' }) as HTMLInputElement;
  const prefs = (put: MockReply) =>
    mockFetch((c) => (new URL(c.url).pathname !== '/api/v1/notifications/preferences/' ? { status: 404, body: {} } : c.method === 'PUT' ? put : { body: flow.artist_preferences.body }));

  it('is off until turned on, and saves only the summary', async () => {
    const { calls } = prefs({ body: flow.artist_turns_summary_on.body });
    mount(<DailySummarySwitch />);
    await waitFor(() => expect(box().disabled).toBe(false));
    expect(box().checked).toBe(false);
    fireEvent.click(box());
    await waitFor(() => expect(box().checked).toBe(true));
    expect(calls.find((c) => c.method === 'PUT')?.body).toEqual({ daily_summary: true });
    expect((flow.artist_turns_summary_on.body as NotificationPreferences).muted_kinds).toEqual([]);
  });

  it('turns off again', async () => {
    const { calls } = mockFetch((c) =>
      new URL(c.url).pathname !== '/api/v1/notifications/preferences/' ? { status: 404, body: {} } : { body: c.method === 'PUT' ? flow.artist_preferences.body : flow.artist_turns_summary_on.body },
    );
    mount(<DailySummarySwitch />);
    await waitFor(() => expect(box().checked).toBe(true));
    fireEvent.click(box());
    await waitFor(() => expect(box().checked).toBe(false));
    expect(calls.find((c) => c.method === 'PUT')?.body).toEqual({ daily_summary: false });
  });

  it('says so when the change is refused', async () => {
    prefs({ status: 500, body: {} });
    mount(<DailySummarySwitch />);
    await waitFor(() => expect(box().disabled).toBe(false));
    fireEvent.click(box());
    expect((await screen.findByRole('alert')).textContent).toBe('The change could not be saved.');
    expect(box().checked).toBe(false);
  });
});
