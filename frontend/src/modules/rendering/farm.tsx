import { useQuery } from '@tanstack/react-query';
import type React from 'react';
import { Link } from 'react-router-dom';
import { renderJobKeys, renderJobsApi } from '@/api/rendering/jobs';
import type { RenderJob } from '@/api/rendering/jobs';
import { formatNumber } from '@/core/locale/studioLocale';
import type { DirectoryListConfig } from '@/modules/directory/types';
import { cn } from '@/shared/utils/cn';
import { JobState, RENDER_REFRESH_MS, frames, refreshEvery, when } from './components/jobParts';

/** The tiles of the strip: jobs the farm still lists, by state (a job the farm dropped keeps its last state). */
export const FARM_TILES = [
  { status: 'running', label: 'Rendering', tone: 'text-sky-300' },
  { status: 'queued', label: 'Queued' },
  { status: 'paused', label: 'Paused' },
  { status: 'failed', label: 'Failed', tone: 'text-rose-300' },
  { status: 'completed', label: 'Done', tone: 'text-emerald-300' },
] as const;

type Counts = Record<(typeof FARM_TILES)[number]['status'], number>;

/** How the farm stands on the toolbar's project, asked again every minute while something renders or waits. */
export const FarmStats: React.FC<{ projectId: string }> = ({ projectId }) => {
  const counts = useQuery({
    queryKey: [...renderJobKeys.lists(), 'stats', projectId],
    queryFn: async ({ signal }) => {
      const entries = await Promise.all(
        FARM_TILES.map(async ({ status }) => [status, (await renderJobsApi.list({ project: projectId, status, removed: false, page_size: 1 }, signal)).count] as const)
      );
      return Object.fromEntries(entries) as Counts;
    },
    refetchInterval: (query) => {
      const c = query.state.data;
      return c && c.running + c.queued + c.paused > 0 ? RENDER_REFRESH_MS : false;
    },
  });
  if (!counts.data) return null;
  const c = counts.data;
  return (
    <dl aria-label="On the farm now" className="grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-5">
      {FARM_TILES.map((t) => (
        <div key={t.status} className="rounded-xl border border-slate-800 bg-slate-900/60 p-3">
          <dt className="text-[11px] uppercase tracking-wide text-slate-500">{t.label}</dt>
          <dd className={cn('mt-1 font-mono text-xl text-slate-100', c[t.status] > 0 && 'tone' in t ? t.tone : undefined)}>{formatNumber(c[t.status])}</dd>
        </div>
      ))}
    </dl>
  );
};

/** The task a job is linked to, or the farm's own sequence and shot when StudioHub has no such task (yet). */
export const JobTaskCell: React.FC<{ job: RenderJob }> = ({ job }) =>
  job.task_id ? (
    <Link to={`/tasks/${job.task_id}?tab=renders`} className="text-cyan-300 hover:underline">
      {job.task_code}
    </Link>
  ) : (
    <span className="text-slate-400" title="No StudioHub task matches this job's shot and step">
      {[job.farm_sequence, job.farm_shot].filter(Boolean).join('/') || '—'} · not linked
    </span>
  );

/**
 * `/farm`: every render job of the toolbar's project the caller may see (CR-111, Q-111-5: `render.view` sees the
 * project's farm), newest first, in pages (CR-113), asked again every minute while a job on screen can change.
 * Read only: StudioHub never changes anything on the farm.
 */
export function useFarmListConfig(scope: { projectId: string }): DirectoryListConfig<RenderJob> {
  return {
    title: 'Render farm',
    noun: 'render',
    subtitle: 'Render jobs of this project on the studio’s Muster farm, read every minute. StudioHub only reads the farm.',
    queryKey: renderJobKeys.lists(),
    fetchPage: renderJobsApi.list,
    // Read only: no create, edit or delete, and no detail page (a job opens its task).
    remove: async () => undefined,
    canEdit: () => false,
    canRemove: () => false,
    managePermission: 'render.farm.manage',
    createPermission: 'render.create',
    rowLink: () => null,
    rowName: (row) => row.name,
    defaultOrdering: '-submitted_at',
    searchPlaceholder: 'Search job, artist, task or shot',
    basePath: '/farm',
    scope: { project: scope.projectId },
    refetchInterval: refreshEvery,
    summary: () => <FarmStats projectId={scope.projectId} />,
    filters: [
      { key: 'status', label: 'State', options: FARM_TILES.map(({ status, label }) => ({ value: status, label })) },
      { key: 'removed', label: 'On the farm', options: [{ value: 'false', label: 'Still on the farm' }, { value: 'true', label: 'Gone from the farm' }] },
      { key: 'linked', label: 'Task', options: [{ value: 'true', label: 'Linked to a task' }, { value: 'false', label: 'Not linked' }] },
      { key: 'owner', label: 'Artist', options: [{ value: 'me', label: 'Mine' }] },
    ],
    columns: [
      {
        header: 'Render',
        sortField: 'name',
        cell: (row) => (
          <div>
            <div className="font-mono text-xs text-slate-200 break-all">{row.name}</div>
            <div className="text-[11px] text-slate-500">
              {row.template ? `${row.template} · ` : ''}job {row.external_id}
            </div>
          </div>
        ),
      },
      { header: 'Task', cell: (row) => <JobTaskCell job={row} /> },
      { header: 'State', sortField: 'status', cell: (row) => <JobState job={row} /> },
      { header: 'Progress', sortField: 'progress', cell: (row) => `${row.progress}%` },
      { header: 'Frames', cell: frames },
      { header: 'Artist', cell: (row) => row.owner_display_name || row.owner_name || '—' },
      { header: 'Submitted', sortField: 'submitted_at', cell: (row) => when(row.submitted_at) },
      { header: 'Finished', sortField: 'finished_at', cell: (row) => when(row.finished_at) },
    ],
    exportColumns: [
      { header: 'Job', value: (r) => r.external_id },
      { header: 'Name', value: (r) => r.name },
      { header: 'Task', value: (r) => r.task_code ?? '' },
      { header: 'Shot', value: (r) => r.shot_code ?? `${r.farm_sequence}/${r.farm_shot}` },
      { header: 'State', value: (r) => (r.removed_at ? 'gone from the farm' : r.status) },
      { header: 'Farm state', value: (r) => r.farm_status },
      { header: 'Progress', value: (r) => r.progress },
      { header: 'First frame', value: (r) => r.first_frame ?? '' },
      { header: 'Last frame', value: (r) => r.last_frame ?? '' },
      { header: 'Artist', value: (r) => r.owner_name },
      { header: 'Submitted', value: (r) => r.submitted_at ?? '' },
      { header: 'Finished', value: (r) => r.finished_at ?? '' },
      { header: 'Scene', value: (r) => r.scene_file },
    ],
  };
}
