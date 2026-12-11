import { useQueries, useQuery } from '@tanstack/react-query';
import type React from 'react';
import { useState } from 'react';
import { Link } from 'react-router-dom';
import { projectScopedApi } from '@/api/production/structure';
import { tasksApi } from '@/api/production/work';
import type { Task } from '@/api/production/work';
import { SearchableSelect } from '@/components/forms/SearchableSelect';
import { QueryBoundary } from '@/components/system/QueryBoundary';
import { useCurrentUser } from '@/core/auth/useCurrentUser';
import { useProductionStore } from '@/core/production/useProductionStore';
import { StatusBadge } from '@/shared/components/StatusBadge';
import { todayIso } from './format';
import { chosenDepartment, departmentsOf, TEAM_GROUPS, teamMemberships, teamOf } from './myTeam';
import type { TeamPerson } from './myTeam';
import { Due } from './MyWorkPage';
import { TaskLink } from './tasks';

const PAGE_SIZE = 200;

const TaskItem: React.FC<{ task: Task }> = ({ task }) => (
  <li aria-label={task.code} className="flex flex-wrap items-center gap-x-3 gap-y-1 py-1.5 text-xs">
    <Link to={`/tasks/${task.id}`} className="font-semibold text-cyan-300 hover:underline">
      {task.code}
    </Link>
    <span className="text-slate-400">{task.title}</span>
    <span className="text-slate-500">
      <TaskLink task={task} />
    </span>
    <span className="ml-auto inline-flex items-center gap-2">
      <Due date={task.due_date} />
      <StatusBadge status={task.status} />
    </span>
  </li>
);

const Counts: React.FC<{ person: TeamPerson }> = ({ person }) => {
  const parts = [
    person.counts.fix > 0 && <span key="fix" className="text-rose-300">{person.counts.fix} to fix</span>,
    person.overdue > 0 && <span key="overdue" className="text-rose-300">{person.overdue} overdue</span>,
    person.counts.working > 0 && <span key="working">{person.counts.working} working on</span>,
    person.counts.next > 0 && <span key="next">{person.counts.next} up next</span>,
    person.counts.waiting > 0 && <span key="waiting">{person.counts.waiting} waiting for review</span>,
  ].filter(Boolean);
  return <p className="flex flex-wrap gap-x-3 text-[11px] text-slate-400">{parts}</p>;
};

const PersonCard: React.FC<{ person: TeamPerson }> = ({ person }) => (
  <section aria-label={person.name} className="rounded-xl border border-slate-800 bg-slate-900/60 p-3 space-y-2">
    <div className="space-y-0.5">
      <h3 className="text-sm font-semibold text-white">{person.name}</h3>
      <Counts person={person} />
    </div>
    <ul aria-label={`Tasks of ${person.name}`} className="divide-y divide-slate-800">
      {person.tasks.map((task) => (
        <TaskItem key={task.id} task={task} />
      ))}
    </ul>
  </section>
);

const Figure: React.FC<{ label: string; value: number; tone?: string }> = ({ label, value, tone = 'text-white' }) => (
  <div className="rounded-xl border border-slate-800 bg-slate-900 px-3 py-2">
    <p className={`text-lg font-semibold tabular-nums ${tone}`}>{value}</p>
    <p className="text-[11px] text-slate-400">{label}</p>
  </div>
);

/** A lead's department on a project, person by person (L1). */
export const MyTeamPage: React.FC = () => {
  const { user } = useCurrentUser();
  const me = user?.id ?? '';
  const memberships = teamMemberships(user);
  const { activeProjectId } = useProductionStore();
  const [picked, setPicked] = useState('');
  const membership = memberships.find((m) => m.project_id === picked) ?? memberships.find((m) => m.project_id === activeProjectId) ?? memberships[0];
  const projectId = membership?.project_id ?? '';
  const fixed = (membership?.department ?? '').trim();
  // A membership naming a department covers only part of the project, and the members list is a whole-project view:
  // the server answers such a member 404, so it is not asked.
  const members = useQuery({
    queryKey: ['production', 'my-team', 'members', projectId],
    queryFn: ({ signal }) => projectScopedApi.members(projectId, signal),
    enabled: Boolean(projectId) && !fixed,
  });
  const [chosen, setChosen] = useState<Record<string, string>>({});
  const departments = members.data ? departmentsOf(members.data.results) : [];
  const remembered = chosen[projectId] ?? (projectId && me ? chosenDepartment.get(me, projectId) : '');
  const department = fixed || (departments.includes(remembered) ? remembered : departments.length === 1 ? departments[0] : '');
  const choose = (value: string) => {
    setChosen((c) => ({ ...c, [projectId]: value }));
    if (me && projectId) chosenDepartment.set(me, projectId, value);
  };

  const lists = useQueries({
    queries: TEAM_GROUPS.map(({ status }) => {
      const params = { project: projectId, department, status, ordering: 'due_date', page_size: PAGE_SIZE };
      return { queryKey: [...tasksApi.keys.lists(), 'my-team', params], queryFn: ({ signal }: { signal?: AbortSignal }) => tasksApi.list(params, signal), enabled: Boolean(projectId && department) };
    }),
  });
  const tasks = lists.flatMap((list) => list.data?.results ?? []);
  const hidden = lists.reduce((sum, list) => sum + (list.data ? list.data.count - list.data.results.length : 0), 0);
  const today = todayIso();
  const team = teamOf(tasks, fixed ? null : (members.data?.results ?? null), department, today);
  const failed = lists.find((list) => list.error && !list.data) ?? (members.error && !members.data ? members : undefined);
  const count = (kind: 'fix' | 'waiting') => team.people.reduce((sum, p) => sum + p.counts[kind], 0);
  const overdue = team.people.reduce((sum, p) => sum + p.overdue, 0);

  if (memberships.length === 0) {
    return (
      <div className="w-full space-y-4 p-4 sm:p-6">
        <h1 className="text-xl font-bold tracking-tight text-white">My Team</h1>
        <p className="text-sm text-slate-400">You are not a member of any project, so you have no team yet.</p>
      </div>
    );
  }

  return (
    <div className="w-full space-y-6 p-4 sm:p-6">
      <div className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-800 pb-4">
        <div>
          <h1 className="text-xl font-bold tracking-tight text-white">My Team</h1>
          <p className="text-xs text-slate-400">{department ? `${department} on ${membership?.project_code ?? ''}` : `Your department on ${membership?.project_code ?? ''}`}</p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          {memberships.length > 1 && (
            <SearchableSelect aria-label="Project" value={projectId} onChange={setPicked} options={memberships.map((m) => ({ value: m.project_id, label: m.project_code ?? m.project_id }))} />
          )}
          {!fixed && departments.length > 0 && <SearchableSelect aria-label="Department" value={department} onChange={choose} placeholder="Choose your department" options={departments.map((d) => ({ value: d, label: d }))} />}
          <Link to={`/attention?project=${projectId}`} className="text-xs text-cyan-300 hover:underline">
            Needs attention
          </Link>
          <Link to="/my-work" className="text-xs text-cyan-300 hover:underline">
            My own work
          </Link>
        </div>
      </div>

      {!department ? (
        <QueryBoundary isLoading={members.isLoading} error={members.error && !members.data ? members.error : null} onRetry={() => void members.refetch()} entityName="the project's members">
          <p className="text-sm text-slate-400">
            {departments.length === 0 ? 'Nobody on this project has a department yet, so there is no team to show. A producer sets departments on the project’s Members tab.' : 'Choose your department to see its people and their work.'}
          </p>
        </QueryBoundary>
      ) : (
        <QueryBoundary
          isLoading={lists.some((list) => list.isLoading) || (!fixed && members.isLoading)}
          error={failed?.error ?? null}
          onRetry={() => {
            lists.forEach((list) => void list.refetch());
            void members.refetch();
          }}
          entityName="your team's work"
          isEmpty={tasks.length === 0 && team.free.length === 0}
          empty={{ title: 'No open work', description: `Nobody in ${department} has an open task on ${membership?.project_code ?? 'this project'}.` }}
        >
          <div className="grid grid-cols-2 gap-2 sm:grid-cols-5">
            <Figure label="People with work" value={team.people.length} />
            <Figure label="To fix" value={count('fix')} tone={count('fix') ? 'text-rose-300' : undefined} />
            <Figure label="Overdue" value={overdue} tone={overdue ? 'text-rose-300' : undefined} />
            <Figure label="Waiting for review" value={count('waiting')} />
            <Figure label="Not assigned" value={team.unassigned.length} tone={team.unassigned.length ? 'text-amber-300' : undefined} />
          </div>
          {hidden > 0 && <p className="text-[11px] text-amber-300">{hidden} more open tasks are not shown. See them all in Tasks.</p>}

          <div className="grid gap-3 lg:grid-cols-2">
            {team.people.map((person) => (
              <PersonCard key={person.id} person={person} />
            ))}
          </div>

          {fixed ? (
            <p className="text-[11px] text-slate-500">Only people with open tasks are listed: your membership covers {fixed}, and the project's member list is open only to members of the whole project.</p>
          ) : (
            <section aria-label="Free" className="space-y-1">
              <h2 className="text-sm font-semibold text-white">Free</h2>
              {team.free.length === 0 ? <p className="text-xs text-slate-500">Everyone in {department} has open work.</p> : <p className="text-xs text-slate-300">{team.free.map((m) => m.name).join(', ')}: no open task.</p>}
            </section>
          )}

          {team.unassigned.length > 0 && (
            <section aria-label="Not assigned" className="space-y-1">
              <h2 className="text-sm font-semibold text-white">Not assigned</h2>
              <ul aria-label="Tasks not assigned" className="divide-y divide-slate-800 rounded-xl border border-slate-800 px-3">
                {team.unassigned.map((task) => (
                  <TaskItem key={task.id} task={task} />
                ))}
              </ul>
            </section>
          )}
        </QueryBoundary>
      )}
    </div>
  );
};
