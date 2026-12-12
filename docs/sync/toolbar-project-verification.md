# The project comes from the toolbar: verification

Branch `feature/toolbar-project` (from `develop` 68dff0fc). The owner asked on 2026-12-12: the toolbar already has a project switch, so no page needs one of its own. My Reviews, My Team and My Work, and every production entity, load the toolbar's project, with no other project choice or filter. The rule is written down for every later page: `frontend/CLAUDE.md`, "The project comes from the toolbar", and a line in the root `CLAUDE.md`. **Frontend only, no backend change**: every route already takes `project`/`project_id`.

## What changed

**One way to read the project:** `useToolbarProject()` (`src/core/production/useActiveProjectScope.ts`). It returns the switcher's project, or `null` before one is chosen; the switcher picks the first project as soon as the projects load. `useActiveProjectScope()` now builds on it. A page with no project asks for nothing and says "Choose a project in the toolbar."

**Pages that had their own project, or showed every project:**
- **My Work:** before, the caller's tasks in every project. Now only the toolbar project's (`project_id=` on its four lists). The Project column and the Project fact on cards are gone. The empty text says "on the project chosen in the toolbar".
- **My Team:** before, the toolbar's project when the lead was a member of it, else their first membership, with a Project select beside it. Now only the toolbar's project. A lead who isn't a member of it is told to choose one of their projects in the toolbar. The Needs attention link no longer carries `?project=`.
- **My Reviews:** before, a project picker ("All projects" by default). Now only the toolbar's project, for every queue; `?project=` in the address is ignored.
- **Dailies:** before, its own queue ("waiting for me") covered every project, and a queue opened from My Reviews took `?project=` from the address. Now both use the toolbar's project, and a switch reads the reel again. A playlist plays as before: it belongs to one project. `dailiesLink` no longer writes `project`, and `queueFromSearch(params, project)` takes the toolbar's.
- **Shot sign-off:** before, a project picker defaulting to the toolbar's. Now only the toolbar's.
- **Needs attention:** before, a project picker, and `?project=` from My Team. Now only the toolbar's.

**Lists:**
- The Tasks, Shots, Assets, Versions, Reviews, Workflows, Media, Playlists, Sequences and Export jobs lists already showed only the toolbar's project, but still offered a Project filter. A list scoped to the toolbar now has no Project filter, and Episodes and Sequences lose their Project column.
- Deliveries, Milestones, Calendar events and Published files already worked this way. Time logs had no Project filter.
- A config used without a scope (another page's tab) keeps its filter. CSV exports keep the Project column.
- The Shots page's Bulk add, Import grades and Export grades open on the toolbar's project; before, they fell back to a Project filter.

**A record's own project on its form** (`DirectoryFormPage`, `FieldInputs`, `isRecordProject` in `modules/directory/formModel.ts`):
- **Which fields:** a required `project` or `project_id` picker. That covers the 13 forms of tasks, shots, assets, episodes, sequences, versions, reviews, workflows, media, playlists, deliveries, export jobs and milestones.
- **A new record** takes the project from the address when a parent record sets it, for example a task made from a shot. Otherwise it takes the toolbar's. Either way the project is shown as a fixed, disabled picker.
- **A saved record** shows its project fixed and never sends it.
- **Optional project fields keep their choice:** a studio-or-project task template, a publish path template, an automation rule and a calendar event, since "none" means the whole studio.

**Browser smokes:** `chooseToolbarProject(page, code)` is now a shared fixture (`e2e/live/fixtures.ts`), taken from the Bulk add smoke. The My Work and Dailies smokes choose their project in the toolbar, as a user does.

## Tests

- **New: `production/__tests__/toolbarProject.test.tsx`**, 26 tests:
  - the hook and the scope;
  - each of 11 lists scoped to the toolbar has no Project filter or column, carries the project in its scope and its create link, and keeps the filter when used without a scope (Episodes never had one);
  - `isRecordProject`;
  - a new task takes the toolbar's project, fixed, and sends it;
  - the address's project wins over the toolbar's;
  - a saved task shows its project fixed and sends only what changed.
- **Changed for the rule, with new cases:**
  - **My Work:** asks with `project_id`; asks nothing without a project; follows a switch; no Project term or column.
  - **My Team:** each describe sets the toolbar's project; a lead who isn't a member of it gets the message and no request; the attention link is plain `/attention`.
  - **My Reviews:** every queue on the toolbar's project, with no picker; `?project=` ignored; a switch followed; without a project, nothing asked. The queue helpers: no request without a project; the address's project not read; the Dailies link without it.
  - **Dailies:** reads with the toolbar's project, including from a queue whose address names another. With no project it asks nothing; it follows a switch, then a second one.
  - **Sign-off:** no picker, the toolbar's project asked, nothing without one.
  - **Needs attention:** no picker, the address ignored, a switch followed, nothing without one.
  - **Forms:** the delivery, export job, workflow, media and task form tests now check the fixed project instead of picking one. These files reset the toolbar after each test.
- **Deliberate breaks:** 23 of 23 caught:
  - **My Work:** no project in the request, asking without one, no hint, the Project column back;
  - **My Team:** the first-membership fallback, the attention link with a project;
  - **Needs attention and Sign-off:** a fallback project;
  - **the queues:** asking without a project, reading the address's project, the link carrying it;
  - **Dailies:** its own queue without a project, asking without one, ignoring a switch;
  - **lists:** the Tasks, Versions, Playlists and Sequences filters always shown, the Episodes column always shown;
  - **forms:** the toolbar not used, the toolbar winning over the address, the picker not fixed, an optional project field fixed.

  Two survived at first:
  - **a switch in Dailies:** the test only went from no project to one. It now switches between two;
  - **a send condition I had added to the form:** on a create every field is sent anyway, so the condition did nothing. It was removed.
- **Checks:**
  - `pnpm typecheck` is clean;
  - `biome check src --diagnostic-level=error` shows 0 errors;
  - `pnpm test`: 229 files, **2,652 tests**, 32 more than develop;
  - `pnpm build` is clean;
  - `unreachable.mjs` lists only tests and helpers.
- **Browser smoke**, `SYNC_LIVE_MEDIA=1 docs/sync/tools/run_role_smoke.sh --grep "My Work|Dailies"` against a throwaway backend: **3 of 3 passed**. They cover Dailies (submit, retake with a note, submit again, approve), My Work (submit, sent back, read why), and the timer that starts the task and logs its time. Playwright 1.65.2 needed Chromium build 1255, which was installed for this run.

## Deploying

Rebuild the nginx image (frontend only). Nothing changes on the backend.

## Not done here

- **The Today card on My Work** (CR-85's `GET notifications/summary/`) still counts every project. The route takes no project, so changing it needs a backend change request.
- **Settings → Archived items** keeps its own project filter: it is the platform administrator's view of every project's archived records (CR-68).
- **Task templates** keep their Scope and Project filters and Make a project copy's picker: a template is the whole studio's, or one project's.
- A project's own pages (`/projects/:id/...`) show that project, as before. The switcher moves there when a project is chosen.
