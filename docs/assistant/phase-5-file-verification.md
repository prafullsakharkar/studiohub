# Assistant, phase 5: records from a file, in the chat and in Bulk add (CR-102)

Built 2026-12-19 on `feature/assistant-bulk-changes`, after v4.60.2, on top of [several records in one change](phase-5-bulk-verification.md). Plan: [PLAN.md](PLAN.md).

## Why

The owner asked for two things: a file upload in the chat for bulk creation, where the person is told what to correct and uploads again; and an upload in Bulk add on every entity page, which also updates what exists.

## In the chat

1. The paper clip takes a CSV or Excel (.xlsx) file, up to 500 rows. The person writes what it is for, or just sends it.
2. **If anything is wrong, nothing is prepared.** The answer lists each wrong cell with its row number in the file, its code, its column and the reason, and asks for the corrected file.
3. **If all of it is right**, one card lists every record: the new ones, and the existing ones with only what changes. One Confirm writes them.

| The message says | New codes | Codes that exist |
|---|---|---|
| "create", "add" | Created | An error: the code exists |
| "update", "change" | An error: no such record | Updated |
| Both, or neither ("import these") | Created | Updated |

- What the file holds comes from the message ("these shots"), else from the file's name, else from its columns. If that is not enough, the assistant asks and keeps the file.
- Words the file does not cover ("in SQ010") are named in the answer as having no effect.
- An empty cell changes nothing.

## In Bulk add

- **Upload file** and **Download template** on episodes, sequences, shots, assets and tasks. Episodes had no Bulk add before. It is offered on episodic projects only.
- In an uploaded file, codes that exist are set to **Update Existing Entity** for somebody who may change them. Typed and pasted rows still start on Skip.
- **Validate** checks the updates too, and the new shots, which it did not before. Rows that can't be used show their row number and every reason, with **Upload again**. Unlike the chat, the person can also go on without them.
- Only the code column is required, so a file can hold just what it changes.

## How it stays safe

1. **The model is not asked**, and nothing of the file or its name reaches it, then or later in the conversation.
2. The browser reads the file. No library was added and no formula or macro runs. A file that unpacks to more than 40 MB is refused.
3. Every row passes StudioHub's dry run as the person before a card is shown. Nothing is written before Confirm.
4. On Confirm the existing records are read again. If one has changed, nothing is written, new records included.
5. StudioHub takes new records and changes in two requests, each whole or not at all. If the second fails, the card says what was created and that the rest was not changed.
6. Only a question with a file may be larger than 16 KB, up to 2 MB.

No change to StudioHub's backend was needed.

## Checks

| Check | Result |
|---|---|
| The assistant's tests | 574 passed, 33 of them new |
| The web application's tests | 2,753 passed, 19 of them new. Type check clean, no lint errors, the build works |
| Deliberate breaks in the new code | 35 tried: 31 caught, 3 more after tests were added. The last changes nothing |
| The chat against a real StudioHub, as an administrator and an artist (`assistant/live/test_live.py`) | Passed, read back from the database |
| 500 shots from a file, on the test server | Created: 12 seconds to check, 12 to write. Updated: 17 and 17. StudioHub is waited for up to 60 seconds a request |
| Bulk add in a browser (`e2e/live/bulk-add.smoke.spec.ts`) | Passed: CSV and Excel, a wrong row, the corrected file, updates, episodes |
| The chat in a browser, with the real service (`e2e/live/assistant-file.smoke.spec.ts`) | Passed: an Excel file with a wrong row, the corrected file, Confirm, and the list beside it up to date |

## Known limits

- **Only these five kinds.** People, clients, vendors, departments, the catalog and the rest have no bulk routes in StudioHub. They would need a backend change request.
- **The columns are those of Bulk add.** A task's assignee and reviewer are not among them.
- **The first sheet only.** The page says which sheets were not read. Old `.xls` files and files with a password are refused, with what to do.
- **Dates must be real Excel dates or written 2027-01-31.** "05/01/2027" is refused, because it could be two days.
- **Codes from before the project's code stood in front** (CR-49): the chat finds them as they are. Bulk add still puts the project's code in front, so it shows them as new.
- **Not part of this:** the shot grid's Priority, Department and Turnover Notes columns have never been saved, because a shot has no such fields. An uploaded file with them is refused as having unknown columns.
