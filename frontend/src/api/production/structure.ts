import { apiClient } from '@/api/client/ApiClient';
import { resourceApi } from '@/api/masterdata/resource';
import { listFetcher } from '@/shared/data/listing';
import type { Page } from '@/shared/data/listing';

/**
 * Production structure: projects, shows, episodes, sequences, editorial tracks, members and the
 * project-scoped read views. Row types are pinned to docs/sync/samples/production/_structure_flow.json.
 *
 * Reads return `project_id` / `episode_id` / `show_id`; writes take `project`, `episode_id`, `show`.
 */
export const PROJECT_TYPES = ['Feature Film', 'Episodic Series', 'Commercial', 'Game Cinematic'] as const;
export const PROJECT_STATUSES = ['In Progress', 'Pending Review', 'Approved', 'Archived', 'On Hold'] as const;
export const PROJECT_WORKFLOWS = ['standard', 'episodic'] as const;
/** RP-23 (C-RP-56, Q-RP-105): who may download a version's review copy, the server's `review_downloads` choices. */
export const REVIEW_DOWNLOADS = [
  { value: 'internal', label: 'Studio members who can see the version' },
  { value: 'everyone', label: 'Everyone who can see the version, vendors and clients too' },
  { value: 'nobody', label: 'Nobody' },
] as const;
export type ReviewDownloads = (typeof REVIEW_DOWNLOADS)[number]['value'];
export const TRACK_TYPES = ['Video', 'Audio', 'VFX Plates', 'Reference', 'Subtitles', 'Markers'] as const;

export interface Project {
  id: string;
  uuid: string;
  code: string;
  project_code: string;
  name: string;
  description: string;
  type: (typeof PROJECT_TYPES)[number];
  status: (typeof PROJECT_STATUSES)[number];
  workflow_type: (typeof PROJECT_WORKFLOWS)[number];
  fps: string | number;
  resolution: string;
  aspect_ratio: string;
  color_space: string;
  /** RP-3 (C-RP-14): approving a version also approves its task. Off by default. */
  approve_task_on_version_approval: boolean;
  /** RP-12 (C-RP-33): review copies made from movies and sequences carry burn-ins. Off by default. */
  review_burn_ins: boolean;
  /** RP-15 (C-RP-39): the OpenColorIO view review copies of scene-referred frames are shown through; blank = the config's default. */
  review_view: string;
  /** RP-15 (C-RP-39): the look applied with the view; blank = none. */
  review_look: string;
  /** RP-20 (C-RP-53): colour-managed review copies carry their shot's grade (ASC CDL). Off by default. */
  review_grades: boolean;
  /** RP-23 (C-RP-56): who may download a version's review copy; `internal` (studio members) by default. */
  review_downloads: ReviewDownloads;
  /** RP-25 (C-RP-59): downloaded movie and sequence copies made while it is on start with a two-second slate. Off by default. */
  review_slates: boolean;
  /** RP-25 (C-RP-59): one line drawn on the slate, at most 120 characters; blank by default. */
  review_slate_note: string;
  /**
   * RP-18 (C-RP-47): the storage root and the folder on it where the studio's renders lie, so a version still in review
   * can have its copy read by path; both blank = off. Only for those who may change the project (`project.update`); left
   * out otherwise, and never shown to external members.
   */
  review_source_root?: string;
  review_source_folder?: string;
  /**
   * CR-84 (C-116): where under the review folder a task's renders lie, a pattern of codes (`{sequence}/{shot}/{department}`);
   * blank = off. Shown with the review folder, to the same people. Submit for review lists the task's folder through it.
   */
  render_folder?: string;
  /**
   * CR-82 (C-114): where on studio storage the project's artists work, a storage root's code and a folder pattern of codes
   * (`{project}/{sequence}/{shot}/{department}`); both blank = off. Everyone on the project reads it; external members do
   * not (they work on their own storage). A task's detail fills it in as `work_path`.
   */
  work_root?: string;
  work_folder?: string;
  start_date: string | null;
  delivery_date: string | null;
  /** Only for holders of project.view_budget; left out otherwise (CR-55). */
  budget_usd?: string;
  thumbnail_url: string;
  client_id: string;
  client_name: string;
  client_contact_id: string;
  client_contact_name: string;
  /** The VFX supervisor: reviews shots and sequences, and assets while there is no CG supervisor (CR-94). */
  supervisor_id: string | null;
  supervisor_name: string;
  /** Reviews assets' work (CR-94); left out for external members, as the supervisor is. */
  cg_supervisor_id: string | null;
  cg_supervisor_name: string;
  coordinator_id: string | null;
  coordinator_name: string;
  vendor_ids: string[];
  vendor_names: string[];
  vendor_team_ids: string[];
  total_shots: number;
  total_assets: number;
  approved_shots: number;
  in_progress_shots: number;
  created_at: string;
  updated_at: string;
}

/** Writable project fields (the rest is derived). `client` is a client id. */
export interface ProjectInput {
  code: string;
  name: string;
  /** User ids; `null` clears. Set on the Reviewers tab, from the project's members (CR-94). */
  supervisor?: string | null;
  cg_supervisor?: string | null;
  coordinator?: string | null;
  type?: Project['type'];
  status?: Project['status'];
  workflow_type?: Project['workflow_type'];
  description?: string;
  fps?: number;
  resolution?: string;
  aspect_ratio?: string;
  color_space?: string;
  approve_task_on_version_approval?: boolean;
  review_burn_ins?: boolean;
  /** RP-15: each must be a name the studio's colour config knows (400 otherwise); `color_space` too, once changed. */
  review_view?: string;
  review_look?: string;
  review_grades?: boolean;
  review_downloads?: ReviewDownloads;
  /** RP-25: the line is one line of text (400 on a line break or tab, or over 120 characters). */
  review_slates?: boolean;
  review_slate_note?: string;
  /** RP-18: the root must be one the server reads; the folder a relative folder on it (400 otherwise). Both blank = off. */
  review_source_root?: string;
  review_source_folder?: string;
  /** CR-84: a folder of codes only (no `{version}` or `{frame}`) under the review folder; 400 otherwise. Blank = off. Needs `project.update`. */
  render_folder?: string;
  /** CR-82: an active storage root and a folder of codes only (no `{version}` or `{frame}`), relative; 400 otherwise. Both blank = off. Needs `project.update`. */
  work_root?: string;
  work_folder?: string;
  start_date?: string | null;
  delivery_date?: string | null;
  budget_usd?: number;
  client_id?: string;
}

export interface Show {
  id: string;
  uuid: string;
  code: string;
  name: string;
  description: string;
  type: string;
  season: number | string | null;
  status: string;
  is_primary: boolean;
  start_date: string | null;
  delivery_date: string | null;
  thumbnail_url: string;
  project_id: string;
  project_code: string;
  created_at: string;
  updated_at: string;
}
export interface ShowInput {
  project: string;
  code: string;
  name: string;
  description?: string;
  is_primary?: boolean;
  start_date?: string | null;
  delivery_date?: string | null;
}

export interface Episode {
  id: string;
  uuid: string;
  code: string;
  name: string;
  description: string;
  episode_number: number | null;
  season_number: number | null;
  status: string;
  air_date: string | null;
  delivery_date: string | null;
  duration_frames: number | null;
  frame_in: number;
  frame_out: number;
  metadata: Record<string, unknown>;
  is_deleted: boolean;
  deleted_at: string | null;
  project_id: string;
  project_code: string;
  project_name: string;
  show_id: string | null;
  created_at: string;
  updated_at: string;
}
export interface EpisodeInput {
  project: string;
  code: string;
  name?: string;
  show?: string | null;
  description?: string;
  episode_number?: number | null;
  season_number?: number | null;
  air_date?: string | null;
  delivery_date?: string | null;
}

export interface Sequence {
  id: string;
  uuid: string;
  code: string;
  name: string;
  description: string;
  status: string;
  department: string;
  frame_in: number;
  frame_out: number;
  tags: string[];
  metadata: Record<string, unknown>;
  shots_count: number;
  lead_artist: string | null;
  lead_artist_id: string | null;
  lead_artist_name: string;
  is_deleted: boolean;
  deleted_at: string | null;
  episode_id: string | null;
  show_id: string | null;
  project_id: string;
  project_code: string;
  project_name: string;
  created_at: string;
  updated_at: string;
}
export interface SequenceInput {
  project: string;
  code: string;
  name?: string;
  /** Required when the project is episodic. */
  episode_id?: string | null;
  description?: string;
  frame_in?: number;
  frame_out?: number;
}

export interface EditorialTrack {
  id: string;
  uuid: string;
  name: string;
  track_type: (typeof TRACK_TYPES)[number];
  track_number: number;
  status: string;
  start_tc: string;
  end_tc: string;
  clip_count: number;
  cut_id: string | null;
  cut_name: string;
  project_id: string;
  project_code: string;
  updated_at: string;
}
export interface EditorialTrackInput {
  project: string;
  name: string;
  track_type?: EditorialTrack['track_type'];
  track_number?: number;
}

export interface ProjectMember {
  id: string;
  user_id: string;
  userId: string;
  project_id: string;
  projectId: string;
  project_code: string;
  project_name: string;
  name: string;
  email: string;
  avatar_url: string | null;
  role: string;
  roles: string[];
  role_id: string | null;
  scope: string;
  status: string;
  /** The show this member is bound to (CR-36); null: the whole project. `show_code` is "" then. */
  show_id: string | null;
  show_code: string;
  department: string;
  department_id: string;
  team_id: string;
  client_id: string;
  vendor_id: string;
  created_at: string;
  updated_at: string;
}

/** What a member can be set to (the server's `status` values). */
export const MEMBER_STATUSES = [
  { value: 'active', label: 'Active' },
  { value: 'on_leave', label: 'On leave' },
  { value: 'suspended', label: 'Suspended' },
  { value: 'terminated', label: 'Terminated' },
] as const;
export type MemberStatus = (typeof MEMBER_STATUSES)[number]['value'];

/** CR-37: every field optional, only what is sent changes. `show` null releases to the whole project. */
export interface ProjectMemberPatch {
  role?: string;
  roles?: string[];
  role_id?: string;
  status?: MemberStatus;
  show?: string | null;
  /** The text a task's department is matched against (case-insensitive); '' clears. */
  department?: string;
  department_id?: string;
  /** CR-60: who the member works for. The project's client, or one of its vendors, makes them external; '' clears. */
  client_id?: string;
  vendor_id?: string;
}

export const NOTE_CATEGORIES = ['Director Feedback', 'Supervisor Note', 'Client Note', 'Pipeline Notice', 'Turnover Requirement', 'General'] as const;
/** What a note can be about (review-pipeline Q-RP-14). The task is the note's own `task_id`, not a link. */
export const NOTE_LINK_TYPES = ['Episode', 'Sequence', 'Shot', 'Asset', 'Version', 'Playlist', 'Review'] as const;
export type NoteLinkType = (typeof NOTE_LINK_TYPES)[number];
export const NOTE_STATUSES = ['Open', 'Addressed', 'Closed'] as const;
export type NoteStatus = (typeof NOTE_STATUSES)[number];
/** A record to link, as written (C-RP-07). */
export interface NoteLinkRef {
  entity_type: NoteLinkType;
  entity_id: string;
}
/**
 * A new thread (C-RP-07). Each link and the task must be a live record of the project, or the answer is 400
 * `{links: [...]}` / `{task_id: [...]}`. At most 20 links. The server writes each record's code and name, the
 * author and the status `Open`; the old `entity_type` + `entity_id` pair still works and becomes the first link.
 */
export interface ProjectNoteInput {
  subject: string;
  body?: string;
  category?: (typeof NOTE_CATEGORIES)[number];
  priority?: string;
  entity_type?: string;
  entity_id?: string;
  links?: NoteLinkRef[];
  task_id?: string | null;
  /** RP-6 (C-RP-25): up to 20 user ids, each able to read the thread, or 400 `{mention_ids: [...]}`. */
  mention_ids?: string[];
}
/**
 * C-RP-12: a thread's fields (`links` replaces the list, `task_id: null` clears); a reply takes only `body` and
 * `mention_ids`. `mention_ids` replaces the mentions; only the people it adds are notified (C-RP-25).
 */
export interface ProjectNotePatch {
  subject?: string;
  body?: string;
  category?: (typeof NOTE_CATEGORIES)[number];
  priority?: string;
  links?: NoteLinkRef[];
  task_id?: string | null;
  mention_ids?: string[];
}
/** A person a note mentions (C-RP-25). */
export interface NoteMention {
  id: string;
  name: string;
}
/** One record a note is about, with its code and name as they are now (C-RP-08). */
export interface NoteLink {
  entity_type: NoteLinkType;
  entity_id: string;
  code: string;
  name: string;
}
export interface ProjectNote {
  id: string;
  subject: string;
  body: string;
  category: string;
  priority: string;
  status: string;
  tags: string[];
  author_id: string;
  author_name: string;
  author_role: string;
  author_avatar: string;
  addressed_at: string | null;
  addressed_by: string;
  entity_type: string;
  entity_id: string;
  entity_code: string;
  entity_name: string;
  frame_number: number | null;
  timecode_ref: string;
  project_id: string;
  project_code: string;
  created_at: string;
  updated_at: string;
  /** RP-2 (C-RP-08). `entity_*` above mirror the first link (or read `Project` with empty values); a note written
   * before RP-2 whose record could not be found keeps what was stored there and has no links. */
  parent_id: string | null;
  links: NoteLink[];
  task_id: string | null;
  task_code: string | null;
  /** Live replies; 0 on a reply. */
  reply_count: number;
  /** RP-6 (C-RP-25): the people it mentions, in the order written. */
  mentions: NoteMention[];
}
/** One thread with its live replies, oldest first (C-RP-10). */
export interface ProjectNoteThread extends ProjectNote {
  replies: ProjectNote[];
}
/** The thread list's filters (C-RP-09); an unknown value gives an empty list, never a 400. */
export interface ProjectNoteFilters {
  entity_type?: NoteLinkType;
  entity_id?: string;
  task_id?: string;
  status?: NoteStatus;
  author_id?: string;
  search?: string;
  ordering?: string;
}

export interface ProjectCounts {
  approved_shots: number;
  assets: number;
  completed_tasks: number;
  deliveries: number;
  editorial: number;
  in_progress_shots: number;
  notes: number;
  reviews: number;
  sequences: number;
  shots: number;
  tasks: number;
  versions: number;
}

const V1 = '/api/v1';

/** A person as the default-reviewer routes name them (CR-75). */
export interface ReviewerRef {
  id: string;
  name: string;
}
/**
 * One of a project's default reviewers: a task type, or a department (CR-94), or neither (every task without a rule of
 * its own), and who reviews it.
 */
export interface DefaultReviewerRule {
  id: string;
  task_type_id: string | null;
  task_type_name: string | null;
  department: string | null;
  reviewer: ReviewerRef;
}
/**
 * `GET projects/{id}/default-reviewers/` (C-99, C-126): the rules, and who stands in when none fits, if they may: the CG
 * supervisor for an asset's task, the supervisor for the rest (Q-75-1, Q-94-1).
 */
export interface DefaultReviewers {
  rules: DefaultReviewerRule[];
  supervisor: ReviewerRef | null;
  cg_supervisor: ReviewerRef | null;
}
/** A rule names a task type or a department, never both (a 400). */
export interface DefaultReviewerRuleInput {
  task_type_id: string | null;
  department?: string | null;
  reviewer_id: string;
}
/** `POST projects/{id}/default-reviewers/apply/` (C-101): what was (or, with `dry_run`, would be) filled. */
export interface DefaultReviewersApplied {
  dry_run: boolean;
  updated: number;
  left_empty: number;
  by_reviewer: Array<{ reviewer: ReviewerRef; tasks: number }>;
}

/** A row of Needs attention's `waiting` list (CR-89): a version waiting for review longer than the limit. */
export interface AttentionWaiting {
  id: string;
  code: string;
  task_id: string | null;
  task_code: string;
  reviewer_id: string | null;
  reviewer_name: string;
  artist_id: string | null;
  artist_name: string;
  /** When it reached Pending Review. */
  waiting_since: string;
  days: number;
}
/** A task sent back at least the limit's times (CR-89). */
export interface AttentionRetake {
  id: string;
  code: string;
  status: string;
  /** Its shot's, asset's or sequence's code. */
  link_code: string;
  assignee_id: string | null;
  assignee_name: string;
  count: number;
  last_retake: string;
}
export interface AttentionOverdue {
  id: string;
  code: string;
  status: string;
  link_code: string;
  assignee_id: string | null;
  assignee_name: string;
  /** `YYYY-MM-DD` */
  due_date: string;
  days_late: number;
}
export interface AttentionList<T> {
  /** Every match; `results` holds the first 50. */
  total: number;
  results: T[];
}
/** `GET projects/{id}/attention/` (CR-89, C-121): only the tasks and versions the caller may open. */
export interface Attention {
  waiting_days: number;
  retakes_at_least: number;
  waiting: AttentionList<AttentionWaiting>;
  retakes: AttentionList<AttentionRetake>;
  overdue: AttentionList<AttentionOverdue>;
  next_milestone: { id: string; name: string; due_date: string } | null;
}

export const projectsApi = {
  ...resourceApi<Project, ProjectInput>('projects', `${V1}/projects/`),
  /** Work that needs attention (CR-89): limits 1 to 30 (400 otherwise), 3 and 3 by default. */
  attention: (id: string, limits: { waiting_days?: number; retakes?: number } = {}, signal?: AbortSignal) => apiClient.get<Attention>(`${V1}/projects/${id}/attention/`, { params: limits, signal }),
  /** Archive = `DELETE` (204). `POST {id}/archive/` does the same since CR-13 was applied; DELETE needs no body. */
  archive: (id: string) => apiClient.delete<void>(`${V1}/projects/${id}/`),
  restore: (id: string) => apiClient.post<Project>(`${V1}/projects/${id}/restore/`, {}),
  archived: listFetcher<Project>(`${V1}/projects/archived/`),
  statistics: (id: string, signal?: AbortSignal) => apiClient.get<ProjectCounts>(`${V1}/projects/${id}/statistics/`, { signal }),
  /** CR-75 (C-99): read by anyone who opens the project; an external member gets 404. */
  defaultReviewers: (id: string, signal?: AbortSignal) => apiClient.get<DefaultReviewers>(`${V1}/projects/${id}/default-reviewers/`, { signal }),
  /** CR-75 (C-100): replaces every rule at once (`project.update`); a refused rule is a 400 `rules: {index: [message]}` and nothing changes. */
  setDefaultReviewers: (id: string, rules: DefaultReviewerRuleInput[]) => apiClient.put<DefaultReviewers>(`${V1}/projects/${id}/default-reviewers/`, { rules }),
  /** CR-75 (C-101): fills the empty reviewer of the project's open tasks; `dryRun` only counts. */
  applyDefaultReviewers: (id: string, dryRun: boolean) => apiClient.post<DefaultReviewersApplied>(`${V1}/projects/${id}/default-reviewers/apply/`, { dry_run: dryRun }),
};

export const showsApi = resourceApi<Show, ShowInput>('shows', `${V1}/shows/`);
export const tracksApi = resourceApi<EditorialTrack, EditorialTrackInput>('editorial-tracks', `${V1}/editorial/tracks/`);

/** Episodes and sequences: soft-deletable, with archive/restore and the bulk routes. */
export function archivable<Row, Input>(name: string, base: string) {
  return {
    ...resourceApi<Row, Input>(name, base),
    archive: (id: string) => apiClient.post<Row>(`${base}${id}/archive/`, {}),
    restoreOne: (id: string) => apiClient.post<Row>(`${base}${id}/restore/`, {}),
    archived: listFetcher<Row>(`${base}archived/`),
    bulkCreate: (projectId: string, items: Array<{ code: string; data: Record<string, unknown> }>) => apiClient.post<BulkResult>(`${base}bulk-create/`, { project_id: projectId, items }),
    /**
     * The fields go beside the id. The route applies both that shape and `{id, data: {...}}` since CR-35; before it, the
     * wrapped shape was answered "updated" and changed nothing. The callers keep the `{id, data}` shape.
     */
    bulkUpdate: (items: Array<{ id: string; data: Record<string, unknown> }>) => apiClient.post<BulkResult>(`${base}bulk-update/`, { items: items.map(({ id, data }) => ({ ...data, id })) }),
    bulkArchive: (ids: string[]) => apiClient.post<BulkResult>(`${base}bulk-archive/`, { ids }),
    bulkRestore: (ids: string[]) => apiClient.post<BulkResult>(`${base}bulk-restore/`, { ids }),
    checkExistence: (projectId: string, codes: string[]) => apiClient.post<ExistenceResult>(`${base}check-existence/`, { project_id: projectId, codes }),
  };
}
export const episodesApi = archivable<Episode, EpisodeInput>('episodes', `${V1}/episodes/`);
export const sequencesApi = archivable<Sequence, SequenceInput>('sequences', `${V1}/sequences/`);

/** Bulk routes answer 200 even when items failed: read `failed` / `results[]`. */
export interface BulkResult {
  operation_id: string;
  processed: number;
  successful?: number;
  failed: number;
  success: boolean;
  partial_success: boolean;
  results: Array<{ index: number; code?: string | null; id?: string | null; status: string; actionTaken: string; success?: boolean; error?: unknown; entity?: unknown }>;
  [field: string]: unknown;
}
export interface ExistenceResult {
  items: Array<{ code: string; state?: string; existing_entity?: unknown; [field: string]: unknown }>;
  [field: string]: unknown;
}

/** `/api/organizations/projects/{id}/…`: the project-scoped tree (404, not 403, for non-members). */
const scoped = (projectId: string) => `/api/organizations/projects/${projectId}`;
export const projectScopedApi = {
  summary: (projectId: string, signal?: AbortSignal) => apiClient.get<{ counts: ProjectCounts; project: Project; [k: string]: unknown }>(`${scoped(projectId)}/summary/`, { signal }),
  members: (projectId: string, signal?: AbortSignal) => apiClient.get<{ count: number; results: ProjectMember[] }>(`${scoped(projectId)}/members/`, { signal }),
  /** 201 when new, 200 when already a member, 404 "User not found." for an unknown e-mail. */
  /** Add someone. For a person already on the project only what is named changes (CR-38: a `role` replaces their role and roles; status and the rest stay), and the panel does not send it for a listed member: edit with `updateMember`. `show` (CR-36): omitted keeps, null releases, an id binds. */
  addMember: (projectId: string, input: { user_id?: string; email?: string; role: string; show?: string | null; client_id?: string; vendor_id?: string }) => apiClient.post<ProjectMember>(`${scoped(projectId)}/members/`, input),
  /** CR-37: change what is sent of a member that is already on the project (`memberId` is the row's `id`). */
  updateMember: (projectId: string, memberId: string, patch: ProjectMemberPatch) => apiClient.patch<ProjectMember>(`${scoped(projectId)}/members/${memberId}/`, patch),
  /** CR-37: take a member off the project (a soft delete; adding them again restores them). */
  removeMember: (projectId: string, memberId: string) => apiClient.delete<void>(`${scoped(projectId)}/members/${memberId}/`),
  /** Threads only (replies are not listed; see `reply_count`). Filter with `ProjectNoteFilters` through `notesPage`. */
  notes: (projectId: string, signal?: AbortSignal) => apiClient.get<Page<ProjectNote>>(`${scoped(projectId)}/notes/`, { signal }),
  notesPage: (projectId: string) => listFetcher<ProjectNote>(`${scoped(projectId)}/notes/`),
  addNote: (projectId: string, input: ProjectNoteInput) => apiClient.post<ProjectNote>(`${scoped(projectId)}/notes/`, input),
  /** A thread with its replies; a reply's id answers with its thread. 404 for a deleted note. */
  note: (projectId: string, noteId: string, signal?: AbortSignal) => apiClient.get<ProjectNoteThread>(`${scoped(projectId)}/notes/${noteId}/`, { signal }),
  /** Stored on the thread's root (a reply to a reply goes there too); `body` must not be blank. Needs `note.create`. */
  replyToNote: (projectId: string, noteId: string, body: string, mentionIds: string[] = []) =>
    apiClient.post<ProjectNote>(`${scoped(projectId)}/notes/${noteId}/replies/`, mentionIds.length ? { body, mention_ids: mentionIds } : { body }),
  /** The author, or a holder of `note.update` (403 otherwise). */
  updateNote: (projectId: string, noteId: string, patch: ProjectNotePatch) => apiClient.patch<ProjectNote>(`${scoped(projectId)}/notes/${noteId}/`, patch),
  /** The author, the assignee of the note's task, or a holder of `note.update`; a reply has no status (400).
   * `Addressed` stamps `addressed_by`/`addressed_at`, `Open` clears them, `Closed` keeps them. */
  setNoteStatus: (projectId: string, noteId: string, status: NoteStatus) => apiClient.post<ProjectNote>(`${scoped(projectId)}/notes/${noteId}/status/`, { status }),
  /** A thread goes with its replies. The author while nobody else has replied, or a holder of `note.delete`. */
  deleteNote: (projectId: string, noteId: string) => apiClient.delete<void>(`${scoped(projectId)}/notes/${noteId}/`),
  activity: (projectId: string, signal?: AbortSignal) => apiClient.get<Page<Record<string, unknown>>>(`${scoped(projectId)}/activity/`, { signal }),
  pipeline: (projectId: string, signal?: AbortSignal) => apiClient.get<ProjectPipeline>(`${scoped(projectId)}/pipeline/`, { signal }),
  resources: (projectId: string, signal?: AbortSignal) => apiClient.get<ProjectResources>(`${scoped(projectId)}/resources/`, { signal }),
  schedule: (projectId: string, signal?: AbortSignal) => apiClient.get<ProjectSchedule>(`${scoped(projectId)}/schedule/`, { signal }),
  files: (projectId: string, signal?: AbortSignal) => apiClient.get<Page<Record<string, unknown>>>(`${scoped(projectId)}/files/`, { signal }),
};

export interface ProjectPipeline {
  project_id: string;
  aspect_ratio: string;
  color_space: string;
  fps: number;
  resolution: string;
  ocio_config: string;
  usd_schema_version: string;
  dcc_integrations: Array<{ name: string; plugin: string; version: string }>;
  pipeline_steps: unknown[];
}
export interface ProjectResources {
  project_id: string;
  total_artists: number;
  artists: unknown[];
  departments: unknown[];
}
export interface ProjectSchedule {
  project_id: string;
  start_date: string | null;
  delivery_date: string | null;
  milestones: unknown[];
}
