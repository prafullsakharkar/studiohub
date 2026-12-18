# CR-104: one route that adds up hours, retakes, completed tasks and versions: verification

Branch `feature/assistant-analytics`, from `develop`. Approved by the owner on 2026-12-17 with **A for Q-104-1 to Q-104-3**. Decision D-74, contract C-130.

No migration, setting or permission code, and no change to an existing route. One new read-only route: `GET /api/v1/analytics/query/`. The assistant uses it from phase 3 (`docs/assistant/phase-3-verification.md`).

## The change

- **`selectors/analytics_query.py`** adds up one measure over the rows the caller may open (`scope_by_project_membership`), without the projects they reach as a vendor or client.
- **`api/serializers/analytics.py`** refuses whatever a list route would ignore.
- **`AnalyticsQueryView`** asks for the permission of the measure's list, and narrows hours to the caller's own without `timelog.view_all`.

## Checked

- **The gate, 50 questions or more with answers worked out by hand: met.** 65 questions about an invented studio, their answers written down from its tables before the route was run. All totals matched the first time. One label did not, see below. They cover each measure and grouping, and a supervisor, an artist, a lead narrowed to a department, a vendor, a person who is staff on one project and a vendor on another, a member of nothing and a superuser; the last second of a Sunday and the first of a Monday, a negative correction, a restore, a task finished twice, a deleted task, a version without a task, a tie and empty results.
- **The rules:** 39 further tests, among them the server's time zone, the 100 groups, the 53 weeks, each permission, and the refusals.
- **Mutations, 11, each caught:** no narrowing; a vendor's project kept; own hours not narrowed; `view_all` or the measure's permission not asked; a restore counted; a task counted twice; the last day left out; submitted hours counted as logged; spellings of a department kept apart; a version's shot ignored.
- **Neighbours:** 956 tests with the velocity, attention, time log, scoping, security and permission files, all passed. `ruff`, `manage.py check` and `makemigrations --check` are clean, and the type checker has no error in the new files. The whole backend suite was not run here; CI does.
- **Speed,** on this machine with 20,000 tasks, 200,000 time logs, 200,000 status changes and 60,000 versions: 72 combinations of person, measure and grouping; half within 0.17 s, the slowest 0.75 s. No index is missing.

## Found by the tests

1. **An empty filter was skipped:** `department=` gave the figure for every department. It is a 400 now, as is every empty parameter.
2. **Two spellings of a department with equal figures** showed the one without the capital.

## Known limits

- **A retake or a finished task counts for who has the task now.** The history does not record who had it.
- **Weeks of completed tasks can add up to more than the total:** a task finished again in another week is in both.
- **A department is the name written on the task,** in any case; "Comp" and "Compositing" are two.
- **Hours of a deleted project stay,** as on the Time logs list (D-49), and so do those of a deleted task.
