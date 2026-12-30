import { apiClient } from '@/api/client/ApiClient';
import { createQueryKeys } from '@/shared/data/queryKeys';

/** StudioHub's reading of a farm job's state (`RenderJobStatus`); `farm_status` keeps the farm's own words. */
export type RenderJobStatus = 'queued' | 'running' | 'paused' | 'completed' | 'failed' | 'other';

/**
 * One render job as StudioHub copied it from the farm (CR-111, read only). Newer than the generated schema snapshot,
 * so typed here and pinned in `jobsRowKeys.ts` to `samples/rendering/_render_jobs_flow.json`. `removed_at` is set once
 * the farm no longer lists the job; the row stays, with the state it last had.
 */
export interface RenderJob {
  id: string;
  farm: string;
  /** The farm's job id. */
  external_id: string;
  name: string;
  /** The artist read from the job name (the farm's logins are shared); `owner_id` when it is a StudioHub account. */
  owner_name: string;
  owner_id: string | null;
  owner_display_name: string | null;
  template: string;
  status: RenderJobStatus;
  farm_status: string;
  progress: number;
  first_frame: number | null;
  last_frame: number | null;
  scene_file: string;
  output_folder: string;
  farm_project: string;
  farm_department: string;
  farm_sequence: string;
  farm_shot: string;
  project_id: string | null;
  project_code: string | null;
  task_id: string | null;
  task_code: string | null;
  shot_id: string | null;
  shot_code: string | null;
  asset_id: string | null;
  asset_code: string | null;
  link_rule: string;
  submitted_at: string | null;
  started_at: string | null;
  finished_at: string | null;
  last_seen_at: string;
  removed_at: string | null;
}

/** Filters of `GET rendering/jobs/`; the backend narrows the rows to what the caller may see (Q-111-5). */
export interface RenderJobFilters {
  task?: string;
  shot?: string;
  project?: string;
  /** `false`: only the jobs the farm still lists. */
  removed?: boolean;
}

export const renderJobKeys = createQueryKeys('rendering-jobs');

/** `GET rendering/jobs/`: a bare array, newest submitted first (the route does not page). */
export const renderJobsApi = {
  list: (filters: RenderJobFilters, signal?: AbortSignal) => apiClient.get<RenderJob[]>('/api/v1/rendering/jobs/', { params: { ...filters }, signal }),
};
