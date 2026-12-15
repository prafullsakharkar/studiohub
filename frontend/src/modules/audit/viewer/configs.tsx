import { auditApi, auditKeys } from '@/api/audit/audit';
import type { ActivityEntry, ApiRequestLog, AuditLogEntry, BackgroundJob, ChangeLog, ErrorLog } from '@/api/audit/audit';
import { ChangeDiff } from '@/components/history/EntityHistory';
import { Badge } from '@/shared/components/Badge';
import { StatusBadge } from '@/shared/components/StatusBadge';
import type { LogListConfig } from './LogListPage';
import { formatDateTime, formatNumber } from '@/core/locale/studioLocale';

const when = (iso: string | null | undefined) => formatDateTime(iso);
const who = (r: { user_name?: string; user_email?: string }) => r.user_name || r.user_email || '—';
const json = (value: unknown) => (
  <pre className="max-h-96 overflow-auto rounded-lg border border-slate-800 bg-slate-950 p-3 text-[11px] text-slate-300 whitespace-pre-wrap break-all">{JSON.stringify(value, null, 2)}</pre>
);
const sevVariant = (s: string) => (s === 'critical' || s === 'error' ? 'error' : s === 'warning' ? 'warning' : 'info');

export const changeLogsConfig: LogListConfig<ChangeLog> = {
  title: 'Change log',
  subtitle: 'Every create, update and delete of the tracked records, with who made it and the before/after values.',
  queryKey: [...auditKeys.all, 'change-logs'],
  fetchPage: auditApi.changeLogs.list,
  searchPlaceholder: 'Search record or description…',
  dateRange: true,
  filters: [
    { key: 'change_type', label: 'Change', options: [{ value: 'create', label: 'Create' }, { value: 'update', label: 'Update' }, { value: 'delete', label: 'Delete' }] },
    { key: 'target_type', label: 'Record type' },
  ],
  rowTitle: (r) => `${r.change_type} ${r.target_type} ${r.target_name}`,
  columns: [
    { header: 'When', sort: 'created_at', cell: (r) => when(r.created_at) },
    { header: 'Change', sort: 'change_type', cell: (r) => <Badge variant={r.change_type === 'create' ? 'success' : r.change_type === 'delete' ? 'error' : 'info'}>{r.change_type}</Badge> },
    { header: 'Record', sort: 'target_type,target_name', cell: (r) => `${r.target_type}: ${r.target_name}` },
    { header: 'By', cell: who },
    { header: 'Fields', cell: (r) => r.changed_fields.join(', ') || '—' },
  ],
  detail: (r) => <ChangeDiff log={r} />,
  exportColumns: [
    { header: 'When', value: (r) => r.created_at },
    { header: 'Change', value: (r) => r.change_type },
    { header: 'Record type', value: (r) => r.target_type },
    { header: 'Record', value: (r) => r.target_name },
    { header: 'By', value: (r) => who(r) },
    { header: 'Fields', value: (r) => r.changed_fields.join(' ') },
  ],
};

export const auditLogsConfig: LogListConfig<AuditLogEntry> = {
  title: 'Audit log',
  subtitle: 'Business and security actions (approvals, deliveries, publishing, scheduling, masterdata events).',
  queryKey: [...auditKeys.all, 'audit-logs'],
  fetchPage: auditApi.auditLogs.list,
  searchPlaceholder: 'Search action, record, actor…',
  rowTitle: (r) => `${r.action} ${r.entity_type}`,
  columns: [
    { header: 'When', sort: 'created_at', cell: (r) => when(r.created_at) },
    { header: 'Action', sort: 'action', cell: (r) => <span className="font-mono">{r.action}</span> },
    { header: 'Record', sort: 'target_type,target_name', cell: (r) => `${r.entity_type}${r.entity_code ? `: ${r.entity_code}` : ''}` },
    { header: 'By', cell: who },
    { header: 'Description', sort: 'description', cell: (r) => <span className="line-clamp-1">{r.description}</span> },
  ],
  detail: (r) => json(r),
};

export const activityConfig: LogListConfig<ActivityEntry> = {
  title: 'Activity',
  subtitle: 'A feed of what people did.',
  queryKey: [...auditKeys.all, 'activity'],
  fetchPage: auditApi.activity.list,
  rowTitle: (r) => r.action,
  columns: [
    { header: 'When', sort: 'created_at', cell: (r) => when(r.timestamp || r.created_at) },
    { header: 'Who', cell: (r) => r.actor_name || r.actor_email || '—' },
    { header: 'Action', sort: 'activity_type', cell: (r) => <span className="font-mono">{r.action}</span> },
    { header: 'Description', sort: 'description', cell: (r) => <span className="line-clamp-1">{r.description}</span> },
  ],
  detail: (r) => json(r),
};

const METHODS = ['GET', 'POST', 'PUT', 'PATCH', 'DELETE'].map((m) => ({ value: m, label: m }));

export const apiRequestsConfig: LogListConfig<ApiRequestLog> = {
  title: 'API requests',
  subtitle: 'Requests the API served, with status and timing.',
  queryKey: [...auditKeys.all, 'api-requests'],
  fetchPage: auditApi.apiRequests.list,
  searchPlaceholder: 'Search path, method, user, IP…',
  dateRange: true,
  filters: [
    { key: 'method', label: 'Method', options: METHODS },
    { key: 'status_code', label: 'Status code' },
  ],
  rowTitle: (r) => `${r.method} ${r.path}`,
  columns: [
    { header: 'When', sort: 'created_at', cell: (r) => when(r.created_at) },
    { header: 'Method', sort: 'method', cell: (r) => <span className="font-mono">{r.method}</span> },
    { header: 'Path', sort: 'path', cell: (r) => <span className="font-mono line-clamp-1">{r.path}</span> },
    { header: 'Status', sort: 'status_code', cell: (r) => <Badge variant={r.status_code >= 500 ? 'error' : r.status_code >= 400 ? 'warning' : 'success'}>{r.status_code}</Badge> },
    { header: 'Time', sort: 'response_time_ms', cell: (r) => `${r.response_time_ms} ms` },
    { header: 'User', cell: who },
  ],
  detail: (r) => json(r),
  exportColumns: [
    { header: 'When', value: (r) => r.created_at },
    { header: 'Method', value: (r) => r.method },
    { header: 'Path', value: (r) => r.path },
    { header: 'Status', value: (r) => r.status_code },
    { header: 'Time (ms)', value: (r) => r.response_time_ms },
    { header: 'User', value: (r) => who(r) },
  ],
};

/** The statuses the backend writes (`BackgroundJob.STATUS_CHOICES`); "started" is running. */
const jobStatuses = [
  { value: 'queued', label: 'Queued' },
  { value: 'started', label: 'Started' },
  { value: 'progress', label: 'In progress' },
  { value: 'completed', label: 'Completed' },
  { value: 'failed', label: 'Failed' },
  { value: 'cancelled', label: 'Cancelled' },
];

/** A Celery task's row names the task in `description` (CR-97); a job without one shows its type. */
const jobName = (r: BackgroundJob) => r.description || r.job_type;

/** How long the job ran, from its start to its end; blank until both are known. */
export function jobDuration(r: Pick<BackgroundJob, 'started_at' | 'completed_at'>): string {
  if (!r.started_at || !r.completed_at) return '—';
  const ms = Date.parse(r.completed_at) - Date.parse(r.started_at);
  if (!Number.isFinite(ms) || ms < 0) return '—';
  if (ms < 1000) return `${formatNumber(ms)} ms`;
  const seconds = ms / 1000;
  if (seconds < 60) return `${formatNumber(Math.round(seconds * 10) / 10)} s`;
  return `${formatNumber(Math.floor(seconds / 60))} min ${formatNumber(Math.round(seconds % 60))} s`;
}

/**
 * Every background task the workers ran (CR-97) and the two inline jobs (delivery Submit, export Republish).
 * The page only records what ran: there is no Retry or Cancel, the backend refuses both (409 `not_supported`).
 */
export const backgroundJobsConfig: LogListConfig<BackgroundJob> = {
  title: 'Background jobs',
  subtitle: 'What ran in the background and how it ended: review copies, e-mails, scheduled work, exports.',
  queryKey: [...auditKeys.all, 'background-jobs'],
  fetchPage: auditApi.backgroundJobs.list,
  searchPlaceholder: 'Search job, type, worker…',
  dateRange: true,
  filters: [
    { key: 'status', label: 'Status', options: jobStatuses },
    { key: 'job_type', label: 'Job type' },
  ],
  rowTitle: (r) => `${jobName(r)} ${r.job_id}`,
  columns: [
    { header: 'Created', sort: 'created_at', cell: (r) => when(r.created_at) },
    { header: 'Job', sort: 'description', cell: (r) => <span className="font-mono text-xs">{jobName(r)}</span> },
    { header: 'Status', sort: 'status', cell: (r) => <StatusBadge status={r.status} /> },
    { header: 'Took', cell: (r) => jobDuration(r) },
    { header: 'Message', cell: (r) => <span className="line-clamp-1">{r.error_message || '—'}</span> },
    { header: 'Worker', sort: 'worker_id', cell: (r) => r.worker_id || '—' },
  ],
  detail: (r) => json(r),
};

export const errorLogsConfig: LogListConfig<ErrorLog> = {
  title: 'Error log',
  subtitle: 'Errors the system recorded. Resolving needs audit.update.',
  queryKey: [...auditKeys.all, 'error-logs'],
  fetchPage: auditApi.errorLogs.list,
  searchPlaceholder: 'Search message, type, code, path…',
  dateRange: true,
  filters: [
    { key: 'severity', label: 'Severity', options: ['info', 'warning', 'error', 'critical'].map((s) => ({ value: s, label: s })) },
    { key: 'error_type', label: 'Error type' },
  ],
  rowTitle: (r) => `${r.error_type}: ${r.message.slice(0, 40)}`,
  columns: [
    { header: 'When', sort: 'created_at', cell: (r) => when(r.created_at) },
    { header: 'Severity', sort: 'severity', cell: (r) => <Badge variant={sevVariant(r.severity)}>{r.severity}</Badge> },
    { header: 'Type', sort: 'error_type', cell: (r) => r.error_type },
    { header: 'Message', sort: 'message', cell: (r) => <span className="line-clamp-1">{r.message}</span> },
    { header: 'Resolved', sort: 'resolved', cell: (r) => (r.resolved ? <StatusBadge status="Resolved" /> : <StatusBadge status="Open" />) },
  ],
  detail: (r) => json(r),
  actions: [{ label: 'Resolve', when: (r) => !r.resolved, confirm: () => 'Mark this error as resolved?', run: (r) => auditApi.errorLogs.resolve(r.id) }],
};
