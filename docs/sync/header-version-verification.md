# Release in the toolbar: verification

Branch `feature/header-version` (from `develop` e218b5fd). Asked for on 2026-12-23: "Add version in after login page
in tool bar". Frontend only.

## The backend, as it is

`GET /api/v1/info/version/` (CR-66) answers `version` (from `git describe --tags`, baked into the image) and
`environment` (`DJANGO_ENV`); the sign-in page already shows it through `releaseLabel` and `useVersionInfo`. No backend
change.

## What changed

- `layouts/Header.tsx`: the header reads the same query (`['platform', 'version']`, kept 5 minutes, so the sign-in
  page's answer is reused) and shows `releaseLabel`'s text, e.g. "V4.62.0 PRODUCTION", as a small pill at the start of
  the toolbar's right side from the `md` breakpoint up, and under the role in the user menu at every width. Nothing is
  shown until the backend answers, or when it fails. Everyone signed in sees it; it needs no permission, like the
  sign-in page.

## Tests

- `layouts/__tests__/HeaderRelease.test.tsx`, serving `core/_version_cr66.json`: the release build shows
  "V4.32.0 PRODUCTION" in the toolbar and the menu with one request; a build between releases shows
  "V4.32.0-2-gabc1234 DOCKER"; a 503 shows nothing in either place.
- Mutation-checked: the label forced to nothing fails all three.
- Gates: `pnpm typecheck`, `biome check src --diagnostic-level=error`, `pnpm test` (236 files, 2,777 tests),
  `pnpm build`; `unreachable.mjs` lists only tests and helpers.
