# CR-103: the AI Assistant is ticked per person: verification

Branch `feature/assistant-access` (from develop `60d81330`). Asked by the owner on 2026-12-17: a check on Access → People for who may use the assistant, or a group.

## What changed

**Backend, role seeds only** (`init_platform`; no migration, route or API field):
- A seeded system role `ai-assistant`, "AI Assistant", grants `assistant.use` and nothing else.
- The other seeded roles no longer grant it, and `init_platform` withdraws it where an earlier run did. platform-admin keeps it with the full catalog.

**Access → People** has an **AI Assistant** column:
- **A tick gives the person that role, clearing it removes it** (`POST`/`DELETE /roles/{id}/users/`), at once and without a dialog. A refusal puts the check back and says why.
- **For many people:** tick the rows, **Give role…**, AI Assistant, as for any role. The role filter lists who has it.
- **Locked, with the reason as its tooltip:**
  - on your own row;
  - for anyone but a superuser, whom the server would refuse;
  - on, where the person has it through another role or a group, which the check can't take away. This is read from each role's grants (`GET /roles/{id}/permissions/`), so a role somebody made by hand counts too.
- **Superusers have it without the role.** The user list doesn't say who is one, so their check looks empty; a line above the table says they always have it.
- **On a server without the role** there is no column and no extra request.
- **Add from directory** doesn't offer the role: there it would replace the person's default role.

**Vendor and client members stay refused** by the assistant service, ticked or not. `ASSISTANT_PEOPLE` still applies on top.

## Checks

- **Backend:** `test_cr103_assistant_role.py` (3 tests): one role grants it, a database where every role had it is brought in line, an artist has it only with the role. Every test file that uses the role seeds (54) passes, and `ruff check`.
- **A red test on develop is fixed by this.** CI on `60d81330` failed `test_org_admin_holds_exactly_this_set_overall`: CR-102 had given org-admin `assistant.use`. The role is back to its pinned set.
- **Frontend:** `peopleAccess.test.tsx` gains 6 tests, with the captured role, assignment and grant rows. Typecheck, biome (0 errors), 2,714 tests and the build pass.
- **Mutation-checked:** swapping give and remove, dropping the superuser lock, ignoring the other role and ignoring an expired grant each fail at least one test.
- **Against the real StudioHub and sign-in** (`assistant/live/test_live.py`, the throwaway test database): an artist without the role is refused, let in at the next request after it is given, and refused again after it is removed; a vendor who holds it is still refused. The service's 162 tests and `ruff` pass.
- **Not checked** in a browser against a running backend.
