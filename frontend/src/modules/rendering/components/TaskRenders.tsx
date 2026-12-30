import type React from 'react';
import { renderJobKeys, renderJobsApi } from '@/api/rendering/jobs';
import type { RenderJob, RenderJobStatus } from '@/api/rendering/jobs';
import { QueryBoundary } from '@/components/system/QueryBoundary';
import { formatDateTime } from '@/core/locale/studioLocale';
import { Pagination } from '@/shared/components/Pagination';
import { StatusBadge } from '@/shared/components/StatusBadge';
import { usePaginatedList } from '@/shared/data/usePaginatedList';

/** The farm reads the queue every minute (CR-111, Q-111-3): while a render is still going, ask as often. */
export const RENDER_REFRESH_MS = 60_000;

const LABELS: Record<RenderJobStatus, string> = {
  queued: 'Queued',
  running: 'Rendering',
  paused: 'Paused',
  completed: 'Done',
  failed: 'Failed',
  other: 'Other',
};

/** Still on the farm and not finished, so its state can still change. */
export const isLive = (job: RenderJob) => !job.removed_at && (job.status === 'queued' || job.status === 'running' || job.status === 'paused');

/** How often to ask again: every minute while one of the jobs on screen can still change, else never. */
export const refreshEvery = (rows: RenderJob[]) => (rows.some(isLive) ? RENDER_REFRESH_MS : false);

const frames = (job: RenderJob) => (job.first_frame !== null && job.last_frame !== null ? `${job.first_frame}–${job.last_frame}` : '—');
const when = (iso: string | null) => (iso ? formatDateTime(iso) : '—');

const JobState: React.FC<{ job: RenderJob }> = ({ job }) =>
  job.removed_at ? (
    <span title={`Last seen ${LABELS[job.status].toLowerCase()} (${job.farm_status}), ${formatDateTime(job.removed_at)}`}>
      <StatusBadge status="archived" label="Gone from the farm" />
    </span>
  ) : (
    <span title={job.farm_status}>
      <StatusBadge status={job.status} label={LABELS[job.status]} />
    </span>
  );

/**
 * A task's render jobs on the farm (CR-111), newest first: the task page's Renders tab. Read only; the backend shows
 * them to the task's assignee, the job's artist and holders of `render.view` (Q-111-5).
 */
export const TaskRenders: React.FC<{ taskId: string }> = ({ taskId }) => {
  const list = usePaginatedList({
    queryKey: [...renderJobKeys.lists(), 'task', taskId],
    fetchPage: renderJobsApi.list,
    filters: { task: taskId },
    refetchInterval: refreshEvery,
  });
  const rows = list.rows;

  return (
    <QueryBoundary
      isLoading={list.isLoading}
      error={rows.length === 0 ? list.error : null}
      onRetry={() => void list.refetch()}
      entityName="renders"
      isEmpty={rows.length === 0}
      empty={{ title: 'No renders', description: 'Render jobs of this task on the farm show here about a minute after they are submitted.' }}
    >
      <div className="table-scroll">
        <table aria-label="Renders of this task" className="w-full text-xs">
          <thead className="bg-slate-900 text-left text-slate-400">
            <tr>
              <th className="py-1 pr-3">Render</th>
              <th className="py-1 pr-3">State</th>
              <th className="py-1 pr-3">Progress</th>
              <th className="py-1 pr-3">Frames</th>
              <th className="py-1 pr-3">Artist</th>
              <th className="py-1 pr-3">Submitted</th>
              <th className="py-1">Finished</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-800">
            {rows.map((job) => (
              <tr key={job.id} className="text-slate-300 align-top">
                <td className="py-1.5 pr-3">
                  <div className="font-mono text-slate-200 break-all">{job.name}</div>
                  {job.scene_file && <div className="font-mono text-[11px] text-slate-500 break-all">{job.scene_file}</div>}
                  <div className="text-[11px] text-slate-500">
                    {job.template ? `${job.template} · ` : ''}job {job.external_id}
                  </div>
                </td>
                <td className="py-1.5 pr-3">
                  <JobState job={job} />
                </td>
                <td className="py-1.5 pr-3">{job.progress}%</td>
                <td className="py-1.5 pr-3 whitespace-nowrap">{frames(job)}</td>
                <td className="py-1.5 pr-3">{job.owner_display_name || job.owner_name || '—'}</td>
                <td className="py-1.5 pr-3 whitespace-nowrap">{when(job.submitted_at)}</td>
                <td className="py-1.5 whitespace-nowrap">{when(job.finished_at)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <Pagination currentPage={list.page} totalCount={list.count} pageSize={list.pageSize} totalPages={list.pageCount} onPageChange={list.setPage} onPageSizeChange={list.setPageSize} itemLabel="renders" />
    </QueryBoundary>
  );
};
