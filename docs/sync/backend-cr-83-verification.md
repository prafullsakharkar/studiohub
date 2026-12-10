# CR-83: sorting by priority puts the most urgent first: verification

Branch `feature/board-drop-submit` (after the Waiting-for-review change, 2a9655fd; proposed in 69db5fdd). A follow-up from My Work's sorting, approved by the owner on 2026-12-10 with the recommended answers (Q-83-1 = A: most urgent first; Q-83-2 = A: tasks and project notes). D-59, C-115.

## What changed

**Backend** (`apps/production`):
- `api/filtersets/priority.py` (new): `PriorityOrderingFilter`, DRF's `OrderingFilter` that turns each allowed `priority` term into a rank annotation (`Case`/`When` over `TaskPriority` in its declared order, Critical 0 to Low 3, anything else 4), direction kept; `by_urgency` rewrites the terms.
- `api/viewsets/task.py`: `filter_backends = (DjangoFilterBackend, PriorityOrderingFilter, SearchFilter)`, the default order with the ordering swapped.
- `api/views/project_scoped.py`: `_entity_list` (the project notes list among others) orders with it; only a route that allows `priority` is affected. The activity list keeps DRF's.
- No model, migration, setting or permission change.

**Frontend:** none. My Work's Sort by Priority and the Tasks table's Priority column already send `ordering=priority`.

## Evidence

- Before: `docs/sync/tools/test_capture_priority_order.py` → `docs/sync/samples/production/_priority_order_cr83.json` (kept): tasks and notes Critical, High, Low, Medium; reversed Medium, Low, High, Critical.
- After: the same tool, now asserting the new order, → `docs/sync/samples/production/_priority_order_flow.json`: Critical, High, Medium, Low; reversed Low, Medium, High, Critical, for both (the sample keeps the first three rows of each list).

## Tests

- `apps/production/tests/test_cr83_priority_order.py`, 7 tests: most urgent first and the reverse; a tie follows the next term (`priority,due_date`, `-priority,due_date`); a value outside the four sorts last; filtering by priority and the response (no `priority_rank`) unchanged; an unknown term still ignored; the notes list; only `priority` terms become the rank.
  - Mutation-checked: 7 changes (an unknown value first, an alphabetical rank, the direction lost, no rank, the task list or the notes list on plain ordering, filtering dropped from the task list), every one caught.
- `apps/production` and `apps/core/tests/test_contract.py`: 2696 passed. `ruff check .`, `manage.py check`, `makemigrations --check` clean; basedpyright: no error in the new module.
