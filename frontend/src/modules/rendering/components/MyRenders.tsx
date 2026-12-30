import { useQuery } from '@tanstack/react-query';
import type React from 'react';
import { Link } from 'react-router-dom';
import { renderJobKeys, renderJobsApi } from '@/api/rendering/jobs';
import type { RenderJob, RenderJobStatus } from '@/api/rendering/jobs';
import { formatDateTime } from '@/core/locale/studioLocale';
import { StatusBadge } from '@/shared/components/StatusBadge';
import { refreshEvery } from './jobParts';

/** A finished render keeps its chip this long: the farm keeps done jobs for weeks, and a chip on every task says nothing. */
export const DONE_SHOWN_MS = 24 * 60 * 60 * 1000;

/** What My Work asks for: the caller's own renders the farm still lists, on the toolbar's project, newest first. */
export const myRendersParams = (projectId: string) => ({ project: projectId, owner: 'me', removed: 'false', ordering: '-submitted_at', page_size: 500 });

/** Whether a task's newest render earns a chip: while it can change, when it failed, and for a day once it is done. */
export function showsChip(job: RenderJob, now: number): boolean {
  if (job.status === 'completed') return Boolean(job.finished_at) && now - Date.parse(job.finished_at as string) < DONE_SHOWN_MS;
  return job.status !== 'other';
}

/**
 * The caller's newest render of each task, from one request (not one per task), asked again every minute while one of
 * them is still on its way (CR-111). A render no task matches is left out: it has no task to show it on.
 */
export function useMyRenders(projectId: string | null | undefined): Map<string, RenderJob> {
  const params = myRendersParams(projectId ?? '');
  const list = useQuery({
    queryKey: [...renderJobKeys.lists(), 'mine', params],
    queryFn: ({ signal }) => renderJobsApi.list(params, signal),
    enabled: Boolean(projectId),
    refetchInterval: (query) => refreshEvery(query.state.data?.results ?? []),
  });
  const newest = new Map<string, RenderJob>();
  for (const job of list.data?.results ?? []) if (job.task_id && !newest.has(job.task_id)) newest.set(job.task_id, job);
  return newest;
}

const CHIP: Record<RenderJobStatus, string> = {
  queued: 'Render queued',
  running: 'Rendering',
  paused: 'Render paused',
  failed: 'Render failed',
  completed: 'Rendered',
  other: '',
};

/** The task's newest render on the farm, linking to the task's Renders tab; nothing when it earns no chip. */
export const RenderChip: React.FC<{ job?: RenderJob; now?: number }> = ({ job, now = Date.now() }) => {
  if (!job?.task_id || !showsChip(job, now)) return null;
  const label = job.status === 'running' ? `${CHIP.running} ${job.progress}%` : CHIP[job.status];
  const finished = job.finished_at ? `, finished ${formatDateTime(job.finished_at)}` : '';
  return (
    <Link to={`/tasks/${job.task_id}?tab=renders`} aria-label={`${label}: ${job.name}`} title={`${job.name} (${job.farm_status}${finished})`} className="inline-flex">
      <StatusBadge status={job.status} label={label} />
    </Link>
  );
};
