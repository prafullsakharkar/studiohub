# Assistant, phase 1: foundation (CR-102)

Built 2026-12-17 on `feature/assistant`. Plan: [PLAN.md](PLAN.md). **No person can use it yet:** there is no screen, it does not call StudioHub, and nothing on the production server runs it.

## The gate

| Gate | Result |
|---|---|
| No outside connection | **Met** on the development machine: from inside the container, no address and no name outside is reached |
| No route to PostgreSQL | **Met** there: not by name, not by address, not through the host |
| A model is chosen on figures | **Met:** `qwen3.8:27b`, 190 of 200, measured on the production card (PLAN.md, section 7) |

The production server has not been set up, so the first two have to be shown there again before a release.

## What was built

- `assistant/`: settings that refuse an address outside the studio or a cloud model; the model client (queue, time limits, stop, a pause after repeated failures); 12 typed actions; the check that turns a value the person did not write into a question; health routes.
- 200 invented questions and 12 answers to write, with the script that scores them.
- `infrastructure/docker/assistant/Dockerfile`, and `assistant/proof/`, the two networks tested from inside.
- A CI job, and the assistant in the image scan, the package audit and Dependabot.

## Checks run here

- 77 tests. Seven deliberate breaks in the code (guessed values, an outside address, a proxy, a redirect, half an answer, no queue limit, skippable fields) each fail at least one.
- `proof/run.sh` passes, and fails when `isolated` is taken out of the networks.
- No known vulnerability in the packages. The image scan is clean after `login.defs` and `passwd` were added to the security updates.
- The GitHub jobs have **not** run: nothing is pushed.

## Found on the way

1. **An `internal` Docker network still reaches the host.** This machine's real PostgreSQL port answered from one. `isolated` closes it.
2. **Fields that could be skipped made wrong filters.** The model writes fields in a fixed order and could not go back. Every field is now written, `null` when not mentioned: 178 became 190 for `qwen3.8:27b`, together with one hint about task codes.
3. **StudioHub's own image has the same finding** (CVE-2026-150246, HIGH, fixed by Debian), in a build of 2026-12-17. The weekly scan will report it. Not changed here.

## Not done, or different from the pack

- Structured logs with redaction, and a type checker. The service logs no question today; both come with the chat in phase 2.
- The client for StudioHub's API: phase 2, with the first tool that needs it.
- The model client does not retry. A second try doubles the wait of everyone behind it.
- Only Ollama's own API is spoken. Another server needs another client behind the same two calls.

## Needed on the production server, each with the owner's yes

1. NVIDIA's container toolkit (sudo), so that the model can run in a container of its own.
2. The assistant's containers and the two networks in `compose.prod.yml`, and the route in nginx.
3. The model kept in memory: loading it took 18.5 s, and Ollama unloads it after 5 idle minutes.
4. What happens to the server's present Ollama, and to the test models `qwen3.5:9b` and `qwen3-coder:30b` in it.

A 16 GB card holds 73% of the model. Six people asking at once waited up to 24 s for the first step alone.
