# Person form: seniority, availability and time zone from lists: verification

Branch `feature/person-form-dropdowns` (from `develop` 62a54f81). Asked for on 2026-12-24: "In person add employee
code also make seniority, Availability and timezone in dropdown in form". The lists are frontend only; the employee code
needs a backend field and is change request CR-105 (`backend-change-requests.md`), waiting for approval.

## The backend, as it is

- `Person.seniority` and `availability_status` are free text, at most 32 characters (`PersonService.clean_field`); any
  value is kept, so the lists need no backend change and older values stay valid.
- `Person.timezone` is checked by `clean_timezone` against Python's `zoneinfo.available_timezones()`, blank allowed.
- On the dev database all 2,176 person rows hold none of the three (read-only count, 2026-12-24), so no saved value
  had to be matched.

## What changed

- `src/shared/utils/timeZones.ts` (new): `TIME_ZONES`, UTC then the 418 zones of the tz database's `zone.tab` (2026c)
  in code-point order, by current names (Asia/Kolkata, Europe/Kyiv, Europe/Amsterdam). Every one was checked against
  `available_timezones()` in the django image and on the host: all accepted. Not read from
  `Intl.supportedValuesOf('timeZone')`: Node and Chrome give old names (Asia/Calcutta, Europe/Kiev) and no UTC, and
  Firefox gives other ones, so the same person would show differently by browser. The tz database's `Z` lines were
  tried first and dropped: they leave out merged zones such as Europe/Amsterdam and Asia/Kuwait.
- `directory/entities/people.tsx`: Seniority (Trainee, Junior, Mid-level, Senior, Lead, Principal), Timezone
  (`TIME_ZONES`, searchable, hint "Type to search, for example Kolkata.") and Availability (Available, Partially
  available, Busy, On leave, Unavailable) are selects; the value sent is the label shown. As every directory select
  does, "—" clears the field, and a saved value the list does not hold is offered as "<value> (current)" and sent only
  when another is chosen.

## Tests

- `directoryPages.test.tsx`: a new person starts with nothing chosen, offers exactly the lists and sends the choices;
  a person saved with `lead`, `Remote` and `Asia/Calcutta` shows them as "(current)" and a PATCH after changing the
  time zone carries only `timezone`; choosing "—" sends `seniority: ''`; the option values fit 32 characters;
  `TIME_ZONES` starts with UTC, holds 419 names once each in order, the current names and none of the old ones.
- Mutation-checked, 4 changes, each caught: seniority back to a text box (3 failures), a value taken out of the
  availability list (1), time zones read from `Intl` (2), the saved value not offered (3).
- Gates from `frontend/`: `pnpm typecheck` clean; `pnpm exec biome check src --diagnostic-level=error` clean; `pnpm test`
  236 files, 2,782 tests passed; `pnpm build` done; `unreachable.mjs` lists the same four files as on `develop`
  (`openapiBridge*`, `openapiTypeChecks.ts`, `permissionCatalog.ts`), none of them new. The assistant's user guide does not mention these
  fields, so it needs no change.
