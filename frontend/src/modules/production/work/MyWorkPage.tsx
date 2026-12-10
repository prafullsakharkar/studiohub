import { useQueries, useQuery } from '@tanstack/react-query';
import type React from 'react';
import { useState } from 'react';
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
import { Button } from '@/shared/components/Button';
import { loadFeedback } from './feedback';
import { isUnfinished, newestVersionQuery } from './newestVersion';
import { StatusMenu } from './StatusMenu';
import { SubmitReviewButton } from './SubmitReview';
import { useTaskAccess } from './taskAccess';
import { TaskLink } from './tasks';
import { TaskTimeCell } from './TaskTimeCell';

const PAGE_SIZE = 50;
const SHOWN = 3;

function localToday(): string {
  const d = new Date();
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`;
}

const Due: React.FC<{ date: string | null }> = ({ date }) => {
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
            <p className="text-slate-500">{[item.who, item.frame !== null && `frame ${item.frame}`, formatDateTime(item.at)].filter(Boolean).join(' · ')}</p>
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

const Row: React.FC<{ task: Task; kind: Kind; version?: Version | null }> = ({ task, kind, version }) => {
  const { user } = useCurrentUser();
  const access = useTaskAccess();
  const [open, setOpen] = useState(kind === 'fix');
  return (
    <li aria-label={task.code} className="space-y-3 rounded-lg border border-slate-800 bg-slate-900/60 p-3">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="min-w-0">
          <Link to={`/tasks/${task.id}`} className="text-sm font-semibold text-slate-100 hover:text-cyan-300">
            {task.code} · {task.title}
          </Link>
          <p className="flex flex-wrap gap-x-2 text-xs text-slate-400">
            <span>{task.project_name || task.project_code}</span>
            <TaskLink task={task} />
            <Due date={task.due_date} />
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          {kind === 'working' && (
            <Button size="xs" variant="ghost" aria-expanded={open} onClick={() => setOpen(!open)}>
              {open ? 'Hide notes' : 'Notes'}
            </Button>
          )}
          {kind !== 'waiting' && <TaskTimeCell task={task} />}
          <StatusMenu entity="task" status={task.status} name={task.code} canChange={access.canChangeStatus(task)} change={(next) => tasksApi.update(task.id, { status: next })} invalidate={[tasksApi.keys.all]} />
          {(kind !== 'waiting' || isUnfinished(version, user?.id)) && <SubmitReviewButton task={task} size="xs" />}
        </div>
      </div>
      {kind === 'waiting' && version && <Submitted version={version} me={user?.id} />}
      {open && <Feedback task={task} />}
    </li>
  );
};

const Section: React.FC<{ title: string; kind: Kind; tasks: Task[]; more?: number; versions?: Map<string, Version | null> }> = ({ title, kind, tasks, more = 0, versions }) =>
  tasks.length === 0 ? null : (
    <section aria-label={title} className="space-y-2">
      <h2 className="text-sm font-semibold text-slate-200">
        {title} <span className="text-slate-500">{tasks.length + more}</span>
      </h2>
      <ul className="space-y-2">
        {tasks.map((task) => (
          <Row key={task.id} task={task} kind={kind} version={versions?.get(task.id)} />
        ))}
      </ul>
      {more > 0 && (
        <Link to="/tasks" className="text-xs text-cyan-300 hover:underline">
          {more} more in Tasks
        </Link>
      )}
    </section>
  );

/** The caller's open tasks in every project, by what to do next. */
export const MyWorkPage: React.FC = () => {
  const { user } = useCurrentUser();
  const canVersions = useCan('version.view');
  const me = user?.id ?? '';
  const lists = useQueries({
    queries: ['Retake', 'In Progress', 'Not Started', 'Pending Review'].map((status) => {
      const params = { assignee_id: me, status, ordering: 'due_date', page_size: PAGE_SIZE };
      return { queryKey: [...tasksApi.keys.lists(), 'my-work', params], queryFn: ({ signal }: { signal?: AbortSignal }) => tasksApi.list(params, signal), enabled: Boolean(me) };
    }),
  });
  const [retake, working, next, waiting] = lists.map((list) => list.data?.results ?? []);
  const [moreRetake, moreWorking, moreNext, moreWaiting] = lists.map((list) => (list.data ? list.data.count - list.data.results.length : 0));
  const newest = useQueries({ queries: waiting.map((task) => ({ ...newestVersionQuery(task.id), enabled: canVersions })) });
  const versions = new Map(waiting.map((task, i) => [task.id, newest[i]?.data ?? null]));
  // A supervisor can send the version back and leave the task in Pending Review: that is work to fix, too.
  const sentBack = waiting.filter((task) => versions.get(task.id)?.status === 'Retake');
  const failed = lists.find((list) => list.error && !list.data);

  return (
    <div className="w-full space-y-6 p-4 sm:p-6">
      <h1 className="border-b border-slate-800 pb-4 text-xl font-bold tracking-tight text-white">My Work</h1>
      <QueryBoundary
        isLoading={lists.some((list) => list.isLoading)}
        error={failed?.error ?? null}
        onRetry={() => lists.forEach((list) => void list.refetch())}
        entityName="your tasks"
        isEmpty={lists.every((list) => list.data?.count === 0)}
        empty={{ title: 'Nothing assigned to you', description: 'Tasks assigned to you, in any project, show here.' }}
      >
        <Section title="Fix first" kind="fix" tasks={[...retake, ...sentBack]} more={moreRetake} />
        <Section title="Working on" kind="working" tasks={working} more={moreWorking} />
        <Section title="Up next" kind="next" tasks={next} more={moreNext} />
        <Section title="Waiting for review" kind="waiting" tasks={waiting.filter((task) => !sentBack.includes(task))} more={moreWaiting} versions={versions} />
      </QueryBoundary>
    </div>
  );
};
