"""
The user guide behind "how do I" questions: short pages in ``guide/``, and the question that picks one.

The model is shown the pages' titles and names one, or none. The answer is that page's own words, never text the model
writes, so it can't describe a button that is not there (``tests/test_guide.py`` checks every name in bold against the
web application). Matching the question's words against the pages was tried first and found the right page for 24 of
138 questions (``evals/how_to.py, WRITTEN_BY_MODEL``): people do not use the guide's words.

A page is ``## id | Title``, then ``also:`` (other words for it), ``needs:`` (StudioHub permission codes, all of them),
``open:`` (a page of StudioHub and its name), a blank line and the text: paragraphs, ``1.`` steps and ``-`` points.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from functools import cache
from pathlib import Path
from typing import Any, Literal

from studiohub_assistant.choose import Choice
from studiohub_assistant.model import ModelClient, ModelError
from studiohub_assistant.tools import Action, AskPerson, Decline, SearchHelp

PAGES = Path(__file__).parent / "guide"

BlockKind = Literal["text", "steps", "points"]
Block = tuple[BlockKind, list[str]]


@dataclass(frozen=True, slots=True)
class Topic:
    id: str
    title: str
    also: tuple[str, ...]
    needs: tuple[str, ...]
    link: str
    link_name: str
    blocks: tuple[Block, ...]


def _blocks(body: str) -> tuple[Block, ...]:
    blocks: list[Block] = []
    for part in re.split(r"\n\s*\n", body.strip()):
        kind: BlockKind = "text"
        lines = part.splitlines()
        if re.match(r"\d+\. ", lines[0]):
            kind, lines = "steps", [re.sub(r"^\d+\. ", "", line) for line in lines]
        elif lines[0].startswith("- "):
            kind, lines = "points", [line.removeprefix("- ") for line in lines]
        else:
            lines = [" ".join(lines)]
        blocks.append((kind, lines))
    return tuple(blocks)


def read_page(text: str) -> list[Topic]:
    topics = []
    for section in re.split(r"^## ", text, flags=re.M)[1:]:
        heading, _, rest = section.partition("\n")
        head, _, body = rest.partition("\n\n")
        id_, _, title = heading.partition(" | ")
        facts = dict(line.split(": ", 1) for line in head.splitlines())
        link, _, link_name = facts["open"].partition(" ")
        also, needs = (
            tuple(one.strip() for one in facts.get(key, "").split(",") if one.strip()) for key in ("also", "needs")
        )
        topics.append(Topic(id_, title, also, needs, link, link_name, _blocks(body)))
    return topics


@cache
def topics() -> tuple[Topic, ...]:
    return tuple(topic for path in sorted(PAGES.glob("*.md")) for topic in read_page(path.read_text("utf-8")))


NONE = "none"


@cache
def instructions() -> str:
    pages = "\n".join(f"- {topic.id}: {topic.title} ({', '.join(topic.also)})" for topic in topics())
    return f"""You choose the page of StudioHub's user guide that answers a question. StudioHub is a VFX and animation \
production tracking application; the person works in a studio that uses it.

Pages:
{pages}

Rules:
- Write the id of the one page that tells the person what they need to do or know.
- People rarely use the guide's words: go by what they want to get done.
- Write "{NONE}" when no page covers it: something StudioHub does not do, another application, or a detail no page has.

Write JSON: {{"page": "<id>"}}"""


def _schema() -> dict[str, Any]:
    page = {"type": "string", "enum": [*(topic.id for topic in topics()), NONE]}
    return {"type": "object", "properties": {"page": page}, "required": ["page"], "additionalProperties": False}


class NoPage(ModelError):
    """The model answered, but with no page on the list."""

    code = "no_choice"


async def pick(client: ModelClient, question: str) -> Topic | None:
    """The page that answers ``question``, or None when the guide has nothing on it."""
    reply = await client.ask(
        [{"role": "system", "content": instructions()}, {"role": "user", "content": question}],
        schema=_schema(),
        max_tokens=40,
    )
    try:
        page = json.loads(reply.text)["page"]
    except (ValueError, TypeError, KeyError) as error:
        raise NoPage("the model did not name a page") from error
    if page == NONE:
        return None
    found = next((topic for topic in topics() if topic.id == page), None)
    if found is None:
        raise NoPage("the model named a page that is not there")
    return found


async def look_up(client: ModelClient, choice: Choice, message: str, *, follows: bool) -> tuple[Action, Topic | None]:
    """
    The action to carry out, and the guide's page for it, if it needs one.

    The first choice takes many a "how do I" for something off the subject ("how do I set up 2FA?") or asks something
    back, so the guide is looked at then too (``docs/assistant/phase-5-guide-verification.md``). A page turns a refusal
    into an answer; a question stays, with the page beside it. One the checks asked for a missing value needs no page.
    """
    action = choice.action
    if isinstance(action, SearchHelp):
        # A follow-up ("and from a folder?") is only clear with the subject the model gave it.
        return action, await pick(client, f"{message}\n({action.query})" if follows else message)
    if isinstance(action, Decline):
        page = await pick(client, message)
        return (SearchHelp(action="search_help", query=message[:200]), page) if page else (action, None)
    if isinstance(action, AskPerson) and choice.replaced is None:
        return action, await pick(client, message)
    return action, None
