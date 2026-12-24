import type { LucideIcon } from 'lucide-react';
import type React from 'react';
import type { PageFetcher } from '@/shared/data/listing';

/** A foreign key on a form: the page renders whatever picker fits (see components/forms/EntityPicker). */
export interface EntityFieldRenderProps {
  /** The parent record's id when the form lives inside one (a project's sequences pick that project's episodes). */
  parentId?: string;
  /** The id of the record being edited, none while creating (a project's supervisors are picked from its own members). */
  recordId?: string;
  /** Every field's current value, for pickers that depend on another field (a task's shot depends on its project). */
  values: Record<string, string | boolean>;
  value: string;
  onChange: (id: string) => void;
  error?: string;
}

/** Several foreign keys on a form (a project's vendors): the page renders an EntityMultiPicker. */
export interface MultiEntityFieldRenderProps {
  values: Record<string, string | boolean>;
  /** The chosen ids, in order. */
  value: string[];
  onChange: (ids: string[]) => void;
  error?: string;
}

/** Shared by every field: render it only for callers holding this backend permission (e.g. sensitive person fields). */
export interface FieldGate {
  permission?: string;
  /** Show (and send) the field only while this holds, e.g. the shot picker only when the entity type is Shot. */
  visibleWhen?: (values: Record<string, string | boolean>) => boolean;
  /**
   * While editing, send a blank (null for an entity, '' for text) when the field has become hidden and the saved record still
   * holds a value, because the server refuses the rest of the change otherwise (a milestone moved from the delivery kind to the
   * general one has to give up its delivery in the same request).
   */
  clearWhenHidden?: boolean;
  /** Show the field only while creating (a value the server never reports back, so an edit form could not show it). */
  onlyOnCreate?: boolean;
  /** Show (and send) the field only while editing (a value the create route does not take, such as a project's review folder). */
  onlyOnEdit?: boolean;
  /** Value of the field on a NEW record (a form can also be pre-filled from the query string). */
  initial?: string | boolean;
  /** The row property that holds the saved value when it is not the write name (a write takes `project`, a read has `project_id`). */
  rowKey?: string;
  /**
   * A text field whose value, on a NEW record, starts with the chosen project's code (`TST_`): the form shows the prefix
   * beside the input, the user types the rest, and the code is sent with the prefix. An edit shows the saved code as it is.
   */
  projectPrefix?: boolean;
  /**
   * A text field whose value, on a NEW record, starts with this fixed prefix (`DEPT-`, `STUDIO_CODE_PREFIX`): shown and
   * added like `projectPrefix`. An edit shows the saved code as it is.
   */
  codePrefix?: string;
  /** Required while creating; an existing record that lacks the value can still be saved (a legacy shot with no sequence). */
  requiredOnCreate?: boolean;
}

export type FieldDef = FieldGate &
  (
    | {
        kind: 'text' | 'textarea' | 'email' | 'url' | 'tel' | 'number' | 'date' | 'datetime';
        name: string;
        label: string;
        required?: boolean;
        hint?: string;
        maxLength?: number;
        /** Numbers: must be greater than zero. */
        positive?: boolean;
        /** Phone numbers: digits only, at most this many. Anything else typed is ignored, and a pasted number keeps its last digits. */
        digits?: number;
      }
    | { kind: 'select'; name: string; label: string; options: ReadonlyArray<{ value: string; label: string }>; required?: boolean; hint?: string }
    | { kind: 'checkbox'; name: string; label: string }
    /** A JSON document typed as text: validated on the form, sent parsed, shown pretty-printed. Blank sends an empty array or object. */
    | { kind: 'json'; name: string; label: string; shape: 'array' | 'object'; required?: boolean; hint?: string }
    /**
     * A value chosen in a control of its own. Blank is sent as null, or as '' with `textValue` (a name from a list, RP-15's
     * colour fields). With `jsonValue` the form holds the value as JSON text and the wire gets it parsed, blank as null
     * (RP-20's shot grade).
     */
    | { kind: 'entity'; name: string; label: string; required?: boolean; textValue?: boolean; jsonValue?: boolean; render: (props: EntityFieldRenderProps) => React.ReactNode }
    /** Several foreign keys. The form holds the ids joined by commas (ids hold none); the wire gets the list, and an edit sends it only when it changed. */
    | { kind: 'multi-entity'; name: string; label: string; required?: boolean; render: (props: MultiEntityFieldRenderProps) => React.ReactNode }
  );

export interface ListColumn<T> {
  header: string;
  cell: (row: T) => React.ReactNode;
  /** Backend `ordering` field; makes the header clickable. Must be one the route supports. */
  sortField?: string;
  /** Show the column only while this holds for the active filters (the Episode column only for an episodic project). */
  visible?: (filters: Record<string, unknown>) => boolean;
}

export interface ListFilter {
  /** Backend filter parameter name. */
  key: string;
  label: string;
  /** Fixed choices. */
  options?: ReadonlyArray<{ value: string; label: string }>;
  /** Or choices loaded from another list route (all rows, e.g. every department). `params` narrows them by the active filters (the chosen project's episodes). */
  optionsFrom?: { queryKey: readonly unknown[]; fetchPage: PageFetcher<{ id: string }>; getLabel: (row: never) => string; params?: (filters: Record<string, unknown>) => Record<string, string> };
  /** Offer the filter only while this holds for the active filters; a hidden filter is cleared. */
  visible?: (filters: Record<string, unknown>) => boolean;
}

/** What a card gets besides the row: the same link, selection box and row controls the table row has. */
export interface CardContext {
  /** Where the title links to; null when the list has no detail page. */
  href: string | null;
  /** The bulk-select checkbox, or null when the list has no bulk actions. */
  select: React.ReactNode;
  /** Restore, the row's actions, Edit and Delete, or null for a viewer. */
  controls: React.ReactNode;
}

export interface DirectoryListConfig<T extends { id: string }> {
  /** Plural noun for titles and messages: "Teams". */
  title: string;
  /** Singular noun: "team". */
  noun: string;
  subtitle: string;
  queryKey: readonly unknown[];
  fetchPage: PageFetcher<T>;
  remove: (id: string) => Promise<unknown>;
  columns: ReadonlyArray<ListColumn<T>>;
  rowName: (row: T) => string;
  defaultOrdering: string;
  searchPlaceholder: string;
  /** False when the route has no search (the box would do nothing). Default true. */
  searchable?: boolean;
  filters?: ReadonlyArray<ListFilter>;
  /** Routes. */
  basePath: string;
  /** Where the first column links to. Default: the detail page `${basePath}/${id}`; null for a list with no detail page (it shows as text). */
  rowLink?: (row: T) => string | null;
  /** Permission code that shows the create/edit/delete controls. */
  managePermission: string;
  /** Creating is its own permission when it differs (an artist updates tasks but cannot create them). */
  createPermission?: string;
  /** Delete is its own permission when it differs (an artist edits tasks but cannot delete them). */
  deletePermission?: string;
  /** Per-row rules: an approved timelog is final, so it offers neither Edit nor Delete. */
  canEdit?: (row: T) => boolean;
  canRemove?: (row: T) => boolean;
  /** Per-row rule for Restore in the Archived view (tasks: only whoever plans them, CR-81). */
  canRestore?: (row: T) => boolean;
  exportColumns?: ReadonlyArray<{ header: string; value: (row: T) => unknown }>;
  /** Soft-deleted rows live on their own route: adds an Active / Archived switch, and Restore in the archived view. */
  archived?: { fetchPage: PageFetcher<T>; restore: (id: string) => Promise<unknown> };
  /** What the delete control is called when "delete" really archives (default "Delete"). */
  deleteLabel?: string;
  /** A sentence added to the archive confirmation, e.g. what is archived along with the row (CR-68). */
  deleteNote?: string;
  /** Filters fixed by where the list sits (a project's shots tab): sent with every request and not offered as controls. */
  scope?: Record<string, string>;
  /** Query string for the New link, e.g. `project=<id>`, so the form opens pre-filled. */
  createQuery?: string;
  /** Extra header controls; receives the active filters (e.g. a bulk-add button once a project is chosen). */
  headerExtra?: (filters: Record<string, unknown>) => React.ReactNode;
  /** Tick rows and act on them all. */
  bulk?: { actions: ReadonlyArray<BulkAction> };
  /** Lifecycle actions on a row (deactivate, restore, …), each behind a confirmation; shown with the manage permission. */
  rowActions?: (row: T) => ReadonlyArray<RowAction>;
  /**
   * Refetch the rows on screen after this many ms (or not, with `false`), decided from them: a version list keeps its
   * signed review-media links fresh (RP-10).
   */
  refetchInterval?: (rows: T[]) => number | false;
  /** The list's own card for Card view. Without it a card is made from the columns. */
  renderCard?: (row: T, ctx: CardContext) => React.ReactNode;
  /** Tailwind grid columns for Card view (default `sm:grid-cols-2 xl:grid-cols-3`). */
  cardGrid?: string;
  /**
   * A Board view beside Table and Card (tasks by status). It uses the page's own search and filters, loads up to
   * `limit` matching rows at once (a board has no pages) in `ordering`, and is not offered in the archived view.
   */
  board?: { render: (rows: T[]) => React.ReactNode; limit?: number; ordering?: string };
  /** A strip above the list that reads the active filters (publishing: how many jobs are exported, failed, running). */
  summary?: (filters: Record<string, unknown>) => React.ReactNode;
}

/** An action on the ticked rows (bulk status, assign, archive). */
export interface BulkAction {
  label: string;
  confirm: (count: number) => string;
  destructive?: boolean;
  /** Only offered while this holds for the active filters (assigning needs a project to pick members from). */
  available?: (filters: Record<string, unknown>) => boolean;
  /** Something to choose first: a status, an assignee. */
  input?: { label: string; required?: boolean; render: (props: { value: string; onChange: (value: string) => void; filters: Record<string, unknown> }) => React.ReactNode };
  /** May return a sentence (e.g. "2 of 3 updated; 1 refused") that is shown after the action. */
  run: (ids: string[], input?: string) => Promise<string | undefined | void>;
}

export interface RowAction {
  label: string;
  /** The round button's icon; by default the one for the label (`rowActionIcon`), else the label as a pill. */
  icon?: LucideIcon;
  confirm: string;
  destructive?: boolean;
  /** Ask for a date first (e.g. the new end date of a contract); it is passed to `run`. */
  askDate?: { label: string; initial?: string | null };
  /** Ask for a reason first (rejecting a timelog needs one); it is passed to `run`. */
  askText?: { label: string; required?: boolean };
  run: (date?: string, text?: string) => Promise<unknown>;
}

/** What `DirectoryFormConfig.onEdit` answers for one record. */
export interface EditShape {
  locked?: Readonly<Record<string, string>>;
  hidden?: ReadonlyArray<string>;
  /** A hint in place of the field's own, for this record (where an edited value goes). */
  hints?: Readonly<Record<string, string>>;
}

export interface DirectoryFormConfig<T extends { id: string }> {
  noun: string;
  /** The list's name, for the back button: "Clients". */
  listTitle: string;
  basePath: string;
  queryKey: readonly unknown[];
  fields: ReadonlyArray<FieldDef>;
  get: (id: string, signal?: AbortSignal) => Promise<T>;
  create: (input: Record<string, unknown>) => Promise<T>;
  update: (id: string, patch: Record<string, unknown>) => Promise<T>;
  /** Where to go after saving. Default: the detail page `${basePath}/${id}`. */
  afterSavePath?: (saved: T) => string;
  /** Fields that cannot change after creation (the backend rejects them), shown read-only on edit. */
  immutableOnEdit?: ReadonlyArray<string>;
  /**
   * How this record's edit form differs, decided by the record and what the caller may do (`can`, a permission check):
   * `locked` fields are read-only with the hint given (where they are changed instead) and never sent; `hidden` fields are
   * not shown or sent. A person with a local login edits its first and last name in place of Name (CR-108).
   */
  onEdit?: (record: T, can: (code: string) => boolean) => EditShape | undefined;
  /**
   * Creating this record gives the caller a membership on the server (a project's creator becomes a member).
   * The session is reloaded after a create so the detail page's membership check sees it.
   */
  refreshSessionOnCreate?: boolean;
  /** Other records a save changes on the server (a time log's task shows its hours): reloaded with the list. */
  alsoInvalidate?: ReadonlyArray<readonly unknown[]>;
}

/** A list of child records inside a parent's workspace (a client's contacts, a vendor's contracts). */
export interface RelatedRecordsConfig<T extends { id: string }> {
  noun: string;
  title: string;
  queryKey: readonly unknown[];
  /** Body field that names the parent: `client`, `vendor` or `project`. */
  parentField: string;
  /** The list filter that names the parent when it differs from the body field (editorial tracks filter on `project_id`). */
  filterField?: string;
  fetchPage: PageFetcher<T>;
  create: (input: Record<string, unknown>) => Promise<unknown>;
  update: (id: string, patch: Record<string, unknown>) => Promise<unknown>;
  remove: (id: string) => Promise<unknown>;
  columns: ReadonlyArray<{ header: string; cell: (row: T) => React.ReactNode }>;
  fields: ReadonlyArray<FieldDef>;
  rowName: (row: T) => string;
  defaultOrdering: string;
  managePermission: string;
  rowActions?: (row: T) => ReadonlyArray<RowAction>;
  /** "Delete" really archives (default "Delete"). */
  deleteLabel?: string;
  /** Soft-deleted rows on their own route: adds an Active / Archived switch and Restore. */
  archived?: { fetchPage: PageFetcher<T>; restore: (id: string) => Promise<unknown> };
  /** Fields the API refuses to change after creation (e.g. a contract's status: use the lifecycle actions). */
  immutableOnEdit?: ReadonlyArray<string>;
}
