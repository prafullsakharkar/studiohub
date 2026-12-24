# CR-105: a person's employee code: verification

Branch `feature/person-form-dropdowns` (from `develop` 62a54f81), after the person form's lists (962d5ab9,
`person-form-dropdowns-verification.md`). Asked for on 2026-12-24 ("In person add employee code"); CR-105 approved the
same day with A for Q-105-1 to Q-105-3: the code as HR gives it, optional, seen by whoever can open the person.

## Backend

- `Person.employee_code` (`models/person.py`): `CharField(30)`, blank, indexed; partial unique constraint
  `masterdata_person_uq_employee_code_ci` on `Lower(employee_code)` among live people when not blank. Migration
  `masterdata.0003_person_employee_code` (one blank column and the constraint; every existing person starts with none).
- `validators/directory.py`: `clean_employee_code`: trimmed, blank or 1 to 30 of ASCII letters, digits, `-`, `_`, `/`,
  `.`; "Use letters, digits, -, _, / and . only, with no spaces." otherwise.
- `PersonService`: `employee_code` writable and in `unique_ci`, so create, update and restore refuse a code in use with
  case ignored (400 on the field, the message every `unique_ci` field has).
- `PersonSerializer`: the field; `PersonViewSet`: in `search_fields` (not gated: a plain reader's search covers it) and
  `ordering_fields`; `PersonFilter`: `?employee_code=`, exact with case ignored.
- `apps/core/tests/test_bootstrap.py`: masterdata may hold 3 migrations.
- Docs: `docs/masterdata/CONTRACTS.md` DOM-MD-PER-12 and the API line; the CR entry; `CLAUDE.md`.

## Frontend

- `api/masterdata/directory.ts`: `Person` gets `employee_code` by hand (the committed OpenAPI snapshot is far behind the
  backend, 1,879 lines differ, so it was not regenerated), `PersonInput` takes it, `PERSON_ORDERING` has it;
  `directoryRowKeys.ts` pins every person field (`PERSON_KEYS`).
- `directory/entities/people.tsx`: an Employee code input under Name (hint "As HR gives it, for example MA0123.
  Letters, digits, - _ / . only."); a sortable Employee code column; the search box says "Search name, employee code
  or email…"; the CSV export has the column.
- `people/pages/PersonWorkspacePage.tsx`: Employee code first on the Overview.

## Evidence

- `docs/sync/tools/test_capture_person_employee_code_cr105.py` writes `samples/masterdata/_person_employee_code_cr105_flow.json`
  on the pytest test database: create with a code (and Senior, Available, Asia/Kolkata from the form's lists), a code
  in use in another case (400), one with a space (400), a change, a cleared seniority, search, filter, ordering, a
  plain reader's read (the code is there, the sensitive fields are not) and their PATCH (403).
- Observed, unchanged: a PATCH answer of a person with no department, team or office leaves out `department_name`,
  `team_name` and `office_name` (the create answer has them as `""`). The contract test records it.

## Tests

- Backend `apps/masterdata/tests/api/test_cr105_employee_code.py`, 23 tests: kept trimmed; optional for any number of
  people; six codes taken and five refused (space, `#`, `Ä`, 31 characters, a tab); in use in another case refused on
  create and update, keeping one's own allowed; a deleted person's code free and their restore refused once taken;
  the database constraint (any case; blanks and deleted rows not counted); the API: a plain reader sees it, a
  directory manager sets and changes it, 400 on the field, 403 without `masterdata.directory.manage`, search, filter
  (exact) and ordering both ways.
- Frontend: `api/masterdata/__tests__/personContracts.test.ts` (the captured rows have exactly `PERSON_KEYS`, the
  reader's all but the sensitive ones, and the rules above); `directoryPages.test.tsx`: the form sends the code, a
  code in use shows the API's message on the form and nothing else happens, the list shows the column, sorts by it
  and shows the new search text.
- Mutation-checked, 8 changes, each caught: backend: no service uniqueness (4 failures), no character rule (4), not
  searchable (1), filter `icontains` (1); frontend: no form field (2), no list column (1), sorted by name (1), a key
  missing from `PERSON_KEYS` (a compile error).
