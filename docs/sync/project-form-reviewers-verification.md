# Who approves, on the project edit form: verification

Branch `feature/project-form-reviewers` (from develop `1524af3e`). It closes a gap CR-94 left: the VFX supervisor, CG supervisor and coordinator could be set only on the project's Reviewers tab ("Settled while building", `backend-change-requests.md`), because a field on the edit form didn't get the project's id and so couldn't list its members. Chosen by the owner on 2026-12-14. **Frontend only:** no backend file changed.

## What changed

- **A form field now receives the edited record's id.** `EntityFieldRenderProps.recordId` is the id of the record being edited, and is empty while creating. `DirectoryFormPage` passes it to `FieldInputs`, which hands it to each entity field's `render`. It sits beside `parentId`, which stays as it was.
- **The project edit form has three new fields:** VFX supervisor, CG supervisor and Coordinator, each with the Reviewers tab's hint.
  - **The pickers:** `MemberSelect` on the project's own members (`GET /api/organizations/projects/{id}/members/`, one request for all three), with "— Nobody —" as the empty choice.
  - **When they show:** only on edit (`onlyOnEdit`), because a new project has no members to choose from. They also need `project.update`, the same rule as the Reviewers tab's editing.
  - **Reading:** each is read from `supervisor_id`, `cg_supervisor_id` and `coordinator_id` (`rowKey`).
  - **Saving:** each is written as `supervisor`, `cg_supervisor` and `coordinator`. As with every other field on the form, only a changed one is sent, and a cleared one is sent as `null`.
  - **A refusal** lands under the field, for example "Invalid pk … object does not exist.".
- **One list for both places:** the three people's labels and hints moved to `components/project-tabs/reviewPeople.ts` (`REVIEW_PEOPLE`), used by the Reviewers tab and the form. The tab is otherwise unchanged.
- **`structure.test.tsx` (CR-55 budget tests):** their mock answered every GET with the project record. The form now also asks for the members, so the members route is answered with a list.

## Evidence

**Capture:** `docs/sync/tools/test_capture_project_form_people.py` writes `docs/sync/samples/production/_project_form_people_flow.json` from the pytest test database, rolled back. Project PFP has three members: Sam (VFX supervisor), Mei (lead) and Cora (artist).

| Step | Answer |
|---|---|
| `GET projects/{id}/` before anyone is named | 200, the three `_id` fields `null` |
| `GET organizations/projects/{id}/members/` | 200, the three members |
| `PATCH` naming all three | 200 |
| `GET` again | 200, the three ids and names ("Sam Example" …) |
| `PATCH {"coordinator": null}` | 200; read again: coordinator `null`, name `""`, the supervisor kept |
| `PATCH` naming a user that does not exist | 400 `supervisor: ["Invalid pk … - object does not exist."]` |
| Cora (artist) `PATCH` | 403 |

The server takes any existing user for these three. Whether a supervisor can stand in as a reviewer is still decided when the work is routed, and the Reviewers tab warns when one can't (CR-94).

## Checks

| Gate | Result |
|---|---|
| `pnpm typecheck` | clean |
| `pnpm exec biome check src --diagnostic-level=error` (Biome 2.6.10) | 0 errors |
| `pnpm test` | 231 files, 2,671 tests passed (4 new) |
| `pnpm build` | clean |
| `unreachable.mjs` | only tests, `*RowKeys.ts`, helpers and the generated OpenAPI bridges, as on develop |
| `ruff check` on the capture tool | clean |

**New tests:** `production/__tests__/projectFormPeople.test.tsx`, served from the capture:
- picks the three from the project's members and sends them in one PATCH;
- shows who is named, sends only a change, and clears one with `null`;
- shows the server's refusal under the field;
- not offered without `project.update`, nor on a new project.

**Deliberate breaks:** 7 made, each on its own, and **7 of 7 caught**. The tree was clean after each one. The breaks:
- the form page not passing the record's id;
- `FieldInputs` not passing it on;
- no `rowKey`;
- no permission;
- shown on create too;
- the field's error not shown;
- a cleared field sent as text instead of `null`.

**Browser smoke** against a real backend: `e2e/live/project-form-people.smoke.spec.ts` (`docs/sync/tools/run_role_smoke.sh --grep "who approves"`). The producer names the VFX supervisor and the coordinator, saves, and the server holds both. The producer then clears the coordinator, and the server holds `null` with the supervisor kept. Result: **1 passed** (12.1 s). The first run failed on the spec itself: it looked for an option by e-mail, but the picker labels a member "Name (Role)". The spec now reads each person's name from the members list.

## Not done
- **A new project still names its people afterwards**, on the edit form or the Reviewers tab, because its members don't exist until it does.
- **The form doesn't warn when a named supervisor can't stand in.** That warning stays on the Reviewers tab, which reads the routing.
