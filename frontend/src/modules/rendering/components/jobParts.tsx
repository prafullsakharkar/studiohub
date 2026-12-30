import type React from 'react';
import type { RenderJob, RenderJobStatus } from '@/api/rendering/jobs';
import { formatDateTime } from '@/core/locale/studioLocale';
import { StatusBadge } from '@/shared/components/StatusBadge';

/** The farm reads the queue every minute (CR-111, Q-111-3): while a render is still going, ask as often. */
export const RENDER_REFRESH_MS = 60_000;

export const LABELS: Record<RenderJobStatus, string> = {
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

export const frames = (job: RenderJob) => (job.first_frame !== null && job.last_frame !== null ? `${job.first_frame}–${job.last_frame}` : '—');
export const when = (iso: string | null) => (iso ? formatDateTime(iso) : '—');

export const JobState: React.FC<{ job: RenderJob }> = ({ job }) =>
  job.removed_at ? (
    <span title={`Last seen ${LABELS[job.status].toLowerCase()} (${job.farm_status}), ${formatDateTime(job.removed_at)}`}>
      <StatusBadge status="archived" label="Gone from the farm" />
    </span>
  ) : (
    <span title={job.farm_status}>
      <StatusBadge status={job.status} label={LABELS[job.status]} />
    </span>
  );
