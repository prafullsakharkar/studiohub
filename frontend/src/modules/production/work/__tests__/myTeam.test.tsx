import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { cleanup, render, screen, waitFor, within } from '@testing-library/react';
import type React from 'react';
import { MemoryRouter, Route, Routes, useLocation } from 'react-router-dom';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import type { ProjectMember } from '@/api/production/structure';
import type { Task } from '@/api/production/work';
import { AuthContext } from '@/core/auth/AuthContext';
import type { AuthContextValue } from '@/core/auth/AuthContext';
import { tokenStorage } from '@/core/auth/tokenStorage';
import { useProductionStore } from '@/core/production/useProductionStore';
import { HomeRedirect } from '@/routes/HomeRedirect';
import { mockFetch } from '@/test/fetchMock';
import type { MockCall, MockReply } from '@/test/fetchMock';
import { loadSample } from '@/test/samples';
import { chooseValue } from '@/test/select';
import type { User } from '@/types/identity';
import { chosenDepartment, departmentsOf, isOverdue, teamMemberships, teamOf } from '../myTeam';
import { MyTeamPage } from '../MyTeamPage';

/**
 * L1 My Team, served from docs/sync/samples/production/_my_team_flow.json (docs/sync/tools/test_capture_my_team.py):
 * project TEAM; the lead's membership names Animation; Ana (Animation) has a task in Retake and one overdue In Progress,
 * Ben (Animation) has none, Cara works in Compositing, the lead's own task waits for review, one Animation task has no
 * assignee. Lena's membership names no department, so she reads the members and picks one. The department lead's
 * members answer is CR-92's, from _department_team_flow.json (test_capture_department_team.py, the same project): the
 * members of Animation only (before CR-92 it was 404).
 */
type Captured = { status: number; body: any };
const flow = loadSample<Record<string, Captured>>('production/_my_team_flow.json');
const lead = flow.lead_me.body as User;
const lena = flow.whole_lead_me.body as User;
const members = flow.whole_lead_members.body.results as ProjectMember[];
// CR-92: the department lead's own capture (same project and people, other ids), so its tasks and members agree.
const departmentFlow = loadSample<Record<string, Captured>>('production/_department_team_flow.json');
const departmentLead = departmentFlow.lead_me.body as User;
const departmentProject = departmentLead.project_memberships?.[0]?.project_id as string;
const departmentMembers: Captured = departmentFlow.lead_members;
const departmentTasks: Record<string, Task[]> = {
  Retake: departmentFlow.lead_tasks_retake.body.results,
  'In Progress': departmentFlow.lead_tasks_in_progress.body.results,
  'Not Started': departmentFlow.lead_tasks_not_started.body.results,
  'Pending Review': departmentFlow.lead_tasks_pending_review.body.results,
};
const byStatus: Record<string, Task[]> = {
  Retake: flow.lead_tasks_retake.body.results,
  'In Progress': flow.lead_tasks_in_progress.body.results,
  'Not Started': flow.lead_tasks_not_started.body.results,
  'Pending Review': flow.lead_tasks_pending_review.body.results,
};
const all = Object.values(byStatus).flat();
const project = lead.project_memberships?.[0]?.project_id as string;
// The capture ran on 2026-12-11; Ana's facial animation was due the day before.
const CAPTURED = new Date('2026-12-11T10:00:00');
const page = (results: unknown[]): MockReply => ({ body: { count: results.length, next: null, previous: null, results } });
const url = (c: MockCall) => new URL(c.url);
const asksTasks = (c: MockCall) => url(c).pathname === '/api/v1/tasks/';
const asksMembers = (c: MockCall) => url(c).pathname.endsWith('/members/');

function backend(membersReply: Captured = flow.whole_lead_members, tasks: Record<string, Task[]> = byStatus) {
  return mockFetch((c) => {
    if (asksTasks(c)) return page(tasks[url(c).searchParams.get('status') ?? ''] ?? []);
    if (asksMembers(c)) return { status: membersReply.status, body: membersReply.body };
    return { status: 404, body: {} };
  });
}

const Where: React.FC = () => <p data-testid="where">{useLocation().pathname}</p>;
function show(user: User, element: React.ReactNode) {
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false, gcTime: 0 } } })}>
      <AuthContext.Provider value={{ user, refreshUser: vi.fn() } as unknown as AuthContextValue}>
        <MemoryRouter>
          <Routes>
            <Route path="/" element={element} />
            <Route path="*" element={<Where />} />
          </Routes>
        </MemoryRouter>
      </AuthContext.Provider>
    </QueryClientProvider>,
  );
}

beforeEach(() => {
  vi.useFakeTimers({ toFake: ['Date'] });
  vi.setSystemTime(CAPTURED);
  localStorage.clear();
  tokenStorage.setTokens({ access: 'a', refresh: 'r' });
});
afterEach(() => {
  cleanup();
  tokenStorage.clearTokens();
  vi.useRealTimers();
});

describe('the team, worked out', () => {
  it('people with work, those with something to fix first; the free and the unassigned apart', () => {
    const team = teamOf(all, members, 'animation', '2026-12-11');
    expect(team.people.map((p) => p.name)).toEqual(['Ana Example', 'Lead Example']);
    expect(team.people[0]).toMatchObject({ counts: { fix: 1, working: 1, next: 0, waiting: 0 }, overdue: 1 });
    expect(team.people[0].tasks.map((t) => t.code)).toEqual(['TEAM_SH010_ANIM', 'TEAM_SH010_ANIM_FACE']);
    expect(team.free.map((m) => m.name)).toEqual(['Ben Example']);
    expect(team.unassigned.map((t) => t.code)).toEqual(['TEAM_SH010_CLEANUP']);
  });

  it('orders by what needs the lead, not by name: someone with work to fix or overdue comes first', () => {
    const renamed = all.map((task) => (task.assignee_name === 'Ana Example' ? { ...task, assignee_name: 'Zoe Example' } : task));
    expect(teamOf(renamed, null, 'Animation', '2026-12-11').people.map((p) => p.name)).toEqual(['Zoe Example', 'Lead Example']);
    const toFix = renamed.map((task) => (task.code === 'TEAM_SH010_ANIM_FACE' ? { ...task, due_date: null } : task));
    expect(teamOf(toFix, null, 'Animation', '2026-12-11').people.map((p) => p.name)).toEqual(['Zoe Example', 'Lead Example']);
    const late = renamed.map((task) => (task.code === 'TEAM_SH010_ANIM' ? { ...task, status: 'In Progress' } : task));
    expect(teamOf(late, null, 'Animation', '2026-12-11').people.map((p) => p.name)).toEqual(['Zoe Example', 'Lead Example']);
  });

  it('without the members list nobody is free: they cannot be known', () => {
    expect(teamOf(all, null, 'Animation', '2026-12-11').free).toEqual([]);
  });

  it('overdue is a date before today on work not waiting for review', () => {
    const face = byStatus['In Progress'][0];
    const block = byStatus['Pending Review'][0];
    expect(isOverdue(face, '2026-12-11')).toBe(true);
    expect(isOverdue(face, '2026-12-10')).toBe(false);
    expect(isOverdue({ ...block, due_date: '2026-12-01' }, '2026-12-11')).toBe(false);
  });

  it('departments are those of the project’s active members, once each', () => {
    expect(departmentsOf(members)).toEqual(['Animation', 'Compositing']);
    expect(departmentsOf(members.map((m) => (m.department === 'Compositing' ? { ...m, status: 'suspended' } : m)))).toEqual(['Animation']);
  });

  it('a vendor’s or client’s membership has no team', () => {
    const [own] = lead.project_memberships ?? [];
    expect(teamMemberships({ ...lead, project_memberships: [own, { ...own, project_id: 'other', vendor_id: 'v1' }] })).toEqual([own]);
  });
});

describe('where a lead starts', () => {
  it('on My Team: they plan work as well as do it', () => {
    show(lead, <HomeRedirect />);
    expect(screen.getByTestId('where').textContent).toBe('/my-team');
  });
});

describe('My Team, for a lead whose membership names a department', () => {
  // The toolbar's project: the lead's team is their department on it.
  beforeEach(() => useProductionStore.setState({ activeProjectId: departmentProject }));
  it('asks the department’s open tasks one status at a time, and the members once (CR-92)', async () => {
    const { calls } = backend(departmentMembers, departmentTasks);
    show(departmentLead, <MyTeamPage />);
    await screen.findByRole('region', { name: 'Ana Example' });
    const asked = calls.filter(asksTasks).map((c) => Object.fromEntries(url(c).searchParams));
    expect(asked.map((p) => p.status).sort()).toEqual(['In Progress', 'Not Started', 'Pending Review', 'Retake']);
    expect(asked.every((p) => p.project === departmentProject && p.department === 'Animation' && p.ordering === 'due_date' && p.page_size === '200')).toBe(true);
    expect(calls.filter(asksMembers).map((c) => url(c).pathname)).toEqual([`/api/organizations/projects/${departmentProject}/members/`]);
    expect(screen.getByText('Animation on TEAM')).toBeTruthy();
    // the department is the membership's: no choice is offered
    expect(screen.queryByRole('combobox', { name: 'Department' })).toBeNull();
    // the project's work at risk, for the same project (CR-89)
    expect(screen.getByRole('link', { name: 'Needs attention' }).getAttribute('href')).toBe('/attention');
    expect(screen.queryByRole('combobox', { name: 'Project' })).toBeNull();
  });

  it('shows each person’s work, the figures, the unassigned task, and who in the department is free', async () => {
    backend(departmentMembers, departmentTasks);
    show(departmentLead, <MyTeamPage />);
    const ana = await screen.findByRole('region', { name: 'Ana Example' });
    expect(within(ana).getByText('1 to fix')).toBeTruthy();
    expect(within(ana).getByText('1 overdue')).toBeTruthy();
    expect(within(within(ana).getByRole('list')).getAllByRole('listitem').map((li) => li.getAttribute('aria-label'))).toEqual(['TEAM_SH010_ANIM', 'TEAM_SH010_ANIM_FACE']);
    expect(within(ana).getByRole('link', { name: 'TEAM_SH010_ANIM' }).getAttribute('href')).toBe(`/tasks/${departmentTasks.Retake[0].id}`);
    expect(within(ana).getByText(/Overdue/)).toBeTruthy();
    const regions = screen.getAllByRole('region').map((r) => r.getAttribute('aria-label'));
    expect(regions.indexOf('Ana Example')).toBeLessThan(regions.indexOf('Lead Example'));
    expect(within(screen.getByRole('region', { name: 'Lead Example' })).getByText('1 waiting for review')).toBeTruthy();
    const figure = (label: string) => screen.getByText(label, { selector: 'p' }).previousElementSibling?.textContent;
    expect([figure('People with work'), figure('To fix'), figure('Overdue'), figure('Waiting for review'), figure('Not assigned')]).toEqual(['2', '1', '1', '1', '1']);
    expect(within(screen.getByRole('region', { name: 'Not assigned' })).getByRole('listitem', { name: 'TEAM_SH010_CLEANUP' })).toBeTruthy();
    expect(within(screen.getByRole('region', { name: 'Free' })).getByText('Ben Example: no open task.')).toBeTruthy();
    expect(screen.queryByText(/Only people with open tasks are listed/)).toBeNull();
  });

  it('with nobody free, says everyone in the department has open work', async () => {
    const busy = departmentMembers.body.results.filter((m: ProjectMember) => m.name !== 'Ben Example');
    backend({ status: 200, body: { count: busy.length, results: busy } }, departmentTasks);
    show(departmentLead, <MyTeamPage />);
    const free = await screen.findByRole('region', { name: 'Free' });
    expect(free.textContent).toContain('Everyone in Animation has open work.');
  });

  it('while the members are on their way, claims nobody is free', async () => {
    let answer: (reply: MockReply) => void = () => {};
    const held = new Promise<MockReply>((resolve) => {
      answer = resolve;
    });
    const { calls } = mockFetch((c) => {
      if (asksTasks(c)) return page(departmentTasks[url(c).searchParams.get('status') ?? ''] ?? []);
      if (asksMembers(c)) return held;
      return { status: 404, body: {} };
    });
    show(departmentLead, <MyTeamPage />);
    // the four task lists have answered; the page still waits for the members before saying who is free
    await waitFor(() => expect(calls.filter(asksTasks)).toHaveLength(4));
    await new Promise((settle) => setTimeout(settle, 50));
    expect(screen.queryByRole('region', { name: 'Free' })).toBeNull();
    expect(screen.queryByRole('region', { name: 'Ana Example' })).toBeNull();
    answer({ body: departmentMembers.body });
    expect(within(await screen.findByRole('region', { name: 'Free' })).getByText('Ben Example: no open task.')).toBeTruthy();
  });

  it('when the members cannot be read, says so and offers to try again', async () => {
    backend({ status: 500, body: { detail: 'down' } }, departmentTasks);
    show(departmentLead, <MyTeamPage />);
    expect(await screen.findByRole('button', { name: /try again|retry/i })).toBeTruthy();
    expect(screen.queryByRole('region', { name: 'Free' })).toBeNull();
  });
});

describe('My Team, for a lead of the whole project', () => {
  beforeEach(() => useProductionStore.setState({ activeProjectId: lena.project_memberships?.[0]?.project_id ?? null }));
  it('reads the members, asks for a department when there are several, then shows it with who is free', async () => {
    const { calls } = backend();
    show(lena, <MyTeamPage />);
    expect(await screen.findByText('Choose your department to see its people and their work.')).toBeTruthy();
    expect(calls.filter(asksTasks)).toEqual([]);
    await chooseValue(screen.getByRole('combobox', { name: 'Department' }), 'Animation');
    const free = await screen.findByRole('region', { name: 'Free' });
    expect(free.textContent).toContain('Ben Example: no open task.');
    expect(screen.getByRole('region', { name: 'Ana Example' })).toBeTruthy();
    expect(calls.filter(asksTasks).every((c) => url(c).searchParams.get('department') === 'Animation')).toBe(true);
    expect(chosenDepartment.get(lena.id, project)).toBe('Animation');
  });

  it('takes the only department there is without asking', async () => {
    const animators = members.filter((m) => m.department !== 'Compositing');
    mockFetch((c) => {
      if (asksTasks(c)) return page(byStatus[url(c).searchParams.get('status') ?? ''] ?? []);
      if (asksMembers(c)) return { body: { count: animators.length, results: animators } };
      return { status: 404, body: {} };
    });
    show(lena, <MyTeamPage />);
    expect(await screen.findByRole('region', { name: 'Free' })).toBeTruthy();
    expect(screen.getByText('Animation on TEAM')).toBeTruthy();
  });

  it('remembers the department in this browser, for this person and project', async () => {
    chosenDepartment.set(lena.id, project, 'Animation');
    backend();
    show(lena, <MyTeamPage />);
    expect(await screen.findByRole('region', { name: 'Free' })).toBeTruthy();
    expect(screen.getByText('Animation on TEAM')).toBeTruthy();
    await waitFor(() => expect(chosenDepartment.get(lead.id, project)).toBe(''));
  });
});

describe('without a project', () => {
  it('says there is no team yet and asks nothing', () => {
    const { calls } = backend();
    show({ ...lead, project_memberships: [] }, <MyTeamPage />);
    expect(screen.getByText('You are not a member of any project, so you have no team yet.')).toBeTruthy();
    expect(calls).toEqual([]);
  });

  it('on a toolbar project the lead is not a member of, says so and asks nothing', () => {
    const { calls } = backend();
    useProductionStore.setState({ activeProjectId: 'someone-elses-project' });
    show(lead, <MyTeamPage />);
    expect(screen.getByText(/You are not a member of the project chosen in the toolbar/)).toBeTruthy();
    expect(calls).toEqual([]);
  });
});
