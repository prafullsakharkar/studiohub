/**
 * Exhaustive field list for the hand-written `RenderJob` type. It lives outside `__tests__` because tsconfig excludes
 * tests from `tsc`: `Record<keyof T, true>` only fails to compile when this file is compiled. The contract test compares
 * the list with the captured responses.
 */
import type { RenderJob } from './jobs';

export const RENDER_JOB_KEYS: Record<keyof RenderJob, true> = {
  asset_code: true,
  asset_id: true,
  external_id: true,
  farm: true,
  farm_department: true,
  farm_project: true,
  farm_sequence: true,
  farm_shot: true,
  farm_status: true,
  finished_at: true,
  first_frame: true,
  id: true,
  last_frame: true,
  last_seen_at: true,
  link_rule: true,
  name: true,
  output_folder: true,
  owner_display_name: true,
  owner_id: true,
  owner_name: true,
  progress: true,
  project_code: true,
  project_id: true,
  removed_at: true,
  scene_file: true,
  shot_code: true,
  shot_id: true,
  started_at: true,
  status: true,
  submitted_at: true,
  task_code: true,
  task_id: true,
  template: true,
};
