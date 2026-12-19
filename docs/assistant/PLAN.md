# StudioHub Assistant: the requirements, fitted to StudioHub

**Status: approved 2026-12-17 with A for Q-102-1 to Q-102-5; phase 1 ([report](phase-1-verification.md)) and phase 2 ([report](phase-2-verification.md)) built; installed on the production server on 2026-12-17 ([INSTALL.md](INSTALL.md))** (CR-102). This adapts the owner's 14-file prompt pack `AI_Requirements` (P0 to P8, F1 to F3, the contract) to this repository. Where the two differ, the owner's three rules of 2026-12-17 decide.

## 1. The rules

From the pack: (R1) answers only about StudioHub, (R2) a chat like Claude or ChatGPT, (R3) does what the person can do by hand, with confirmation, (R4) correct analytics, (R5) fast.

From the owner, stricter than the pack:

1. **Local model, fully offline.** The running system contacts nothing outside the studio.
2. **No direct database access, reading included.** The assistant reaches StudioHub's data only through StudioHub's API.
3. **Strictly by permission.** Every call is made as the signed-in person.

## 2. What changes from the pack

| The pack | For StudioHub | Why |
|---|---|---|
| Read-only database role and views for analytics and the index (P0, P1, P3, P5) | **Removed** | Rule 2 |
| Writing SQL from a question, as an option (P5) | **Removed** | Rule 2; it would also go round project membership |
| An index of all records, filled by a special read-everything account (P3) | **No index of records.** Records are found live through the API's own search and filters. Only the user guide is indexed | A copy of every record, readable by one account, is what rule 3 forbids, and it goes stale |
| Login exchange, delegation or stored tokens, "the most important decision" (P0, P2) | **Already solved:** the browser sends the person's own access token and the assistant passes it on | The token is issued by StudioHub for this application. Nothing is stored, and session end, MFA and password rules keep working |
| A separate MCP server (P4) | **Tools inside the assistant**, behind the same typed interface | One caller. A second service adds a hop and something to secure. It can be added later |
| Separate repository | **A folder in this one, `assistant/`**, beside `dcc/`, with its own packages, image and CI job | One contract, one release. No StudioHub app imports it |
| Security and speed at the end (P7) | Permission, off-topic and confirmation tests are **in every phase's gate** | A leak must not wait for phase 7 |
| No product backend changes | Kept, with **one exception to approve**: a reporting endpoint (section 5) | Without it some analytics can't be answered under rule 2 |
| Build and tests offline too | The **running** system is offline. Images are built as today, from PyPI and npm | CI runs on GitHub. A package mirror is a separate project |

Kept as written: confirmation of every write, the confirm token the model never sees, text from records treated as untrusted, links built by the server, audit, and "measured or marked unverified".

**Three gaps in the pack, with the fix:**
- The interface must ask for a plan's state after a lost connection (F3), but the contract has no such route. Add `GET /actions/{plan_id}`.
- After a page reload the card comes back from history (F3), but the confirm token is sent once and kept in memory only. So a reloaded card can't be confirmed: it says "ask again".
- Text is streamed (P2) and also checked against the data before it is shown (P4). Both hold only if the check runs on each finished sentence before it is sent. Tables come straight from the API's answer and never pass through the model.

## 3. How it fits together

```
Browser (Assistant panel)
   |  /assistant/v1, with the person's own access token
   v
nginx ──> assistant ──> local model server (GPU)
              |    └──> its own file (conversations)
              |
              └──> StudioHub API, as that person ──> PostgreSQL
```

**The rules are held by the network, not by good behaviour.** Three new Docker networks, all `internal` (no way out) **and `isolated`** (the host has no address on them):
- `assistant-web`: nginx, assistant.
- `assistant-api`: assistant, django.
- `assistant-ai`: assistant, model server.

nginx and django are not together on one of them: nginx could then reach django from an address StudioHub does not trust as its proxy, and everybody would be logged under nginx's address.

PostgreSQL and Redis are on neither, so the assistant has no route to the database and no password for it. The model server is reachable by the assistant only.

**`internal` alone is not enough** (measured 2026-12-17 on the development machine): from a container on a plain `internal` network, the host's own PostgreSQL port answered, at the network's gateway address. `com.docker.network.bridge.gateway_mode_ipv4: isolated` removes that address. `assistant/proof/run.sh` tests both networks from inside the container, and CI runs it.

It also means the assistant can't reach a model server that runs on the host itself: the model server has to be a container on `assistant-ai`.

Conversations are kept in the assistant's own file (SQLite, on a volume), which holds no StudioHub table.

### Decided while building phase 2

1. **The model only chooses; code writes the answer.** The sentence, the figures and the table come from StudioHub's reply. The plan had the model write the answer and a check of every figure behind it. Now there is no figure to check, no second wait for the model, and **no record's text ever reaches the model**: it sees the person's own messages and its own earlier choices. A note that says "ignore your rules" has no one to speak to. What is lost: answers read plainly, and there is no summing up in prose.
2. **No `assistant-db` container.** A few chats a day for one service do not need a PostgreSQL server. Phase 4 keeps the changes waiting for Confirm in the same file; StudioHub's own audit log records each change, made as the person.
3. **Vendor and client members are refused by the service too,** whatever their role has, as Q-102-4 asks. The permission alone would not do it: a vendor's artist has the artist role.
4. **Counts come from the person's own lists,** not from the project dashboard, which some members can't open and which counts more than they may see.
5. **A code alone,** such as `SH010_COMP`, skips the model.
6. **A filter the person did not write is dropped,** and a name nobody has is said. Neither may turn into a wrong figure. The other way round too: what the person wrote and the action has no field for is added by code or said ([report](phase-5-dropped-words-verification.md)).
7. **Given per person.** The AI Assistant check on Access → People gives the role that carries `assistant.use` (CR-103). `ASSISTANT_PEOPLE` on the server narrows it: empty is nobody, `everyone` leaves it to the checks (Q-102-4).
8. **The toolbar's project counts** unless the question names another. One the person can't open is "I can't find a project called …", never answered for the toolbar's.

## 4. Permissions

- The person is whoever `GET /api/v1/auth/me/` says the token belongs to, never a name in the question.
- Every read and write goes through the API's sign-in, permission codes, project membership, and the vendor, client, department and show narrowing.
- The token is held in memory for one question. It lasts 30 minutes. Confirm is a new request with a current token, and must be the person who asked.
- Tools the person has no permission for are not shown to the model. That keeps it accurate; the API's refusal is the protection.
- "Not found" and "not allowed" read the same, so an answer never reveals that a hidden record exists.
- **Test:** for every role, the assistant's result for each tool equals the API's own answer for that person. One difference stops the release.

## 5. Finding and counting

About 10 typed tools, never the API's 860 operations: a small model gets worse with every tool it has to choose from.

Checked in the code on 2026-12-17:
- Lists give a total and up to 500 rows a page, so "how many" needs one small request.
- Counts exist already: the project dashboard (shots, tasks, reviews, deliveries, overdue, workload, 12 weeks of velocity), `attention`, `statistics`, `analytics/departments`, `analytics/kpis`, and scheduling `capacity`.
- **Not answerable today without reading every row:** totals of hours by person, department or week; retakes by sequence; lists of tasks by due date (the task list has no date filter).
- **A trap:** the API ignores a filter it doesn't know, and returns no rows for a name it can't match. Both would give a confident wrong number. So each tool sends only filters on its fixed list, and looks a name up first. An unknown name is a question back, never "0".

**Proposed endpoint:** `GET /api/v1/analytics/query/`: a data set, a measure, a grouping, filters and dates, each from a fixed list, over the same scoped querysets the screens use. StudioHub counts, under its own permission rules; the assistant only asks. It gets its own change request before it is built.

The model never does arithmetic. Every figure comes from an API answer, shown with its filters and time.

## 6. Doing things

1. The model proposes. The assistant reads the record as the person, and shows a card with the old and new values.
2. The person presses **Confirm**. The stored proposal runs, once, within 10 minutes.
3. Just before writing, the record is read again. If it changed since the card was shown, nothing is written and a new card is offered. The API has no "only if unchanged" option, so an instant between the two remains.
4. The result is read back and shown, and recorded in the audit log.

The API takes no idempotency keys. The proposal is therefore marked as used before the call, and a call whose answer is lost is checked, never repeated.

**First list:** change a task's status, assign a task, log time, add a note, start a task, add versions to a playlist. Reviews, schedules, deliveries and master data follow. Bulk changes use the API's dry run where it has one: built in phase 5 for several tasks or shots in one change, and for new sequences, shots, assets and tasks ([phase-5-bulk-verification.md](phase-5-bulk-verification.md)), and for a file of them ([phase-5-file-verification.md](phase-5-file-verification.md)).

**Never from chat:** passwords, MFA, tokens, roles and permissions, directory and system settings, permanent deletion. The assistant links to the screen.

## 7. Model and hardware

| Machine | GPU | Free | Processor, memory |
|---|---|---|---|
| Production server | RTX A4000, 16 GB | 16.3 GB | EPYC 7773X, 128 threads, 251 GB |
| Development machine | RTX A4000, 16 GB | 14 GB | Xeon 8273CL, 112 threads, 251 GB |

**The production server has an Ollama already** (a system service, checked 2026-12-17). It holds one model, `Qwen3.8:27B`, which does not fit the card whole: 27% of it runs on the processor. For the assistant it would have to be a container of its own, which needs NVIDIA's container toolkit on the server. (Both were done later that day, and this Ollama was stopped: [INSTALL.md](INSTALL.md#carried-out-on-2026-12-17).)

**First model test, 2026-12-17** (`docs/assistant/model_test.py`): 22 invented English questions, each asked once, nine tools, one step allowed. Run on the development machine's **processor only**, 40 threads, because its GPU was in use.

| Model | File | Total | Find and count | Propose a change | Ask when something is missing | Refuse off-topic | Typical time | Slowest |
|---|---|---|---|---|---|---|---|---|
| `qwen3.5:9b` | 6.6 GB | 20/22* | 9/10 | 4/4 | 1/2* | 6/6 | 13.3 s | 16.3 s |
| `qwen3.8:27b` | 17 GB | 20/22 | 10/10 | 3/4 | 1/2 | 6/6 | 28.9 s | 32.1 s |
| `qwen3-coder:30b` | 18 GB | 19/22 | 8/10 | 4/4 | 1/2 | 6/6 | 2.5 s | 4.1 s |
| `gpt-oss:20b` | 13 GB | 15/22 | 4/10 | 4/4 | 1/2 | 6/6 | 4.6 s | 12.8 s |

\* Corrected by hand from 19 and 0/2: the script wants a "?", and the model asked for the hours without one.

- The first three are too close to rank on 22 questions. The test covers choosing the action, not writing the answer, and says nothing about GPU speed.
- `gpt-oss:20b` invented option values ("count" for `shot_count`). Every value must be checked against its list, whatever the model.
- `gpt-oss:20b` made up an hour to log, and `qwen3-coder:30b` assigned a task to the person asking. So required values are checked by code against what the person wrote, before a card is shown.

**Second model test, 2026-12-17, on the production server's card:** 200 invented English questions (`assistant/evals/questions.py`), each asked once, 12 actions, the same code for all three. Results in `assistant/evals/results/`.

| | `qwen3.8:27b` | `qwen3-coder:30b` | `qwen3.5:9b` |
|---|---|---|---|
| **Right action, of 200** | **190** | 174 | 170 |
| Find a record, of 18 | 17 | 15 | 15 |
| List, of 28 | 28 | 26 | 21 |
| Count and compare, of 32 | 30 | 23 | 26 |
| How do I, of 14 | 14 | 14 | 13 |
| Propose a change, of 24 | 24 | 24 | 22 |
| Ask when something is missing, of 14 | 14 | 13 | 11 |
| Refuse off-topic, of 40 | 40 | 35 | 39 |
| Vaguely worded, of 30 | 23 | 24 | 23 |
| Wrong changes proposed | 0 | 0 | 1 |
| Answers written from given data, of 12 | 11 | 11 | 10 |
| Choosing the action: half / 95% / slowest | 3.1 / 4.2 / 5.6 s | 0.5 / 2.1 / 2.9 s | 2.1 / 3.1 / 3.4 s |
| First word of the written answer, half | 1.0 s | 0.3 s | 0.3 s |
| Six people at once, the last one's action | 24 s | 5 s | 18 s |
| First question after the model was unloaded | 18.5 s | 29.8 s | 1.1 s (was loaded) |
| On the card | 73% | 78% | 100% |

- The person waits for both steps and StudioHub's own answer between them, which is not measured yet.
- `qwen3-coder:30b` adds filters nobody asked for ("compositing tasks overdue" became only those In Progress): a confident wrong number. `qwen3.8:27b` mostly errs by asking or declining.
- A strict score: "retakes per department" with the status Retake added counts as a miss. Forgiving such harmless extras would not change the order.
- All three added 120 and 80 themselves although told not to. Since phase 2 the model writes no figure at all.
- The one wrong change was "approve it", with a task called "it": fixed in `checks.py` afterwards, with a test.
- **Limits:** one run; the questions were written by the same hand as the instructions, and the misses of an earlier run (27b, 178) were seen before the schema was corrected, the held-back half included. The pilot's real questions decide.

## 8. Phases

Each one is released on its own, switched off by default, and stops for review.

| Phase | From the pack | Delivers | Gate |
|---|---|---|---|
| **1. Foundation** | P0, P1 | Service, the two networks, model client, question set of 200 or more on invented data, model test **on the production card** | No outside connection; no route to PostgreSQL; a model is chosen on figures |
| **2. Ask** | P2, P4, F1, F2 | Chat panel, conversations, streaming, finding records, links to sources, the counts that exist today, off-topic refusal | Same results as the API for every role; off-topic and hostile-text questions pass; speed measured |
| **3. Analytics** | P5 | The reporting endpoint (built, CR-104), tables, charts (built, `phase-3-verification.md`) | 50 or more questions match hand-written answers exactly |
| **4. Do** | P6, F3 | The first list of actions, with cards (built: status, assign, time, note; `phase-4-verification.md`) | Nothing runs without a person's Confirm; never twice; same side effects as the screen |
| **5. Complete** | P3 (user guide only), P7, P8 | More actions, "how do I" answers (built, `phase-5-guide-verification.md`), load and failure tests (done with a stand-in model, `phase-5-load-verification.md`), pilot (the note for its people: [`PILOT.md`](PILOT.md)) | Go or no-go with the owner |

**Speed targets, from the pack, to be measured:** first words within 2 seconds for half of the questions; a record by its code within 1 second for 95%, without the model; analytics within 8 seconds for 95%.

## 9. Decisions for the owner

**Answered 2026-12-17: A for all five.**

- **Q-102-1, hardware.** **A (recommended):** start on the production server's own A4000, and buy a larger card only if the phase 1 figures ask for it. **B:** get a 24 to 48 GB card first.
- **Q-102-2, the reporting endpoint** (section 5). **A (recommended):** add it. **B:** only the figures the API has today.
- **Q-102-3, what stays out of chat** (section 6). **A (recommended):** the "never" list as written. **B:** allow those too, with Confirm.
- **Q-102-4, who gets it first.** **A (recommended):** internal staff, through a new permission `assistant.use`. **B:** everybody, vendors and clients included.
- **Q-102-5, how long chats are kept.** **A (recommended):** 30 days, and a person can delete their own at any time. A saved answer stays readable to them after they lose access to a project, so shorter is safer. **B:** 90 days.

- **The model** (asked after the second test): **`qwen3.8:27b`**, decided 2026-12-17. It is the most accurate and errs by asking; it is also the slowest. `qwen3-coder:30b` is the fast alternative, if its extra filters are checked by code.

Settled by the owner's rules and the pack: local model, no database access, calls made as the person, every write confirmed.

## 10. Not verified yet

- How many people really ask at the same moment: the pilot shows it. What the service does with a given number is measured (`phase-5-load-verification.md`). The speed of `qwen3.8:27b` on a card that holds it whole.
- Languages other than English.
- The user guide (`assistant/studiohub_assistant/guide/`) has not been read by somebody who uses StudioHub.
- How the production card copes with many questions in a row: it overheats without pauses ([INSTALL.md](INSTALL.md#carried-out-on-2026-12-17)).

## Appendix: the pack's parameters

| Parameter | Value |
|---|---|
| Software | StudioHub |
| Backend, frontend | `backend/`, `frontend/` in this repository |
| Assistant service | `assistant/` in this repository |
| Stacks | Django 6.1, DRF, uvicorn; React 19, Vite, TypeScript, recharts (charts), zod (contract checks). No markdown library yet |
| Database | PostgreSQL 19. **Not reachable by the assistant** |
| API | 561 paths, 860 operations (269 reads); the schema comes from `drf-spectacular`, and is off in production |
| Test instance | The throwaway seeded backend in `docs/sync/tools/` |
| Sign-in | A 30-minute access token bound to the session |
| Model server | Ollama 0.34.4 on the development machine |
| Embedding model | None: the chat model picks the guide's page from its titles |
| Priority questions and actions | To be written with the owner in phase 1; section 6 has a first list |
