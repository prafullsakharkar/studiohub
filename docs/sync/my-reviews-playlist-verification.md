# My Reviews: play or keep the ticked versions: verification

Branch `feature/my-reviews-playlist` (from develop `76060cae`). It builds one of the two things CR-93's report left out ("No playlist from ticked rows", `backend-cr-93-verification.md`). Approved by the owner on 2026-12-14. **Frontend only:** no backend file changed. The routes it uses already existed, and their answers are captured.

## What changed

**Ticks on My Reviews:**
- **Columns:** each row has a tick box (`Tick <version code>`), and the header has one that ticks every row shown, or unticks them all.
- **The bar above the table:**
  - **The count:** "N versions ticked", or a line saying what ticking is for.
  - **Play ticked** is a link, offered to everyone. It is off while nothing is ticked.
  - **Add to playlist** is offered with `playlist.create` or `playlist.update`, so to leads, supervisors and producers, and not to artists. It is off while nothing is ticked.
  - **Clear ticks** shows once something is ticked.
- **The ticks belong to one queue.** Another tab, department or toolbar project starts with none, and coming back doesn't bring the old ones back. A ticked row that leaves the queue, for example after Set reviewer, drops out.
- **Order:** both actions use the queue's order (oldest first), not the order the rows were ticked in.

**Play ticked:** opens Dailies on the same queue with `?only=<ids>`, the ids joined by commas.
- Dailies reads the queue afresh and keeps only those versions, so one decided since is left out.
- It says "The versions you ticked in My Reviews, oldest first."
- If none of them still waits there, it says so.
- `?only=` without a queue is ignored, and Dailies plays its own list.

**Add to playlist** is a dialog over the ticked versions, for the toolbar's project.
- **A new playlist:** name and code (both required, as on the playlist form). It is made with the versions in one call, `POST playlists/` with `entries` (`playlist.create`).
  - The server makes it whole or not at all.
  - A refusal is shown in the dialog. The server's "Entry 2: Unknown version." is shown as "<version code>: Unknown version.".
- **A playlist that exists:** one of the toolbar project's playlists, picked with `?project=`. Adding needs `playlist.update`.
  - The playlist is read first, and a version already in it is left out, because the server would list it twice.
  - The others go in one `add-entry` call each.
  - A version the server refuses doesn't stop the rest; the dialog lists it with the server's reason.
- **Who gets which:** with both permissions the dialog offers both choices, defaulting to a new playlist. With one of them it offers only that one.
- **After adding:**
  - **What it says:** "Added N versions to CODE · Name.", "Already in it: …" and "Not added: CODE: reason".
  - **Links:** **Play in Dailies** (`/dailies?playlist=`) and **Open playlist**.
  - **Closing** clears the ticks if anything was added.

**Files:**
- `review/AddToPlaylist.tsx` (new);
- `MyReviewsPage.tsx`;
- `reviewQueues.ts`: `dailiesLink(…, ticked)`, `tickedFromSearch` and `queueTitle(…, ticked)`;
- `DailiesPage.tsx`.

## Evidence

**Capture:** `docs/sync/tools/test_capture_my_reviews_playlist.py` writes `docs/sync/samples/production/_my_reviews_playlist_flow.json` from the pytest test database, rolled back.
- **The people:** project REV, Sam the VFX supervisor, Lia the Lighting lead and Ben a lighting artist.
- **The work:** Ben submits SH010, SH020 and SH030 for Sam.
- **A second project:** OTH has a version and a playlist of its own.

| Step | Answer |
|---|---|
| Sam's Assigned to me | 200, three rows, oldest first |
| `GET playlists/?project=<REV>` | 200, only REV_PL001 (OTH's isn't listed) |
| `POST playlists/` with two entries | 201, entries in the order sent |
| `POST playlists/` without a code | 201, `code: ""` (the dialog still asks for one, as the form does) |
| `POST playlists/` without a name | 400 `name` |
| `GET playlists/{REV_PL001}/` | 200, holds SH010 |
| `add-entry` SH020, then SH030 | 200 each; the playlist then lists SH010, SH020, SH030 |
| `add-entry` with OTH's version | 400 `version_id: ["Unknown version."]` |
| `POST playlists/` with an OTH version second | 400 `entries: ["Entry 2: Unknown version."]`, and no playlist is made |
| Lia (lead) `POST playlists/` | 201 |
| Ben (artist) `POST playlists/`, `add-entry` | 403, 403 |

## Checks

| Gate | Result |
|---|---|
| `pnpm typecheck` | clean |
| `pnpm exec biome check src --diagnostic-level=error` (Biome 2.6.10) | 0 errors |
| `pnpm test` | 230 files, 2,667 tests passed (13 new) |
| `pnpm build` | clean |
| `unreachable.mjs` | only tests, `*RowKeys.ts`, helpers and the generated OpenAPI bridges, as on develop. `AddToPlaylist.tsx` is reached |

**New tests:**
- **`review/__tests__/myReviewsPlaylist.test.tsx`** (10 tests, from the capture):
  - Play ticked in the queue's order;
  - tick all, untick all, clear;
  - a new queue starts unticked;
  - a new playlist made in one call;
  - adding to the existing playlist, with the version already in it left out and the picker narrowed to the project;
  - a refused version that doesn't stop the rest;
  - a refused create that names the version;
  - a lead offered Add to playlist, an artist only Play ticked;
  - the parts on their own.
- **`dailies.test.tsx`** (3 new tests): plays only the ticked versions in the queue's order, says so when none still waits, and ignores `?only=` without a queue.
- **`myReviews.test.tsx`:** the task cell's index moves by one for the new tick column.

**Deliberate breaks:** 17 made, each on its own, and **17 of 17 caught** by those three files. The tree was clean after each one. The breaks:
- **Links and Dailies:**
  - the link dropping `only`;
  - an empty `only` read as a list;
  - the title ignoring ticks;
  - Dailies playing the whole queue;
  - Dailies taking ticks without a queue.
- **Ticks:**
  - in the order they were ticked;
  - surviving a queue change;
  - tick-all never unticking;
  - Add offered without the permission;
  - closing keeping the ticks.
- **The dialog:**
  - no skipping of what is already in it;
  - stopping at the first refusal;
  - an untrimmed name;
  - the code made optional;
  - "Entry N" not renamed;
  - the picker not narrowed to the project;
  - the "Already in it" line dropped.

**Browser smoke** against a real backend: `e2e/live/my-reviews-playlist.smoke.spec.ts`, run with `SYNC_LIVE_MEDIA=1 docs/sync/tools/run_role_smoke.sh --grep "ticked"`. **1 of 1 passed** (19 s), with no server error, no uncaught exception and no forbidden request. Screenshots are in `frontend/test-results/my-reviews-playlist-smoke`. The steps:
1. The artist submits three versions for the supervisor.
2. The supervisor ticks the third and the first, and Play ticked plays exactly those two, first then third.
3. The supervisor ticks all three and makes "SMKPL_PL1 · Smoke picks". The server holds them in the queue's order, and Play in Dailies plays the three.
4. The supervisor adds the first again to SMKPL_PL1. The dialog says "Added 0 versions … Already in it", and the playlist still holds three.

**Full role smoke** (all 20 tests) was run on main `bfc1a6d3` the day before this branch, which is the same code apart from this change. It was not run again on this branch.

## Not done
- **No sidebar count**, the other item CR-93 left out. The sidebar has no counts anywhere.
- **Reordering:** a playlist keeps the queue's order. Reordering stays on the playlist's own page.
- **A ticked set is not kept across page loads:** a reload of My Reviews starts unticked. A reload of Dailies keeps playing them, because they're in its address.
