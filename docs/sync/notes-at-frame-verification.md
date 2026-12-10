# Notes open at their frame (A4): verification

Branch `feature/notes-at-frame` (from `develop` 32eb7a16). Fourth item of the artist workflow roadmap, asked for with "next" on 2026-12-10. Frontend only: no backend change, every field was already served.

## What the backend already gave

Every note an artist sees on My Work is about the task's newest version (`work/feedback.ts`: its status history, its reviews' comments and annotations, the task's open notes and the version's open notes), and comments, annotations and notes each carry `frame_number`. The player could seek (`MediaPlayerHandle.seekToFrame`), and the version page's Compare tab already put a version (A) against the newest other version of its shot or asset (B). Only the link between them was missing: "frame 1042" was plain text.

## What changed

- `shared/components/media/MediaPlayer.tsx`, `MediaCompare.tsx`: `initialFrame`. The player seeks to it once, when the video has told its length (clamped to it); a new source opens at its head. The compare view waits until both sides have loaded; a new pair is a new compare (its parent remounts it).
- `review/VersionWorkspace.tsx`: `?frame=` (a whole number, `frameParam`) goes to the Media and Compare tabs. `VersionMediaTab` passes it to the version's own movie (not to a plate chosen after); `VersionCompareTab` to the pair, and when the version has no other to compare with it shows the version's own player at that frame under the "no other version" sentence.
- `work/feedback.ts` `frameHref(versionId, frame)` = `/versions/{id}?tab=compare&frame={frame}`. On My Work (a task's notes: open in Fix first, behind Notes elsewhere) a note's frame is a link to it, named "Watch frame N of <version>", when the task has a version; without one it stays text.
- `review/DailiesPage.tsx`: the open notes of the round before are listed beside the new version's player; a note's frame is a button that takes that player to the frame ("Go to frame N"), so the supervisor sees whether this round fixed it. Without a movie the frame stays text.

**Not done:** B in Compare is still the newest *other* version. Opened from My Work that is the version before (the note is on the newest), but opened by hand on an older version it is a newer one; that is how the tab worked before.

## Tests

- `mediaPlayer.test.tsx`: opens at the frame, clamped, once (a second load does not send it back); a new source opens at its head.
- `mediaCompare.test.tsx`: waits for both sides, shows the frame on both, clamped to the shorter.
- `versionTabs.test.tsx`: the pair at a note's frame; the version alone at its frame when nothing else exists; `frameParam` refuses blanks, negatives, decimals, exponents, words and unsafe numbers.
- `reviewMovie.test.tsx`: the Media tab's movie starts at the frame.
- `myWork.test.tsx`: the retake's note frame links to the newest version's Compare tab at that frame.
- `dailies.test.tsx`: the frame button takes the player there; without a movie there is no button.
- Mutation-checked: 15 changes (the once guard, ignoring the frame in either player, seeking before both sides loaded, a loose or unsafe `?frame=`, the Media or Compare tab dropping it, no player when alone, the wrong tab, no link, a button without a movie or one that does not seek), every one caught. The once guard first survived (a second load of the same length never re-ran it); the new-source test catches it.
- Gates from `frontend/`: `pnpm typecheck`, `biome check src` (0 errors), `pnpm test` (219 files, 2494 tests), `pnpm build`, `unreachable.mjs` (nothing new).
- Not run: the browser role smoke (needs a live backend; no smoke opens a note's frame).
