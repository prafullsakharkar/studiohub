# CR-75 verification: a default reviewer per task type

Branch `feature/default-reviewer` (from `develop` 8d93c8f2). Approved by the owner on 2026-12-09, Q-75-1 = A, Q-75-2 = A, Q-75-3 = A. Entry: `docs/sync/backend-change-requests.md` CR-75. Decision D-51 (`docs/production/DECISIONS.md`), contracts C-99 to C-102 (`docs/production/CONTRACTS.md`).

## Deploying

- Migration `production.0021` (a new table, `production_project_default_reviewer`). No setting, dependency or permission code.
- Rebuild the django images (and restart the Celery workers, which run the same code) and the nginx image (the frontend).
- Nothing is filled on deploy. A project with a supervisor who is a member of the whole project needs no setup: new tasks get the supervisor. To fill the existing tasks, open the project's Reviewers tab and choose Fill empty reviewers.

## What changed

**Backend**
- Model `ProjectDefaultReviewer` (project, task type or none, reviewer), with one rule per project and task type, and one project-wide rule. Registered in the admin with `NoHardDeleteMixin`, like every production admin. Rules are replaced, and deleted, by the service only.
- `selectors/default_reviewer.py`:
  - `ReviewerPicker` reads a project's rules once and checks who fits: an active account with an active internal membership (no vendor, no client, no show) covering the whole project, or, for a type's rule, the task's department (or the type's when the task has none).
  - `pick` tries the type's rule, then the project-wide rule, then the supervisor, and skips the assignee.
- `services/default_reviewer.py`:
  - `replace` checks every rule (task type by id or code, no duplicate, the reviewer fits) and answers `rules: {index: [message]}` with nothing changed when one is wrong.
  - `fill` sets an empty reviewer.
  - `apply` plans a reviewer for the project's live tasks that are not approved or archived and have none, and, without `dry_run`, writes them under `select_for_update`, so a reviewer set meanwhile stays. It records one bulk batch.
- `TaskService.create` fills an empty reviewer, which covers single create, Bulk add and task templates. `SubmissionService` fills it under the task's lock before the version is made.
- Routes on the project viewset:
  - `GET` and `PUT default-reviewers/` (`project.view` / `project.update`);
  - `POST default-reviewers/apply/` (`project.update`);
  - all of them 404 for an external member, through `_require_full_access`.

**Frontend**
- `projectsApi.defaultReviewers`, `setDefaultReviewers`, `applyDefaultReviewers` and their types (`api/production/structure.ts`), with row-key lists.
- The project page has a **Reviewers** tab (Reviews & Notes). For holders of `project.update`:
  - one row per rule (task type, or "Every other task type", and a reviewer picked from the project's active internal members, a member narrowed to a department shown with it);
  - Add a rule, Save, and Fill empty reviewers…, which shows the count per reviewer before it writes.
- The tab also says who stands in when no rule fits (the supervisor, or nobody). Others see the rules read only.
- A refused rule is shown as "Row N: message".
- On the task form, the Reviewer field's empty choice is "— Project default —", with a line saying when the default is set.

## Tests

**Backend**
- `apps/production/tests/test_cr75_default_reviewer.py` (17):
  - the order of choice;
  - a sent reviewer wins;
  - the assignee, a former member and an inactive account are skipped;
  - a department member fits their type's rule but not the project-wide one;
  - vendor and show members never fit;
  - Bulk add and templates;
  - the routes: read, replace, a type named by its code, refusals with nothing changed, the supervisor shown only when they fit, 404 for external members and on a deleted project;
  - apply: dry run, then fill; closed tasks left alone; permissions;
  - submit fills an empty reviewer, so the version is on that person's to-review list, and keeps an existing one.
- `apps/production`, `notifications`, `core` and `scheduling`: 3,772 passed and 1 failed, the admin registry test, because the new model had no admin.
- Merged into develop, with the admin added, `apps/production`, `notifications`, `core`, `scheduling`, `deliveries`, `publishing` and `audit` gave 5,265 passed and 1 failed: `test_lifecycle_protection.py`, because the new admin could delete. It now uses `NoHardDeleteMixin`, like every production admin.
- Mutation-checked: 22 changes, all caught. The first run left "a project-wide rule needs a whole-project member" uncaught, so a test was added for it.
- `ruff check` clean, `manage.py check` and `makemigrations --check` clean. basedpyright reports no errors in the new files.

**Captured samples**
- `docs/sync/samples/production/_default_reviewers_flow.json`, made by `docs/sync/tools/test_capture_default_reviewers.py` on the pytest test database.
- It covers: empty rules, the refusals (403 for an artist, 400 for an outsider or a duplicate), a replace, an artist reading the rules, two tasks created after the rules, and a dry run and an apply.

**Frontend**
- `api/production/__tests__/defaultReviewersContracts.test.ts` (6) pins the types to the capture.
- `components/project-tabs/__tests__/projectReviewersTab.test.tsx` (6) covers:
  - the stored rules, with vendor and show-bound members not offered;
  - Save sends every rule, with null for every other type;
  - a refusal names its row;
  - the count comes before the fill;
  - the supervisor line;
  - read only without `project.update`, with no members or task types asked for.
- Mutation-checked: 8 changes, all caught. The first version of the members check called `optionValues` inside `waitFor` and hung when it failed, as `test/select.ts` warns; it now uses `openWithOptions` and `menuValues`.
- Gates:
  - `pnpm typecheck`, biome at error level (0 errors), and `pnpm build` are clean;
  - `pnpm test` passes: 213 files, 2,387 tests;
  - `unreachable.mjs` reports only tests, row-key lists and helpers.
- Live run, `src/test/live/defaultReviewers.live.test.tsx`, through `docs/sync/tools/run_role_smoke.sh --vitest` on a throwaway seeded backend: 2 passed. A rule saved on the tab was stored, and a task created afterwards had the supervisor as its reviewer. Fill empty reviewers counted 1 task and then filled it. The first run failed on the test itself: a create answers `reviewer`, not `reviewer_id`, so the test now reads the task back.

## Known limits

- The task form does not say *who* the default will be: the server decides, because who fits depends on memberships the form does not load. The form says that an empty reviewer is filled.
- Editing a task to clear its reviewer leaves it empty until its work is submitted. Rules are not applied on edit.
- A rule whose reviewer later leaves the project stays listed. It is skipped when choosing, and saving the rules again refuses it.
- The Reviewers tab offers every active internal member, including members narrowed to a department (shown with it). The server refuses such a member on a rule outside their department, and the tab shows that refusal against its row.
