import type { ProjectMember } from '@/api/production/structure';
import type { Task } from '@/api/production/work';
import type { ProjectMembership, User } from '@/types/identity';

/**
 * My Team (lead and supervisor workflow L1, frontend only): a lead's department on a project, person by person.
 * Owner's decision of 2026-12-11: "my team" is everyone in the lead's department on the project. The department is the
 * lead's membership's; a membership that names none covers the whole project, and the lead picks one of the departments
 * its members are in.
 */

export type TeamKind = 'fix' | 'working' | 'next' | 'waiting';

/** My Work's groups, in its order, and the task status each one reads. */
export const TEAM_GROUPS: ReadonlyArray<{ kind: TeamKind; status: string; title: string }> = [
  { kind: 'fix', status: 'Retake', title: 'Fix first' },
  { kind: 'working', status: 'In Progress', title: 'Working on' },
  { kind: 'next', status: 'Not Started', title: 'Up next' },
  { kind: 'waiting', status: 'Pending Review', title: 'Waiting for review' },
];

const KIND_OF_STATUS = new Map(TEAM_GROUPS.map((g) => [g.status, g.kind]));

export interface TeamPerson {
  id: string;
  name: string;
  tasks: Task[];
  counts: Record<TeamKind, number>;
  overdue: number;
}

export interface Team {
  /** People with open work, those with something to fix or overdue first. */
  people: TeamPerson[];
  /** Department members with no open task: known only when the members list could be read. */
  free: ProjectMember[];
  unassigned: Task[];
}

const same = (a: string, b: string) => a.trim().toLowerCase() === b.trim().toLowerCase();

/** Overdue: due before today and not waiting for someone else's review. */
export function isOverdue(task: Task, today: string): boolean {
  return Boolean(task.due_date) && (task.due_date as string) < today && task.status !== 'Pending Review';
}

/** The memberships a lead may have a team in: active and internal (a vendor's or client's member has none). */
export function teamMemberships(user: User | null): ProjectMembership[] {
  return (user?.project_memberships ?? []).filter((m) => (m.status ?? 'active').toLowerCase() === 'active' && !m.vendor_id && !m.client_id);
}

/** The departments a lead may choose on a whole-project membership: those of the project's active members. */
export function departmentsOf(members: ProjectMember[]): string[] {
  const names = new Map<string, string>();
  for (const m of members) {
    const name = m.department.trim();
    if (name && m.status.toLowerCase() === 'active' && !names.has(name.toLowerCase())) names.set(name.toLowerCase(), name);
  }
  return [...names.values()].sort((a, b) => a.localeCompare(b));
}

export function teamOf(tasks: Task[], members: ProjectMember[] | null, department: string, today: string): Team {
  const people = new Map<string, TeamPerson>();
  const unassigned: Task[] = [];
  const inDepartment = (members ?? []).filter((m) => m.status.toLowerCase() === 'active' && same(m.department, department) && !m.vendor_id && !m.client_id);
  const nameOf = new Map(inDepartment.map((m) => [m.user_id, m.name]));
  for (const task of tasks) {
    const kind = KIND_OF_STATUS.get(task.status);
    if (!kind) continue;
    if (!task.assignee_id) {
      unassigned.push(task);
      continue;
    }
    let person = people.get(task.assignee_id);
    if (!person) {
      person = { id: task.assignee_id, name: task.assignee_name || nameOf.get(task.assignee_id) || 'Someone', tasks: [], counts: { fix: 0, working: 0, next: 0, waiting: 0 }, overdue: 0 };
      people.set(task.assignee_id, person);
    }
    person.tasks.push(task);
    person.counts[kind] += 1;
    if (isOverdue(task, today)) person.overdue += 1;
  }
  const order = (task: Task) => TEAM_GROUPS.findIndex((g) => g.status === task.status);
  for (const person of people.values()) person.tasks.sort((a, b) => order(a) - order(b) || (a.due_date ?? '9999').localeCompare(b.due_date ?? '9999'));
  const sorted = [...people.values()].sort((a, b) => b.counts.fix - a.counts.fix || b.overdue - a.overdue || a.name.localeCompare(b.name));
  const free = inDepartment.filter((m) => !people.has(m.user_id)).sort((a, b) => a.name.localeCompare(b.name));
  return { people: sorted, free, unassigned };
}

// --- the department chosen on a whole-project membership, kept in this browser ----------------------------------

const KEY = 'studiohub_my_team_department';

export const chosenDepartment = {
  get(userId: string, projectId: string): string {
    try {
      return localStorage.getItem(`${KEY}:${userId}:${projectId}`) ?? '';
    } catch {
      return '';
    }
  },
  set(userId: string, projectId: string, department: string) {
    try {
      localStorage.setItem(`${KEY}:${userId}:${projectId}`, department);
    } catch {
      // storage unavailable: the choice lasts as long as the page
    }
  },
};
