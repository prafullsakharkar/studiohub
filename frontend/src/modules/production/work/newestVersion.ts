import { REVIEW_MEDIA_POLL_MS, reviewMediaInFlight, versionsApi } from '@/api/production/review';
import type { Version } from '@/api/production/review';

/** A task's newest version, or null; asked again while its review copy is being made. */
export const newestVersionQuery = (taskId: string) => ({
  queryKey: [...versionsApi.keys.lists(), 'newest', taskId] as const,
  queryFn: async ({ signal }: { signal?: AbortSignal }): Promise<Version | null> => (await versionsApi.list({ task_id: taskId, ordering: '-created_at', page_size: 1 }, signal)).results[0] ?? null,
  refetchInterval: (query: { state: { data?: Version | null } }) => (reviewMediaInFlight(query.state.data?.review_media_job) ? REVIEW_MEDIA_POLL_MS : (false as const)),
});

/**
 * A version of `me` that was submitted and whose movie never arrived, could not be read, or whose frames stopped
 * before the last (CR-77): the next submit finishes it instead of making another one.
 */
export function isUnfinished(version: Version | null | undefined, me: string | undefined): boolean {
  if (!version || !me || version.artist_id !== me || version.status !== 'Pending Review') return false;
  const job = version.review_media_job;
  return !version.review_media && !version.video_url && (!job || job.status === 'failed' || job.status === 'uploading');
}
