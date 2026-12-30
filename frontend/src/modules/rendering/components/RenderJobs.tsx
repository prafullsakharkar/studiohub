import type React from 'react';
import { renderJobKeys, renderJobsApi } from '@/api/rendering/jobs';
import { QueryBoundary } from '@/components/system/QueryBoundary';
import { Pagination } from '@/shared/components/Pagination';
import { usePaginatedList } from '@/shared/data/usePaginatedList';
import { JobState, JobTaskCell, frames, refreshEvery, when } from './jobParts';

/**
 * Render jobs on the farm (CR-111), newest first, in pages (CR-113), asked again every minute while one on screen can
 * still change. Read only; the backend shows a job to its task's assignee, the job's artist and holders of
 * `render.view` (Q-111-5), so each person sees only those.
 */
const RenderJobsTable: React.FC<{ filters: { task: string } | { shot: string }; label: string; empty: string; showTask?: boolean }> = ({
  filters,
  label,
  empty,
  showTask = false,
}) => {
  const list = usePaginatedList({
    queryKey: [...renderJobKeys.lists(), ...Object.entries(filters).flat()],
    fetchPage: renderJobsApi.list,
    filters,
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
      empty={{ title: 'No renders', description: empty }}
    >
      <div className="table-scroll">
        <table aria-label={label} className="w-full text-xs">
          <thead className="bg-slate-900 text-left text-slate-400">
            <tr>
              <th className="py-1 pr-3">Render</th>
              {showTask && <th className="py-1 pr-3">Task</th>}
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
                {showTask && (
                  <td className="py-1.5 pr-3 whitespace-nowrap">
                    <JobTaskCell job={job} />
                  </td>
                )}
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

/** The task page's Renders tab: the task's render jobs. */
export const TaskRenders: React.FC<{ taskId: string }> = ({ taskId }) => (
  <RenderJobsTable
    filters={{ task: taskId }}
    label="Renders of this task"
    empty="Render jobs of this task on the farm show here about a minute after they are submitted."
  />
);

/**
 * The shot page's Renders tab: the render jobs of every task of the shot (`?shot=` goes through the job's task, so a job
 * no task matches is on the Farm page only), each with its task.
 */
export const ShotRenders: React.FC<{ shotId: string }> = ({ shotId }) => (
  <RenderJobsTable
    filters={{ shot: shotId }}
    label="Renders of this shot"
    empty="Render jobs of this shot’s tasks on the farm show here about a minute after they are submitted."
    showTask
  />
);
