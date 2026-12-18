"""
Carrying out a change the person confirmed: once, as the person, and only if the record still says what the card said.

The API takes no idempotency key and has no "only if unchanged" option. So the proposal is marked used before the
call (``Store.claim``), the record is read again just before writing, and a call whose answer is lost is followed by
a read, never by a second call. Between that read and the write an instant remains, as on the screens.
"""

from __future__ import annotations

from typing import Any

from studiohub_assistant.reads import CardState, Plan
from studiohub_assistant.studiohub import Hidden, Lost, Refused, StudioHub, StudioHubError

NOTHING = "nothing was changed"


async def carry_out(api: StudioHub, plan: Plan) -> tuple[CardState, str]:
    """Where the change ended, and the sentence that says so."""
    try:
        before = await api.get(plan.check_path)
    except Hidden:
        return "refused", f"{plan.record} isn't open to you any more, so {NOTHING}."
    if not _holds(before, plan.check):
        return "changed", f"{plan.record} changed since I asked, so {NOTHING}."
    try:
        result = await api.send(plan.method, plan.path, plan.body)
    except Lost:
        if plan.after and _holds(await _read(api, plan.check_path), plan.after):
            return "done", plan.done
        unsure = f"StudioHub did not answer, so I can't tell whether {plan.record} was changed."
        return "unknown", f"{unsure} Look at it before asking again."
    if isinstance(result, Refused):
        return (
            "refused",
            f"StudioHub refused: {result.message}" if result.message else f"StudioHub refused, so {NOTHING}.",
        )
    if not plan.after:
        return "done", plan.done
    after = await _read(api, plan.check_path)
    if _holds(after, plan.after):
        return "done", plan.done
    # Taken, and then something else moved it on (an automation, or another person at the same moment).
    return "done", f"StudioHub took the change, but {plan.record} shows something else now. Open it to see."


def _holds(record: dict[str, Any], values: dict[str, Any]) -> bool:
    return bool(record) and all(record.get(key) == value for key, value in values.items())


async def _read(api: StudioHub, path: str) -> dict[str, Any]:
    try:
        return await api.get(path)
    except StudioHubError:
        return {}
