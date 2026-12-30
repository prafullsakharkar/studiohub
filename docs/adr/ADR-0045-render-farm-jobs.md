# ADR-0045: StudioHub keeps a copy of the render farm's jobs, read from Muster and never trusted for access

Status: **accepted** (2026-12-28, the owner: "lets first focus on local muster server"; CR-111 approved with A for
Q-111-1 to Q-111-5) · App: `backend/apps/rendering` · Reference: [`docs/apps/rendering.md`](../apps/rendering.md)

## Context

The studio renders on a local Muster 9 farm; artists submit from Maya with Muster's own submitter. StudioHub knew
nothing about those jobs. Muster's Dispatcher has a web server with a JSON API (HTTPS on 9891) whose sign-in sends the
password in the address and whose token travels in the query string. The farm knows usernames, scene paths and output
folders; it knows nothing of StudioHub's projects, tasks or permissions.

## Decisions

1. **A copy, not a window.** A Celery beat task reads the farm's whole queue every minute (Q-111-3) and writes one
   `RenderJob` per farm job. The browser never talks to the farm, and pages read StudioHub's copy, so a farm that does
   not answer leaves the last state on screen with the time it was read. A job gone from the farm keeps its row
   (`removed_at`).
2. **The farm says what happened; StudioHub decides what it belongs to and who sees it.** Project, task and owner are
   links made by code: the scene file under a project's work folder (CR-82) or the output under its render folder
   (CR-84), read back through Publishing's pattern language, codes matched with case ignored; the owner by the
   directory username (Q-111-2). Nothing is guessed: codes that fit no task or several leave the task empty. No farm
   field (project, department, notes) grants or narrows access.
3. **Access follows the task.** A job is seen by its owner and the task's assignee; with `render.view`, by whoever may
   open its task, never through a vendor or client membership; with `render.farm.manage`, by the farm's managers, who
   also see what is linked to no project. Nobody sees the jobs of a deleted project.
4. **The farm's password is a secret of its own.** Encrypted at rest under `RENDER_FARM_ENCRYPTION_KEY` (fail closed,
   Q-111-4), write-only through the API, left out of the change log; HTTPS only; the sync turns on only after a
   connection test passed, and a change to the connection clears the test. The address and token never reach a log.
5. **Phase R1 only reads.** Submitting, pausing or retrying a job (R3) and making a finished render a version (R2) are
   later decisions; so is cloud rendering.

## Consequences

- A job is linked only once a project's work or render folder is set, so the farm is useful in proportion to how
  well those patterns describe the studio's folders.
- The sync's rules are written against `FarmJob`, not Muster's field names: the Muster client is the only code that
  knows them, and a second farm needs only a second client.
- The status mapping and the client are written from responses captured from the studio's own Dispatcher
  (`docs/sync/samples/rendering/`), not from Muster's documentation, which lists no job status values.

## Amendment 2026-12-30: what the studio's Dispatcher showed

Read from the studio's Dispatcher (read only; [`docs/sync/samples/rendering/`](../sync/samples/rendering/)) and decided
by the owner (CR-111, "Amended 2026-12-30"):

- **Decision 1:** not the whole queue. Only the render jobs of the farm projects named in the settings (`projects`,
  the owner: "we just want the GRO project jobs not others", "only render jobs") are kept; nothing else is stored.
  Each minute the sync reads the queue's job fields only (about 5 MB); a job's scene file, frames and output are read
  once, when StudioHub does not have it yet, from that job to the end of the queue, which lists the oldest first.
- **Decision 2:** the farm's own codes come first. Muster's Shot field (`gro/100/0230/Lighting`) or the job's name
  names the project, sequence, shot and step; the task is that shot's one live task whose department or task type
  is the step. The folder rules follow. The owner is the artist in the job's name (the farm logins are shared),
  matched to the directory login of that username. As before, nothing is guessed and no farm field grants access.
- **Decision 4:** plain HTTP is accepted to a private IP address only (the studio's Dispatcher serves no HTTPS); a
  name or a public address still needs HTTPS.
- Muster's status numbers are read from the studio's queue and its chunks, not from documentation; a number not in
  the table is `other`, with the number kept.
