import { keepPreviousData, useQueries, useQuery } from '@tanstack/react-query';
import type React from 'react';
import { useState } from 'react';
import { ArrowDown, ArrowUp } from 'lucide-react';
import { SearchableSelect } from '@/components/forms/SearchableSelect';
import { Link } from 'react-router-dom';
import { reviewMediaInFlight } from '@/api/production/review';
import type { Version } from '@/api/production/review';
import { tasksApi } from '@/api/production/work';
import type { Task } from '@/api/production/work';
import { QueryBoundary } from '@/components/system/QueryBoundary';
import { useCurrentUser } from '@/core/auth/useCurrentUser';
import { formatDate, formatDateTime } from '@/core/locale/studioLocale';
import { partialMembershipOf } from '@/core/permissions/access';
import { useCan } from '@/core/permissions/useCan';
import { useToolbarProject } from '@/core/production/useActiveProjectScope';
import { ListViewToggle } from '@/modules/directory/ListViewToggle';
import { useListViewMode } from '@/modules/directory/listViewMode';
import { RecordCard } from '@/modules/directory/RecordCard';
import { Button } from '@/shared/components/Button';
import { SearchInput } from '@/shared/components/SearchInput';
import { useDebouncedValue } from '@/shared/hooks/useDebouncedValue';
import type { RenderJob } from '@/api/rendering/jobs';
import { RenderChip, showsChip, useMyRenders } from '@/modules/rendering';
import { frameHref, loadFeedback } from './feedback';
import { TodaySummary } from './TodaySummary';
import { isUnfinished, newestVersionQuery } from './newestVersion';
import { StatusMenu } from './StatusMenu';
import { TaskBoardLanes } from './TaskBoard';
import type { BoardLane } from './TaskBoard';
import { SubmitReviewButton, SubmitReviewDialog } from './SubmitReview';
import { useTaskAccess } from './taskAccess';
import { TaskLink } from './tasks';
import { TaskTimeCell } from './TaskTimeCell';
import { formatHours } from './format';

const PAGE_SIZE = 50;
const SHOWN = 3;

function localToday(): string {
  const d = new Date();
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`;
}

/** A due date, red when past and amber today; nothing without one. My Team (L1) shows it too. */
export const Due: React.FC<{ date: string | null }> = ({ date }) => {
  if (!date) return null;
  const today = localToday();
  const tone = date < today ? 'text-rose-300' : date === today ? 'text-amber-300' : 'text-slate-400';
  // Local midnight: a bare date would be read as UTC, and shown a day early west of it.
  return <span className={tone}>{date < today ? 'Overdue' : 'Due'} {date === today ? 'today' : formatDate(`${date}T00:00:00`)}</span>;
};

/** What other people said about the task and its newest version. */
const Feedback: React.FC<{ task: Task }> = ({ task }) => {
  const { user } = useCurrentUser();
  const canReviews = useCan('review.view');
  const canVersions = useCan('version.view');
  const [all, setAll] = useState(false);
  const newest = useQuery({ ...newestVersionQuery(task.id), enabled: canVersions });
  const version = newest.data ?? null;
  const me = user?.id ?? '';
  const notes = partialMembershipOf(user, task.project_id) === null;
  const { data, isLoading } = useQuery({
    queryKey: [...tasksApi.keys.detail(task.id), 'feedback', version?.id ?? null],
    queryFn: ({ signal }) => loadFeedback(task, { me, version, reviews: canReviews, notes }, signal),
    enabled: !newest.isLoading,
  });
  if (newest.isLoading || isLoading) return <p className="text-xs text-slate-500">Loading notes…</p>;
  const items = data?.items ?? [];
  return (
    <div className="space-y-2 border-l-2 border-rose-500/40 pl-3 text-xs">
      {items.length === 0 && !data?.incomplete && <p className="text-slate-500">No notes were left.</p>}
      <ul aria-label={`Notes on ${task.code}`} className="space-y-2">
        {(all ? items : items.slice(0, SHOWN)).map((item) => (
          <li key={item.id}>
            <p className="whitespace-pre-wrap text-slate-200">{item.text}</p>
            <p className="text-slate-500">
              {[item.who, item.frame !== null && !version && `frame ${item.frame}`, formatDateTime(item.at)].filter(Boolean).join(' · ')}
              {item.frame !== null && version && (
                <>
                  {' · '}
                  <Link to={frameHref(version.id, item.frame)} className="text-cyan-300 hover:underline" aria-label={`Watch frame ${item.frame} of ${version.code}`}>
                    frame {item.frame}
                  </Link>
                </>
              )}
            </p>
          </li>
        ))}
      </ul>
      {data?.incomplete && <p className="text-amber-300">Some notes could not be loaded.</p>}
      <div className="flex gap-3">
        {!all && items.length > SHOWN && (
          <button type="button" onClick={() => setAll(true)} className="text-cyan-300 hover:underline">
            Show all {items.length}
          </button>
        )}
        {version && (
          <Link to={`/versions/${version.id}`} className="text-cyan-300 hover:underline">
            Watch {version.version_number}
          </Link>
        )}
      </div>
    </div>
  );
};

/** Where a submitted version is. */
const Submitted: React.FC<{ version: Version; me?: string }> = ({ version, me }) => {
  const text = reviewMediaInFlight(version.review_media_job)
    ? 'making the review copy…'
    : version.review_media_job?.status === 'failed'
      ? 'the movie could not be read, submit it again'
      : version.review_media_job?.status === 'uploading'
        ? 'not every frame arrived, submit it again'
      : isUnfinished(version, me)
        ? 'no movie yet, submit it again'
        : formatDateTime(version.created_at);
  return (
    <p className={`text-xs ${isUnfinished(version, me) ? 'text-amber-300' : 'text-slate-400'}`}>
      <Link to={`/versions/${version.id}`} className="text-cyan-300 hover:underline">
        {version.version_number}
      </Link>{' '}
      · {text}
    </p>
  );
};

type Kind = 'fix' | 'working' | 'next' | 'waiting';

/** The task page's What you need tab (A3): the shot's frames, approved work, plates and references. */
const WhatYouNeed: React.FC<{ task: Task }> = ({ task }) => (
  <Link to={`/tasks/${task.id}?tab=context`} aria-label={`What you need for ${task.code}`} className="mr-auto text-xs text-cyan-300 hover:underline">
    What you need
  </Link>
);

/** The Card view's card: the Tasks page's card, with My Work's notes and Submit for review. */
const Row: React.FC<{ task: Task; kind: Kind; version?: Version | null; render?: RenderJob }> = ({ task, kind, version, render }) => {
  const { user } = useCurrentUser();
  const access = useTaskAccess();
  const [open, setOpen] = useState(kind === 'fix');
  const notes = kind === 'working' && (
    <Button size="xs" variant="ghost" aria-expanded={open} onClick={() => setOpen(!open)}>
      {open ? 'Hide notes' : 'Notes'}
    </Button>
  );
  const submit = (kind !== 'waiting' || isUnfinished(version, user?.id)) && <SubmitReviewButton task={task} size="xs" />;
  return (
    <RecordCard
      aria-label={task.code}
      title={
        <Link to={`/tasks/${task.id}`} className="font-semibold text-cyan-300 hover:underline">
          {task.code} · {task.title}
        </Link>
      }
      fields={[
        { label: 'For', value: <TaskLink task={task} /> },
        { label: 'Priority', value: task.priority },
        { label: 'Due', value: task.due_date ? <Due date={task.due_date} /> : '—' },
        { label: 'Hours', value: `${formatHours(task.logged_hours)} / ${formatHours(task.estimated_hours)}` },
        { label: 'Status', value: <StatusMenu entity="task" status={task.status} name={task.code} canChange={access.canChangeStatus(task)} change={(next) => tasksApi.update(task.id, { status: next })} invalidate={[tasksApi.keys.all]} /> },
        kind === 'waiting' ? { label: 'Version', value: version ? <Submitted version={version} me={user?.id} /> : '—' } : { label: 'Time', value: <TaskTimeCell task={task} /> },
        // Only when the chip shows: no empty Render line once a done render's day is over.
        ...(render && showsChip(render, Date.now()) ? [{ label: 'Render', value: <RenderChip job={render} /> }] : []),
      ]}
      footer={
        <>
          <WhatYouNeed task={task} />
          {notes}
          {submit}
        </>
      }
    >
      {open && (
        <div className="mt-3">
          <Feedback task={task} />
        </div>
      )}
    </RecordCard>
  );
};

/** What My Work sorts by, as the Tasks page does (the server's `ordering`); with none, the due date comes first. */
const SORTS = [
  { field: 'code', label: 'Task' },
  { field: 'priority', label: 'Priority' },
  { field: 'due_date', label: 'Due' },
] as const;
type Sort = { field: string; direction: 'asc' | 'desc' } | null;
type Sorting = { sort: Sort; toggle: (field: string) => void };

const sortOf = (ordering: string | undefined): Sort => (ordering ? (ordering.startsWith('-') ? { field: ordering.slice(1), direction: 'desc' } : { field: ordering, direction: 'asc' }) : null);
const Arrow: React.FC<{ direction: 'asc' | 'desc' }> = ({ direction }) => (direction === 'asc' ? <ArrowUp className="w-3 h-3" /> : <ArrowDown className="w-3 h-3" />);

/** The Card and Board views' sort, the Tasks page's: a field, then the direction. */
const SortControl: React.FC<{ sort: Sort; set: (ordering: string | undefined) => void }> = ({ sort, set }) => (
  <span className="inline-flex items-center gap-1 text-xs text-slate-400">
    <SearchableSelect aria-label="Sort by" value={sort?.field ?? ''} onChange={(value) => set(value || undefined)} options={[{ value: '', label: 'Default order' }, ...SORTS.map((s) => ({ value: s.field, label: s.label }))]} />
    {sort && (
      <button type="button" aria-label={sort.direction === 'asc' ? 'Ascending, switch to descending' : 'Descending, switch to ascending'} className="rounded-lg border border-slate-800 p-1.5 hover:text-slate-200" onClick={() => set(sort.direction === 'asc' ? `-${sort.field}` : sort.field)}>
        <Arrow direction={sort.direction} />
      </button>
    )}
  </span>
);

type Group = { title: string; kind: Kind; tasks: Task[]; more: number; versions?: Map<string, Version | null> };

/**
 * The Board view's lanes are the sections: the status a card dropped there takes, and its colour. Nothing is dropped
 * on Fix first (sending back is the supervisor's, CR-81); there is no Approved lane, approving is not the artist's.
 */
const LANE: Record<Kind, Pick<BoardLane, 'status' | 'tone'>> = {
  fix: { status: null, tone: 'Retake' },
  working: { status: 'In Progress', tone: 'In Progress' },
  next: { status: 'Not Started', tone: 'Not Started' },
  waiting: { status: 'Pending Review', tone: 'Pending Review' },
};

/** Submit for review on a board card, as on the card and the table row; a waiting task only when its version needs it again. */
const BoardSubmit: React.FC<{ task: Task; kind: Kind; version?: Version | null }> = ({ task, kind, version }) => {
  const { user } = useCurrentUser();
  return kind !== 'waiting' || isUnfinished(version, user?.id) ? <SubmitReviewButton task={task} size="xs" /> : null;
};

const More: React.FC<{ more: number }> = ({ more }) =>
  more > 0 ? (
    <Link to="/tasks" className="text-xs text-cyan-300 hover:underline">
      {more} more in Tasks
    </Link>
  ) : null;

const Heading: React.FC<{ group: Group }> = ({ group }) => (
  <h2 className="text-sm font-semibold text-slate-200">
    {group.title} <span className="text-slate-500">{group.tasks.length + group.more}</span>
  </h2>
);

/** The Card view: the Tasks page's cards, in a grid under each section, the notes at hand. */
const Section: React.FC<{ group: Group; renders: Map<string, RenderJob> }> = ({ group, renders }) =>
  group.tasks.length === 0 ? null : (
    <section aria-label={group.title} className="space-y-2">
      <Heading group={group} />
      <ul aria-label={group.title} className="grid gap-3 sm:grid-cols-2 xl:grid-cols-3">
        {group.tasks.map((task) => (
          <Row key={task.id} task={task} kind={group.kind} version={group.versions?.get(task.id)} render={renders.get(task.id)} />
        ))}
      </ul>
      <More more={group.more} />
    </section>
  );

const TableRow: React.FC<{ task: Task; kind: Kind; version?: Version | null; render?: RenderJob }> = ({ task, kind, version, render }) => {
  const { user } = useCurrentUser();
  const access = useTaskAccess();
  return (
    <tr className="hover:bg-slate-900/60">
      <td className="px-4 py-2">
        <Link to={`/tasks/${task.id}`} className="font-semibold text-cyan-300 hover:underline">
          {task.code} · {task.title}
        </Link>
      </td>
      <td className="px-4 py-2 text-slate-300">
        <TaskLink task={task} />
      </td>
      <td className="px-4 py-2 text-slate-300">{task.priority}</td>
      <td className="px-4 py-2 whitespace-nowrap">
        <Due date={task.due_date} />
      </td>
      <td className="px-4 py-2">
        <StatusMenu entity="task" status={task.status} name={task.code} canChange={access.canChangeStatus(task)} change={(next) => tasksApi.update(task.id, { status: next })} invalidate={[tasksApi.keys.all]} />
      </td>
      <td className="px-4 py-2">{kind === 'waiting' ? version && <Submitted version={version} me={user?.id} /> : <TaskTimeCell task={task} />}</td>
      <td className="px-4 py-2 whitespace-nowrap">
        <RenderChip job={render} />
      </td>
      <td className="px-4 py-2 text-right">
        <span className="inline-flex items-center gap-3">
          <WhatYouNeed task={task} />
          {(kind !== 'waiting' || isUnfinished(version, user?.id)) && <SubmitReviewButton task={task} size="xs" />}
        </span>
      </td>
    </tr>
  );
};

/** The Table view: the same groups, one row per task. */
const SectionTable: React.FC<{ group: Group; sorting: Sorting; renders: Map<string, RenderJob> }> = ({ group, sorting, renders }) =>
  group.tasks.length === 0 ? null : (
    <section aria-label={group.title} className="space-y-2">
      <Heading group={group} />
      <div className="table-scroll rounded-xl border border-slate-800">
        <table aria-label={group.title} className="w-full text-xs">
          <thead className="bg-slate-900 text-left text-slate-400">
            <tr>
              {['Task', 'For', 'Priority', 'Due', 'Status', group.kind === 'waiting' ? 'Version' : 'Time', 'Render'].map((header) => {
                const field = SORTS.find((s) => s.label === header)?.field;
                const active = field && sorting.sort?.field === field ? sorting.sort : null;
                return (
                  <th key={header} scope="col" aria-sort={active ? (active.direction === 'asc' ? 'ascending' : 'descending') : undefined} className="px-4 py-2 font-semibold">
                    {field ? (
                      <button type="button" className="inline-flex items-center gap-1 hover:text-slate-200" onClick={() => sorting.toggle(field)}>
                        {header}
                        {active && <Arrow direction={active.direction} />}
                      </button>
                    ) : (
                      header
                    )}
                  </th>
                );
              })}
              <th scope="col" className="px-4 py-2">
                <span className="sr-only">Submit</span>
              </th>
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-800">
            {group.tasks.map((task) => (
              <TableRow key={task.id} task={task} kind={group.kind} version={group.versions?.get(task.id)} render={renders.get(task.id)} />
            ))}
          </tbody>
        </table>
      </div>
      <More more={group.more} />
    </section>
  );

/** The caller's open tasks on the toolbar's project, by what to do next. */
export const MyWorkPage: React.FC = () => {
  const { user } = useCurrentUser();
  // The toolbar's project, as on every production page.
  const project = useToolbarProject();
  const canVersions = useCan('version.view');
  const me = user?.id ?? '';
  // Cards first: the page as artists know it; the choice is kept in this browser.
  const [view, setView] = useListViewMode('/my-work', 'cards');
  const [typed, setTyped] = useState('');
  const [ordering, setOrdering] = useState<string | undefined>(undefined);
  // On the board a task goes to Waiting for review by being submitted, so a version always comes with it: dropping it
  // there (or its arrow or status menu) opens Submit for review, which moves it once the version is made.
  const [submitting, setSubmitting] = useState<Task | null>(null);
  const submitOnWaiting = (task: Task, to: string) => {
    if (to !== 'Pending Review') return false;
    setSubmitting(task);
    return true;
  };
  const sort = sortOf(ordering);
  // A header click, as on the Tasks table: ascending, descending, then the default order.
  const toggle = (field: string) => setOrdering((current) => (current === field ? `-${field}` : current === `-${field}` ? undefined : field));
  // The server searches a task's title, code and description.
  const search = useDebouncedValue(typed.trim());
  const lists = useQueries({
    queries: ['Retake', 'In Progress', 'Not Started', 'Pending Review'].map((status) => {
      const params = { assignee_id: me, project_id: project ?? '', status, ordering: ordering ?? 'due_date', page_size: PAGE_SIZE, ...(search ? { search } : {}) };
      // The previous answer stays on screen while a new search loads.
      return { queryKey: [...tasksApi.keys.lists(), 'my-work', params], queryFn: ({ signal }: { signal?: AbortSignal }) => tasksApi.list(params, signal), enabled: Boolean(me && project), placeholderData: keepPreviousData };
    }),
  });
  const [retake, working, next, waiting] = lists.map((list) => list.data?.results ?? []);
  const [moreRetake, moreWorking, moreNext, moreWaiting] = lists.map((list) => (list.data ? list.data.count - list.data.results.length : 0));
  const newest = useQueries({ queries: waiting.map((task) => ({ ...newestVersionQuery(task.id), enabled: canVersions })) });
  const versions = new Map(waiting.map((task, i) => [task.id, newest[i]?.data ?? null]));
  // A supervisor can send the version back and leave the task in Pending Review: that is work to fix, too.
  const sentBack = waiting.filter((task) => versions.get(task.id)?.status === 'Retake');
  const failed = lists.find((list) => list.error && !list.data);
  const groups: Group[] = [
    { title: 'Fix first', kind: 'fix', tasks: [...retake, ...sentBack], more: moreRetake },
    { title: 'Working on', kind: 'working', tasks: working, more: moreWorking },
    { title: 'Up next', kind: 'next', tasks: next, more: moreNext },
    { title: 'Waiting for review', kind: 'waiting', tasks: waiting.filter((task) => !sentBack.includes(task)), more: moreWaiting, versions },
  ];
  const shown = [...retake, ...working, ...next, ...waiting];
  const kindOf = new Map(groups.flatMap((group) => group.tasks.map((task) => [task.id, group.kind] as const)));
  const hidden = moreRetake + moreWorking + moreNext + moreWaiting;
  // CR-111: the newest of the caller's renders on each task, from one request.
  const renders = useMyRenders(project);

  return (
    <div className="w-full space-y-6 p-4 sm:p-6">
      <div className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-800 pb-4">
        <h1 className="text-xl font-bold tracking-tight text-white">My Work</h1>
        <div className="flex flex-wrap items-center gap-2">
          <SearchInput placeholder="Search my tasks" value={typed} onChange={(e) => setTyped(e.target.value)} onClear={() => setTyped('')} aria-label="Search my tasks" className="w-56" />
          {view !== 'table' && <SortControl sort={sort} set={setOrdering} />}
          <ListViewToggle mode={view} onChange={setView} board />
        </div>
      </div>
      {project && <TodaySummary project={project} />}
      {!project && <p className="text-sm text-slate-400">Choose a project in the toolbar.</p>}
      <QueryBoundary
        isLoading={lists.some((list) => list.isLoading)}
        error={failed?.error ?? null}
        onRetry={() => lists.forEach((list) => void list.refetch())}
        entityName="your tasks"
        isEmpty={lists.every((list) => list.data?.count === 0)}
        empty={search ? { title: 'No tasks match', description: `None of your open tasks has “${search}” in its code, title or description.` } : { title: 'Nothing assigned to you', description: 'Tasks assigned to you on the project chosen in the toolbar show here.' }}
      >
        {view === 'board' ? (
          <div className="space-y-3">
            {hidden > 0 && (
              <p className="text-[11px] text-amber-300">
                Showing {shown.length} of {shown.length + hidden} tasks. Search to narrow them, or see the rest in <Link to="/tasks" className="text-cyan-300 hover:underline">Tasks</Link>.
              </p>
            )}
            <>
              <TaskBoardLanes
                lanes={groups.map((group) => ({ title: group.title, tasks: group.tasks, ...LANE[group.kind] }))}
                footer={(task) => (
                  <>
                    <RenderChip job={renders.get(task.id)} />
                    <BoardSubmit task={task} kind={kindOf.get(task.id) ?? 'next'} version={versions.get(task.id)} />
                  </>
                )}
                takeOver={submitOnWaiting}
              />
              {submitting && <SubmitReviewDialog task={submitting} onClose={() => setSubmitting(null)} />}
            </>
          </div>
        ) : (
          groups.map((group) => (view === 'table' ? <SectionTable key={group.kind} group={group} sorting={{ sort, toggle }} renders={renders} /> : <Section key={group.kind} group={group} renders={renders} />))
        )}
      </QueryBoundary>
    </div>
  );
};
