"""
The user guide: it parses, it names only what is on the screens, and a "how do I" question is answered with a page of it.

The checks against the web application read its source, so a renamed button fails here until the guide follows.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest
from starlette.testclient import TestClient

from evals.how_to import HOW_TO, WRITTEN_BY_MODEL
from studiohub_assistant import guide
from studiohub_assistant.model import Queue
from tests.test_app import MINE, Site, ask

ROOT = Path(__file__).resolve().parents[2]
WEB = ROOT / "frontend/src"
HELP = {"action": "search_help", "query": "submit an image sequence"}

# Names the screens put together from parts: the part that is written in the source, and the file it is in.
COMPOSED = {
    "New leave request": ("noun: 'leave request'", "modules/scheduling/records.tsx"),
    "New playlist": ("noun: 'playlist'", "modules/production/review/playlists.tsx"),
    "New episode": ("noun: 'episode'", "modules/production/structure/lists.tsx"),
    "New sequence": ("noun: 'sequence'", "modules/production/structure/lists.tsx"),
    "New task": ("noun: 'task'", "modules/production/work/tasks.tsx"),
    "New shot": ("noun: 'shot'", "modules/production/work/shots.tsx"),
    "New token": ("noun: 'token'", "modules/identity/account/TokensPage.tsx"),
    "Bulk add tasks": ("Bulk add {spec.plural}", "modules/production/bulk/StagedBulkAdd.tsx"),
    "Bulk add": ("Bulk add {spec.plural}", "modules/production/bulk/StagedBulkAdd.tsx"),
    "Validate & Resolve": ("Validate &amp; Resolve", "modules/production/bulk/StagedBulkManager.tsx"),
    "Execute Bulk Operation": ("Execute Bulk Operation (", "shared/components/bulk/BulkOperationPreview.tsx"),
    "Pass to": ("`Pass to ${receiver.name}", "modules/production/review/VersionDecision.tsx"),
    "Send notes to artists": ("`Send notes to artists (${waiting})`", "modules/production/review/DailiesPage.tsx"),
    "Sign in": ('QPushButton("Sign in")', "../../dcc/studiohub_panel/panel.py"),
}


@pytest.fixture(scope="module")
def web() -> str:
    """The screens' source without their tests and comments: a name in a comment is not on the screen."""
    files = [
        path
        for path in WEB.rglob("*.ts*")
        if "__tests__" not in path.parts and "test" not in path.relative_to(WEB).parts[0]
    ]
    text = "\n".join(path.read_text("utf-8") for path in files)
    return re.sub(r"/\*.*?\*/", "", text, flags=re.S)


def named(topic: guide.Topic) -> set[str]:
    return {name for _, lines in topic.blocks for line in lines for name in re.findall(r"\*\*(.+?)\*\*", line)}


def test_every_page_is_whole():
    pages = guide.topics()
    assert len({page.id for page in pages}) == len(pages) == 49
    for page in pages:
        assert page.title and page.also and page.blocks and page.link_name, page.id
        assert all(kind != "text" or len(lines) == 1 for kind, lines in page.blocks), page.id
        assert all(line.count("**") % 2 == 0 for _, lines in page.blocks for line in lines), page.id


@pytest.mark.parametrize("topic", guide.topics(), ids=lambda topic: topic.id)
def test_a_page_names_only_what_is_on_the_screens(topic, web):
    for name in sorted(named(topic)):
        if name in COMPOSED:
            part, file = COMPOSED[name]
            assert part in (WEB / file).read_text("utf-8"), name
            continue
        # As the text of an element, or as a string.
        shown = re.escape(name).replace("\\ ", r"\s+").replace("'", "(?:'|\\\\'|&apos;|’)")
        assert re.search(rf"(?:>|^|['\"`])\s*{shown}\s*(?:<|$|['\"`{{])", web, flags=re.M), (
            f"{topic.id}: {name!r} is on no screen"
        )


@pytest.mark.parametrize("topic", guide.topics(), ids=lambda topic: topic.id)
def test_a_page_opens_a_page_of_the_application(topic, web):
    assert f"'{topic.link}'" in web or f'"{topic.link}"' in web, topic.link


def test_the_codes_are_studiohubs():
    backend = "\n".join(path.read_text("utf-8") for path in (ROOT / "backend/apps").rglob("constants/*.py"))
    commands = (ROOT / "backend/apps/core/management/commands/init_platform.py").read_text("utf-8")
    for code in {code for topic in guide.topics() for code in topic.needs}:
        area, _, action = code.rpartition(".")
        assert f'"{code}"' in backend + commands or (area in commands and action in commands), code


def test_the_questions_name_pages_that_exist():
    known = {topic.id for topic in guide.topics()} | {None}
    assert {page for _, page in HOW_TO} <= known
    assert {page for _, pages in WRITTEN_BY_MODEL for page in pages} <= known


def test_a_how_to_question_is_answered_with_the_guides_own_words(tmp_path):
    site = Site(tmp_path, HELP, {"page": "submit-sequence"})
    with TestClient(site.app) as client:
        answer = ask(client, "how do I submit an image sequence?")["answer"]
    page = next(topic for topic in guide.topics() if topic.id == "submit-sequence")
    assert answer["text"] == page.title and answer["answered"]
    assert [kind for kind, _ in answer["guide"]][-2:] == ["steps", "text"]
    first, second = site.asked
    assert first[-1] == second[-1] == {"role": "user", "content": "how do I submit an image sequence?"}
    assert first[0]["content"] != second[0]["content"], "the page is a question of its own"
    assert site.hub.writes == []


def test_a_page_beyond_the_persons_roles_says_so_and_has_no_link(tmp_path):
    site = Site(tmp_path, HELP, {"page": "give-role"}, HELP, {"page": "statuses"})
    with TestClient(site.app) as client:
        locked = ask(client, "how do I give someone a role")["answer"]
        own = ask(client, "what does retake mean")["answer"]
    assert locked["guide"][0] == [
        "text",
        ["Your roles don't include this, so you may not see these buttons. An administrator can change that."],
    ]
    assert locked["link"] is None and locked["answered"]
    assert (own["link"], own["link_name"]) == ("/my-work", "My Work")


def test_nothing_in_the_guide_is_said_plainly(tmp_path):
    site = Site(tmp_path, HELP, {"page": "none"})
    with TestClient(site.app) as client:
        answer = ask(client, "how do I print a call sheet")["answer"]
    assert answer["text"] == "The user guide has nothing on that yet. Your lead or coordinator may know."
    assert answer["guide"] == [] and not answer["answered"]


@pytest.mark.parametrize("said", [{"page": "made-up"}, {"topic": "submit"}, ["submit"]])
def test_a_page_that_is_not_there_is_an_error_not_an_answer(tmp_path, said):
    site = Site(tmp_path, HELP, said)
    with TestClient(site.app) as client:
        assert ask(client, "how do I submit") == {"error": "no_choice"}


def test_a_follow_up_carries_its_subject(tmp_path):
    site = Site(
        tmp_path,
        HELP,
        {"page": "submit-sequence"},
        {**HELP, "query": "submit from storage"},
        {"page": "submit-storage"},
    )
    with TestClient(site.app) as client:
        first = ask(client, "how do I submit an image sequence?")
        ask(client, "and from the server?", conversation_id=first["conversation_id"])
    assert site.asked[-1][-1]["content"] == "and from the server?\n(submit from storage)"


def test_other_questions_ask_the_model_once(tmp_path):
    site = Site(tmp_path, MINE)
    with TestClient(site.app) as client:
        answer = ask(client, "my tasks")["answer"]
    assert len(site.asked) == 1 and answer["guide"] == []


def test_a_refusal_gives_way_to_a_page_and_stays_without_one(tmp_path):
    decline = {"action": "decline"}
    site = Site(tmp_path, decline, {"page": "two-factor"}, decline, {"page": "none"})
    with TestClient(site.app) as client:
        found = ask(client, "how do I set up 2FA properly?")["answer"]
        refused = ask(client, "what is the capital of France?")["answer"]
    assert found["text"] == "Use two-factor authentication" and found["guide"] and found["answered"]
    assert refused["text"] == "I can only help with StudioHub and the work tracked in it." and refused["guide"] == []


def test_a_question_back_stays_with_the_page_beside_it(tmp_path):
    back = {"action": "ask_person", "question": "Which queue do you mean?"}
    site = Site(tmp_path, back, {"page": "statuses"}, back, {"page": "none"})
    with TestClient(site.app) as client:
        beside = ask(client, "why is my task back in retake")["answer"]
        alone = ask(client, "hm")["answer"]
    assert beside["text"] == alone["text"] == "Which queue do you mean?"
    assert beside["guide_title"] == "What the statuses mean" and beside["guide"] and not beside["answered"]
    assert alone["guide_title"] is None and alone["guide"] == []


def test_a_missing_value_is_asked_for_without_the_guide(tmp_path):
    # The person wrote no hours: the checks turn the model's choice into a question, and the model is asked once.
    site = Site(tmp_path, {"action": "log_time", "task": "SH010_COMP", "hours": 2, "note": None})
    with TestClient(site.app) as client:
        answer = ask(client, "log my time on SH010_COMP")["answer"]
    assert len(site.asked) == 1 and answer["text"].endswith("?") and answer["guide"] == []


def test_asking_the_model_twice_takes_one_turn(tmp_path, monkeypatch):
    # Otherwise a person who has waited is sent to the back of the queue, or told "busy", half way through.
    turns = []
    queue = Queue.turn
    monkeypatch.setattr(Queue, "turn", lambda self, moved: (turns.append(1), queue(self, moved))[1])
    site = Site(tmp_path, {"action": "search_help", "query": "log time"}, {"page": "statuses"})
    with TestClient(site.app) as client:
        assert ask(client, "what do the statuses mean?")["answer"]["guide"]
    assert len(site.asked) == 2 and len(turns) == 1
