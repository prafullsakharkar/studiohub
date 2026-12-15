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
import { apiRequestsConfig, backgroundJobsConfig, changeLogsConfig, errorLogsConfig, jobDuration } from '../viewer/configs';
import { AuditWorkspacePage } from '../pages/AuditWorkspacePage';
import { JobsWorkspacePage } from '../pages/JobsWorkspacePage';
import { SystemLogsWorkspacePage } from '../pages/SystemLogsWorkspacePage';
import { LogListPage } from '../viewer/LogListPage';
import { chooseValue } from '@/test/select';

type Captured = { status: number; body: any };
const flow = loadSample<Record<string, Captured>>('audit/_audit_flow.json');
const auth = loadSample('identity/_auth_flow.json');
const superuser = auth.me_admin.body as unknown as User;
const artist = auth.me_artist.body as unknown as User;

const reply = (c: Captured): MockReply => ({ status: c.status, body: c.body });
const path = (c: MockCall) => new URL(c.url).pathname;
const q = (c: MockCall) => Object.fromEntries(new URL(c.url).searchParams);

function renderPage(ui: React.ReactElement, user: User) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false, gcTime: 0 } } });
  render(
    <QueryClientProvider client={client}>
      <AuthContext.Provider value={{ user, refreshUser: vi.fn(), can: () => true } as unknown as AuthContextValue}>
        <MemoryRouter>{ui}</MemoryRouter>
      </AuthContext.Provider>
    </QueryClientProvider>
  );
}

beforeEach(() => tokenStorage.setTokens({ access: 'a', refresh: 'r' }));
afterEach(() => {
  cleanup();
  tokenStorage.clearTokens();
  vi.unstubAllGlobals();
});

describe('change log page', () => {
  it('lists changes with the actor and opens the before/after diff', async () => {
    const { calls } = mockFetch(() => reply(flow.changelogs_all));
    renderPage(<LogListPage config={changeLogsConfig} />, superuser);
    const rows = flow.changelogs_all.body.results as Array<{ id: string; change_type: string; target_type: string; target_name: string }>;
    const first = rows[0];
    expect(await screen.findByRole('table', { name: 'Change log' })).toBeTruthy();
    expect(path(calls[0])).toBe('/api/v1/audit/change-logs/');
    expect(q(calls[0])).toMatchObject({ page: '1', page_size: '25' });

    fireEvent.click(screen.getAllByRole('button', { name: /^Details of/ })[0]);
    const dialog = await screen.findByRole('dialog');
    expect(within(dialog).getByRole('table', { name: /Changes in/ })).toBeTruthy();
    expect(first).toBeTruthy();
  });

  it('sends the route’s own filter names and the created_at window', async () => {
    const { calls } = mockFetch(() => reply(flow.changelogs_all));
    renderPage(<LogListPage config={changeLogsConfig} />, superuser);
    await screen.findByRole('table', { name: 'Change log' });

    chooseValue(screen.getByLabelText('Filter by change'), 'update');
    await waitFor(() => expect(calls.some((c) => q(c).change_type === 'update')).toBe(true));

    const typeFilter = screen.getByLabelText('Filter by record type');
    fireEvent.change(typeFilter, { target: { value: 'Department' } });
    fireEvent.keyDown(typeFilter, { key: 'Enter' });
    await waitFor(() => expect(calls.some((c) => q(c).target_type === 'Department')).toBe(true));

    fireEvent.change(screen.getByLabelText('From'), { target: { value: '2026-10-01' } });
    fireEvent.change(screen.getByLabelText('To'), { target: { value: '2026-10-31' } });
    await waitFor(() => expect(calls.some((c) => q(c).created_at__gte === '2026-10-01' && q(c).created_at__lte === '2026-10-31')).toBe(true));
  });

  it('says the API refused when the caller lacks audit.view (403)', async () => {
    mockFetch(() => reply(flow.artist_changelogs));
    renderPage(<LogListPage config={changeLogsConfig} />, artist);
    expect((await screen.findAllByText(/permission/i)).length).toBeGreaterThan(0);
  });
});

describe('api requests', () => {
  it('filters by method and status code on the server', async () => {
    const { calls } = mockFetch(() => reply(flow.api_requests));
    renderPage(<LogListPage config={apiRequestsConfig} />, superuser);
    await screen.findByRole('table', { name: 'API requests' });
    chooseValue(screen.getByLabelText('Filter by method'), 'PATCH');
    await waitFor(() => expect(calls.some((c) => q(c).method === 'PATCH')).toBe(true));
  });
});

describe('background jobs (CR-97) and error log actions', () => {
  const tasks = loadSample<Record<string, Captured>>('audit/_task_jobs_cr97_flow.json');
  const rows = tasks.tasks_list.body.results as Array<Record<string, unknown>>;

  it('lists each task by name with how it ended, and offers no Retry or Cancel', async () => {
    const { calls } = mockFetch(() => ({ body: tasks.tasks_list.body }));
    renderPage(<LogListPage config={backgroundJobsConfig} />, superuser);
    const table = await screen.findByRole('table', { name: 'Background jobs' });
    for (const name of ['production.process_review_media', 'exports.render_package', 'audit.purge']) {
      expect(within(table).getByText(name)).toBeTruthy();
    }
    expect(within(table).getByText('OSError: No space left on device writing EXP-0001')).toBeTruthy();
    expect(screen.queryByRole('button', { name: /^(Retry|Cancel job)/ })).toBeNull();
    expect(calls.every((c) => c.method === 'GET')).toBe(true);
    expect(rows.map((r) => r.status)).toEqual(['queued', 'failed', 'completed']);
  });

  it('filters by the statuses the backend writes', async () => {
    const { calls } = mockFetch(() => ({ body: tasks.tasks_failed.body }));
    renderPage(<LogListPage config={backgroundJobsConfig} />, superuser);
    await screen.findByRole('table', { name: 'Background jobs' });
    chooseValue(screen.getByLabelText('Filter by status'), 'started');
    await waitFor(() => expect(calls.some((c) => new URL(c.url).searchParams.get('status') === 'started')).toBe(true));
  });

  it('shows how long a job took, and nothing until it has ended', () => {
    const done = rows.find((r) => r.status === 'completed') as { started_at: string; completed_at: string };
    expect(jobDuration(done)).toMatch(/^\d[\d,.]* (ms|s)$/);
    expect(jobDuration({ started_at: '2026-12-15T06:00:00Z', completed_at: '2026-12-15T06:02:05Z' })).toBe('2 min 5 s');
    expect(jobDuration({ started_at: '2026-12-15T06:00:00Z', completed_at: null })).toBe('—');
  });

  it('resolving an error posts to the resolve route', async () => {
    const err = (flow.errors_list.body.results as Array<{ id: string; resolved: boolean; error_type: string; message: string }>)[0];
    const open = { ...err, resolved: false };
    const { calls } = mockFetch((c) => (c.method === 'POST' ? { body: { status: 'resolved' } } : { body: { count: 1, next: null, previous: null, results: [open] } }));
    renderPage(<LogListPage config={errorLogsConfig} />, superuser);
    fireEvent.click(await screen.findByRole('button', { name: /^Resolve / }));
    fireEvent.click(within(await screen.findByRole('dialog')).getByRole('button', { name: 'Resolve' }));
    await waitFor(() => expect(calls.some((c) => c.method === 'POST')).toBe(true));
    expect(path(calls.find((c) => c.method === 'POST')!)).toBe(`/api/v1/audit/error-logs/${open.id}/resolve/`);
  });
});

describe('sorting and the fixed header', () => {
  it('opens newest first, and a header asks the server for its order with newest first among equals', async () => {
    const { calls } = mockFetch(() => reply(flow.api_requests));
    renderPage(<LogListPage config={apiRequestsConfig} />, superuser);
    await screen.findByRole('table', { name: 'API requests' });
    const sorted = (name: string) => screen.getByRole('columnheader', { name }).getAttribute('aria-sort');
    expect(q(calls[0]).ordering).toBeUndefined(); // the API's own order is newest first
    expect(sorted('When')).toBe('descending');

    fireEvent.click(screen.getByRole('button', { name: 'Status' }));
    await waitFor(() => expect(q(calls[calls.length - 1]).ordering).toBe('status_code,-created_at'));
    expect(sorted('Status')).toBe('ascending');
    expect(sorted('When')).toBeNull();
    fireEvent.click(screen.getByRole('button', { name: 'Status' }));
    await waitFor(() => expect(q(calls[calls.length - 1]).ordering).toBe('-status_code,-created_at'));

    fireEvent.click(screen.getByRole('button', { name: 'When' }));
    await waitFor(() => expect(q(calls[calls.length - 1]).ordering).toBe('created_at'));
    // The user shown is not a field the API orders by.
    expect(screen.queryByRole('button', { name: 'User' })).toBeNull();
  });

  it('turns every field of a two-part column around', async () => {
    const { calls } = mockFetch(() => reply(flow.changelogs_all));
    renderPage(<LogListPage config={changeLogsConfig} />, superuser);
    await screen.findByRole('table', { name: 'Change log' });
    fireEvent.click(screen.getByRole('button', { name: 'Record' }));
    fireEvent.click(screen.getByRole('button', { name: 'Record' }));
    await waitFor(() => expect(q(calls[calls.length - 1]).ordering).toBe('-target_type,-target_name,-created_at'));
  });

  // jsdom has no layout: a flex column around the page is what lets it shrink to the screen (src/index.css).
  it.each([
    ['System logs', <SystemLogsWorkspacePage key="s" />],
    ['Audit', <AuditWorkspacePage key="a" />],
    ['Jobs', <JobsWorkspacePage key="j" />],
  ])('%s: the tab’s page sits in a flex column, so its table scrolls and not the screen', async (_name, page) => {
    const sample = { '/api/v1/audit/api-requests/': flow.api_requests, '/api/v1/audit/background-jobs/': flow.jobs_list } as Record<string, Captured>;
    mockFetch((c) => reply(sample[path(c)] ?? flow.changelogs_all));
    renderPage(page, superuser);
    const root = (await screen.findByRole('heading', { level: 1 })).closest('.page-fill') as HTMLElement;
    expect([...(root.parentElement as HTMLElement).classList]).toEqual(expect.arrayContaining(['flex', 'flex-col', 'flex-1', 'min-h-0']));
  });
});
