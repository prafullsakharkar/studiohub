"""
One change to several records, and new records: the card, and the plan Confirm carries out.

The words say which records (``many``), StudioHub says which exist, and its own dry run says which it would take. The
card names every one of them, so nothing changes that the person has not seen. Confirm sends them in one request that
StudioHub makes whole or not at all.
"""

from __future__ import annotations

import asyncio
import re
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field, replace
from datetime import date
from typing import Any, get_args

from studiohub_assistant.checks import plain
from studiohub_assistant.extras import DONT, is_nobody
from studiohub_assistant.many import (
    CREATE,
    MOST,
    Making,
    Selection,
    Span,
    Unclear,
    cut_episode,
    cut_name,
    cut_target,
    full_code,
    kind_made,
    making,
    names_in,
    says_what,
    selection_of,
    several_meant,
    split_code,
)
from studiohub_assistant.reads import KINDS, Answer, Card, Plan, Reader, Row, Unanswered, day, many, span
from studiohub_assistant.studiohub import PAGE, Refused
from studiohub_assistant.tools import Action, AssignTask, ChangeMany, CreateMany, SetTaskStatus, TaskStatus

_CATEGORIES = ("Character", "Environment", "Vehicle", "Prop", "FX Rig", "Shader & LookDev", "Matte Painting", "Crowd Agent", "Costume / Groom")  # fmt: skip
_ASKED_PLACE = re.compile(r"Which (episode|sequence) should the ")
_ONE_WORD = re.compile(r"\s*[A-Za-z0-9]+(?:[_-][A-Za-z0-9]+)*\s*\.?\s*")
# As StudioHub codes the tasks of a template.
_UNSAFE = re.compile(r"[^A-Z0-9_-]+")
# "With the same shots as SQ050": the codes have to be looked up.
_LIKE = re.compile(r"\b(?:same|like|copy|copies|duplicate|match(?:ing)?)\b", re.IGNORECASE)
_TASK_CODE = 44
_BECAME = {"status": "{}", "assignee_id": "assigned to {}", "priority": "{} priority", "due_date": "due {}"}


@dataclass(slots=True)
class _Chosen:
    rows: list[Row]
    # Named by code, or picked from a list: then "these 3 tasks". Else the words, as a list says them.
    named: bool = True
    said: list[str] = field(default_factory=list)


@dataclass(slots=True)
class _New:
    """What ``_create`` puts on its card."""

    items: list[tuple[str, Row, str, str]]  # code, data, what it is, and why it is left out
    where: str = ""
    link: tuple[str, str] | None = None
    # A place that is not there yet: it is offered first, and this is what was asked for.
    first_for: tuple[str, str] | None = None
    kind: str = ""


class Proposer(Reader):
    """The reader that can also offer a change to several records, and new ones."""

    async def _propose(self, action: Action) -> Answer:
        try:
            if isinstance(action, SetTaskStatus | AssignTask) and (several := self._for_several(action)):
                action = several
            if isinstance(action, ChangeMany | CreateMany):
                if self._said and DONT.search(self._said[-1]):
                    raise Unanswered("You wrote not to, so I changed nothing. Tell me only what to do.")
                return await (self._change(action) if isinstance(action, ChangeMany) else self._create(action))
        except Unclear as reason:
            raise Unanswered(str(reason), beyond=reason.beyond) from None
        return await super()._propose(action)

    def _for_several(self, action: SetTaskStatus | AssignTask) -> ChangeMany | None:
        """The model can take "set A, B and C to approved" for a change to A alone."""
        new = {"status": action.status} if isinstance(action, SetTaskStatus) else {"person": action.person}
        wanted = ChangeMany(action="change_many", kind="task", **new)  # type: ignore[arg-type]
        if not self._said:
            return None
        try:
            rest, _ = cut_target(wanted, self._said[-1], self._day)
        except Unclear:
            return None  # Two new values: the card for one says that the other has to be asked for.
        return wanted if several_meant(rest) else None

    @property
    def _day(self) -> date:
        return date.fromisoformat(self._today)

    # -- one change to several ------------------------------------------------------------------------------------

    async def _change(self, action: ChangeMany) -> Answer:
        kind, project = action.kind, self._need_project()
        self._may(f"{kind}.update", f"change {kind}s")
        if kind == "shot" and (action.person or action.priority or action.due):
            raise Unanswered(
                "On shots I can set only the status. People, priorities and due dates are set on their tasks.",
                beyond=True,
            )
        if kind == "task" and action.status and action.status not in get_args(TaskStatus):
            raise Unanswered(f"A task has no status {action.status}.")
        wanted_rows, due = selection_of(action, self._said, self._day)
        new, sent, shown = await self._new_values(action.status, action.person, action.priority, due)
        chosen = await self._chosen(kind, wanted_rows)
        if not chosen.rows:
            raise Unanswered(f"There are no {self._words_for(kind, chosen, 2)} to change.")
        rows = [row for row in chosen.rows if any(row.get(key) != value for key, value in new.items())]
        same = len(chosen.rows) - len(rows)
        if not rows:
            whom = chosen.rows[0]["code"] if same == 1 else f"All {same} {kind}s"
            raise Unanswered(f"{whom} {'is' if same == 1 else 'are'} already set that way: {_listed(shown.values())}.")
        if len(rows) > MOST:
            raise Unanswered(
                f"That is {len(rows):,} {kind}s, and I can change {MOST} at a time. Narrow it down, such as by sequence, department or person."
            )

        path = f"{kind}s/bulk-update/"
        body = {"project_id": project["id"], "items": [{"id": row["id"], **sent} for row in rows]}
        refused = await self._dry_run(path, body)
        taken = [row for n, row in enumerate(rows) if n not in refused]
        left_out = [(rows[n]["code"], reason) for n, reason in refused.items()]
        if not taken:
            raise Unanswered(_all_refused(left_out))

        after = _listed(shown.values())
        one = taken[0]["code"] if len(taken) == 1 else None
        which = one or self._words_for(kind, chosen, len(taken), counted=True)
        them = _Phrases(which, "it" if one else "them")
        asks = " and ".join(them.ask(key, shown[key]) for key in new)
        became = " and ".join(_BECAME[key].format(shown[key]) for key in new)
        result = f"{one or many(len(taken), kind)} {'is' if one else 'are'} now {became}."
        self.plan = Plan(
            "POST", path, {**body, "items": [{"id": row["id"], **sent} for row in taken], "dry_run": False, "atomic": True},
            "", {}, one or many(len(taken), kind), new, result,
            rows=[{"path": f"{kind}s/{row['id']}/", "code": row["code"], "check": {key: row.get(key) for key in new}} for row in taken],
        )  # fmt: skip
        title = f"Change {one or many(len(taken), kind)}"
        card = Card(
            action.action,
            title,
            [(row["code"], self._values_now(row, new), after) for row in taken],
            f"/{kind}s",
            left_out=left_out,
        )
        text = f"Shall I {asks}?"
        if same:
            text += f" {same} more {'is' if same == 1 else 'are'} already set that way."
        return Answer(
            text + _left_out(left_out), card=card, link=KINDS[kind].page + str(taken[0]["id"]) if one else None
        )

    async def _new_values(
        self, status: str | None, person: str | None, priority: str | None, due: date | None
    ) -> tuple[Row, Row, dict[str, str]]:
        """The new values as StudioHub answers them, as it takes them, and as the card shows them."""
        if person and is_nobody(person):
            raise Unanswered(
                "I can give tasks to a person, but not take them off one. You can do that on each task's page."
            )
        new: Row = {}
        sent: Row = {}
        shown: dict[str, str] = {}
        if status:
            new["status"] = sent["status"] = shown["status"] = status
        if person:
            user, name = await self._who(person)
            shown["assignee_id"] = (self._person.name or "you") if name == "you" else name
            new["assignee_id"] = sent["assignee"] = user
        if priority:
            new["priority"] = sent["priority"] = shown["priority"] = priority
        if due:
            new["due_date"] = sent["due_date"] = due.isoformat()
            shown["due_date"] = f"{due:%a} {day(due)}"
        return new, sent, shown

    @staticmethod
    def _values_now(row: Row, new: Row) -> str:
        values = {**row, "assignee_id": row.get("assignee_name"), "due_date": _day_of(row.get("due_date"))}
        return _listed(str(values.get(key) or ("Nobody" if key == "assignee_id" else "None")) for key in new)

    def _words_for(self, kind: str, chosen: _Chosen, number: int, *, counted: bool = False) -> str:
        noun = kind if number == 1 else f"{kind}s"
        if chosen.named:
            return f"these {number} {noun}" if counted else noun
        words = " ".join([*self._before(chosen.said), noun, *self._after(chosen.said)])
        return f"{f'{number} ' if counted else ''}{words} in {self._need_project()['code']}"

    async def _dry_run(self, path: str, body: Row) -> dict[int, str]:
        """Which rows StudioHub would refuse, by position, and why."""
        refused: dict[int, list[str]] = {}
        for n, _, why in await self._refusals(path, body):
            refused.setdefault(n, []).append(why)
        return {n: " ".join(dict.fromkeys(reasons)) for n, reasons in refused.items()}

    async def _refusals(self, path: str, body: Row) -> list[tuple[int, str, str]]:
        """(position, field, why) of each refusal. StudioHub checks and writes every row, and takes all of it back."""
        answer = await self._api.check(path, {**body, "dry_run": True, "atomic": False})
        if isinstance(answer, Refused):
            raise Unanswered(
                f"StudioHub would refuse this: {answer.message}" if answer.message else "StudioHub would refuse this."
            )
        refused: dict[int, dict[tuple[str, str], None]] = {
            row["index"]: {} for row in answer["results"] if not row["success"]
        }
        for error in answer["errors"]:
            refused[error["row"]][str(error["field"] or ""), str(error["message"])] = None
        return [
            (n, *one) for n, why in sorted(refused.items()) for one in why or {("", "StudioHub would refuse it."): 0}
        ]

    # -- which records --------------------------------------------------------------------------------------------

    async def _chosen(self, kind: str, wanted: Selection) -> _Chosen:
        if wanted.codes or wanted.spans:
            found, places = await self._by_code(kind, wanted.codes, wanted.spans)
            if found and (places or wanted.filters):
                await self._words_known(kind, wanted.rest)  # a word that is nothing known is said as that
                raise Unanswered(
                    f"You named {found[0]['code']} and also described other {kind}s. Ask for one, then for the other.",
                    beyond=True,
                )
            if found:
                return _Chosen(found)
        elif wanted.these:
            rows = await self._shown_before(kind)
            keep, said, _ = await self._filters(kind, wanted)
            return _Chosen([row for row in rows if all(one(row) for one in keep)], named=not said, said=said)
        else:
            places = []
        keep, said, params = await self._filters(kind, wanted)
        rows = await self._in_places(kind, places, params)
        for place, row in places:
            said.append(f"in sequence {row['code']}" if place == "sequence" else f"on {row['code']}")
        if len(places) > 1:
            said = [one for one in said if not one.startswith(("in sequence", "on "))]
            said.append(
                "on " + _listed((row["code"] for _, row in places[:4]), ", ") + (" and more" if len(places) > 4 else "")
            )
        return _Chosen([row for row in rows if all(one(row) for one in keep)], named=False, said=said)

    async def _by_code(
        self, kind: str, codes: Sequence[str], spans: Sequence[Span]
    ) -> tuple[list[Row], list[tuple[str, Row]]]:
        """The records of ``kind`` named by code, and the shots, sequences and assets their tasks are asked for."""
        if len(codes) > MOST:
            raise Unanswered(f"That is {len(codes)} codes. I can take {MOST} at a time.")
        kinds = ("task", "sequence", "shot", "asset") if kind == "task" else ("shot", "sequence")
        rows: list[Row] = []
        places: list[tuple[str, Row]] = []
        for at, row in await asyncio.gather(*(self._exact(kinds, code) for code in codes)):
            if at == kind:
                rows.append(row)
            else:
                places.append((at, row))
        for one in spans:
            for at in (kind, "shot"):
                if found := await self._between(at, one):
                    rows += found if at == kind else []
                    places += [] if at == kind else [(at, row) for row in found]
                    break
            else:
                raise Unanswered(f"I can't find any {kind}s from {one.first} to {one.last}{self._in_project(kind)}.")
        return list({row["id"]: row for row in rows}.values()), places

    async def _exact(self, kinds: Sequence[str], code: str) -> tuple[str, Row]:
        for kind in kinds:
            exact, near = await self._look(kind, code)
            # "SH010_COMP" for MUS_SQ010_SH010_COMP, when only one ends so.
            ends = [row for row in near if plain(row["code"]).endswith(f" {plain(code)}")] if not exact else []
            found = exact or ends
            if len(found) == 1:
                return kind, found[0]
            if found:
                raise Unanswered(f"Which {code} do you mean: {', '.join(row['code'] for row in found[:5])}?")
        raise Unanswered(f"I can't find {code}{self._in_project(kinds[0])}.", missing=code)

    async def _between(self, kind: str, wanted: Span) -> list[Row]:
        """What exists from one code to another: 010 to 050 takes 015 too."""
        head, _, tail = split_code(wanted.first)
        low, high = wanted.numbers
        pattern = re.compile(rf"(?:.*[_-])?{re.escape(head)}(\d+){re.escape(tail)}", re.IGNORECASE)
        params = {"project_id": self._need_project()["id"], **({"search": head.strip("_-")} if plain(head) else {})}
        rows = await self._every(KINDS[kind].path, **params, ordering="code")
        return [row for row in rows if (m := pattern.fullmatch(row["code"])) and low <= int(m[1]) <= high]

    async def _in_places(self, kind: str, places: list[tuple[str, Row]], params: Row) -> list[Row]:
        path, project = KINDS[kind].path, {"project_id": self._need_project()["id"]}
        if not places:
            return await self._every(path, **project, **params, ordering="code")
        if kind == "shot":
            asked = [{"sequence_id": row["id"]} for _, row in places]
        else:
            shots = [row["id"] for at, row in places if at == "shot"]
            sequences = [row["id"] for at, row in places if at == "sequence"]
            for one in sequences:
                shots += [row["id"] for row in await self._every("shots/", **project, sequence_id=one)]
            asked = [{"entity_id": row["id"]} for at, row in places if at != "shot"]
            if len(shots) > MOST:
                # One reading of the whole project is less than one for each shot.
                inside = set(shots)
                rows = await self._every(path, **project, **params, ordering="code")
                own = {one["entity_id"] for one in asked}
                return [row for row in rows if row.get("shot_id") in inside or row.get("entity_id") in own]
            asked += [{"shot_id": one} for one in shots]
        pages = await asyncio.gather(*(self._every(path, **project, **params, **one) for one in asked))
        rows = {row["id"]: row for page in pages for row in page}
        return sorted(rows.values(), key=lambda row: row["code"])

    async def _filters(self, kind: str, wanted: Selection) -> tuple[list[Callable[[Row], bool]], list[str], Row]:
        """Tests for a row, the words for them, and what StudioHub can already filter by."""
        departments, types, people = await self._words_known(kind, wanted.rest)
        if wanted.mine:
            people = {self._person.id: "you", **people}
        if kind == "shot" and (
            people or departments or types or wanted.unassigned or wanted.priorities or wanted.due or wanted.overdue
        ):
            raise Unanswered(
                "I can pick shots by code, sequence and status only. For a person, a department or a date, ask about the tasks.",
                beyond=True,
            )
        keep: list[Callable[[Row], bool]] = []
        said: list[str] = []
        params: Row = {}
        if wanted.statuses:
            keep.append(lambda row: row["status"] in wanted.statuses)
            said.append(" or ".join(wanted.statuses))
            params |= {"status": wanted.statuses[0]} if len(wanted.statuses) == 1 else {}
        if wanted.unfinished:
            keep.append(lambda row: row["status"] != "Approved")
            said.append("unapproved")
        if wanted.overdue:
            keep.append(
                lambda row: bool(row["due_date"]) and row["due_date"] < self._today and row["status"] != "Approved"
            )
            said.append("overdue")
        if wanted.unassigned:
            keep.append(lambda row: not row["assignee_id"])
            said.append("unassigned")
        if wanted.priorities:
            keep.append(lambda row: row["priority"] in wanted.priorities)
            said.append(f"{' or '.join(wanted.priorities)} priority")
            params |= {"priority": wanted.priorities[0]} if len(wanted.priorities) == 1 else {}
        if departments or types:
            # "Comp and roto tasks": one is a department here, the other a kind of task.
            keep.append(lambda row: row["department"] in departments or str(row.get("task_type_id")) in types)
            said.append(" and ".join([*departments, *types.values()]))
            params |= {"department": departments[0]} if len(departments) == 1 and not types else {}
        if people:
            keep.append(lambda row: str(row["assignee_id"]) in people)
            said.append(f"assigned to {' or '.join(people.values())}")
            params |= {"assignee_id": next(iter(people))} if len(people) == 1 else {}
        if wanted.due:
            first, last = wanted.due[0].isoformat(), wanted.due[1].isoformat()
            keep.append(lambda row: first <= (row["due_date"] or "") <= last)
            said.append(f"due {wanted.due[2]} ({span(*wanted.due[:2])})")
        return keep, said, params

    async def _kinds_of_task(self) -> list[Row]:
        rows = (await self._api.get("platform/master-data/task-types"))["results"]
        return [row for row in rows if row["status"] == "active"]

    async def _words_known(
        self, kind: str, groups: Sequence[Sequence[str]]
    ) -> tuple[list[str], dict[str, str], dict[str, str]]:
        """The departments, kinds of task and people among the words. One that is none of them stops the change."""
        departments: list[str] = []
        types: dict[str, str] = {}
        people: dict[str, str] = {}
        names = await self._departments() if groups else []
        catalog = await self._kinds_of_task() if groups else []
        project = {plain(self._need_project().get("code")), plain(self._need_project().get("name"))}
        for group in groups:
            at = 0
            while at < len(group):
                for size in range(min(3, len(group) - at), 0, -1):
                    phrase = " ".join(group[at : at + size])
                    if plain(phrase) in project:
                        break
                    if found := _one_of(phrase, names):
                        departments.append(found)
                        break
                    if found := _type_called(phrase, catalog):
                        types[str(found["id"])] = found["name"]
                        break
                    if not any(one.isdigit() for one in phrase) and (who := await self._people(phrase)):
                        if len(who) > 1:
                            raise Unanswered(f"Which {phrase} do you mean: {', '.join(sorted(who.values())[:5])}?")
                        people |= who
                        break
                else:
                    by = (
                        "code, sequence and status"
                        if kind == "shot"
                        else "code, shot, sequence, department, kind of task, person, status, priority and due date"
                    )
                    raise Unanswered(
                        f"I can't tell what “{group[at]}” means here, so I prepared nothing. I can pick {kind}s by {by}.",
                        beyond=True,
                    )
                at += size
        return list(dict.fromkeys(departments)), types, people

    async def _shown_before(self, kind: str) -> list[Row]:
        """ "These tasks": the ones in the last list or card that was shown."""
        page = KINDS[kind].page
        for answer in reversed(self._given):
            table, card = answer.get("table"), answer.get("card")
            links = [str(row.get("link") or "") for row in (table or {}).get("rows") or []]
            if links and all(link.startswith(page) for link in links):
                if table["total"] > len(links):
                    raise Unanswered(
                        f"That list has {table['total']:,} {kind}s and I showed {len(links)}. Describe the ones you mean, such as by sequence or department."
                    )
                return list(await asyncio.gather(*(self._api.get(link.removeprefix("/") + "/") for link in links)))
            if card and card.get("headings"):
                # Several steps hold several kinds, and the rows don't say which.
                raise Unanswered(f"Which {kind}s of that card do you mean? Give their codes.", beyond=True)
            if card and card["link"] == page.rstrip("/"):
                return [(await self._exact((kind,), code))[1] for code, _, _ in card["rows"]]
            if card and card["link"].startswith(page):
                return [await self._api.get(card["link"].removeprefix("/") + "/")]
        raise Unanswered(
            f"Which {kind}s do you mean? Give their codes, or describe them, such as “all my comp tasks in SQ010”."
        )

    # -- new records ----------------------------------------------------------------------------------------------

    async def _create(self, action: CreateMany) -> Answer:
        project = self._need_project()
        text = self._request()
        kind = kind_made(text) or action.kind
        self._may(f"{kind}.create", f"add {kind}s")
        make = {
            "episode": self._new_episodes, "sequence": self._new_sequences, "shot": self._new_shots,
            "task": self._new_tasks, "asset": self._new_assets,
        }[kind]  # fmt: skip
        new = await make(self._without_project(text), action)
        if new.first_for:
            kind = new.kind
            self._may(f"{kind}.create", f"add {kind}s")
        items, where, link = new.items, new.where, new.link
        left_out = [(code, why) for code, _, _, why in items if why]
        items = [one for one in items if not one[3]]
        if len(items) > MOST:
            raise Unanswered(f"That is {len(items)} {kind}s, and I can make {MOST} at a time.")
        path = f"{kind}s/bulk-create/"
        if items:
            body = {"project_id": project["id"], "items": [{"code": code, "data": data} for code, data, _, _ in items]}
            refused = await self._dry_run(path, body)
            left_out += [(items[n][0], reason) for n, reason in refused.items()]
            items = [one for n, one in enumerate(items) if n not in refused]
        if not items:
            raise Unanswered(_all_refused(left_out))
        number = many(len(items), kind)
        self.plan = Plan(
            "POST", path, {"project_id": project["id"], "items": [{"code": code, "data": data} for code, data, _, _ in items], "dry_run": False, "atomic": True},
            f"{kind}s/check-existence/", {}, number, {}, f"Created {number}{where}.", made=[code for code, _, _, _ in items],
        )  # fmt: skip
        rows = [(code, None, about) for code, _, about, _ in items]
        card = Card(action.action, f"Create {number}{where}", rows, f"/{kind}s", left_out=left_out)
        what = f"the {kind} {items[0][0]}" if len(items) == 1 else f"these {number}"
        text = f"Shall I create {what}{where}?{_left_out(left_out)}"
        if new.first_for:
            typed, then = new.first_for
            text = f"I can't find {kind} {typed} in {project['code']}. Shall I create {items[0][0]}{where} first? After Confirm, write “go on” for the {then}."
            # Enough as it is: the steps took 6 to 13 seconds more and came back to this card (smarter-3-changing.md).
        answer = Answer(text, card=card)
        if link:
            answer.link, answer.link_name = link
        return answer

    def _request(self) -> str:
        """The newest message, with the ones before it while it does not say what to make: "SH010 to SH050", "create it"."""
        text = self._said[-1]
        before = [str(answer.get("text") or "") for answer in self._given[-1:]]
        if (
            before
            and (asked := _ASKED_PLACE.match(before[0]))
            and not CREATE.search(text)
            and _ONE_WORD.fullmatch(text)
        ):
            text = f"in {asked[1]} {text.strip(' .')}"  # "EP101", said to "Which episode ...?"
        for earlier in reversed(self._said[-5:-1]):
            if CREATE.search(text) and (says_what(text) or not CREATE.search(earlier)):
                break
            text = f"{earlier} . {text}"
        return text

    async def _some(self, kind: str, **params: Any) -> str:
        """ "MUS has MUS_051, MUS_052 and 3 more.", or nothing: what there is to choose from."""
        project = self._need_project()
        found = await self._api.get(KINDS[kind].path, project_id=project["id"], ordering="code", page_size=5, **params)
        codes = [row["code"] for row in found["results"]]
        if not codes:
            return ""
        more = found["count"] - len(codes)
        return f" {project['code']} has {', '.join(codes)}{f' and {more:,} more' if more > 0 else ''}."

    @property
    def _episodic(self) -> bool:
        return self._need_project().get("workflow_type") == "episodic"

    async def _put_in(self, kind: str, code: str, *, episode: Row | None = None) -> Row | None:
        """The sequence or episode the person names as a place: by its code, or the end of it when only one ends so."""
        exact, near = await self._look(kind, code)
        if episode:
            exact, near = ([row for row in rows if row.get("episode_id") == episode["id"]] for rows in (exact, near))
        found = exact or [row for row in near if plain(row["code"]).endswith(f" {plain(code)}")]
        if len(found) > 1:
            raise Unanswered(f"Which {code} do you mean: {', '.join(row['code'] for row in found[:5])}?")
        return found[0] if found else None

    def _without_project(self, text: str) -> str:
        """Without "in MIRAGE", but not inside a code."""
        for name in (self._need_project().get("code"), self._need_project().get("name")):
            text = (
                re.sub(rf"(?<![\w-]){re.escape(str(name))}(?![\w-])", " ", text, flags=re.IGNORECASE) if name else text
            )
        return text

    @staticmethod
    def _one_place(kind: str, read: Making) -> tuple[str | None, list[str]]:
        """The code of the one sequence or episode the new records go into, and the codes to make."""
        if len({plain(code) for code in read.places}) > 1:
            raise Unanswered(f"I can make them in one {kind} at a time.", beyond=True)
        return (read.places[0] if read.places else None), [code for code in read.codes if code not in read.places]

    def _codes_to_make(self, kind: str, read: Making, codes: list[str]) -> list[str]:
        if read.rest:
            raise Unanswered(
                f"I can't tell what “{read.rest[0][0]}” means here, so I prepared nothing. I can make {kind}s with a code and their place, one kind at a time.",
                beyond=True,
            )
        # Episodes are counted one by one, sequences and shots mostly in tens.
        by_one = 1 if kind == "episode" else None
        codes += [code for one in read.spans for code in one.codes(read.step or by_one)]
        if not codes:
            example = {"shot": "SH010 to SH050, step 10", "sequence": "SQ010 and SQ020", "episode": "E001 to E010"}[
                kind
            ]
            raise Unanswered(
                f"Which codes should the {kind}s get? Such as {example}.",
                beyond=bool(_LIKE.search(" ".join(self._said[-1:]))),
            )
        if read.count and read.count > 1 and len(codes) == 1:
            head, digits, tail = split_code(codes[0])
            if not digits:
                raise Unanswered(f"I can't count on from {codes[0]}. Which codes should the {kind}s get?")
            step = read.step or by_one or (10 if int(digits) % 10 == 0 else 1)
            last = int(digits) + (read.count - 1) * step
            codes = Span(codes[0], f"{head}{last:0{len(digits)}d}{tail}").codes(step)
        elif read.count and read.count != len(codes):
            raise Unanswered(f"You asked for {read.count} {kind}s and named {len(codes)} codes. Which do you mean?")
        return list(dict.fromkeys(code.upper() for code in codes))

    async def _new_episodes(self, text: str, _: CreateMany) -> _New:
        code = self._need_project()["code"]
        if not self._episodic:
            raise Unanswered(f"{code} has no episodes: only an episodic project has them.")
        text, name = cut_name(text)
        data: Row = {}
        if season := re.search(r"\b(?:(?:in|of|for)\s+)?(?:the\s+)?season\s+(\d{1,3})\b", text, re.IGNORECASE):
            data["season_number"] = int(season[1])
            text = f"{text[: season.start()]} | {text[season.end() :]}"
        read = making("episode", text)
        if read.places:
            raise Unanswered(
                f"An episode stands in the project itself, so I can't put it in {read.places[0]}.", beyond=True
            )
        codes = self._codes_to_make("episode", read, list(read.codes))
        about = "Episode" + (f", season {season[1]}" if season else "")
        return _New(
            self._with_name([(full_code(one, code, None, by_sequence=False), data, about, "") for one in codes], name)
        )

    async def _new_sequences(self, text: str, _: CreateMany) -> _New:
        text, name = cut_name(text)
        read = making("sequence", text)
        typed, codes = self._one_place("episode", read)
        code = self._need_project()["code"]
        if typed and not self._episodic:
            raise Unanswered(
                f"{code} has no episodes, so its sequences stand in the project itself. Ask without {typed}."
            )
        codes = self._codes_to_make("sequence", read, codes)
        place = await self._put_in("episode", typed) if typed else None
        if typed and place is None:
            return self._episode_first(typed, "sequence" if len(codes) == 1 else "sequences")
        if self._episodic and place is None:
            # "E001_010" says its episode itself.
            heads = {one.rpartition("_")[0] for one in codes}
            exact = (await self._look("episode", heads.pop()))[0] if len(heads) == 1 and all(heads) else []
            if len(exact) != 1:
                raise Unanswered(await self._which_episode("sequence" if len(codes) == 1 else "sequences"))
            place = exact[0]
        inside = bool(place) and await self._numbered_in_episodes(codes)
        data = {"episode_id": place["id"]} if place else {}
        where = f" in {place['code']}" if place else ""
        link = (KINDS["episode"].page + str(place["id"]), place["code"]) if place else None
        items = [
            (full_code(one, code, place["code"] if place else None, by_sequence=inside), data, f"Sequence{where}", "")
            for one in codes
        ]
        return _New(self._with_name(items, name), where, link)

    async def _new_shots(self, text: str, _: CreateMany) -> _New:
        text, name = cut_name(text)
        text, episode_typed = cut_episode(text)
        read = making("shot", text)
        typed, codes = self._one_place("sequence", read)
        codes = self._codes_to_make("shot", read, codes)
        project, them = self._need_project(), "shot" if len(codes) == 1 else "shots"
        episode = None
        if episode_typed:
            if not self._episodic:
                raise Unanswered(f"{project['code']} has no episodes. Ask without {episode_typed}.")
            episode = await self._put_in("episode", episode_typed)
            if episode is None:
                return self._episode_first(episode_typed, them)
        place = await self._put_in("sequence", typed, episode=episode) if typed else None
        if typed and place is None:
            return await self._sequence_first(typed, episode, them)
        if place is None:
            # "SQ010_0010" says its sequence itself.
            heads = {code.rpartition("_")[0] for code in codes}
            exact = (await self._look("sequence", heads.pop()))[0] if len(heads) == 1 and all(heads) else []
            if len(exact) != 1:
                inside = {"episode_id": episode["id"]} if episode else {}
                there = await self._some("sequence", **inside)
                if not there:
                    example = "create sequence SQ010" + (
                        f" in {episode['code'] if episode else 'episode E001'}" if self._episodic else ""
                    )
                    raise Unanswered(
                        f"There are no sequences in {episode['code'] if episode else project['code']} yet, and a shot needs one. Make it first, such as “{example}”."
                    )
                raise Unanswered(f"Which sequence should the {them} go into?{there}")
            place = exact[0]
        by_sequence = await self._numbered_in_sequences(place, codes)
        where = f" in {place['code']}"
        items = [
            (
                full_code(one, project["code"], place["code"], by_sequence=by_sequence),
                {"sequence_id": place["id"]},
                f"Shot{where}",
                "",
            )
            for one in codes
        ]
        return _New(self._with_name(items, name), where, (KINDS["sequence"].page + str(place["id"]), place["code"]))

    @staticmethod
    def _with_name(items: list[tuple[str, Row, str, str]], name: str | None) -> list[tuple[str, Row, str, str]]:
        if not name:
            return items
        if len(items) != 1:
            raise Unanswered(
                f"I can name one at a time, and “{name}” would be the name of {len(items)}. Leave it out, or ask for one."
            )
        code, data, about, why = items[0]
        return [(code, {**data, "name": name}, f"{name}, {about[0].lower()}{about[1:]}", why)]

    def _episode_first(self, typed: str, then: str) -> _New:
        code = full_code(typed, self._need_project()["code"], None, by_sequence=False)
        return _New([(code, {}, "Episode", "")], first_for=(typed, then), kind="episode")

    async def _sequence_first(self, typed: str, episode: Row | None, then: str) -> _New:
        project = self._need_project()["code"]
        if self._episodic and episode is None:
            raise Unanswered(
                f"I can't find sequence {typed} in {project}. If it is a new one, write which episode it goes into, such as “create sequence {typed} in episode E001”."
                + await self._some("episode")
            )
        inside = bool(episode) and await self._numbered_in_episodes([typed])
        code = full_code(typed, project, episode["code"] if episode else None, by_sequence=inside)
        where = f" in {episode['code']}" if episode else ""
        data = {"episode_id": episode["id"]} if episode else {}
        return _New([(code, data, f"Sequence{where}", "")], where, first_for=(typed, then), kind="sequence")

    async def _which_episode(self, them: str) -> str:
        project = self._need_project()["code"]
        there = await self._some("episode")
        if not there:
            return f"{project} has no episodes yet, and a sequence needs one. Make it first, such as “create episode E001”."
        return f"Which episode should the {them} go into?{there}"

    async def _numbered_in_episodes(self, codes: list[str]) -> bool:
        """Whether this project's sequences carry their episode's code (MUS_100_001)."""
        project = self._need_project()
        rows = (await self._api.get("sequences/", project_id=project["id"], page_size=PAGE))["results"]
        episodes = {row["id"]: row["code"] for row in await self._every("episodes/", project_id=project["id"])}
        return self._carried([(row["code"], episodes.get(row.get("episode_id"))) for row in rows], codes)

    async def _numbered_in_sequences(self, sequence: Row | None, codes: list[str]) -> bool:
        """
        Whether this project's shots carry their sequence's code (MUS_100_001_0010): as in this one, else as elsewhere.

        Without a ``sequence`` it is a new one, which holds no shots yet.
        """
        project = self._need_project()["id"]
        pairs: list[tuple[str, str | None]] = []
        for params in [*([{"sequence_id": sequence["id"]}] if sequence else []), {}]:
            rows = (await self._api.get("shots/", project_id=project, **params, page_size=PAGE))["results"]
            if pairs := [(row["code"], row["sequence_code"]) for row in rows if row.get("sequence_code")]:
                break
        return self._carried(pairs, codes)

    def _carried(self, pairs: list[tuple[str, str | None]], codes: list[str]) -> bool:
        """
        Whether most codes start with their parent's, in (code, parent's code). The project's own start does not count.

        Where there are none yet, a bare number does: "0010" is in every sequence, so alone it would be taken after one.
        """
        start = f"{self._need_project()['code'].upper()}_"
        within = [(one.upper().removeprefix(start), up.upper().removeprefix(start)) for one, up in pairs if up]
        if not within:
            return all(code.isdigit() for code in codes)
        return sum(one.startswith(f"{up}_") for one, up in within) * 2 > len(within)

    async def _new_tasks(self, text: str, _: CreateMany) -> _New:
        read = making("task", text)
        catalog = await self._kinds_of_task()
        read, named = await self._named_assets(read, catalog)
        types = self._types(read, catalog)
        if read.these and not read.codes and not read.spans:
            about = [("shot", row) for row in await self._shown_before("shot")]
        else:
            about = named if named and not read.codes and not read.spans else [*named, *await self._about(read)]
        if len(about) * len(types) > 4 * MOST:
            raise Unanswered(f"That is {len(about) * len(types):,} tasks, and I can make {MOST} at a time.")
        items = await self._task_items(about, types)
        where = f" on {about[0][1]['code']}" if len(about) == 1 else ""
        link = (KINDS[about[0][0]].page + str(about[0][1]["id"]), about[0][1]["code"]) if where else None
        return _New(items, where, link)

    async def _task_items(self, about: list[tuple[str, Row]], types: list[Row]) -> list[tuple[str, Row, str, str]]:
        """A task of each of ``types`` on each record. One whose id is no text does not exist yet, so it has none."""
        project = self._need_project()

        async def its_tasks(row: Row) -> list[Row]:
            if not isinstance(row["id"], str):
                return []
            return await self._every("tasks/", project_id=project["id"], entity_id=row["id"])

        pages = await asyncio.gather(*(its_tasks(row) for _, row in about))
        items = []
        for (kind, row), tasks in zip(about, pages, strict=True):
            has = {str(task.get("task_type_id")): task["code"] for task in tasks}
            for one in types:
                code = _UNSAFE.sub("-", f"{row['code']}_{one['code']}".upper()).strip("-_")[:_TASK_CODE]
                code = full_code(code, project["code"], None, by_sequence=False)
                data = {
                    "title": one["name"],
                    "entity_type": KINDS[kind].label,
                    "entity_id": row["id"],
                    "task_type_id": one["id"],
                }
                there = has.get(str(one["id"]))
                why = f"{row['code']} already has a {one['name']} task, {there}." if there else ""
                items.append((code, data, f"{one['name']} on {row['code']}", why))
        return items

    async def _named_assets(self, read: Making, catalog: list[Row]) -> tuple[Making, list[tuple[str, Row]]]:
        """ "A roto task for Castle Gate": assets are called by their name, which is no code."""
        rest: list[tuple[str, ...]] = []
        named: list[tuple[str, Row]] = []
        for group in read.rest:
            exact = [] if any(_type_called(word, catalog) for word in group) else (await self._look("asset", " ".join(group)))[0]  # fmt: skip
            if len(exact) == 1:
                named.append(("asset", exact[0]))
            else:
                rest.append(group)
        return replace(read, rest=tuple(rest)), named

    def _types(self, read: Making, catalog: list[Row]) -> list[Row]:
        types: list[Row] = []
        for group in read.rest:
            at = 0
            while at < len(group):
                for size in range(min(3, len(group) - at), 0, -1):
                    phrase = " ".join(group[at : at + size])
                    if found := _type_called(phrase, catalog):
                        types.append(found)
                        break
                else:
                    raise Unanswered(
                        f"StudioHub has no kind of task called “{group[at]}”. It has {', '.join(row['name'] for row in catalog[:25])}.",
                        beyond=True,
                    )
                at += size
        if not types:
            raise Unanswered("Which tasks should I make? Such as “comp and lighting tasks for SH010 and SH020”.")
        return list({row["id"]: row for row in types}.values())

    async def _about(self, read: Making) -> list[tuple[str, Row]]:
        if not read.codes and not read.spans:
            raise Unanswered(
                "Which shots or assets are the tasks for? Give their codes, or say “for all shots in SQ010”."
            )
        found = list(
            await asyncio.gather(*(self._exact(("shot", "asset", "sequence"), code) for code in read.codes[:MOST]))
        )
        for one in read.spans:
            shots = await self._between("shot", one)
            if not shots:
                raise Unanswered(f"I can't find any shots from {one.first} to {one.last}{self._in_project('shot')}.")
            found += [("shot", row) for row in shots]
        sequences = [row for kind, row in found if kind == "sequence"]
        if sequences and not read.shots_of:
            raise Unanswered(
                f"{sequences[0]['code']} is a sequence. For a task on every shot in it, say “for all shots in {sequences[0]['code']}”."
            )
        about = [one for one in found if one[0] != "sequence"]
        for sequence in sequences:
            rows = await self._every(
                "shots/", project_id=self._need_project()["id"], sequence_id=sequence["id"], ordering="code"
            )
            about += [("shot", row) for row in rows]
        if not about:
            raise Unanswered(f"There are no shots in {sequences[0]['code']}.")
        return list({row["id"]: (kind, row) for kind, row in about}.values())

    async def _new_assets(self, text: str, action: CreateMany) -> _New:
        names = names_in(action.names or "")
        for name in names:
            found = re.search(r"\W+".join(re.escape(word) for word in re.findall(r"\w+", name)), text, re.IGNORECASE)
            if not found:
                names = []
                break
            text = f"{text[: found.start()]} | {text[found.end() :]}"
        if not names:
            raise Unanswered("What should the assets be called? Such as “create the props Sword and Shield”.")
        read = making("asset", text)
        if read.spans or read.codes:
            raise Unanswered(
                f"I can't tell what “{(read.codes or [read.spans[0].first])[0]}” means here, so I prepared nothing."
            )
        if read.count and read.count != len(names):
            raise Unanswered(f"You asked for {read.count} assets and named {len(names)}. Which do you mean?")
        categories = [_category(word) or word for group in read.rest for word in _joined(group)]
        if unknown := [one for one in categories if one not in _CATEGORIES]:
            raise Unanswered(
                f"I can't tell what “{unknown[0]}” means here, so I prepared nothing. I can make assets with a name and a category.",
                beyond=True,
            )
        if len(set(categories)) != 1:
            raise Unanswered(
                f"Which category are they: {', '.join(_CATEGORIES)}? I can take one at a time.",
                beyond=len(set(categories)) > 1,
            )
        return _New(await self._asset_items(names, categories[0]))

    async def _asset_items(self, names: list[str], category: str) -> list[tuple[str, Row, str, str]]:
        types = (await self._api.get("platform/master-data/asset-types"))["results"]
        same = [row["id"] for row in types if row["status"] == "active" and plain(row["name"]) == plain(category)]
        start = f"{self._need_project()['code'].upper()}_"
        items = []
        for name in names:
            code = re.sub(r"[^A-Z0-9]+", "_", name.upper()).strip("_")
            data = {"name": name, "category": category, **({"asset_type_id": same[0]} if same else {})}
            items.append((code if code.startswith(start) else start + code, data, f"{name}, {category}", ""))
        return items


# -- words ------------------------------------------------------------------------------------------------------------


class _Phrases:
    """ "move these 3 tasks to Approved and assign them to Bo Rao"."""

    def __init__(self, which: str, then: str) -> None:
        self._which, self._then = which, then

    def ask(self, key: str, value: str) -> str:
        which, self._which = self._which, self._then
        match key:
            case "status":
                return f"move {which} to {value}"
            case "assignee_id":
                return f"assign {which} to {value}"
        return f"set the {'priority' if key == 'priority' else 'due date'} of {which} to {value}"


def _listed(values: Any, join: str = " · ") -> str:
    return join.join(values)


def _day_of(value: str | None) -> str | None:
    return day(date.fromisoformat(value[:10])) if value else None


def _left_out(left_out: list[tuple[str, str]]) -> str:
    if not left_out:
        return ""
    if len(left_out) == 1:
        return f" I left out {left_out[0][0]}: {left_out[0][1]}"
    return f" I left out {len(left_out)} more; the card says why."


def _all_refused(left_out: list[tuple[str, str]]) -> str:
    reasons = list(dict.fromkeys(reason for _, reason in left_out))
    if len(reasons) == 1:
        return f"I can't do that: {reasons[0]}"
    return "I can't do that. " + " ".join(f"{code}: {reason}" for code, reason in left_out[:5])


def _one_of(phrase: str, names: Sequence[str]) -> str | None:
    """The name meant: the whole of it, or the start of one only ("comp", "light")."""
    wanted = plain(phrase)
    exact = [name for name in names if plain(name) == wanted]
    starts = [name for name in names if plain(name).startswith(wanted)] if len(wanted) > 2 else []
    found = exact or starts
    return found[0] if len(found) == 1 else None


def _type_called(phrase: str, catalog: Sequence[Row]) -> Row | None:
    """The kind of task meant, by its code, else by its name."""
    by_code = [row for row in catalog if plain(row["code"]) == plain(phrase)]
    name = None if by_code else _one_of(phrase, [row["name"] for row in catalog])
    return next((row for row in by_code or catalog if by_code or row["name"] == name), None)


def _category(word: str) -> str | None:
    one = plain(word)
    return next((name for name in _CATEGORIES if one in {plain(name), f"{plain(name)}s"}), None)


def _joined(group: Sequence[str]) -> list[str]:
    """The words of a group, with "matte paintings" as one."""
    whole = " ".join(group)
    return [whole] if _category(whole) else list(group)
