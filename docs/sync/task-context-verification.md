# What you need (A3, Phase 1): verification

Branch `feature/task-context` (from `develop` e8c9a39b). Third item of the artist workflow roadmap. Planned and approved by the owner on 2026-12-10. Frontend only: every read already existed. The work-folder path is CR-82, proposed on the same branch (adcbab24), approved and applied after this phase (`backend-cr-82-verification.md`): the tab now starts with a Work folder block.

## What changed

- **`work/TaskContext.tsx`** (`TaskContextPanel`): the task page's new first tab, **What you need**, for a task on a shot or an asset. Each block asks only what the caller may read.
  - **The shot** (`shot.view`): frames in–out with the length, and the range with handles.
  - **Approved work on this shot or asset** (`version.view`): `versions/?entity_type=&entity_id=&status=Approved&ordering=-created_at`, keeping the newest version of each other task (`approvedWork`; the task itself is left out). Each row shows task code and title, department, artist and date, with links to the task and the player. A member limited to one department sees that department's versions only; that is the server's rule (Q-82-3).
  - **Plates and references**: the media on the shot or asset (`media/?entity_type=&entity_id=`, a bare array, filtered by the server; `media.view`), grouped Plate, Reference, the rest by name, then Other (`byCategory`), with Preview and Open links in a new tab. The files attached to the record (CR-52) are listed with Download. When there are none, it says so and links to the shot or asset page.
  - A task on no shot or asset says there is nothing to gather, and asks nothing.
- **Task page:** `?tab=` opens a section. Someone who plans tasks (`task.create`) still starts on Time; an artist starts on What you need.
- **My Work:** a "What you need" link on each card and table row (`/tasks/{id}?tab=context`).

## Found on the way

- Media create (`MediaCreateSerializer`) takes no `name`, `title`, `code` or `file_name`, so media made through the API are nameless. The panel names a medium by its name when it has one, else by the file in its link (`mediaLabel`), else by its category and kind. No change asked for: media made by import keep their names.

## Tests

- **Capture:** `docs/sync/tools/test_capture_task_context.py` → `docs/sync/samples/production/_task_context_flow.json` (test database).
  - The setup: an animator's approved animation, a layout sent back, a plate and a reference on the shot, a plate on another shot, a file on the shot, and an asset task with nothing.
  - A seeded artist reads them all (200). Only the animation comes back as approved, and only the shot's two media.
- **Unit,** `work/__tests__/taskContext.test.tsx`, 11 tests:
  - `approvedWork`, `byCategory` and `mediaLabel`;
  - the shot task's four blocks and their requests;
  - without `media.view`, `version.view` or `shot.view`;
  - a refused read shown in its own block;
  - the asset task's empty states;
  - a task on no shot or asset;
  - the task page's starting tab and `?tab=`.
  - `myWork.test.tsx` also checks the What you need link on the card and the table row.
- **Mutation-checked:** 15 changes, all caught.
- **Checks:** typecheck, Biome (0 errors), 2,472 tests in 218 files, build. The unreachable check lists only the known `openapiBridge`, `openapiTypeChecks` and `permissionCatalog`.
- **Browser, real backend:** `e2e/live/my-work.smoke.spec.ts` puts SMKTIM_LIGHT on a shot with a plate, opens What you need from its My Work card, and sees the frames (1001–1048), the plate and "Nothing approved on this shot yet." Screenshot: `what-you-need.png`. Both My Work tests pass.

## Known limits

- Department-limited artists may not see the upstream work of other departments (Q-82-3).
- The work folder came with CR-82 (`backend-cr-82-verification.md`).
- Approved work lists the newest 100 approved versions on the record, then keeps one per task.
