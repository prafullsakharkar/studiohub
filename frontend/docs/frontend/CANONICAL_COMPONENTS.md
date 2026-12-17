# Canonical Components Registry

> The shared UI and data pieces of the StudioHub frontend, and where each one lives.
> **Rule: one implementation per pattern. Reuse it; do not write a module-local copy.**
>
> Every path below was checked against the file tree (`src/`). An earlier version of this file described a `src/components/index.ts` barrel and directories (`components/data`, `components/workspace`, `components/entity`, `components/navigation`) that were never built or have been removed; 40 of its 54 paths did not exist. There is **no barrel**: import from the file that owns the component. If you add a shared piece, add a row here.

## Where things belong

| Directory | Owns | Must not contain |
|---|---|---|
| `components/ui`, `components/forms`, `components/history`, `components/system` | Pieces used by more than one module | Domain rules, routes |
| `shared/components` | Visual primitives and shared screens' parts (Button, Modal, Pagination, the bulk grid and the shot bulk manager's screens, tabs) | Data fetching for a particular record |
| `shared/workspace/canonical` | The chrome of a record workspace (header, action bar, overflow menu, shell) | Business rules |
| `shared/data`, `shared/forms`, `shared/hooks` | List fetching, server-error forms, small hooks | Components |
| `modules/directory` | The list, form and workspace machinery for records that are *configs* | Anything specific to one record type (that goes in `entities/`) |
| `core/permissions` | `useCan`, the permission map, the route registry, gating components | UI beyond the gates |
| `layouts` | The application shell | Page content |

Domain behaviour stays in `src/modules/<module>/`.

## Visual primitives

| Component | Source | Notes |
|---|---|---|
| `Button` | `shared/components/Button` | primary / secondary / outline / ghost / danger |
| `Badge`, `StatusBadge` | `shared/components/Badge`, `shared/components/StatusBadge` | every status goes through `StatusBadge` (colour by meaning, `DESIGN_SYSTEM.md` §5); `Badge` is for tags; `PriorityBadge` for priority |
| `UserAvatar` | `shared/components/UserAvatar` | a person's picture, else their initials (`avatarInitials`); never a placeholder from another site (the page's CSP allows images from this origin only) |
| `Card` | `shared/components/Card` | |
| `SearchInput` | `shared/components/SearchInput` | debounced |
| `Pagination` | `shared/components/Pagination` | DRF-style controls |
| `Table`, `PageShell` | `modules/identity/components/ui` | the table and page chrome of the identity, settings and audit screens; `DirectoryListPage` draws the same table |
| `table-scroll`, `page-fill` | `src/index.css` | every table sits in a `table-scroll` box (its header row stays while the rows scroll); a list page's root, and any block between it and the table, is `page-fill`, so the page fills the screen and only the rows scroll, with the title, filters and `Pagination` in view (from 640 × 560 px; smaller screens scroll the page). `Table`, `PageShell` and `DirectoryListPage` already carry them; a hand-written table needs the class and a solid `thead` background |
| `Dialog` | `components/ui/Dialog` | focus trap, ESC, overlay |
| `Modal` | `shared/components/Modal` | the modal every dialog uses (`Dialog` wraps it): named, Escape, focus trap and return, page scroll locked; a dialog opened from a dialog closes alone. Do not draw a `fixed inset-0` overlay by hand |
| `useDialogLayer` | `shared/components/useDialogLayer` | `Modal`'s open-dialog behaviour for a dialog with its own layout (the command palette) |
| `SmartImg` | `components/ui/SmartImg` | image with a fallback |
| `EmptyState`, `LoadingSpinner` | `shared/components/EmptyState`, `shared/components/LoadingSpinner` | |
| `ScrollableTabs` | `shared/components/tabs/ScrollableTabs` | |
| `CommandPalette`, `KeyboardShortcutsModal`, `CoachMarkOverlay` | `shared/components/` | app-level overlays |
| `ToastContainer` | `shared/components/ToastContainer` | shown by `notify` (`core/notifications/notify`) |

## System states and feedback

| Component | Source | Notes |
|---|---|---|
| `QueryBoundary` | `components/system/QueryBoundary` | loading, error and empty states for a query |
| `ApiErrorState` | `components/system/ApiErrorState` | an error from `normalizeApiError`, with the request id |
| `ConfirmDialog` | `components/system/ConfirmDialog` | |
| `GlobalApiStatus` | `components/system/GlobalApiStatus` | |
| `notify` | `core/notifications/notify` | `notify.success`, `notify.fromError(error)` |

## Forms

| Piece | Source | Notes |
|---|---|---|
| `FormDialog` | `shared/forms/FormDialog` | the create/edit dialog: `Dialog` > `<form noValidate>` with banner, fields, Cancel / submit footer. Closing is ignored while saving, a typed-in form asks "Discard changes?", focus starts on the first field. Mount it only while open. `formDialogCopy(noun, editing)` gives the title, button and toast wording |
| `FormPage` | `shared/forms/FormPage` | the create/edit page, in the look of the department form: back button, icon + title + line, one card, two-column grid (`FieldInputs grid`), ruled footer. Used by `DirectoryFormPage`, the department form and the task-template form |
| `FormActions` | `shared/forms/FormActions` | Cancel + primary footer for `FormDialog` (`dialog`) and `FormPage` (`page`) |
| `Field`, `inputClass`, `FormBanner` | `shared/forms/FormParts` | label + input + hint/error, the input class, the server-error banner (re-exported by `modules/identity/components/ui`) |
| `Table` | `modules/identity/components/ui` | a plain table with a label and headers; `sort` makes the named headers buttons with `aria-sort` and an arrow, the caller sorts the rows (first use: a project's members, by name and role) |
| `useServerForm` | `shared/forms/useServerForm` | a `useForm` that puts a 400's field errors on the inputs and the rest in a banner |
| `serverErrors` | `shared/forms/serverErrors` | the mapping |
| `EntityPicker` | `components/forms/EntityPicker` | combobox over a typed, paginated list: the search box sits inside the menu (server-side, 300 ms debounce), Load more pages, keyboard ↑ ↓ Enter Esc; tests drive it with `pickEntity` / `openPicker` from `test/picker` |
| `EntityMultiPicker` | `components/forms/EntityMultiPicker` | the same menu for several records (`pickerParts`: shared list, keys and menu): chips in the field with a remove button each, checkmarks in the menu, the menu stays open on a toggle, Backspace in an empty search removes the last chip, "Clear all". A chosen id off the loaded pages is fetched by id (`fetchOne`); one that no longer exists is an amber "unknown" chip that can only be removed. In directory forms: the `multi-entity` field kind (the form holds the ids comma-joined; an edit sends the list only when it changed). First use: a project's vendors (`VendorMultiPicker`) |
| `SearchableSelect` | `components/forms/SearchableSelect` | the select of every form and filter: there is no native `<select>` in the app. A field (`role="combobox"`, named by its `<label htmlFor>` or `aria-label`) opens a floating menu (portal, above dialogs, flips up near the bottom) whose search box has focus and filters the caller's options as you type, the match highlighted and a check on the chosen one; `group` lists options under a heading (`role="group"`, as an `<optgroup>`). Keys: ↓ ↑ Enter Space or a letter open it, ↑ ↓ Home End move, Enter picks, Escape and Tab close and return to the field without closing a dialog around it. Options are a fixed list from the caller; a list from the server is `EntityPicker`. Tests drive it with `chooseOption` / `chooseValue` / `openWithOptions` / `selectedValue` / `optionValues` / `menuValues` from `test/select` (never `fireEvent.change`) |
| `FormSelect` | `shared/forms/FormSelect` | `SearchableSelect` bound to a react-hook-form field (`control`, `name`, `onValueChange` for `clearServerError`), where a form used `register` on a select |
| `DirectoryFormPage` | `modules/directory/DirectoryFormPage` | a create/edit page from a config; prefills from URL search params by field name |
| `FieldInputs`, `pickers` | `modules/directory/FieldInputs`, `modules/directory/pickers` | the input kinds a config can use |
| `formModel` | `modules/directory/formModel` | config → values, payload and validation |

## Lists and records

| Piece | Source | Notes |
|---|---|---|
| `listFetcher`, `fetchAllRows` | `shared/data/listing` | never fetch page 1 and treat it as the whole list |
| `usePaginatedList` | `shared/data/usePaginatedList` | |
| `createQueryKeys` | `shared/data/queryKeys` | |
| `exportAll` | `shared/data/exportAll` | CSV/JSON export of a whole list |
| `DirectoryListPage` | `modules/directory/DirectoryListPage` | a list screen from a config (filters, columns, row actions, archive/restore) |
| `ListViewToggle`, `useListViewMode` | `modules/directory/ListViewToggle`, `modules/directory/listViewMode` | the Table / Card / Board switch and the choice kept per screen in this browser (a screen may start on another view); `DirectoryListPage` and My Work use them |
| `RecordCard` | `modules/directory/RecordCard` | the card of a Card view: the title, the other values as label and value, extra content, then the controls; `DirectoryListPage` and My Work draw it |
| `RowActionButton`, `RowActionLink`, `RowActions`, `rowActionIcon` | `shared/components/RowActionButton` | a table row's actions (Edit, Archive, Delete, Revoke …) as round icon buttons; the label is the tooltip and the accessible name; tones `default`, `warning`, `danger`; a label with no icon is a text pill. Every table's action column uses it |
| `RelatedRecords` | `modules/directory/RelatedRecords` | the records that point at this one, with a server-side count |
| `EntityHistory` | `components/history/EntityHistory` | the record's audit history |
| bulk grid | `shared/components/bulk/BulkImportGrid.tsx` | editable rows with a paste dialog; the caller parses pasted text (`onPaste`), else the built-in parser; `sampleRows` adds "Load Template". "Bulk add" of sequences, assets and tasks: `modules/production/bulk/StagedBulkManager` (the shot manager's steps, driven by `specs.ts`); "Edit fields" on selected rows (`editFieldsAction`) for all four |
| project code in front of a new code | `modules/production/codePrefix.ts` (`withProjectPrefix`), `hooks/useProjectCode.ts`; the form field option `projectPrefix` (and `requiredOnCreate`) in `modules/directory/types.ts`, used by `DirectoryFormPage`, `RelatedRecords` and both Bulk add managers | `TST_` beside the code input, added once on save (D-43; the backend enforces it too, CR-49) |
| studio prefix in front of a new code | `shared/utils/codePrefix.ts` (`withCodePrefix`, `STUDIO_CODE_PREFIX`); the form field option `codePrefix` in `modules/directory/types.ts`, used by `DirectoryFormPage` and `RelatedRecords`; the department form adds it itself | `DEPT-`, `TEAM-`, `POS-`, `OFF-`, `CLI-`, `VEN-` beside the code input, added once on save (the backend enforces it too, CR-56) |
| shot bulk manager's screens | `shared/components/bulk/` | validation summary, resolve, archived recovery, preview, result; types in `bulk/types.ts`; used by `ShotBulkManager` and `StagedBulkManager` |
| delimited text | `shared/utils/csv.ts` | RFC 4180 parse (`parseDelimited`); write with `toCsv` / `downloadCsv` (`shared/data/exportAll.ts`) |

## Record workspace chrome

| Piece | Source | Notes |
|---|---|---|
| `WorkspaceShell`, `CanonicalWorkspaceHeader`, `WorkspaceActionBar`, `WorkspaceOverflowMenu`, `WorkspaceOpenButton` | `shared/workspace/canonical/` (barrel `index.ts`) | an action has `permission` (a backend code) and may have `confirm` |
| `WorkspaceShell` (directory) | `modules/directory/workspace/WorkspaceShell` | the shell the directory record workspaces use |
| `DetailGrid`, `RecordActions`, `PeopleTab`, `PersonLabel`, `ProjectsOfClient`, `TeamsOfDepartment`, `TeamMembersTab` | `modules/directory/workspace/` | the parts the client, vendor, department, office, team and person workspaces share |

## Permissions

| Piece | Source | Notes |
|---|---|---|
| `useCan(code \| codes, { projectId, showId, mode })` | `core/permissions/useCan` | the one way to ask; codes are backend permission codes |
| `usePermissions` | `core/permissions/usePermissions` | `can(query)` with the chosen project as the default scope |
| `PermissionGate`, `PermissionButton`, `PermissionMenuItem` | `core/permissions/PermissionComponents` | hide or disable by code |
| `usePermissionControl`, `PermissionControlled`, `PermissionActionButton` | `core/permissions/PermissionControl` | disable / hide / read-only by mode; `Button` uses it |
| route registry | `core/permissions/routePermissionsRegistry` | every route needs an entry; a test fails on a gate code with no rule |

## Layout

| Piece | Source |
|---|---|
| `AppLayout`, `Sidebar`, `Header`, `Breadcrumbs`, `ProjectSwitcher` | `layouts/` |
| `LayoutDensityControl` | `shared/layouts/LayoutDensityControl` |
| `AssistantButton` (the chat panel, CR-102) | `modules/assistant`; a box that floats on the right moves beside the open panel with the `assistant-open:` variant |
| error pages | `pages/` (401, 403, 404, 500, no project access) |

## Small utilities

| Piece | Source |
|---|---|
| `cn` | `shared/utils/cn` |
| `safeWebUrl` | `shared/utils/safeUrl` (only http(s) becomes an `href`) |
| `useDebouncedValue`, `useKeyboardNavigation`, `useBulkEntity` | `shared/hooks/` |
