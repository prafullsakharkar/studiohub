import { useContext } from 'react';
import { tasksApi, timelogsApi } from '@/api/production/work';
import type { BulkApproveResult, BulkApproveSkip, Timelog } from '@/api/production/work';
import { AuthContext } from '@/core/auth/AuthContext';
import { useCan } from '@/core/permissions/useCan';
import type { BulkAction, DirectoryFormConfig, DirectoryListConfig, FieldDef, RowAction } from '@/modules/directory/types';
import { StatusBadge } from '@/shared/components/StatusBadge';
import { formatHours, todayIso, toHours } from './format';
import { TaskPicker } from './pickers';


/** Why `bulk-approve` left a log alone (CR-88), in words. */
const SKIPPED: Record<BulkApproveSkip, string> = {
  own_time: 'your own time',
  not_submitted: 'not waiting for approval',
  not_found: 'not found',
};

/** "5 approved." or "5 approved, 2 skipped (1 your own time, 1 not waiting for approval)." */
export function bulkApproveSentence(result: BulkApproveResult): string {
  const approved = `${result.approved.length} approved`;
  if (result.skipped.length === 0) return `${approved}.`;
  const counts = new Map<string, number>();
  for (const { reason } of result.skipped) counts.set(SKIPPED[reason] ?? reason, (counts.get(SKIPPED[reason] ?? reason) ?? 0) + 1);
  return `${approved}, ${result.skipped.length} skipped (${[...counts].map(([why, n]) => `${n} ${why}`).join(', ')}).`;
}

/** Approve the ticked logs in one action (CR-88): the server skips what it may not approve and says why. */
export const approveTimeAction: BulkAction = {
  label: 'Approve',
  confirm: (n) => `Approve ${n} time log${n === 1 ? '' : 's'}? Your own time and logs no longer waiting are skipped. Each person is told once.`,
  run: async (ids) => bulkApproveSentence(await timelogsApi.bulkApprove(ids)),
};

/** Monday of the week `weeksAgo` before today's, `YYYY-MM-DD` in the browser's time. */
export function mondayOf(today: Date, weeksAgo = 0): string {
  const day = new Date(today.getFullYear(), today.getMonth(), today.getDate() - ((today.getDay() + 6) % 7) - 7 * weeksAgo);
  return `${day.getFullYear()}-${String(day.getMonth() + 1).padStart(2, '0')}-${String(day.getDate()).padStart(2, '0')}`;
}

/**
 * Time logged against tasks. An artist sees only their own logs; a holder of `timelog.view_all` (leads,
 * supervisors) sees the whole project's and approves them, except their own (the server refuses that).
 */
export function useTimelogsListConfig(scope?: { projectId: string }): DirectoryListConfig<Timelog> {
  const me = useContext(AuthContext)?.user?.id ?? '';
  const canApprove = useCan('timelog.approve');
  const canViewAll = useCan('timelog.view_all');
  return {
    title: 'Time logs',
    noun: 'time log',
    subtitle: canViewAll ? 'Time logged on tasks. Submitted entries wait here for approval.' : 'Your time logs. A lead approves them once submitted.',
    queryKey: timelogsApi.keys.lists(),
    fetchPage: timelogsApi.list,
    remove: timelogsApi.remove,
    rowName: (row) => `${row.task_code} ${row.date}`,
    defaultOrdering: '-date',
    searchPlaceholder: 'Search notes',
    basePath: '/timelogs',
    scope: scope ? { project_id: scope.projectId } : undefined,
    rowLink: (row) => `/tasks/${row.task_id}`,
    managePermission: 'timelog.create',
    deletePermission: 'timelog.delete',
    // An approved log is edited by its person or an approver and stays Approved (CR-70); it is never deleted (409).
    canEdit: (row) => row.status !== 'Approved' || row.person_id === me || canApprove,
    canRemove: (row) => row.status !== 'Approved',
    filters: [
      { key: 'status', label: 'Status', options: ['Submitted', 'Approved', 'Rejected', 'Draft'].map((value) => ({ value, label: value })) },
      ...(canViewAll && me ? [{ key: 'person', label: 'Person', options: [{ value: me, label: 'Me' }] }] : []),
      { key: 'billable', label: 'Billing', options: [{ value: 'true', label: 'Billable' }, { value: 'false', label: 'Non-billable' }] },
      // With Status Submitted and every row ticked: approve the week (CR-88)
      {
        key: 'start_date',
        label: 'Logged from',
        options: [
          { value: mondayOf(new Date()), label: 'This week' },
          { value: mondayOf(new Date(), 1), label: 'Since last week' },
        ],
      },
    ],
    bulk: canApprove ? { actions: [approveTimeAction] } : undefined,
    columns: [
      { header: 'Task', cell: (row) => `${row.task_code} · ${row.task_title}` },
      ...(canViewAll ? [{ header: 'Person', cell: (row: Timelog) => row.person_name || '—' }] : []),
      { header: 'Date', cell: (row) => row.date, sortField: 'date' },
      { header: 'Hours', cell: (row) => formatHours(row.duration_hours), sortField: 'duration_hours' },
      {
        header: 'Status',
        cell: (row) => (
          <span className="inline-flex flex-col gap-0.5">
            <StatusBadge status={row.status} />
            {row.status === 'Rejected' && row.rejection_reason && <span className="text-[11px] text-rose-300">{row.rejection_reason}</span>}
          </span>
        ),
      },
      { header: 'Notes', cell: (row) => row.notes || '—' },
    ],
    exportColumns: [
      { header: 'Task', value: (r) => r.task_code },
      { header: 'Person', value: (r) => r.person_name },
      { header: 'Date', value: (r) => r.date },
      { header: 'Hours', value: (r) => toHours(r.duration_hours) },
      { header: 'Billable', value: (r) => r.billable },
      { header: 'Status', value: (r) => r.status },
    ],
    rowActions: (row): RowAction[] => {
      const actions: RowAction[] = [];
      if (canApprove && row.status === 'Submitted' && row.person_id !== me) {
        actions.push({ label: 'Approve', confirm: `Approve ${formatHours(row.duration_hours)} logged by ${row.person_name || 'this person'} on ${row.task_code}?`, run: () => timelogsApi.approve(row.id) });
        actions.push({ label: 'Reject', destructive: true, confirm: `Reject ${formatHours(row.duration_hours)} on ${row.task_code}? The person sees the reason and can resubmit.`, askText: { label: 'Reason', required: true }, run: (_date, reason) => timelogsApi.reject(row.id, reason as string) });
      }
      if (row.status === 'Rejected' && row.person_id === me) {
        actions.push({ label: 'Resubmit', confirm: `Send ${formatHours(row.duration_hours)} on ${row.task_code} for approval again?`, run: () => timelogsApi.update(row.id, { status: 'Submitted' }) });
      }
      return actions;
    },
  };
}

export function timelogsFormFields(): ReadonlyArray<FieldDef> {
  return [
    { kind: 'entity', name: 'task_id', label: 'Task', required: true, render: (p) => <TaskPicker label="Task *" value={p.value} onChange={(id) => p.onChange(id ?? '')} error={p.error} /> },
    { kind: 'date', name: 'date', label: 'Date', required: true, initial: todayIso() },
    // The server refuses non-positive hours on an ordinary entry (CR-14); the form says so before sending.
    { kind: 'number', name: 'duration_hours', label: 'Hours', required: true, positive: true, hint: 'Greater than zero.' },
    { kind: 'textarea', name: 'notes', label: 'Notes' },
    { kind: 'checkbox', name: 'billable', label: 'Billable', initial: true },
  ];
}

export const timelogsFormConfig: DirectoryFormConfig<Timelog> = {
  noun: 'time log',
  listTitle: 'Time logs',
  basePath: '/timelogs',
  queryKey: timelogsApi.keys.lists(),
  alsoInvalidate: [tasksApi.keys.all], // editing an approved log changes the task's logged hours at once
  fields: timelogsFormFields(),
  get: timelogsApi.get,
  create: (input) => timelogsApi.create(input as never),
  update: (id, patch) => timelogsApi.update(id, patch as never),
  // The task cannot change (the update serializer has no `task`): log the time again on the right task.
  immutableOnEdit: ['task_id'],
  afterSavePath: () => '/timelogs',
};
