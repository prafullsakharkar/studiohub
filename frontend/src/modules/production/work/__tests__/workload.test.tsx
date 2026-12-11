import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { cleanup, render, screen, waitFor } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import type { Task } from '@/api/production/work';
import type { Booking, ResourceRow } from '@/api/scheduling/scheduling';
import { AuthContext } from '@/core/auth/AuthContext';
import type { AuthContextValue } from '@/core/auth/AuthContext';
import { tokenStorage } from '@/core/auth/tokenStorage';
import { mockFetch } from '@/test/fetchMock';
import type { MockReply } from '@/test/fetchMock';
import { loadSample } from '@/test/samples';
import type { User } from '@/types/identity';
import { MemberSelect } from '../pickers';
import { bookedHours, loadLabel, loadSentence, weekWindow, workloadOf } from '../workload';

// docs/sync/tools/test_capture_signoff_workload.py: the week of Monday 2026-12-14
type Captured = { status: number; body: any };
const flow = loadSample<Record<string, Captured>>('production/_signoff_workload_flow.json');
const lead = flow.me_lead.body as User;
const members = flow.members.body.results as Array<{ user_id: string; name: string }>;
const [ana, ben] = ['Ana', 'Ben'].map((n) => members.find((m) => m.name === n)?.user_id as string);
const open = ['open_tasks_not_started', 'open_tasks_in_progress', 'open_tasks_retake'].flatMap((k) => flow[k].body.results as Task[]);
const resources = flow.resources.body as ResourceRow[];
const bookings = flow.bookings_of_week.body as Booking[];
const UTC_WEEK = { start: new Date('2026-12-14T00:00:00Z'), end: new Date('2026-12-21T00:00:00Z') };
const projectId = open[0].project_id;
const reply = (c: Captured): MockReply => ({ status: c.status, body: c.body });

function backend() {
  return mockFetch((c) => {
    const { pathname, searchParams } = new URL(c.url);
    if (pathname.endsWith('/members/')) return reply(flow.members);
    if (pathname === '/api/v1/tasks/') return reply(flow[`open_tasks_${(searchParams.get('status') ?? '').toLowerCase().replace(' ', '_')}`]);
    if (pathname === '/api/v1/scheduling/resources/') return reply(flow.resources);
    if (pathname === '/api/v1/scheduling/schedules/') return reply(flow.bookings_of_week);
    return { status: 404, body: {} };
  });
}

function show(user: User, value: string, workload = true) {
  return render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <AuthContext.Provider value={{ user, refreshUser: vi.fn() } as unknown as AuthContextValue}>
        <MemberSelect projectId={projectId} value={value} onChange={vi.fn()} label="Assignee" workload={workload} />
      </AuthContext.Provider>
    </QueryClientProvider>
  );
}

beforeEach(() => {
  vi.useFakeTimers({ toFake: ['Date'] });
  vi.setSystemTime(new Date('2026-12-16T12:00:00Z'));
  tokenStorage.setTokens({ access: 'a', refresh: 'r' });
});
afterEach(() => {
  cleanup();
  vi.useRealTimers();
  tokenStorage.clearTokens();
  vi.unstubAllGlobals();
});

describe('the load (L4)', () => {
  it('a week runs from Monday to Monday', () => {
    const { start, end } = weekWindow(new Date(2026, 11, 16, 15));
    expect([start.getDay(), start.getDate(), start.getHours(), end.getDate()]).toEqual([1, 14, 0, 21]);
    expect(weekWindow(new Date(2026, 11, 14, 0, 0)).start.getDate()).toBe(14);
    expect(weekWindow(new Date(2026, 11, 20, 23)).start.getDate()).toBe(14); // Sunday still belongs to it
  });

  it('counts booked time inside the week only, and nothing for Available', () => {
    const hours = bookedHours(bookings, UTC_WEEK);
    const id = (name: string) => resources.find((r) => r.name === name)?.id as string;
    expect(hours.get(id('Ana'))).toBe(12); // 4 + 8; the Available day books nothing
    expect(hours.get(id('Ben'))).toBe(4); // 20:00 to midnight; the 2 h after the week are left out
    // A booking over the start of the week counts from Monday 00:00 only (Ana's first booking, two hours earlier).
    const early = { ...bookings[0], start_time: '2026-12-13T22:00:00Z', end_time: '2026-12-14T02:00:00Z' };
    expect(bookedHours([early], UTC_WEEK).get(early.resource)).toBe(2);
  });

  it('open tasks on the project per person, and hours against the weekly capacity', () => {
    const load = workloadOf(open, resources, bookings, UTC_WEEK);
    expect(load.get(ana)).toEqual({ open: 2, hours: 12, capacity: 40 });
    expect(load.get(ben)).toEqual({ open: 1, hours: 4, capacity: 32 });
    expect(workloadOf(open, null, bookings, UTC_WEEK).get(ana)).toEqual({ open: 2, hours: null, capacity: null });
  });

  it('says it briefly beside a name and in full under the field', () => {
    expect(loadLabel({ open: 2, hours: 12, capacity: 40 })).toBe('2 open · 12 h of 40 h');
    expect(loadLabel({ open: 1, hours: null, capacity: null })).toBe('1 open');
    expect(loadLabel(undefined)).toBe('0 open');
    expect(loadSentence('Ana', { open: 2, hours: 12, capacity: 40 })).toBe('Ana has 2 open tasks on this project and 12 h booked this week, of 40 h.');
    expect(loadSentence('Ben', { open: 1, hours: null, capacity: null })).toBe('Ben has 1 open task on this project.');
  });
});

describe('the assignee picker', () => {
  it('shows each person’s load, and the chosen person’s in full', async () => {
    backend();
    show(lead, ana);
    expect(await screen.findByText('Ana has 2 open tasks on this project and 12 h booked this week, of 40 h.')).toBeTruthy();
  });

  it('without schedule.view, only the open tasks, and the planner is not asked', async () => {
    const { calls } = backend();
    show({ ...lead, permissions: lead.permissions.filter((c) => c !== 'schedule.view') } as User, ben);
    expect(await screen.findByText('Ben has 1 open task on this project.')).toBeTruthy();
    expect(calls.some((c) => new URL(c.url).pathname.startsWith('/api/v1/scheduling/'))).toBe(false);
  });

  it('asks nothing extra where no load is wanted', async () => {
    const { calls } = backend();
    show(lead, ana, false);
    await waitFor(() => expect(calls.some((c) => c.url.includes('/members/'))).toBe(true));
    expect(calls.filter((c) => !c.url.includes('/members/'))).toEqual([]);
    expect(screen.queryByText(/open task/)).toBeNull();
  });
});
