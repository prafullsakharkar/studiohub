import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import type React from 'react';
import { MemoryRouter } from 'react-router-dom';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { AuthContext } from '@/core/auth/AuthContext';
import type { AuthContextValue } from '@/core/auth/AuthContext';
import { tokenStorage } from '@/core/auth/tokenStorage';
import { formatDate } from '@/core/locale/studioLocale';
import { mockFetch } from '@/test/fetchMock';
import type { MockCall, MockReply } from '@/test/fetchMock';
import { loadSample } from '@/test/samples';
import type { User } from '@/types/identity';
import { useProductionStore } from '@/core/production/useProductionStore';
import { ClientDeliveryHealth } from '../components/ClientDeliveryHealth';
import { DashboardHeader } from '../components/DashboardHeader';
import { DashboardEmptyState } from '../components/DashboardEmptyState';
import { DashboardWidget } from '../components/DashboardWidget';
import { ProjectKpiHud } from '../components/ProjectKpiHud';
import { ScheduleMilestonesWidget } from '../components/ScheduleMilestonesWidget';
import { UpcomingOverdueWidget } from '../components/UpcomingOverdueWidget';
import { ProjectDashboardPage } from '../pages/ProjectDashboardPage';
import type { ProjectDashboardData } from '../types';
import { milestoneState, upcomingDeliveryItems } from '../utils/dashboardMetrics';

type Captured = { status: number; body: any };
const flow = loadSample<Record<string, Captured>>('dashboards/_flow.json');
const auth = loadSample('identity/_auth_flow.json');
const artist = auth.me_artist.body as unknown as User;
const withCodes = (...codes: string[]) => ({ ...artist, permissions: [...artist.permissions, ...codes] }) as User;
const dash = flow.dashboard.body as ProjectDashboardData;
/** A signed-in user who may not view the schedule. */
const plain = { ...artist, permissions: artist.permissions.filter((p) => !p.startsWith('schedule.')) } as User;
const items = (key: string): any[] => flow[key].body.items ?? flow[key].body;
const bare = (list: any[]): MockReply => ({ status: 200, body: list });
const path = (c: MockCall) => new URL(c.url).pathname;

function renderWith(ui: React.ReactElement, user: User = artist) {
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false, gcTime: 0 } } })}>
      <AuthContext.Provider value={{ user, refreshUser: vi.fn() } as unknown as AuthContextValue}>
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

describe('deliveries', () => {
  // the captured project: a Draft due in the future, a Draft past its date and a Cancelled one past its date
  const deliveries = dash.deliveries;

  it('the server leaves a cancelled past-due delivery out of late (CR-31), so the screens show its figures as they are', () => {
    expect(deliveries).toMatchObject({ total: 3, late: 1, upcoming: 1, delivered: 0 });
  });
  it('upcoming items leave out cancelled, delivered and past-due ones', () => {
    expect(upcomingDeliveryItems(deliveries, new Date('2026-10-30T12:00:00Z')).map((d) => d.title)).toEqual(['Upcoming delivery']);
  });
  it('the delivery tiles and the KPI card show the counted figures', () => {
    const now = vi.useFakeTimers({ toFake: ['Date'] });
    vi.setSystemTime(new Date('2026-10-30T12:00:00Z'));
    renderWith(<ClientDeliveryHealth deliveries={deliveries} projectId="p" />);
    const late = screen.getByText('Late').parentElement as HTMLElement;
    expect(within(late).getByText('1')).toBeTruthy(); // the server's figure: the cancelled one is not counted
    cleanup();
    renderWith(<ProjectKpiHud summary={dash.summary} projectId="p" />);
    expect(screen.getByText('1 Late')).toBeTruthy();
    now.useRealTimers();
  });
  it('someone without delivery.view sees no delivery panel, KPI card or upcoming turnovers; the rest stays (CR-53)', () => {
    // The captured artist predates CR-53 and still holds delivery.view; a seeded artist no longer does.
    expect(artist.permissions).toContain('delivery.view');
    const noDeliveries = { ...artist, permissions: artist.permissions.filter((p) => p !== 'delivery.view') } as User;
    const now = vi.useFakeTimers({ toFake: ['Date'] });
    vi.setSystemTime(new Date('2026-10-30T12:00:00Z'));

    renderWith(<ClientDeliveryHealth deliveries={deliveries} projectId="p" />, noDeliveries);
    expect(document.getElementById('dashboard-client-deliveries')).toBeNull();
    cleanup();
    renderWith(<ProjectKpiHud summary={dash.summary} projectId="p" />, noDeliveries);
    expect(screen.queryByText('Client Deliveries')).toBeNull();
    expect(screen.getByText('Sequence Shots')).toBeTruthy();
    cleanup();
    renderWith(<UpcomingOverdueWidget tasks={dash.tasks} deliveries={deliveries} />, noDeliveries);
    expect(screen.queryByText('Upcoming Client Turnovers')).toBeNull();
    expect(document.getElementById('dashboard-upcoming-overdue')).toBeTruthy();
    cleanup();

    renderWith(<UpcomingOverdueWidget tasks={dash.tasks} deliveries={deliveries} />);
    expect(screen.getByText('Upcoming Client Turnovers')).toBeTruthy();
    expect(screen.getByText('DLV-DSH-0001')).toBeTruthy(); // the upcoming turnover, by its package code
    cleanup();
    renderWith(<ProjectKpiHud summary={dash.summary} projectId="p" />);
    expect(screen.getByText('Client Deliveries')).toBeTruthy();
    now.useRealTimers();
  });
});

describe('the watchlist', () => {
  it('lists the unfinished overdue task and the blocked one, not Approved tasks past their date (the server’s flag agrees with its count, CR-31)', () => {
    vi.useFakeTimers({ toFake: ['Date'] });
    vi.setSystemTime(new Date('2026-10-30T12:00:00Z'));
    renderWith(<UpcomingOverdueWidget tasks={dash.tasks} deliveries={dash.deliveries} />);
    const section = screen.getByText(/Attention Needed/).closest('div')!.parentElement as HTMLElement;
    expect(within(section).getByText('Task 2')).toBeTruthy(); // in progress, past its date
    expect(within(section).queryByText('Task 6')).toBeNull(); // approved
    expect(within(section).queryByText('Task 7')).toBeNull();
    expect(within(section).getByText('Task 4')).toBeTruthy(); // blocked
    vi.useRealTimers();
  });
});

describe('the production widget', () => {
  it('shows the server’s weighted overall progress with its method, and no invented health index', () => {
    renderWith(<DashboardWidget summary={dash.summary} tasksData={dash.tasks} production={dash.production} shotsData={dash.shots} projectId="p" />);
    expect(screen.queryByText('Health Index')).toBeNull();
    const tile = screen.getByText('Overall Progress').parentElement as HTMLElement;
    expect(within(tile).getByText(`${dash.production.overall_progress_pct}%`).getAttribute('title')).toBe(dash.production.methodology_note);
  });
});

describe('the velocity trend (CR-69)', () => {
  const cr69 = loadSample<Record<string, Captured>>('dashboards/_velocity_cr69.json');
  const velocity = cr69.dashboard.body.velocity as NonNullable<ProjectDashboardData['velocity']>;
  const openTab = (v?: ProjectDashboardData['velocity']) => {
    renderWith(<DashboardWidget summary={dash.summary} tasksData={dash.tasks} production={dash.production} shotsData={dash.shots} projectId="p" velocity={v} />);
    fireEvent.click(screen.getByRole('button', { name: /Velocity Trend/ }));
  };
  const cells = () =>
    within(screen.getByRole('table', { name: 'Tasks approved per week' }))
      .getAllByRole('row')
      .slice(1)
      .map((row) => within(row).getAllByRole('cell')[1].textContent);

  it('shows the server’s weeks, with no record before the first status change and this week marked', () => {
    openTab(velocity);
    // the record starts 8 weeks ago: the three weeks that ended before that week have no record, not a zero
    expect(cells()).toEqual(['no record', 'no record', 'no record', '0', '0', '2', '0', '0', '1', '0', '0', '1']);
    expect(screen.getByText(`Recorded since ${formatDate(velocity.since)}`)).toBeTruthy();
    expect(screen.getByText(/\(this week\)$/)).toBeTruthy();
    expect(screen.queryByText('Velocity history is unavailable')).toBeNull();
  });
  it('a project with no task status change yet says so, with no chart', () => {
    openTab(cr69.dashboard_empty.body.velocity);
    expect(screen.getByText('No task has been approved in StudioHub yet in this project')).toBeTruthy();
    expect(screen.queryByRole('table', { name: 'Tasks approved per week' })).toBeNull();
  });
  it('the page passes the payload’s velocity to the tab', async () => {
    const body = cr69.dashboard.body;
    mockFetch((c) => (path(c).endsWith('/dashboard/') ? { status: 200, body } : bare([])));
    useProductionStore.setState({ activeProjectId: body.project.id });
    renderWith(<ProjectDashboardPage />, auth.me_admin.body as unknown as User);
    fireEvent.click(await screen.findByRole('button', { name: /Velocity Trend/ }));
    expect(cells()).toContain('2');
    useProductionStore.setState({ activeProjectId: null });
  });
  it('a server without CR-69 keeps the unavailable message', () => {
    openTab(undefined);
    expect(screen.getByText('Velocity history is unavailable')).toBeTruthy();
  });
});

describe('milestones', () => {
  const real = flow.project_schedule.body.milestones.map((m: any) => ({ id: m.id, name: m.name, due_date: m.date, status: m.status, project_code: 'DSH' }));

  it('lists the project’s own milestones from Scheduling (the payload now carries the same ones, CR-30)', async () => {
    const { calls } = mockFetch((c) => (path(c) === '/api/v1/scheduling/milestones/' ? bare(real) : bare([])));
    renderWith(<ScheduleMilestonesWidget schedule={dash.schedule} projectId="p-1" />, withCodes('schedule.view'));
    expect(await screen.findByText('Turnover')).toBeTruthy();
    expect(screen.getByText('Previs lock')).toBeTruthy();
    expect(dash.schedule.milestones.map((m: any) => m.name).sort()).toEqual(real.map((m: any) => m.name).sort());
    expect(new URL(calls.find((c) => path(c) === '/api/v1/scheduling/milestones/')!.url).searchParams.get('project_id')).toBe('p-1');
  });
  it('asks nothing of someone who cannot view the schedule, and says so', async () => {
    const { calls } = mockFetch(() => bare([]));
    renderWith(<ScheduleMilestonesWidget schedule={dash.schedule} projectId="p-1" />, plain);
    expect(screen.getByText(/visible to people who can view the schedule/)).toBeTruthy();
    await new Promise((resolve) => setTimeout(resolve, 50)); // a request, if one is made, is made by now
    expect(calls.filter((c) => path(c).includes('/scheduling/'))).toHaveLength(0);
  });
  it('says plainly when there are none and offers to add one', async () => {
    mockFetch(() => bare([]));
    renderWith(<ScheduleMilestonesWidget schedule={dash.schedule} projectId="p-1" />, withCodes('schedule.view'));
    expect(await screen.findByText(/no milestones yet/)).toBeTruthy();
    expect(screen.getByRole('link', { name: 'Add one' }).getAttribute('href')).toBe('/scheduling/milestones/new?project_id=p-1');
  });
  it('a pending milestone past its date is overdue; a completed one never is', () => {
    const now = new Date('2026-10-30T12:00:00Z');
    expect(milestoneState({ status: 'Pending', due_date: '2026-10-18' }, now)).toBe('overdue');
    expect(milestoneState({ status: 'Completed', due_date: '2026-10-18' }, now)).toBe('completed');
    expect(milestoneState({ status: 'In Progress', due_date: '2026-11-09' }, now)).toBe('in_progress');
    expect(milestoneState({ status: 'Pending', due_date: '2026-11-09' }, now)).toBe('upcoming');
    expect(milestoneState({ status: 'Pending', due_date: '2026-10-30' }, now)).toBe('upcoming'); // due today is not late yet
  });
});

describe('the home dashboard without a project', () => {
  it('shows the studio overview from the analytics routes: the figures the server gave, departments with their share, and no render-farm or storage meter', async () => {
    const { calls } = mockFetch((c) => (path(c) === '/api/v1/analytics/kpis/' ? { status: 200, body: flow.analytics_kpis.body } : bare(items('analytics_departments'))));
    renderWith(<DashboardEmptyState />);
    const overview = await screen.findByRole('region', { name: 'Studio overview' });
    const k = flow.analytics_kpis.body;
    await screen.findByText('Active projects');
    const tile = (label: string) => screen.getByText(label).parentElement as HTMLElement;
    expect(within(tile('Active projects')).getByText(String(k.total_active_projects))).toBeTruthy();
    expect(within(tile('Shots')).getByText(String(k.total_shots))).toBeTruthy();
    expect(within(tile('Approval rate')).getByText(`${k.approval_rate_percentage}%`)).toBeTruthy();
    expect(await within(overview).findByText('Compositing')).toBeTruthy();
    expect(within(overview).getByText('1 of 4 · 25%')).toBeTruthy();
    expect(within(overview).queryByText(/render|storage/i)).toBeNull();
    expect(calls.map(path).sort()).toEqual(['/api/v1/analytics/departments/', '/api/v1/analytics/kpis/']);
    await waitFor(() => expect(screen.queryByText(/studio figures could not/i)).toBeNull());
  });
  it('says plainly when no task has a department', async () => {
    mockFetch((c) => (path(c) === '/api/v1/analytics/kpis/' ? { status: 200, body: flow.analytics_kpis_empty.body } : bare([])));
    renderWith(<DashboardEmptyState />);
    expect(await screen.findByText('No task has a department yet.')).toBeTruthy();
  });
});

describe('the header', () => {
  it('links to the project’s shots and tasks, and has no create buttons', () => {
    renderWith(<DashboardHeader project={dash.project} isFetching={false} onRefresh={vi.fn()} />);
    expect(screen.getByRole('link', { name: 'Shot Matrix' }).getAttribute('href')).toBe(`/shots?project=${dash.project.id}`);
    expect(screen.getByRole('link', { name: 'Task Matrix' }).getAttribute('href')).toBe(`/tasks?project=${dash.project.id}`);
    expect(screen.queryByText(/Create (Shot|Task)/)).toBeNull();
  });
});
