# StudioHub panel for Nuke, Maya and Houdini

A small window inside the application. It shows the artist's **My Work** (Fix first, Working on, Up next, Waiting for
review), opens or copies a task's **work folder**, **starts** a Not Started task, and **submits for review** a render
from the task's folder on studio storage, with the newest render chosen. It talks to StudioHub with the artist's personal access token;
nothing else is needed on the server.

Requirements: Python 3.10 or newer inside the application, and its PySide6 or PySide2 (each application ships one).
The panel uses only the standard library. Older releases that ship Python 3.7 to 3.9 are not supported.

## Installing (pipeline)

Copy or check out this `dcc/` folder somewhere every workstation can read, for example `/studio/tools/studiohub/dcc`
(`S:\tools\studiohub\dcc` on Windows). Then, per application:

| Application | What to set | Menu |
|---|---|---|
| Nuke | `NUKE_PATH` += `<dcc>/nuke` | Nuke menu, StudioHub, My Work |
| Maya | `MAYA_MODULE_PATH` += `<dcc>/maya` (the module adds `<dcc>` to `PYTHONPATH`) | StudioHub, My Work |
| Houdini | copy `houdini/studiohub.json` into a `HOUDINI_PACKAGE_DIR` folder and set its `STUDIOHUB_DCC` to `<dcc>` | StudioHub, My Work |

Optionally set `STUDIOHUB_URL` (for example `https://studiohub.example`) in the launcher, so artists only paste a token.

The hooks are small (`nuke/menu.py`, `maya/scripts/userSetup.py`, `houdini/MainMenuCommon.xml`) and all open
`studiohub_panel.hosts.show()`. A studio that already has a `userSetup.py` or `MainMenuCommon.xml` can call that one
line from its own.

## Signing in (artist)

1. In StudioHub, open your **Account** page, **Tokens**, **New token**, and press **Token for the DCC panel**. It names
   the token and picks what the panel uses: `task.view`, `task.update` and `version.create`. Set an expiry if you like,
   create it, and copy the token (it is shown once).
2. In the application, open **StudioHub, My Work**, type StudioHub's address if it is empty, paste the token and press
   **Sign in**.

The address and token are kept in `~/.studiohub/panel.json`, readable only by you (`STUDIOHUB_PANEL_CONFIG` moves it).
**Sign out** forgets the token. Revoking the token on the Account page signs the panel out everywhere; it then asks for
a new one.

## What the panel calls

| Action | Route | Codes |
|---|---|---|
| Who am I | `GET /api/v1/identity/users/me/` (the browser's `auth/me` takes a session only) | none |
| My Work | `GET /api/v1/tasks/?assignee_id=<me>&status=<…>&ordering=due_date&page_size=50` per section | `task.view` |
| Work folder | `GET /api/v1/tasks/{id}/` (`work_path`, CR-82) | `task.view` |
| Start | `PATCH /api/v1/tasks/{id}/` `{"status": "In Progress"}` (own task only, CR-81) | `task.update` |
| Renders | `GET /api/v1/tasks/{id}/renders/` (CR-84) | `task.update`, `version.create` |
| Submit | `POST /api/v1/tasks/{id}/submit/` `{"path", "first_frame", "last_frame", "notes"}` (CR-77), 202 | `task.update`, `version.create` |

The inbox is not in the panel: routes that check no permission code refuse every scoped token.

## Developing

```bash
cd dcc
uv run --no-project --with pytest python -m pytest                    # the client, the calls and the config
uv run --no-project --with pytest --with PySide6 python -m pytest     # also the Qt panel, offscreen
uv run --no-project --with ruff ruff check . && uv run --no-project --with ruff ruff format --check .
```

The tests serve the captured answers in `docs/sync/samples/identity/_dcc_token_flow.json`
(`docs/sync/tools/test_capture_dcc_token.py`) from a real HTTP server on 127.0.0.1. `docs/sync/tools/test_live_dcc_panel.py`
runs the panel's client against a real backend (pytest-django's `live_server`, on the pytest test database).
Run them from a folder without a broken `.venv` above it, or uv picks that interpreter.
CI runs the same on every push (the `dcc` job in `.github/workflows/ci.yml`): Python 3.10 and 3.14 with PySide6, 3.10 with PySide2.

Loading the panel inside Nuke, Maya and Houdini is checked by hand on a workstation (`docs/sync/dcc-panel-verification.md`).
