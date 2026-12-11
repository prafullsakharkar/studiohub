# C7: the StudioHub panel for Nuke, Maya and Houdini: verification

Branch `feature/dcc-panel` (from `develop` 9957be4f, with `fix/cr85-default-calendar` merged in). The last step of the artist
workflow roadmap. The owner chose, on 2026-12-10, the recommended answers:
- the code is `dcc/` in this repository, one Python package with no outside libraries, using the application's own PySide;
- it supports Nuke, Maya and Houdini, through one shared panel and a small menu hook for each;
- the artist signs in by pasting a personal access token;
- it does My Work, the work folder, Start and Submit with the newest render; file upload and time logs come later.

The owner then set **Python 3.10 and newer**: older application releases with 3.7 to 3.9 are not supported.

**No backend change.** Captured before anything was built (`docs/sync/tools/test_capture_dcc_token.py` →
`docs/sync/samples/identity/_dcc_token_flow.json`):
- An artist creates a token on their own, with no permission code, scoped to `task.view`, `task.update` and `version.create`.
- A token without a scope, or with a code the artist does not hold (`task.approve`), is refused (400).
- With the token, these all answer:
  - who the artist is (`identity/users/me/`);
  - their tasks;
  - a task with `work_path`;
  - Start (`PATCH` to In Progress);
  - the renders;
  - submitting the newest by path (202, `DCC_SH0010_V001`).
- These are refused:
  - the browser's `auth/me` (401: it takes a session only);
  - the inbox (403 `credential_scope_not_applicable`: it checks no code, so no scoped token reaches it);
  - versions and time logs (403: out of scope).

## What changed

**`dcc/` (new):**
- `studiohub_panel/api.py`: an urllib client. It sends `Authorization: Token`, JSON and `User-Agent: StudioHub-DCC-Panel/<version>`.
  - Only http and https addresses are allowed, so not `file:`.
  - Every failure is an `ApiError` with the status, the server's code and a sentence. A 401 says to make a new token; an unreachable server or an answer that isn't JSON names the address.
- `studiohub_panel/work.py`: the calls (the table in `dcc/README.md`).
  - My Work's four sections, by status and due date, 50 each, with the rest counted.
  - This computer's work folder, opened in the file browser without a shell.
  - Start, the renders, and submit (a sequence sends its frames, notes only when written).
- `studiohub_panel/config.py`: `~/.studiohub/panel.json`. The folder is the user's only, and the file is written to a private temporary file, then moved into place. `STUDIOHUB_URL` gives the address, `STUDIOHUB_PANEL_CONFIG` moves the file, and sign-out keeps the address.
- `studiohub_panel/panel.py`, the Qt window:
  - sign-in with a hidden token field;
  - My Work as a tree; section headings can't be picked; "N more" says where the rest is;
  - the work folder line, with Open and Copy;
  - Start for Not Started only; Submit for review for Not Started, In Progress or Retake;
  - the submit dialog: the newest render chosen, notes, and the server's reason when refused.
- `studiohub_panel/hosts.py`: one window, above Houdini's (`hou.qt.mainWindow()`), Maya's (`MayaWindow`) or Nuke's main window. `qt.py`: PySide6, else PySide2.
- Hooks: `nuke/menu.py`, `maya/studiohub.mod` + `maya/scripts/userSetup.py`, `houdini/MainMenuCommon.xml` + `houdini/studiohub.json`.
- `README.md` covers installing, signing in, the routes and developing. `pyproject.toml` holds the pytest and ruff settings (target py310).

**Frontend:** `modules/identity/account/TokensPage.tsx`: **Token for the DCC panel** in the new token dialog (tokens only, not API keys).
- It names the token "DCC panel" and picks exactly `DCC_PANEL_SCOPES` of the codes the user holds.
- It names any code the user lacks; a code they don't hold is never sent, because the API would refuse the whole token.

**Fix carried in:** `fix/cr85-default-calendar` (3cefddf2). CI on develop 9957be4f failed one CR-85 test:
- `scheduling.0001` seeds a default calendar in every new test database, and the test added a second one.
- The CR-85 tests now start from the seeded calendar, and the calendar test replaces it.

## Tests

- `dcc/tests`, 41 tests, against the captured answers served from a real HTTP server on 127.0.0.1:
  - the client: headers, addresses, 401, scope refusal, field errors, not JSON, unreachable;
  - the calls: sections, query, more, work folder per OS, Start, submitting a movie and a sequence, a refusal;
  - labels;
  - the config: file mode 600, folder 700, no temporary file left, `STUDIOHUB_URL`, sign-out, a broken file;
  - the Qt panel, offscreen:
    - sign-in: saved as checked, a refused token, a bad address, sign-out;
    - the tree, buttons per status, the folder and copy, a detail read once;
    - Start, a refused start, the submit dialog: the newest chosen, notes, no render folder or no render, truncated, refused;
    - one window; finding Maya's main window.
- Ran on Python 3.10, 3.11, 3.13 and 3.14 with PySide6 6.12.1, and on 3.10 with PySide2.
- Mutation-checked: 30 changes, every one caught. Four survived the first pass and were dealt with:
  - a blank search: `parse_qs` drops blank values, so the test now keeps them;
  - a detail read again: picking the same row emits no change, so the test now clears the selection first;
  - the second window: `hosts` had no test, so it got its own;
  - the file mode: `mkstemp` already makes the file 600, so the redundant `chmod` was removed.
- `docs/sync/tools/test_live_dcc_panel.py` runs the panel's client against a real backend over HTTP (`live_server`, pytest test database):
  - who am I, My Work, the work folder, Start, the renders (a sequence with 4 frames and a movie);
  - submit with notes: version Pending Review, task Pending Review, one review copy job recorded;
  - a narrower token is refused with the token sentence; a bad token gets 401.
- Frontend: `accountPages.test.tsx`, 3 new tests: the preset and what is sent; a missing code; not for API keys.
  - Mutation-checked: 5 changes, every one caught after a survivor (a code not held, now checked in the request).
- Gates:
  - frontend: `pnpm typecheck`, `pnpm test` (2527), `biome check src` (0 errors), `pnpm build`, the unreachable check;
  - backend: `ruff check .`; the CR-85 module with `test_bootstrap.py` and RP-13 (99 passed);
  - `dcc/`: `ruff check` and `ruff format --check` clean.

## In CI (follow-up, `feature/dcc-ci`)

The CI workflow's `dcc` job runs the panel's tests on every push and pull request, offscreen: Python 3.10 and 3.14
with PySide6 6.12.1, and Python 3.10 with PySide2 5.15.2.1 (Maya 2022 to 2024), with pytest 9.2.0; ruff 0.17.7 runs
`check` and `format --check` once. The Qt tests skip when the binding cannot be imported, so the job loads QtWidgets
first and a missing library fails it instead. Locally, the same commands: 41 passed in each of the three, none
skipped. The pinned ruff found one line over 160 characters in `tests/test_panel.py`, which the gate above had missed;
it is split.

## Not checked here (no application on this machine)

Loading inside the applications needs a workstation. For each of Nuke, Maya and Houdini, with the variables in
`dcc/README.md` set:

1. The StudioHub menu appears with My Work, and the window opens above the main window.
2. Sign in with a token made with **Token for the DCC panel**; My Work lists your tasks.
3. Pick a task: the work folder is shown, Open opens it, Copy copies it.
4. Start a Not Started task; it moves to Working on (and on StudioHub).
5. Submit for review: the newest render is chosen; after submitting, the task is under Waiting for review and the version's review copy appears in StudioHub.
6. Sign out, reopen the menu: the address is kept, the token is asked for.

Points to watch there:
- Maya: whether the module's relative paths (`+ StudioHub 1.0 .`, `PYTHONPATH +:= ..`) resolve, and whether another `userSetup.py` on the path also runs.
- Houdini: whether the package's `STUDIOHUB_DCC` and the menu file are picked up.
- Nuke: whether `nuke.pluginPath()` finds the folder next to the package.
