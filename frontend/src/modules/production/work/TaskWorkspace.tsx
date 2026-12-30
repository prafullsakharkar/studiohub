import { useQuery } from '@tanstack/react-query';
import type React from 'react';
import { useState } from 'react';
import { Link, useParams, useSearchParams } from 'react-router-dom';
import { tasksApi, timelogsApi } from '@/api/production/work';
import { versionsApi } from '@/api/production/review';
import type { TaskDetail } from '@/api/production/work';
import { RecordAttachments } from '@/components/attachments/RecordAttachments';
import { QueryBoundary } from '@/components/system/QueryBoundary';
import { EntityHistory } from '@/components/history/EntityHistory';
import { formatDateTime } from '@/core/locale/studioLocale';
import { useCan } from '@/core/permissions/useCan';
import { TaskRenders } from '@/modules/rendering';
import { StatusBadge } from '@/shared/components/StatusBadge';
import { Button } from '@/shared/components/Button';
import { usePaginatedList } from '@/shared/data/usePaginatedList';
import { StatusHistory } from './StatusHistory';
import { StatusMenu } from './StatusMenu';
import { SubmitReviewButton } from './SubmitReview';
import { TaskContextPanel } from './TaskContext';
import { useTaskAccess } from './taskAccess';
import { ReopenTaskDialog, SplitTaskDialog } from './TaskDialogs';
import { TaskLink, TaskTimeCell } from './tasks';
import { formatHours } from './format';

type TabId = 'context' | 'time' | 'versions' | 'renders' | 'attachments' | 'status' | 'history';
const TABS: ReadonlyArray<{ id: TabId; label: string; permission?: string }> = [
  // A3: what the shot or asset already holds for the work
  { id: 'context', label: 'What you need' },
  { id: 'time', label: 'Time' },
  // RP-26 (C-RP-61): this task's versions, through versions/?task_id=
  { id: 'versions', label: 'Versions', permission: 'version.view' },
  // CR-111: its jobs on the render farm; the backend decides which the caller sees, so no code gates the tab
  { id: 'renders', label: 'Renders' },
  { id: 'attachments', label: 'Attachments' },
  { id: 'status', label: 'Status history' },
  { id: 'history', label: 'Changes' },
];

const Fact: React.FC<{ label: string; children: React.ReactNode }> = ({ label, children }) => (
  <div>
    <dt className="text-[11px] uppercase tracking-wide text-slate-500">{label}</dt>
    <dd className="mt-0.5 text-sm text-slate-200">{children}</dd>
  </div>
);

/** The time logged on this task, with each entry's state; approving is done from Time logs. */
const TaskTime: React.FC<{ taskId: string }> = ({ taskId }) => {
  const list = usePaginatedList({ queryKey: [...timelogsApi.keys.lists(), 'task', taskId], fetchPage: timelogsApi.list, filters: { task: taskId }, ordering: '-date' });
  return (
    <QueryBoundary isLoading={list.isLoading} error={list.rows.length === 0 ? list.error : null} onRetry={() => void list.refetch()} entityName="time logs" isEmpty={list.rows.length === 0} empty={{ title: 'No time logged', description: 'Time logged on this task shows here. You see your own entries; leads see everyone’s.' }}>
      <div className="table-scroll">
        <table aria-label="Time logged on this task" className="w-full text-xs">
          <thead className="bg-slate-900 text-left text-slate-400">
            <tr>
              <th className="py-1 pr-3">Date</th>
              <th className="py-1 pr-3">Person</th>
              <th className="py-1 pr-3">Hours</th>
              <th className="py-1 pr-3">Status</th>
              <th className="py-1">Notes</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-800">
            {list.rows.map((log) => (
              <tr key={log.id}>
                <td className="py-1.5 pr-3">{log.date}</td>
                <td className="py-1.5 pr-3">{log.person_name || '—'}</td>
                <td className="py-1.5 pr-3">{formatHours(log.duration_hours)}</td>
                <td className="py-1.5 pr-3">
                  <StatusBadge status={log.status} />
                  {log.status === 'Rejected' && log.rejection_reason && <span className="ml-2 text-rose-300">{log.rejection_reason}</span>}
                </td>
                <td className="py-1.5">{log.notes || '—'}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </QueryBoundary>
  );
};

/** RP-26 (C-RP-61): the versions made for this task, newest first, each linking to its page. */
const TaskVersions: React.FC<{ taskId: string }> = ({ taskId }) => {
  const list = usePaginatedList({ queryKey: [...versionsApi.keys.lists(), 'task', taskId], fetchPage: versionsApi.list, filters: { task_id: taskId }, ordering: '-created_at' });
  return (
    <QueryBoundary isLoading={list.isLoading} error={list.rows.length === 0 ? list.error : null} onRetry={() => void list.refetch()} entityName="versions" isEmpty={list.rows.length === 0} empty={{ title: 'No versions', description: 'Versions made for this task show here.' }}>
      <div className="table-scroll">
        <table aria-label="Versions of this task" className="w-full text-xs">
          <thead className="bg-slate-900 text-left text-slate-400">
            <tr>
              <th className="py-1 pr-3">Version</th>
              <th className="py-1 pr-3">Artist</th>
              <th className="py-1 pr-3">Status</th>
              <th className="py-1">Made</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-800">
            {list.rows.map((version) => (
              <tr key={version.id}>
                <td className="py-1.5 pr-3">
                  <Link to={`/versions/${version.id}`} className="text-cyan-300 hover:underline">
                    {version.code} · {version.version_number}
                  </Link>
                </td>
                <td className="py-1.5 pr-3">{version.artist_name || '—'}</td>
                <td className="py-1.5 pr-3">
                  <StatusBadge status={version.status} />
                </td>
                <td className="py-1.5">{formatDateTime(version.created_at)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </QueryBoundary>
  );
};

/** CR-78: a main task's parts (the tasks split from it), with how many are approved. */
const TaskParts: React.FC<{ taskId: string }> = ({ taskId }) => {
  const list = usePaginatedList({ queryKey: [...tasksApi.keys.lists(), 'parts', taskId], fetchPage: tasksApi.list, filters: { split_from: taskId }, ordering: 'code' });
  const approved = list.rows.filter((part) => part.status === 'Approved').length;
  return (
    <section aria-label="Parts" className="space-y-2">
      <h2 className="text-sm font-semibold text-slate-200">
        Parts
        {list.rows.length > 0 && <span className="ml-2 text-xs font-normal text-slate-400">{`${approved} of ${list.count} approved`}</span>}
      </h2>
      <QueryBoundary isLoading={list.isLoading} error={list.rows.length === 0 ? list.error : null} onRetry={() => void list.refetch()} entityName="parts" isEmpty={list.rows.length === 0} empty={{ title: 'No parts you can open', description: 'The tasks split from this one show here.' }}>
        <div className="table-scroll">
          <table aria-label="Parts of this task" className="w-full text-xs">
            <thead className="bg-slate-900 text-left text-slate-400">
              <tr>
                <th className="py-1 pr-3">Task</th>
                <th className="py-1 pr-3">Artist</th>
                <th className="py-1 pr-3">Status</th>
                <th className="py-1">Hours</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-800">
              {list.rows.map((part) => (
                <tr key={part.id}>
                  <td className="py-1.5 pr-3">
                    <Link to={`/tasks/${part.id}`} className="text-cyan-300 hover:underline">
                      {part.code}
                    </Link>
                  </td>
                  <td className="py-1.5 pr-3">{part.assignee_name || '—'}</td>
                  <td className="py-1.5 pr-3">
                    <StatusBadge status={part.status} />
                  </td>
                  <td className="py-1.5">{`${formatHours(part.logged_hours)} of ${formatHours(part.estimated_hours)}`}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </QueryBoundary>
    </section>
  );
};

export const TaskWorkspace: React.FC = () => {
  const { taskId = '' } = useParams();
  const access = useTaskAccess();
  const canApprove = useCan('task.approve');
  const [dialog, setDialog] = useState<'split' | 'reopen' | null>(null);
  const canViewVersions = useCan('version.view');
  const tabs = TABS.filter((t) => t.permission !== 'version.view' || canViewVersions);
  // `?tab=` opens a section (My Work links to What you need); otherwise someone who plans tasks starts on Time, an
  // artist on What you need.
  const [params] = useSearchParams();
  const asked = params.get('tab');
  const [tab, setTab] = useState<TabId>(() => (tabs.some((t) => t.id === asked) ? (asked as TabId) : access.canPlan ? 'time' : 'context'));
  const task = useQuery({ queryKey: tasksApi.keys.detail(taskId), queryFn: ({ signal }) => tasksApi.get(taskId, signal), enabled: Boolean(taskId) });
  const row = task.data as TaskDetail | undefined;

  return (
    <div className="p-4 sm:p-6 space-y-5 w-full">
      <QueryBoundary isLoading={task.isLoading} error={task.error} onRetry={() => void task.refetch()} entityName="task">
        {row && (
          <>
            <div className="flex flex-col sm:flex-row sm:items-start sm:justify-between gap-3 pb-4 border-b border-slate-800">
              <div>
                <Link to="/tasks" className="text-[11px] text-slate-500 hover:text-slate-300">
                  ← Tasks
                </Link>
                <h1 className="text-xl font-bold text-white tracking-tight">
                  {row.code} · {row.title}
                </h1>
                <p className="text-xs text-slate-400 mt-1">
                  {row.project_code} · <TaskLink task={row} />
                </p>
                {row.split_from_id && (
                  <p className="text-xs text-slate-400 mt-1">
                    Part of{' '}
                    <Link to={`/tasks/${row.split_from_id}`} className="text-cyan-300 hover:underline">
                      {row.split_from_code}
                    </Link>
                  </p>
                )}
              </div>
              <div className="flex flex-wrap items-center gap-3">
                <StatusMenu entity="task" status={row.status} name={row.code} canChange={access.canChangeStatus(row)} change={(next) => tasksApi.update(row.id, { status: next })} invalidate={[tasksApi.keys.all]} />
                <TaskTimeCell task={row} />
                <SubmitReviewButton task={row} />
                {canApprove && row.status === 'Approved' && !row.is_archived && (
                  <Button size="sm" variant="outline" onClick={() => setDialog('reopen')}>
                    Reopen
                  </Button>
                )}
                {access.canPlan && row.status !== 'Approved' && !row.is_archived && !row.split_from_id && (
                  <Button size="sm" variant="outline" onClick={() => setDialog('split')}>
                    Split task
                  </Button>
                )}
                {access.canPlan && !row.is_archived && (
                  <Link to={`/tasks/${row.id}/edit`}>
                    <Button size="sm" variant="outline">
                      Edit
                    </Button>
                  </Link>
                )}
              </div>
            </div>

            {dialog === 'split' && <SplitTaskDialog task={row} onClose={() => setDialog(null)} />}
            {dialog === 'reopen' && <ReopenTaskDialog task={row} onClose={() => setDialog(null)} />}

            <dl className="grid grid-cols-2 md:grid-cols-4 gap-4">
              <Fact label="Priority">{row.priority}</Fact>
              <Fact label="Assignee">{row.assignee_name || '—'}</Fact>
              <Fact label="Reviewer">{row.reviewer_name || '—'}</Fact>
              <Fact label="Task type">{row.task_type_name || '—'}</Fact>
              <Fact label="Due">{row.due_date ?? '—'}</Fact>
              <Fact label="Estimated">{formatHours(row.estimated_hours)}</Fact>
              <Fact label="Logged (approved)">{formatHours(row.logged_hours)}</Fact>
              <Fact label="Awaiting approval">{formatHours(row.pending_hours)}</Fact>
            </dl>
            {row.description && <p className="text-sm text-slate-300 whitespace-pre-wrap">{row.description}</p>}
            {row.parts_count > 0 && <TaskParts taskId={row.id} />}

            <div role="tablist" aria-label="Task sections" className="flex gap-1 border-b border-slate-800">
              {tabs.map((t) => (
                <button key={t.id} type="button" role="tab" aria-selected={tab === t.id} onClick={() => setTab(t.id)} className={`px-3 py-2 text-xs font-semibold ${tab === t.id ? 'text-cyan-300 border-b-2 border-cyan-400' : 'text-slate-400 hover:text-slate-200'}`}>
                  {t.label}
                </button>
              ))}
            </div>
            {tab === 'context' && <TaskContextPanel task={row} />}
            {tab === 'time' && <TaskTime taskId={row.id} />}
            {tab === 'versions' && canViewVersions && <TaskVersions taskId={row.id} />}
            {tab === 'renders' && <TaskRenders taskId={row.id} />}
            {tab === 'attachments' && <RecordAttachments target={{ type: 'Task', id: row.id }} />}
            {tab === 'status' && <StatusHistory queryKey={[...tasksApi.keys.detail(row.id), 'status-history']} fetch={(signal) => tasksApi.statusHistory(row.id, signal)} />}
            {tab === 'history' && <EntityHistory targetType="Task" targetId={row.id} />}
          </>
        )}
      </QueryBoundary>
    </div>
  );
};
