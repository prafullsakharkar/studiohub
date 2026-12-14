import { WorkRootSelect } from './WorkRootSelect';
import { PROJECT_STATUSES, PROJECT_TYPES, PROJECT_WORKFLOWS, REVIEW_DOWNLOADS, TRACK_TYPES, episodesApi, projectsApi, sequencesApi, showsApi, tracksApi } from '@/api/production/structure';
import type { EditorialTrack, Episode, Project, Sequence, Show } from '@/api/production/structure';
import { EntityPicker } from '@/components/forms/EntityPicker';
import { ClientPicker, VendorMultiPicker } from '@/modules/directory/pickers';
import { REVIEW_PEOPLE } from '@/modules/production/components/project-tabs/reviewPeople';
import { ReviewColourSelect } from '@/modules/production/review/ReviewColourSelect';
import { MemberSelect } from '@/modules/production/work/pickers';
import type { DirectoryFormConfig, DirectoryListConfig, FieldDef, RelatedRecordsConfig } from '@/modules/directory/types';
import { Badge } from '@/shared/components/Badge';
import { StatusBadge } from '@/shared/components/StatusBadge';
import { EpisodeCode } from '../work/episodic';

const opts = (values: readonly string[]) => values.map((v) => ({ value: v, label: v }));
const MANAGE_PROJECT = 'project.update';

// ---------------------------------------------------------------- projects
/** CR-80: what archiving a project does to the people booked on it. */
export const PROJECT_ARCHIVE_NOTE = 'Its bookings from now on are released, so the people booked on it are free again. Restoring it brings them back, unless their time was booked meanwhile.';

export const projectsListConfig: DirectoryListConfig<Project> = {
  title: 'Projects',
  noun: 'project',
  subtitle: 'Productions the studio works on. You see the projects you are a member of.',
  queryKey: projectsApi.keys.all,
  fetchPage: projectsApi.list,
  remove: projectsApi.archive,
  deleteLabel: 'Archive',
  deleteNote: PROJECT_ARCHIVE_NOTE,
  archived: { fetchPage: projectsApi.archived, restore: projectsApi.restore },
  rowName: (p) => p.name,
  defaultOrdering: 'name',
  searchPlaceholder: 'Search name, code or client…',
  basePath: '/projects',
  managePermission: 'project.create',
  filters: [
    { key: 'status', label: 'Status', options: opts(PROJECT_STATUSES) },
    { key: 'type', label: 'Type', options: opts(PROJECT_TYPES) },
  ],
  columns: [
    { header: 'Name', cell: (p) => p.name, sortField: 'name' },
    { header: 'Code', cell: (p) => <span className="font-mono">{p.code}</span>, sortField: 'code' },
    { header: 'Type', cell: (p) => p.type },
    { header: 'Client', cell: (p) => p.client_name || '—' },
    { header: 'Shots', cell: (p) => `${p.approved_shots}/${p.total_shots}` },
    { header: 'Delivery', cell: (p) => p.delivery_date ?? '—' },
    { header: 'Status', cell: (p) => <StatusBadge status={p.status} /> },
  ],
  exportColumns: [
    { header: 'Code', value: (p) => p.code },
    { header: 'Name', value: (p) => p.name },
    { header: 'Type', value: (p) => p.type },
    { header: 'Status', value: (p) => p.status },
    { header: 'Client', value: (p) => p.client_name },
    { header: 'Start', value: (p) => p.start_date },
    { header: 'Delivery', value: (p) => p.delivery_date },
  ],
};

export const projectsFormConfig: DirectoryFormConfig<Project> = {
  noun: 'project',
  listTitle: 'Projects',
  basePath: '/projects',
  queryKey: projectsApi.keys.all,
  get: projectsApi.get,
  create: (input) => projectsApi.create(input as never),
  update: (id, patch) => projectsApi.update(id, patch as never),
  // An episodic project creates its first episode and takes episodes; the workflow cannot change afterwards.
  immutableOnEdit: ['workflow_type'],
  // The backend makes the creator a member (ProjectViewSet._add_creator_membership); the detail route needs that membership.
  refreshSessionOnCreate: true,
  fields: [
    { kind: 'text', name: 'name', label: 'Name', required: true },
    { kind: 'text', name: 'code', label: 'Code', required: true, hint: 'Unique, for example ALPHA.' },
    { kind: 'select', name: 'type', label: 'Type', options: opts(PROJECT_TYPES) },
    { kind: 'select', name: 'workflow_type', label: 'Workflow', options: opts(PROJECT_WORKFLOWS), hint: 'Episodic projects have episodes; standard ones do not.' },
    { kind: 'select', name: 'status', label: 'Status', options: opts(PROJECT_STATUSES) },
    { kind: 'entity', name: 'client_id', label: 'Client', render: (p) => <ClientPicker {...p} value={p.value || null} onChange={(id) => p.onChange(id ?? '')} /> },
    { kind: 'multi-entity', name: 'vendor_ids', label: 'Vendors', render: (p) => <VendorMultiPicker value={p.value} onChange={p.onChange} error={p.error} hint="The partner studios on this project. Only vendors that exist can be chosen." /> },
    { kind: 'textarea', name: 'description', label: 'Description' },
    { kind: 'date', name: 'start_date', label: 'Start date' },
    { kind: 'date', name: 'delivery_date', label: 'Delivery date' },
    { kind: 'number', name: 'fps', label: 'Frame rate (fps)' },
    { kind: 'text', name: 'resolution', label: 'Resolution', hint: 'For example 4096x2160.' },
    { kind: 'text', name: 'aspect_ratio', label: 'Aspect ratio' },
    // RP-15 (C-RP-39): names from the studio's OpenColorIO config; blank is sent as '' (no transform, the default view, no look).
    { kind: 'entity', textValue: true, name: 'color_space', label: 'Color space', initial: 'ACEScg', render: (p) => <ReviewColourSelect field="color_space" value={p.value} onChange={p.onChange} error={p.error} /> },
    // RP-3 (C-RP-14, C-RP-15): the server approves the task once the version's approval has committed.
    { kind: 'checkbox', name: 'approve_task_on_version_approval', label: 'Approve the task when one of its versions is approved by someone who may approve tasks' },
    // RP-12 (C-RP-33): review copies made afterwards carry the codes, the version, the date and the frame number.
    { kind: 'checkbox', name: 'review_burn_ins', label: 'Burn the shot, version and frame number into review copies' },
    { kind: 'entity', textValue: true, name: 'review_view', label: 'Review view', render: (p) => <ReviewColourSelect field="review_view" value={p.value} onChange={p.onChange} error={p.error} /> },
    { kind: 'entity', textValue: true, name: 'review_look', label: 'Review look', render: (p) => <ReviewColourSelect field="review_look" value={p.value} onChange={p.onChange} error={p.error} /> },
    // RP-20 (C-RP-53): off by default; only colour-managed copies (EXR frames, uploads naming a colour space) take a grade.
    { kind: 'checkbox', name: 'review_grades', label: "Apply shot grades (ASC CDL) to colour-managed review copies" },
    // RP-23 (C-RP-56, Q-RP-105): studio members by default; clients and vendors only when a show allows it.
    { kind: 'select', name: 'review_downloads', label: 'Who may download review copies', initial: 'internal', options: [...REVIEW_DOWNLOADS], hint: 'A download saves the copy with its burn-ins and grade, and is recorded.' },
    // RP-25 (C-RP-59, Q-RP-113, Q-RP-114): only the downloaded file gets the slate; playback is unchanged. The line is
    // shown (and sent) only while the switch is on, so turning it off keeps the saved line.
    { kind: 'checkbox', name: 'review_slates', label: 'Put a slate before downloaded review copies' },
    { kind: 'text', name: 'review_slate_note', label: 'Slate line', maxLength: 120, visibleWhen: (v) => v.review_slates === true, hint: 'One line on the slate, for example "Confidential: do not forward". Up to 120 characters.' },
    // RP-18 (C-RP-47): where the studio's renders lie, so a version still in review can have its copy read by path. Read
    // and written only with project.update, set once the project exists; both blank switches it off.
    { kind: 'text', name: 'review_source_root', label: 'Review folder: storage root', permission: MANAGE_PROJECT, onlyOnEdit: true, hint: 'A storage root the server reads, for example STUDIO.' },
    { kind: 'text', name: 'review_source_folder', label: 'Review folder: folder on the root', permission: MANAGE_PROJECT, onlyOnEdit: true, hint: 'Where the renders lie, for example shows/alpha/renders. Review copies can be read from under it before approval.' },
    // CR-84 (C-116): where under the review folder each task's renders lie, so Submit for review offers the newest.
    { kind: 'text', name: 'render_folder', label: 'Review folder: renders of a task', permission: MANAGE_PROJECT, onlyOnEdit: true, maxLength: 512, hint: 'Under the review folder, made of codes: {project}, {episode}, {sequence}, {shot}, {asset}, {asset_type}, {task}, {department}. For example {sequence}/{shot}/{department}. Submit for review then offers the task\'s newest render.' },
    // CR-82 (C-114): where the project's artists work; each task's "What you need" shows its folder. Set once the project
    // exists, with project.update; both blank switches it off.
    { kind: 'entity', textValue: true, name: 'work_root', label: 'Work folder: storage root', permission: MANAGE_PROJECT, onlyOnEdit: true, render: (p) => <WorkRootSelect value={p.value} onChange={p.onChange} error={p.error} /> },
    { kind: 'text', name: 'work_folder', label: 'Work folder: folder on the root', permission: MANAGE_PROJECT, onlyOnEdit: true, maxLength: 512, hint: 'Made of codes: {project}, {episode}, {sequence}, {shot}, {asset}, {asset_type}, {task}, {department}. For example {project}/{sequence}/{shot}/{department}.' },
    // CR-94: who approves, as on the Reviewers tab. Picked from the project's own members, so only once it exists, with
    // project.update; the write names `supervisor`, the read `supervisor_id`. Blank sends null: nobody.
    ...REVIEW_PEOPLE.map(
      ({ field, label, hint }): FieldDef => ({
        kind: 'entity',
        name: field,
        rowKey: `${field}_id`,
        label,
        permission: MANAGE_PROJECT,
        onlyOnEdit: true,
        render: (p) => <MemberSelect projectId={p.recordId} label={label} value={p.value} emptyLabel="— Nobody —" hint={hint} error={p.error} onChange={p.onChange} />,
      })
    ),
    // Read and written only with project.view_budget (CR-55): hidden, it is never sent.
    { kind: 'number', name: 'budget_usd', label: 'Budget (USD)', permission: 'project.view_budget' },
  ],
};

// ---------------------------------------------------------------- children of a project
const base = { managePermission: MANAGE_PROJECT, parentField: 'project' } as const;

export const showsConfig: RelatedRecordsConfig<Show> = {
  ...base,
  noun: 'show',
  title: 'Shows',
  queryKey: showsApi.keys.all,
  fetchPage: showsApi.list,
  create: (input) => showsApi.create(input as never),
  update: (id, patch) => showsApi.update(id, patch as never),
  remove: showsApi.remove,
  rowName: (s) => s.name,
  defaultOrdering: 'code',
  columns: [
    { header: 'Code', cell: (s) => <span className="font-mono">{s.code}</span> },
    { header: 'Name', cell: (s) => s.name },
    { header: 'Primary', cell: (s) => (s.is_primary ? <Badge variant="info">Primary</Badge> : '') },
    { header: 'Status', cell: (s) => s.status || '—' },
  ],
  fields: [
    { kind: 'text', name: 'code', label: 'Code', required: true },
    { kind: 'text', name: 'name', label: 'Name', required: true },
    { kind: 'textarea', name: 'description', label: 'Description' },
    { kind: 'date', name: 'start_date', label: 'Start date' },
    { kind: 'date', name: 'delivery_date', label: 'Delivery date' },
    { kind: 'checkbox', name: 'is_primary', label: 'Primary show' },
  ],
};

export const episodesConfig: RelatedRecordsConfig<Episode> = {
  ...base,
  noun: 'episode',
  title: 'Episodes',
  queryKey: episodesApi.keys.all,
  fetchPage: episodesApi.list,
  create: (input) => episodesApi.create(input as never),
  update: (id, patch) => episodesApi.update(id, patch as never),
  remove: episodesApi.archive,
  deleteLabel: 'Archive',
  archived: { fetchPage: episodesApi.archived, restore: episodesApi.restoreOne },
  rowName: (e) => e.name || e.code,
  defaultOrdering: 'episode_number',
  columns: [
    { header: 'Code', cell: (e) => <span className="font-mono">{e.code}</span> },
    { header: 'Name', cell: (e) => e.name || '—' },
    { header: 'Season', cell: (e) => e.season_number ?? '—' },
    { header: 'Episode', cell: (e) => e.episode_number ?? '—' },
    { header: 'Status', cell: (e) => e.status },
  ],
  fields: [
    { kind: 'text', name: 'code', label: 'Code', required: true, projectPrefix: true },
    { kind: 'text', name: 'name', label: 'Name' },
    { kind: 'number', name: 'season_number', label: 'Season' },
    { kind: 'number', name: 'episode_number', label: 'Episode number' },
    { kind: 'textarea', name: 'description', label: 'Description' },
    { kind: 'date', name: 'air_date', label: 'Air date' },
    { kind: 'date', name: 'delivery_date', label: 'Delivery date' },
  ],
};

/** On an episodic project every sequence belongs to an episode of THAT project. */
const episodeField: FieldDef = {
  kind: 'entity',
  name: 'episode_id',
  label: 'Episode',
  render: ({ parentId, value, onChange, error }) => (
    <EntityPicker<Episode>
      label="Episode"
      queryKey={episodesApi.keys.all}
      fetchPage={episodesApi.list}
      fetchOne={episodesApi.get}
      getLabel={(e) => `${e.code}${e.name ? `: ${e.name}` : ''}`}
      filters={{ project: parentId }}
      value={value || null}
      onChange={(id) => onChange(id ?? '')}
      error={error}
    />
  ),
};

/** A project's sequences on an episodic project: each is filed under an episode. */
export const sequencesConfig: RelatedRecordsConfig<Sequence> = {
  ...base,
  noun: 'sequence',
  title: 'Sequences',
  queryKey: sequencesApi.keys.all,
  fetchPage: sequencesApi.list,
  create: (input) => sequencesApi.create(input as never),
  update: (id, patch) => sequencesApi.update(id, patch as never),
  remove: sequencesApi.archive,
  deleteLabel: 'Archive',
  archived: { fetchPage: sequencesApi.archived, restore: sequencesApi.restoreOne },
  rowName: (s) => s.name || s.code,
  defaultOrdering: 'code',
  columns: [
    { header: 'Code', cell: (s) => <span className="font-mono">{s.code}</span> },
    { header: 'Name', cell: (s) => s.name || '—' },
    { header: 'Episode', cell: (s) => <EpisodeCode projectId={s.project_id} episodeId={s.episode_id} /> },
    { header: 'Frames', cell: (s) => `${s.frame_in}–${s.frame_out}` },
    { header: 'Shots', cell: (s) => s.shots_count },
    { header: 'Status', cell: (s) => s.status },
  ],
  fields: [
    { kind: 'text', name: 'code', label: 'Code', required: true, projectPrefix: true },
    { kind: 'text', name: 'name', label: 'Name' },
    episodeField,
    { kind: 'textarea', name: 'description', label: 'Description' },
    { kind: 'number', name: 'frame_in', label: 'First frame' },
    { kind: 'number', name: 'frame_out', label: 'Last frame' },
  ],
};

export const tracksConfig: RelatedRecordsConfig<EditorialTrack> = {
  ...base,
  filterField: 'project_id',
  noun: 'track',
  title: 'Editorial tracks',
  queryKey: tracksApi.keys.all,
  fetchPage: tracksApi.list,
  create: (input) => tracksApi.create(input as never),
  update: (id, patch) => tracksApi.update(id, patch as never),
  remove: tracksApi.remove,
  rowName: (t) => t.name,
  defaultOrdering: 'track_number',
  columns: [
    { header: 'Track', cell: (t) => t.track_number },
    { header: 'Name', cell: (t) => t.name },
    { header: 'Type', cell: (t) => t.track_type },
    { header: 'Clips', cell: (t) => t.clip_count },
    { header: 'Range', cell: (t) => (t.start_tc || t.end_tc ? `${t.start_tc || '…'} → ${t.end_tc || '…'}` : '—') },
  ],
  fields: [
    { kind: 'text', name: 'name', label: 'Name', required: true },
    { kind: 'select', name: 'track_type', label: 'Type', options: opts(TRACK_TYPES) },
    { kind: 'number', name: 'track_number', label: 'Track number' },
  ],
};

/** A standard project's sequences: no episode anywhere, neither column nor picker (CR-47). */
export const standardSequencesConfig: RelatedRecordsConfig<Sequence> = {
  ...sequencesConfig,
  columns: sequencesConfig.columns.filter((column) => column.header !== 'Episode'),
  fields: sequencesConfig.fields.filter((field) => field.name !== 'episode_id'),
};

/** The sequences config for a project of this workflow. */
export const sequencesConfigFor = (episodic: boolean): RelatedRecordsConfig<Sequence> => (episodic ? sequencesConfig : standardSequencesConfig);
