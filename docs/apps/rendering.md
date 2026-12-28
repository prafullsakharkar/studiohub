# Rendering

StudioHub's copy of the render farm's jobs ([CR-111](../sync/backend-change-requests.md), [ADR-0045](../adr/ADR-0045-render-farm-jobs.md)).
Phase R1 reads the studio's Muster 9 farm; nothing is sent to it.

## What is built and what waits

| Part | State |
|---|---|
| `RenderJob`, `MusterConfiguration`, migration `rendering.0001` | built |
| Linking a job to its project and task by its paths (`services/linking.py`) | built |
| Writing one read of the queue (`RenderJobService.apply`) | built |
| `GET rendering/jobs/`, `GET rendering/jobs/{id}/`, `GET`/`PATCH rendering/settings/` | built |
| `render.view`, `render.farm.manage` (seeded by `init_platform`) | built |
| The Muster client, its status mapping, the connection test, the beat task | waits for responses captured from the studio's Dispatcher |
| Farm page, Renders block on task and shot pages, My Work chip, Settings → Render farm | not started |

## How a job is linked (Q-111-1)

Rules in this order; the first that names one task wins, else the first that names a project:

1. `work_folder`: the job's scene file lies under the project's work root (a storage root's Linux, Windows or Mac
   path) and fits its work-folder pattern, such as `{project}/{sequence}/{shot}/{department}`.
2. `render_folder`: the output folder lies under the project's review folder and fits its render-folder pattern.

The codes read from the folders are looked up among the project's live tasks, case ignored: `{task}` by the task's
code, `{shot}`, `{asset}`, `{sequence}`, `{episode}`, `{asset_type}` by the entity's code, `{department}` by the task's
department. One task: linked. None or several: the project only. Windows and Mac paths are compared with case ignored
and either slash. A job is linked again at every read while it has no task; once it has one it keeps it.

**The patterns must be set.** On 2026-12-28 no project on production had a work folder, a render folder or a storage
root, so nothing would link until they are set from a real job's paths.

The owner (Q-111-2) is the active account whose directory username is the farm's username, case ignored, or failing
that whose e-mail it is.

## Who sees what (Q-111-5)

| Caller | Jobs |
|---|---|
| Everyone signed in | their own (`owner`) and those of tasks assigned to them |
| `render.view` (org-admin, production-admin, vfx-supervisor, lead-artist) | also every job of a task they can open, and the jobs tied to a project but no task in the projects they reach as a whole; never through a vendor or client membership |
| `render.farm.manage` (platform-admin), superusers | every job, those tied to no project too |

Nobody sees the jobs of a deleted project.

## API

`GET /api/v1/rendering/jobs/` (paginated), filters: `project`, `task`, `shot`, `asset` (ids), `status` (repeatable:
`queued`, `running`, `paused`, `completed`, `failed`, `other`), `owner=me`, `linked=true|false`,
`removed=true|false`, `search`, `ordering` (`submitted_at`, `started_at`, `finished_at`, `status`, `progress`,
`name`; newest submitted first by default). A row: `id`, `farm`, `external_id`, `name`, `owner_name`, `owner_id`,
`owner_display_name`, `template`, `status`, `farm_status`, `progress`, `first_frame`, `last_frame`, `scene_file`,
`output_folder`, `farm_project`, `farm_department`, `project_id`, `project_code`, `task_id`, `task_code`, `shot_id`,
`shot_code`, `asset_id`, `asset_code`, `link_rule`, `submitted_at`, `started_at`, `finished_at`, `last_seen_at`,
`removed_at`. `GET /api/v1/rendering/jobs/{id}/`: one row, 404 when the caller does not see it.

`GET`/`PATCH /api/v1/rendering/settings/` (`render.farm.manage`): `enabled`, `base_url` (HTTPS, scheme, host and port
only), `ca_certificate` (PEM), `username`, `password` (write-only: a value sets it, `""` clears it, absent keeps it),
`timeout_seconds` (1 to 60); read only `has_password`, `encryption_key_set`, `last_tested_at`, `last_synced_at`,
`last_sync_error`, `updated_at`. Turning `enabled` on needs a test that passed; a change to the address, certificate,
username or password clears it. Changes are in the change log, without the password or the certificate.

## Settings

`RENDER_FARM_ENCRYPTION_KEY`: Fernet key(s), comma-separated for rotation. Without it the password cannot be saved
(503 `render_farm_secret_unavailable`) and StudioHub never reaches the farm.
