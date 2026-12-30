# Rendering

StudioHub's copy of the render farm's jobs ([CR-111](../sync/backend-change-requests.md), [ADR-0045](../adr/ADR-0045-render-farm-jobs.md)).
Phase R1 reads the studio's Muster 9 farm; nothing is sent to it.

## What is built and what waits

| Part | State |
|---|---|
| `RenderJob`, `MusterConfiguration`, migrations `rendering.0001`, `0002` | built |
| Linking a job to its project and task by the farm's codes, then its paths (`services/linking.py`) | built |
| Writing one read of the queue (`RenderJobService.apply`) | built |
| The Muster client (`services/muster_client.py`) and mapping (`services/muster_mapping.py`) | built, checked against the studio's Dispatcher |
| The sync (`services/sync.py`), beat task `rendering.sync_muster` every minute | built |
| `GET rendering/jobs/`, `GET rendering/jobs/{id}/`, `GET`/`PATCH rendering/settings/`, `POST rendering/settings/test/` | built |
| `render.view`, `render.farm.manage` (seeded by `init_platform`) | built |
| A job's chunks | not built: the Dispatcher's `chunks/list` ignored `jobId` |
| Settings → Render farm (`/settings/system/render-farm`, `render.farm.manage`) | built (frontend `modules/rendering`) |
| The task page's **Renders** tab (`modules/rendering/components/TaskRenders.tsx`, `GET rendering/jobs/?task=`) | built |
| The Farm page (`/farm`, `render.view`; `modules/rendering/farm.tsx`) | built |
| The shot page's Renders tab (`ShotRenders`, `?shot=`) | built |
| My Work's render chip (`components/MyRenders.tsx`) | built |

## The studio's Dispatcher

Muster 9 at `http://192.168.1.33:9890` (HTTP only), captured read only on 2026-12-30 in
[`docs/sync/samples/rendering/`](../sync/samples/rendering/) (artists renamed, no token). What it does, which the code
relies on:

- `GET /api/login?username=&password=` gives `authToken`, sent as `authToken` on every other call; every answer is
  `{"ResponseData": ..., "ResponseStatus": {"Code": 200}}`. A wrong password is `sign_in_refused`.
- `GET /api/queue/list` lists every job and folder, oldest `jobId` first: 7,472 entries, 63 MB with every field.
  `$select` works, `$skip` works together with `$top`; `$filter` and `$orderby` are ignored. There is no
  `queue/get`. `chunks/list` ignored `jobId`.
- Jobs are submitted under shared logins (`admin`, `lite`); the artist is in the job's name. The Shot field reads
  `project/sequence/shot/step`; the Department field holds the artists' notes ("updated", "mail sent"), not a
  department.

## The sync

Every minute while `enabled` (beat `rendering.sync_muster`; a lock in the cache stops a slow run overlapping the next):

1. sign in, read the templates and the queue's job fields (`JOB_FIELDS`, about 5 MB, under a second at the studio);
2. keep the **render jobs** (`packetType` 1: frames; the command template's copy and movie jobs are 8) of the
   **followed projects** (`projects`; a job with an empty project follows by its name, `gro_...`);
3. for those StudioHub does not have yet, read `attributes` (scene file `job_file`, `start_frame`/`end_frame`, the
   output: `MAYADESTINATION` when ticked, else the folder of the first image in `frames_mask`) from the first of
   them to the end of the queue; a job the answer leaves out waits for the next sync;
4. write them (`RenderJobService.apply`); a job StudioHub has keeps its details, a job no longer listed is marked
   removed.

A failure writes no job and leaves `last_sync_error`, a fixed sentence (`muster_client.REASONS`); a queue with no
entries while StudioHub holds jobs is a bad answer, not every job removed. A run is a Background Jobs row only when it fails (CR-112).

**Status** (Muster's numbers, read from the queue and its chunks): 1 idle → `queued`; 2 in progress, 4 in progress
with warnings → `running`; 8 in progress with errors → `failed`; 1024 completed, 2048 completed with warnings →
`completed`; 4096 completed with errors → `failed`. A paused job that waits or runs is `paused`. Another number is
`other`, its number in `farm_status`, which always holds the farm's words ("completed, warnings"). Muster gives an
ending time to unfinished jobs too, so `finished_at` is set only for the last three.

## How a job is linked (Q-111-1)

Rules in this order; the first that names one task wins, else the first that names a project:

1. `farm_shot`: the farm's project, sequence, shot and step (`farm_project`, `farm_sequence`, `farm_shot`,
   `farm_department`, from Muster's Shot field or the job's name). The project is the live one with that code; the
   shot its one live shot whose code is the shot or `<PROJECT>_<sequence>_<shot>`, or whose name is the shot, in the
   sequence whose code is the sequence or `<PROJECT>_<sequence>`, or whose name it is; the task that shot's one live
   task whose department, task type code or task type name is the step. GRO's are `GRO_100`, `GRO_100_0230`,
   `GRO_100_0230_LGT` (Lighting department), `_SCT` (Scout task type), `_PVZ` (Previz task type).
2. `work_folder`: the job's scene file lies under the project's work root (a storage root's Linux, Windows or Mac
   path) and fits its work-folder pattern, such as `{project}/{sequence}/{shot}/{department}`.
3. `render_folder`: the output folder lies under the project's review folder and fits its render-folder pattern.

The codes read from the folders are looked up among the project's live tasks, case ignored: `{task}` by the task's
code, `{shot}`, `{asset}`, `{sequence}`, `{episode}`, `{asset_type}` by the entity's code, `{department}` by the task's
department. One task: linked. None or several: the project only. Windows and Mac paths are compared with case ignored
and either slash. A job is linked again at every read while it has no task; once it has one it keeps it.

Rules 2 and 3 need a project's folder patterns, which no project on production had on 2026-12-28; rule 1 needs none.

The owner (Q-111-2, amended) is read from the job's name, its last `first.last` part (`haidar.ali`), else the farm's
login; the active account whose directory username it is, case ignored, or failing that whose e-mail it is.

## Who sees what (Q-111-5)

| Caller | Jobs |
|---|---|
| Everyone signed in | their own (`owner`) and those of tasks assigned to them |
| `render.view` (org-admin, production-admin, vfx-supervisor, lead-artist) | also every job of a task they can open, and the jobs tied to a project but no task in the projects they reach as a whole; never through a vendor or client membership |
| `render.farm.manage` (platform-admin), superusers | every job, those tied to no project too |

Nobody sees the jobs of a deleted project.

## API

`GET /api/v1/rendering/jobs/`, in pages (CR-113: `{count, next, previous, results}`, `page`, `page_size`, 25 by
default, at most 500), filters: `project`, `task`, `shot`, `asset` (ids), `status` (repeatable:
`queued`, `running`, `paused`, `completed`, `failed`, `other`), `owner=me`, `linked=true|false`,
`removed=true|false`, `search`, `ordering` (`submitted_at`, `started_at`, `finished_at`, `status`, `progress`,
`name`; newest submitted first by default). A row: `id`, `farm`, `external_id`, `name`, `owner_name`, `owner_id`,
`owner_display_name`, `template`, `status`, `farm_status`, `progress`, `first_frame`, `last_frame`, `scene_file`,
`output_folder`, `farm_project`, `farm_department`, `project_id`, `project_code`, `task_id`, `task_code`, `shot_id`,
`shot_code`, `asset_id`, `asset_code`, `link_rule`, `submitted_at`, `started_at`, `finished_at`, `last_seen_at`,
`removed_at`. `GET /api/v1/rendering/jobs/{id}/`: one row, 404 when the caller does not see it.

`GET`/`PATCH /api/v1/rendering/settings/` (`render.farm.manage`): `enabled`, `base_url` (scheme, host and port only;
HTTPS, or plain HTTP to a private, loopback or link-local IP address), `ca_certificate` (PEM), `username`, `password`
(write-only: a value sets it, `""` clears it, absent keeps it), `timeout_seconds` (1 to 60), `projects` (the farm's
project codes to follow, upper-cased, letters, digits, `_`, `-`, at most 50); read only `has_password`,
`encryption_key_set`, `last_tested_at`, `last_synced_at`, `last_sync_error`, `updated_at`. Turning `enabled` on needs
a test that passed and at least one project; a change to the address, certificate, username or password clears the
test. Changes are in the change log, without the password or the certificate.

`POST /api/v1/rendering/settings/test/` (`render.farm.manage`): signs in with the saved settings and reads one queue
entry; always 200: `{"ok": true, "detail", "tested_at"}`, or `{"ok": false, "reason", "detail"}` with `reason` one of
`unreachable`, `timeout`, `certificate`, `sign_in_refused`, `bad_answer`, `secret_unavailable` (or no `reason` when
the settings are not saved yet). A pass allows turning the sync on.

A job row also carries `farm_sequence` and `farm_shot`.

## Screens

**Settings → Render farm** (`/settings/system/render-farm`, a tab of the system settings and a SETTINGS link in the
sidebar, for holders of `render.farm.manage`): the Dispatcher's web server address, its certificate for HTTPS, the
Muster username and password (write-only: the page says whether one is saved, typing replaces it, "Remove the saved
password" clears it), the timeout and the farm project codes to follow (comma-separated; the backend upper-cases them).
Beside it: the sync's state (on or off, the last passing test, the last sync and why it failed), Test connection, and
Turn the farm sync on/off. The order to set it up: save, test, turn on. To change the connection while it is on, turn it
off first; the save is otherwise refused with that sentence.

**The task page's Renders tab** (after Versions, for everyone: the backend shows a task's jobs to its assignee, the
job's artist and holders of `render.view`): the task's jobs newest first, with their state (Queued, Rendering, Paused,
Done, Failed; the farm's own words as the tooltip), progress, frames, the artist, when submitted and finished, the scene
file and the farm's job id. A job the farm no longer lists is **Gone from the farm**, never still rendering. The tab
asks again every minute while a job on screen can still change, and pages like the other lists (CR-113).

**The shot page's Renders tab** (after Versions): the render jobs of every task of the shot, `GET rendering/jobs/?shot=`,
which goes through the job's task (a job no task matches is on the Farm page only), with a Task column linking to the
task's own Renders tab; otherwise the task tab's table, paging and refresh (`components/RenderJobs.tsx` holds both).
Each person sees what the backend gives them: a lead every task's renders, an artist their own task's.

**My Work's render chip**: on each task, in the Card, Table (a Render column) and Board views, the newest of the
caller's own renders of it that the farm still lists, linking to the task's Renders tab: Render queued, Rendering 62%,
Render paused, Render failed, or Rendered for a day after it finished (the farm keeps done jobs for weeks). One request
for the page, `GET rendering/jobs/?project=<toolbar>&owner=me&removed=false&ordering=-submitted_at&page_size=500`, asked
again every minute while one of them can still change. A render no task matches has no task to show it on.

**The Farm page** (`/farm`, Render farm in the sidebar after Needs attention, for holders of `render.view`: leads,
supervisors, production and administrators): every render job of the project chosen in the toolbar, and of that
project only (no project chosen: "Choose a project in the toolbar.", nothing asked). A strip counts the jobs the farm
still lists by state (Rendering, Queued, Paused, Failed, Done), asked again every minute while something renders or
waits. The list: the job, its task (linking to the task's Renders tab; a job whose shot and step match no StudioHub
task shows the farm's sequence and shot and "not linked"), state, progress, frames, artist, submitted, finished;
search (job, artist, task or shot), filters by state, still on the farm or gone, linked to a task or not, and Mine;
sorting; CSV export; pages; asked again every minute while a job on screen can change. Read only: no New, edit or
delete (`render.create` is an `unbacked` rule, so not even a superuser is offered New). A state filter alone still
lists a job the farm dropped in its last state; the strip and "Still on the farm" leave it out.

## Settings

`RENDER_FARM_ENCRYPTION_KEY`: Fernet key(s), comma-separated for rotation. Without it the password cannot be saved
(503 `render_farm_secret_unavailable`) and StudioHub never reaches the farm.
