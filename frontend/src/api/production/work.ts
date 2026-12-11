import { apiClient } from '@/api/client/ApiClient';
import { resourceApi } from '@/api/masterdata/resource';
import { archivable } from './structure';
import { UPLOAD_TIMEOUT_MS } from './review';
import type { Version } from './review';
import type { BulkResult, ExistenceResult } from './structure';

/**
 * Production work: shots, assets, tasks, timelogs, task templates. Row types are pinned to
 * docs/sync/samples/production/_work_flow.json (see backend-change-requests.md, "Phase 6 notes").
 *
 * Three rules the capture established:
 *  - reads name the parent `project_id`, writes take `project`; a task is linked with
 *    `entity_type` + `entity_id` (`shot_id` on a write is silently dropped);
 *  - write responses are NOT read-shaped (a task saved with `task_type_id` answers without any task type; the detail has `task_type_code`): re-read the record;
 *  - timelog hours are numbers on reads and strings on write responses; tasks carry hour strings.
 */
const V1 = '/api/v1';

export const SHOT_STATUSES = ['Not Started', 'In Progress', 'Pending Review', 'Approved', 'Retake', 'On Hold', 'Archived'] as const;
export const TASK_STATUSES = ['Not Started', 'In Progress', 'Pending Review', 'Approved', 'Retake', 'Archived'] as const;
export const ASSET_STATUSES = TASK_STATUSES;
export const TASK_PRIORITIES = ['Critical', 'High', 'Medium', 'Low'] as const;
export const ASSET_CATEGORIES = ['Character', 'Environment', 'Vehicle', 'Prop', 'FX Rig', 'Shader & LookDev', 'Matte Painting', 'Crowd Agent', 'Costume / Groom'] as const;
export const TIMELOG_STATUSES = ['Draft', 'Submitted', 'Approved', 'Rejected'] as const;
/** What a task is about; `General` is a project-level task with no link. */
export const TASK_ENTITY_TYPES = ['Shot', 'Asset', 'Sequence', 'General'] as const;
/** A template targets a shot or an asset only. */
export const TEMPLATE_ENTITY_TYPES = ['Shot', 'Asset'] as const;

export type ShotStatus = (typeof SHOT_STATUSES)[number];
export type TaskStatus = (typeof TASK_STATUSES)[number];
export type TaskPriority = (typeof TASK_PRIORITIES)[number];
export type TimelogStatus = (typeof TIMELOG_STATUSES)[number];

// ----------------------------------------------------------------------------------------------- shots

export interface Shot {
  id: string;
  uuid: string;
  code: string;
  name: string;
  description: string;
  status: string;
  frame_in: number;
  frame_out: number;
  frame_count: number;
  handle_frames: number;
  thumbnail_url: string;
  video_url: string;
  current_version: string;
  current_version_id: string | null;
  assigned_artist_id: string | null;
  assigned_artist_name: string;
  supervisor_approved: boolean;
  client_approved: boolean;
  /** `{layout, animation, fx, lighting, comp}` → stage status. */
  pipeline: Record<string, string>;
  /** RP-20 (C-RP-52): the shot's grade, its ASC CDL, applied to review copies while the project's `review_grades` is on. */
  grade: ShotGrade | null;
  /** The file and correction the grade was imported from, e.g. `reel1.ccc (SH010)`; blank when typed. */
  grade_source: string;
  grade_updated_at: string | null;
  project_id: string;
  project_code: string;
  sequence_id: string | null;
  sequence_code: string;
  episode_id: string | null;
  show_id: string | null;
  created_at: string;
  updated_at: string;
}
/**
 * A shot's grade, its ASC CDL (RP-20, C-RP-52): red, green and blue each. Slope 0 to 10, offset -1 to 1, power above 0
 * up to 10, saturation 0 to 10; the server keeps six decimal places.
 */
export interface ShotGrade {
  slope: [number, number, number];
  offset: [number, number, number];
  power: [number, number, number];
  saturation: number;
}

/** One correction of an imported file matched to a shot (C-RP-54). `id` is the correction's id in the file. */
export interface GradeImportMatch {
  id: string;
  shot: { id: string; code: string };
  old: ShotGrade | null;
  new: ShotGrade;
}

/**
 * `POST projects/{id}/grades/import/` (RP-20, C-RP-54; RP-22, C-RP-55), pinned to docs/sync/samples/production/_shot_grades_flow.json.
 * Only shots the caller may update are matched; a shot they cannot see is `unmatched`. For an EDL or an ALE each id is
 * `event <n>: <name>` or `row <n>: <name>`, and an unmatched one lists every name tried.
 */
export interface GradeImport {
  dry_run: boolean;
  file_name: string;
  corrections: number;
  matched: GradeImportMatch[];
  unchanged: Omit<GradeImportMatch, 'old' | 'new'>[];
  unmatched: string[];
  invalid: { id: string; field: string; message: string }[];
  /** How many shots were written: 0 on a dry run. */
  applied: number;
  /** EDL events or ALE rows without a grade: counted, not listed (Q-RP-104); 0 for CDL files. */
  ungraded: number;
}

export interface ShotInput {
  project: string;
  code: string;
  name?: string;
  description?: string;
  sequence_id?: string | null;
  /** Required by the server when the project is episodic. */
  episode_id?: string | null;
  show_id?: string | null;
  status?: string;
  frame_in?: number;
  frame_out?: number;
  handle_frames?: number;
  assigned_artist?: string | null;
  /** RP-20: edit only; null clears it. 400 on `grade` naming the part out of range. */
  grade?: ShotGrade | null;
}

/** `GET /shots/{id}/assets/`: a bare array. */
export interface ShotAssetLink {
  id: string;
  shot_id: string;
  asset_id: string;
  asset_code: string;
  asset_name: string;
  asset_category: string;
  asset_status: string;
  thumbnail_url: string;
  quantity: number;
  notes: string;
  created_at: string;
}
/** `GET /assets/{id}/shots/`: a bare array. */
export interface AssetShotLink {
  id: string;
  asset_id: string;
  shot_id: string;
  shot_code: string;
  shot_name: string;
  shot_status: string;
  quantity: number;
  notes: string;
  created_at: string;
}
/** `GET /{shots,tasks,timelogs}/{id}/status-history/`: a bare array, newest first. */
export interface StatusHistoryRow {
  id: string;
  entity_type: string;
  entity_id: string;
  entity_code: string;
  from_status: string;
  to_status: string;
  reason: string;
  actor_id: string;
  actor_name: string;
  changed_at: string;
}

export const shotsApi = {
  ...archivable<Shot, ShotInput>('shots', `${V1}/shots/`),
  /**
   * Only from Pending Review, and needs `shot.approve` (the supervisor's, not leads': CR-87); any other state is 400
   * `invalid_transition`. 409 `tasks_open` while a live task of the shot is not approved; the message names them.
   */
  approve: (id: string) => apiClient.post<Shot>(`${V1}/shots/${id}/approve/`, {}),
  /** An approved shot goes back to Retake; needs `shot.approve` and a reason (CR-76). Its tasks are not touched. */
  reopen: (id: string, reason: string) => apiClient.post<Shot>(`${V1}/shots/${id}/reopen/`, { reason }),
  /** Needs `production.code.rename`. */
  renameCode: (id: string, code: string) => apiClient.post<Shot>(`${V1}/shots/${id}/rename-code/`, { code }),
  statusHistory: (id: string, signal?: AbortSignal) => apiClient.get<StatusHistoryRow[]>(`${V1}/shots/${id}/status-history/`, { signal }),
  assets: (id: string, signal?: AbortSignal) => apiClient.get<ShotAssetLink[]>(`${V1}/shots/${id}/assets/`, { signal }),
  linkAsset: (id: string, input: { asset_id: string; quantity?: number; notes?: string }) => apiClient.post<ShotAssetLink>(`${V1}/shots/${id}/assets/`, input),
  updateAssetLink: (id: string, assetId: string, patch: { quantity?: number; notes?: string }) => apiClient.patch<ShotAssetLink>(`${V1}/shots/${id}/assets/${assetId}/`, patch),
  unlinkAsset: (id: string, assetId: string) => apiClient.delete<void>(`${V1}/shots/${id}/assets/${assetId}/`),
  /**
   * RP-20 (C-RP-54): the shots' grades from a client's `.cc`, `.ccc` or `.cdl` file (1 MiB at most); `shot.update`. A dry
   * run unless `dryRun` is false, which writes every matched shot or none. 400 on `file` for a file that cannot be read.
   */
  importGrades: (projectId: string, file: File, dryRun: boolean) => {
    const form = new FormData();
    form.append('file', file);
    form.append('dry_run', dryRun ? 'true' : 'false');
    return apiClient.upload<GradeImport>(`${V1}/projects/${projectId}/grades/import/`, form);
  },
  /**
   * RP-27 (C-RP-62): the graded shots the caller reads, or one sequence's, as a `.ccc`, saved as the server names it
   * (`gradeExportName`); `shot.view`. An unknown sequence gives an empty collection. Each export is an audit row.
   */
  exportGrades: (projectId: string, projectCode: string, sequenceId?: string) =>
    apiClient.download(`${V1}/projects/${projectId}/grades/export/`, gradeExportName(projectCode), { params: { sequence_id: sequenceId } }),
};

/** RP-27 (C-RP-62): the exported file's name, as the server gives it in `Content-Disposition` (not readable cross-origin). */
export const gradeExportName = (projectCode: string) => `${projectCode}_grades.ccc`;

// ---------------------------------------------------------------------------------------------- assets

export interface Asset {
  id: string;
  uuid: string;
  code: string;
  name: string;
  description: string;
  category: string;
  status: string;
  version: string;
  software: string;
  file_format: string;
  poly_count: number;
  lod_levels: number;
  usd_prim_path: string;
  thumbnail_url: string;
  turntable_video_url: string;
  tags: string[];
  is_archived: boolean;
  asset_type_id: string | null;
  asset_type_code: string;
  asset_type_name: string;
  assigned_artist_id: string | null;
  assigned_artist_name: string;
  assigned_artist_avatar: string | null;
  department_id: string | null;
  department_name: string;
  team_id: string | null;
  team_name: string;
  parent_asset_id: string | null;
  project_id: string;
  project_code: string;
  project_name: string;
  show_id: string | null;
  created_at: string;
  updated_at: string;
}
export interface AssetInput {
  project: string;
  code: string;
  name: string;
  category: string;
  description?: string;
  status?: string;
  software?: string;
  file_format?: string;
  tags?: string[];
  asset_type_id?: string | null;
  assigned_artist?: string | null;
  parent_asset?: string | null;
  team?: string | null;
  show_id?: string | null;
}

export const assetsApi = {
  ...archivable<Asset, AssetInput>('assets', `${V1}/assets/`),
  /** Needs `production.code.rename`. */
  renameCode: (id: string, code: string) => apiClient.post<Asset>(`${V1}/assets/${id}/rename-code/`, { code }),
  shots: (id: string, signal?: AbortSignal) => apiClient.get<AssetShotLink[]>(`${V1}/assets/${id}/shots/`, { signal }),
};

// ----------------------------------------------------------------------------------------------- tasks

export interface Task {
  id: string;
  uuid: string;
  code: string;
  title: string;
  description: string;
  status: string;
  priority: string;
  due_date: string | null;
  /** Decimal strings, unlike timelog hours. `pending_hours` can be negative. */
  estimated_hours: string;
  logged_hours: string;
  pending_hours: string;
  entity_type: string;
  entity_id: string;
  entity_code: string;
  entity_name: string;
  /** The link, readable only: set it with `entity_type` + `entity_id`. */
  shot_id: string | null;
  asset_id: string | null;
  sequence_id: string | null;
  task_type_id: string | null;
  task_type_code: string;
  task_type_name: string;
  /** CR-78: the task this one was split from (null when it is not a part), and its live parts the caller can open. */
  split_from_id: string | null;
  split_from_code: string | null;
  parts_count: number;
  department: string;
  department_id: string;
  team_id: string | null;
  team_name: string;
  assignee_id: string | null;
  assignee_name: string;
  assignee_role: string;
  assignee_avatar: string | null;
  reviewer_id: string | null;
  reviewer_name: string;
  reviewer_avatar: string | null;
  vendor_id: string;
  vendor_name: string;
  vendor_code: string;
  software: string;
  tags: string[];
  workflow: Record<string, unknown>;
  schedule: Record<string, unknown>;
  dependencies: Record<string, unknown>;
  is_archived: boolean;
  project_id: string;
  project_code: string;
  project_name: string;
  created_at: string;
  updated_at: string;
}
export interface TaskInput {
  project: string;
  title: string;
  code: string;
  entity_type?: string;
  entity_id?: string;
  task_type_id?: string | null;
  /** CR-78: a task id (same project, shot, asset or sequence and type, not itself a part), or null to clear it. */
  split_from?: string | null;
  assignee?: string | null;
  reviewer?: string | null;
  team?: string | null;
  priority?: string;
  status?: string;
  due_date?: string | null;
  estimated_hours?: string | number;
  description?: string;
  tags?: string[];
  software?: string;
}

/** `bulk-status` answers 200, or 207 when any item failed: per-item `ok` / `error`. */
export interface BulkStatusResult {
  success: boolean;
  updated_count: number;
  failed_count: number;
  results: Array<{ id: string; ok: boolean; error: 'not_found' | 'invalid_transition' | 'not_permitted' | null }>;
}
export interface BulkAssignResult {
  success: boolean;
  updated_count: number;
  results: Array<{ id: string; status: string }>;
}

/**
 * The status of all of a shot's or asset's tasks of one type (CR-71). Tasks without a type are grouped by the task they
 * were split from (CR-78): the type fields are null, and `group_task_id` / `group_name` name that main task.
 */
export interface TaskTypeStatus {
  task_type_id: string | null;
  task_type_code: string | null;
  task_type_name: string | null;
  group_task_id: string | null;
  group_name: string | null;
  status: string;
  total: number;
  approved: number;
}
/** Most ids one `tasks/type-status/` request may carry. */
export const TYPE_STATUS_MAX_IDS = 100;

/** One render in a task's folder (CR-84, C-116); `path` is relative to the review folder, as submit takes it. */
export interface TaskRender {
  path: string;
  name: string;
  kind: 'movie' | 'still' | 'sequence';
  /** A sequence's range, its frame count and the frames missing in between; `null` for a movie or still. */
  first_frame: number | null;
  last_frame: number | null;
  frames: number | null;
  missing: number | null;
  modified_at: string;
}

/** `GET tasks/{id}/renders/`: the newest first, at most 10; `available: false` when the project has no folder to read. */
export interface TaskRenders {
  available: boolean;
  /** The folder was larger than the server reads (3 levels, 2,000 entries). */
  truncated: boolean;
  renders: TaskRender[];
}

/** What one submit sends (CR-77): a movie or still, an image sequence whose frames follow, or a render in the project's review folder. */
export type SubmitSource =
  | { file: File }
  | { sequence: { name: string; extension: string; first_frame: number; last_frame: number } }
  | { storage: { path: string; first_frame?: number; last_frame?: number } };

/** CR-82 (C-114): the folder a task's artist works in, per OS; `""` for an OS its storage root names no path for. */
export interface WorkPath {
  linux: string;
  windows: string;
  mac: string;
}

/**
 * `GET tasks/{id}/` only: a task with its work folder (CR-82). `null` when the project has none, its root was retired,
 * a code in the pattern is missing on this task, or the caller is a vendor or client member. Lists, writes and the bulk
 * routes leave it out.
 */
export interface TaskDetail extends Task {
  work_path: WorkPath | null;
}

export const tasksApi = {
  ...archivable<Task, TaskInput>('tasks', `${V1}/tasks/`),
  get: (id: string, signal?: AbortSignal) => apiClient.get<TaskDetail>(`${V1}/tasks/${id}/`, { signal }),
  /** The renders waiting in the task's folder on studio storage (CR-84); only the assignee, with the rights to submit (403 otherwise). */
  renders: (id: string, signal?: AbortSignal) => apiClient.get<TaskRenders>(`${V1}/tasks/${id}/renders/`, { signal }),
  statusHistory: (id: string, signal?: AbortSignal) => apiClient.get<StatusHistoryRow[]>(`${V1}/tasks/${id}/status-history/`, { signal }),
  /** An approved task goes back to Retake; needs `task.approve` and a reason (CR-71). */
  reopen: (id: string, reason: string) => apiClient.post<Task>(`${V1}/tasks/${id}/reopen/`, { reason }),
  /**
   * The assignee's work as a new version, with the task, to Pending Review (CR-72, CR-77). 202 with the version; a
   * refused source (400 on its field) or switched-off review media (409) leaves nothing behind. A sequence answers with
   * its upload row in `review_media_job` (`uploading`): its frames follow on `reviewMediaApi.sendFrames`, then `complete`.
   */
  submit: (id: string, source: SubmitSource, notes = '') => {
    const form = new FormData();
    if ('file' in source) form.append('file', source.file);
    else if ('sequence' in source) for (const [field, value] of Object.entries(source.sequence)) form.append(field, String(value));
    else {
      form.append('path', source.storage.path);
      if (source.storage.first_frame !== undefined) form.append('first_frame', String(source.storage.first_frame));
      if (source.storage.last_frame !== undefined) form.append('last_frame', String(source.storage.last_frame));
    }
    if (notes) form.append('notes', notes);
    return apiClient.upload<Version>(`${V1}/tasks/${id}/submit/`, form, { timeout: UPLOAD_TIMEOUT_MS });
  },
  /** 1 to 100 ids; one with no task the caller can open has no row. */
  typeStatus: (entityType: 'Shot' | 'Asset', ids: string[]) => apiClient.get<{ results: Array<{ entity_id: string; types: TaskTypeStatus[] }> }>(`${V1}/tasks/type-status/`, { params: { entity_type: entityType, entity_ids: ids.join(',') } }),
  /** One of `assignee_id` / `team_id`; each assignee must be a member of every task's project. */
  bulkAssign: (taskIds: string[], target: { assignee_id?: string | null; team_id?: string | null }) => apiClient.post<BulkAssignResult>(`${V1}/tasks/bulk-assign/`, { task_ids: taskIds, ...target }),
  /** 1 to 100 ids. */
  bulkStatus: (taskIds: string[], status: string) => apiClient.post<BulkStatusResult>(`${V1}/tasks/bulk-status/`, { task_ids: taskIds, status }),
  /** Takes `task_ids` (not `ids`, unlike the other bulk routes); soft-archives. */
  bulkDelete: (taskIds: string[]) => apiClient.post<{ success: boolean; deleted_count: number }>(`${V1}/tasks/bulk-delete/`, { task_ids: taskIds }),
};

// -------------------------------------------------------------------------------------------- timelogs

export interface Timelog {
  id: string;
  uuid: string;
  task_id: string;
  task_code: string;
  task_title: string;
  person_id: string;
  person_name: string;
  person_role: string;
  person_avatar: string | null;
  /** A JSON number here; the create/patch response carries a string. */
  duration_hours: number;
  hourly_rate_usd: number;
  date: string;
  billable: boolean;
  notes: string;
  status: string;
  activity_category: string;
  department: string;
  adjustment_of: string | null;
  approved_by_id: string | null;
  approved_at: string | null;
  rejection_reason: string;
  project_id: string;
  project_code: string;
  project_name: string;
  created_at: string;
  updated_at: string;
}
export interface TimelogInput {
  task_id: string;
  /** Greater than zero (400 otherwise), unless correcting an approved entry with `adjustment_of` (CR-14). */
  duration_hours: string | number;
  date: string;
  notes?: string;
  billable?: boolean;
  activity_category?: string;
  status?: 'Draft' | 'Submitted';
  adjustment_of?: string;
  /** Needs `timelog.manage` when it is not the caller. */
  person_id?: string;
}

export type BulkApproveSkip = 'not_found' | 'not_submitted' | 'own_time';
export interface BulkApproveResult {
  approved: string[];
  skipped: Array<{ id: string; reason: BulkApproveSkip }>;
}

export const timelogsApi = {
  ...resourceApi<Timelog, TimelogInput>('timelogs', `${V1}/timelogs/`),
  /** Needs `timelog.approve`, and the approver may not be the person who logged it. */
  approve: (id: string, overrideReason?: string) => apiClient.post<Timelog>(`${V1}/timelogs/${id}/approve/`, overrideReason ? { override_reason: overrideReason } : {}),
  reject: (id: string, rejectionReason: string) => apiClient.post<Timelog>(`${V1}/timelogs/${id}/reject/`, { rejection_reason: rejectionReason }),
  /**
   * Approve up to 500 logs in one action (CR-88), each by the single approval's rules; the others are skipped with a
   * reason and never stop the rest. Needs `timelog.approve`.
   */
  bulkApprove: (ids: string[]) => apiClient.post<BulkApproveResult>(`${V1}/timelogs/bulk-approve/`, { ids }),
  statusHistory: (id: string, signal?: AbortSignal) => apiClient.get<StatusHistoryRow[]>(`${V1}/timelogs/${id}/status-history/`, { signal }),
};

// ------------------------------------------------------------------------------------- task templates

export interface TemplateItem {
  id: string;
  name: string;
  order: number;
  default_bid_hours: string;
  task_type_id: string;
  task_type_code: string;
  task_type_name: string;
  department_name: string;
}
export interface TaskTemplate {
  id: string;
  name: string;
  description: string;
  /** Shot or Asset. */
  entity_type: string;
  is_active: boolean;
  /** `studio` templates are shared; writes need `tasktemplate.manage_studio`. */
  scope: 'studio' | 'project';
  project_id: string | null;
  project_code: string;
  items: TemplateItem[];
  created_at: string;
  updated_at: string;
}
export interface TaskTemplateInput {
  name: string;
  description?: string;
  entity_type?: string;
  is_active?: boolean;
  /** Omit for a studio template. */
  project_id?: string | null;
  items?: Array<{ task_type_id: string; name: string; order?: number; default_bid_hours?: string | number }>;
}
export interface TemplateApplyResult {
  created: Array<{ id: string; code: string; title: string; task_type_id: string; estimated_hours: string }>;
  /** Tasks that already existed for this record: applying twice creates nothing new. */
  existing: TemplateApplyResult['created'];
}

export const taskTemplatesApi = {
  ...resourceApi<TaskTemplate, TaskTemplateInput>('task-templates', `${V1}/task-templates/`),
  /** 201 with `created` the first time, 200 with the same tasks under `existing` after. */
  apply: (id: string, input: { project_id: string; entity_id: string }) => apiClient.post<TemplateApplyResult>(`${V1}/task-templates/${id}/apply/`, input),
  copyToProject: (id: string, input: { project_id: string; name?: string }) => apiClient.post<TaskTemplate>(`${V1}/task-templates/${id}/copy-to-project/`, input),
};

export type { BulkResult, ExistenceResult };
