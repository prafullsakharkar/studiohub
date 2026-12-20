"""
Carrying out a change the person confirmed: once, as the person, and only if the record still says what the card said.

The API takes no idempotency key and has no "only if unchanged" option. So the proposal is marked used before the
call (``Store.claim``), the record is read again just before writing, and a call whose answer is lost is followed by
a read, never by a second call. Between that read and the write an instant remains, as on the screens.
"""

from __future__ import annotations

import asyncio
from typing import Any

from studiohub_assistant.reads import CardState, Plan
from studiohub_assistant.studiohub import PAGE, Hidden, Lost, Refused, StudioHub, StudioHubError

NOTHING = "nothing was changed"


async def carry_out(api: StudioHub, plan: Plan) -> tuple[CardState, str]:
    """Where the change ended, and the sentence that says so."""
    if plan.steps:
        return await _carry_out_steps(api, [Plan(**one) for one in plan.steps])
    if plan.then:
        return await _carry_out_both(api, plan, Plan(**plan.then))
    if plan.rows or plan.made:
        return await _carry_out_many(api, plan)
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


async def _carry_out_both(api: StudioHub, new: Plan, changes: Plan) -> tuple[CardState, str]:
    """
    A file's new records and its changes to others: StudioHub takes them in two requests, so one can fail alone.

    The records to change are looked at before anything is made, and where the second request ended is said as it is.
    """
    if moved := await _moved(api, changes):
        return moved
    state, made = await _carry_out_many(api, new)
    if state != "done":
        return state, made
    state, changed = await _carry_out_many(api, changes)
    if state == "done":
        return "done", f"{made} {changed}"
    return "partly", f"{made} The changes to the others: {changed.replace(NOTHING, 'none of them was changed')}"


async def _carry_out_steps(api: StudioHub, plans: list[Plan]) -> tuple[CardState, str]:
    """
    One after the other, until one fails: what is made stays, and what was not done is named.

    All records to change are looked at before the first step. Not again before each: a step can move the records of
    the next one itself, as an approved last task moves its shot.
    """
    for one in plans:
        if one.rows and (moved := await _moved(api, one)):
            return moved
    ids: dict[str, str] = {}
    said: list[str] = []
    for n, one in enumerate(plans):
        try:
            one.body["items"] = [_with_ids(item, ids) for item in one.body["items"]]
            state, text = await _carry_out_many(api, one, looked=True, ids=ids)
        except _NoId as gone:
            state, text = "refused", f"StudioHub did not say where {gone} is, so the rest was not tried."
        except StudioHubError:
            # The sign-in can end between two steps. Before the first, the caller says it.
            if not said:
                raise
            state, text = "refused", "StudioHub did not take the next step."
        if state != "done":
            if not said:
                return state, text if n == len(plans) - 1 else f"{text} None of the steps after it was tried."
            left = [f"{step.title[:1].upper()}{step.title[1:]}" for step in plans[n + 1 :]]
            rest = f" Not tried: {'; '.join(left)}." if left else ""
            why = text.replace(NOTHING, "that step changed nothing")
            return "partly", f"{' '.join(said)} Then it stopped at “{one.title}”: {why}{rest}"
        said.append(text)
    return "done", " ".join(said)


class _NoId(Exception):
    """A new record whose id StudioHub did not give back."""


def _with_ids(item: dict[str, Any], ids: dict[str, str]) -> dict[str, Any]:
    """``{"$new": code}`` as the id the record got when an earlier step made it."""

    def value(one: Any) -> Any:
        if isinstance(one, dict) and one.keys() == {"$new"}:
            if one["$new"] not in ids:
                raise _NoId(one["$new"])
            return ids[one["$new"]]
        return one

    return {**item, "data": {key: value(one) for key, one in item["data"].items()}} if "data" in item else item


async def _moved(api: StudioHub, plan: Plan) -> tuple[CardState, str] | None:
    """Where it ends at once, because a record is not what the card showed any more."""
    try:
        before = await _now(api, plan)
    except Hidden:
        return "refused", f"Not all of them are open to you any more, so {NOTHING}."
    moved = [row["code"] for row, now in zip(plan.rows, before, strict=True) if not _holds(now, row["check"])]
    if not moved:
        return None
    which = moved[0] if len(moved) == 1 else f"{moved[0]} and {len(moved) - 1} more"
    return "changed", f"{which} changed since I asked, so {NOTHING}. Ask again to see them as they are now."


async def _now(api: StudioHub, plan: Plan) -> list[dict[str, Any]]:
    """The records of ``plan`` as they are: each by itself, or for a file's, which can be hundreds, from their list."""
    if all("path" in row for row in plan.rows):
        return await asyncio.gather(*(api.get(row["path"]) for row in plan.rows))
    found: dict[str, dict[str, Any]] = {}
    page = 1
    while True:
        answer = await api.get(plan.check_path, project_id=plan.body["project_id"], page=page, page_size=PAGE)
        found |= {row["id"]: row for row in answer["results"]}
        if not answer.get("next"):
            break
        page += 1
    if any(row["id"] not in found for row in plan.rows):
        raise Hidden("not in the list any more")
    return [found[row["id"]] for row in plan.rows]


async def _carry_out_many(
    api: StudioHub, plan: Plan, *, looked: bool = False, ids: dict[str, str] | None = None
) -> tuple[CardState, str]:
    """
    Several records in one request, which StudioHub makes whole or not at all (``atomic``).

    New records need no reading first: StudioHub refuses a code that exists. ``looked``: the others were read already.
    ``ids`` takes the id of each new record, by its code.
    """
    if not looked and plan.rows and (moved := await _moved(api, plan)):
        return moved
    try:
        result = await api.send(plan.method, plan.path, plan.body, several=True)
    except Lost:
        if await _made(api, plan, ids):
            return "done", plan.done
        what = f"it created {plan.record}" if plan.made else f"the change to {plan.record} was made"
        return "unknown", f"StudioHub did not answer, so I can't tell whether {what}. Look at them before asking again."
    if isinstance(result, Refused):
        why = f": {result.message}" if result.message else f", so {NOTHING}."
        return "refused", f"StudioHub refused{why}"
    if result.get("committed") and not result.get("failed"):
        _keep_ids(plan, result, ids)
        return "done", plan.done
    codes = [item.get("code") for item in plan.body["items"]] if plan.made else [row["code"] for row in plan.rows]
    if errors := result.get("errors"):
        return "refused", f"StudioHub refused {codes[errors[0]['row']]}, so {NOTHING}: {errors[0]['message']}"
    return "refused", f"StudioHub refused, so {NOTHING}."


def _keep_ids(plan: Plan, answer: dict[str, Any], ids: dict[str, str] | None) -> None:
    if ids is not None and plan.made:
        rows = sorted(answer.get("results") or [], key=lambda row: row.get("index") or 0)
        ids |= {code: str(row["id"]) for code, row in zip(plan.made, rows, strict=False) if row.get("id")}


async def _made(api: StudioHub, plan: Plan, ids: dict[str, str] | None = None) -> bool:
    """After a lost answer: whether the change is there, on every record."""
    if plan.rows:
        try:
            found = await _now(api, plan)
        except StudioHubError:
            return False
        return all(_holds(now, row.get("after", plan.after)) for now, row in zip(found, plan.rows, strict=True))
    try:
        found = await api.check(plan.check_path, {"project_id": plan.body["project_id"], "codes": plan.made})
    except StudioHubError:
        return False
    if isinstance(found, Refused) or [one["state"] for one in found["items"]] != ["EXISTS"] * len(plan.made):
        return False
    _keep_ids(plan, found, ids)
    return True


def _holds(record: dict[str, Any], values: dict[str, Any]) -> bool:
    return bool(record) and all(record.get(key) == value for key, value in values.items())


async def _read(api: StudioHub, path: str) -> dict[str, Any]:
    try:
        return await api.get(path)
    except StudioHubError:
        return {}
