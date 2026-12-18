"""Phase 4: a change is offered as a card, and made only by the asker's Confirm, once, if the record still matches."""

from __future__ import annotations

import json
import sqlite3
from datetime import UTC, datetime, timedelta

import httpx
import pytest
from starlette.testclient import TestClient

from tests.fake_studiohub import BO, MIRAGE, _id
from tests.test_app import Site, ask, sign

STATUS = {"action": "set_task_status", "task": "SH010_COMP", "status": "Pending Review"}
ASSIGN = {"action": "assign_task", "task": "SH020_FX", "person": "Bo"}
TIME = {"action": "log_time", "task": "SH010_COMP", "hours": 2, "note": None}
NOTE = {"action": "add_note", "record": "SH010_COMP", "text": "edges are soft on the left"}
TASK = f"/api/v1/tasks/{_id(11)}/"


def confirm(client: TestClient, proposal: str, who: str = "ana") -> httpx.Response:
    return client.post(f"/assistant/v1/changes/{proposal}/confirm", headers=sign(who))


def task(site: Site, number: int) -> dict:
    return next(row for row in site.hub.data["tasks"] if row["id"] == _id(number))


def test_a_status_change_is_offered_then_made_once_on_confirm(tmp_path):
    site = Site(tmp_path, STATUS)
    with TestClient(site.app) as client:
        offered = ask(client, "move SH010_COMP to pending review")
        card = offered["answer"]["card"]
        assert offered["answer"]["text"] == "Shall I move SH010_COMP from In Progress to Pending Review?"
        assert card["rows"] == [["Status", "In Progress", "Pending Review"]] and card["state"] == "offered"
        assert site.hub.writes == [], "nothing is written before Confirm"
        done = confirm(client, offered["proposal_id"])
        assert done.status_code == 200
        assert done.json()["answer"]["card"] | {} == {
            **card,
            "state": "done",
            "result": "SH010_COMP is now Pending Review.",
        }
        assert site.hub.writes == [("PATCH", TASK, {"status": "Pending Review"})]
        # A second press, a second tab or a retried request: where the first ended, and nothing more is written.
        again = confirm(client, offered["proposal_id"])
        assert again.status_code == 200 and again.json() == done.json()
        assert len(site.hub.writes) == 1
        assert sum(request.method == "PATCH" for request in site.hub.requests) == 1


def test_time_is_logged_for_the_day_the_person_wrote(tmp_path):
    # The model has no field for the day and copies it into the note (2026-12-18): it was logged for today.
    site = Site(tmp_path, {**TIME, "note": "yesterday"}, {**TIME, "note": "last week"}, {**TIME, "note": "monday"})
    today = datetime.now(UTC).date()
    with TestClient(site.app) as client:
        offered = ask(client, "log 2 hours on SH010_COMP yesterday")
        day = today - timedelta(days=1)
        shown = f"{day:%a} {day.day} {day:%b %Y}"
        assert offered["answer"]["text"] == f"Shall I log 2 hours on SH010_COMP for {shown}?"
        assert offered["answer"]["card"]["rows"] == [["Hours", None, "2"], ["Date", None, shown]]
        done = confirm(client, offered["proposal_id"]).json()["answer"]["card"]
        assert done["result"] == f"Logged 2 hours on SH010_COMP for {shown}."
        assert site.hub.writes == [
            ("POST", "/api/v1/timelogs/", {"task_id": _id(11), "duration_hours": "2.00", "date": day.isoformat()})
        ]
        asked = ask(client, "log 2 hours on SH010_COMP last week")
        assert asked["answer"]["text"].startswith("Which day should I log 2 hours on SH010_COMP for?")
        assert asked["answer"]["card"] is None and "proposal_id" not in asked
        # The answer to that question, a weekday that is not today's.
        name = f"{today - timedelta(days=3):%A}"
        offered = ask(client, name, conversation_id=asked["conversation_id"])
        confirm(client, offered["proposal_id"])
        assert site.hub.writes[-1][2]["date"] == (today - timedelta(days=3)).isoformat()


def test_assigning_logging_time_and_a_note(tmp_path):
    site = Site(tmp_path, ASSIGN, TIME, NOTE)
    with TestClient(site.app) as client:
        assign = ask(client, "assign SH020_FX to Bo")
        assert assign["answer"]["card"]["rows"] == [["Assigned to", "Nobody", "Bo Rao"]]
        assert confirm(client, assign["proposal_id"]).json()["answer"]["card"]["result"] == "SH020_FX is now assigned to Bo Rao."  # fmt: skip
        assert task(site, 15)["assignee_id"] == BO

        time = ask(client, "log 2 hours on SH010_COMP")
        assert time["answer"]["text"] == "Shall I log 2 hours on SH010_COMP for today?"
        assert confirm(client, time["proposal_id"]).json()["answer"]["card"]["state"] == "done"

        note = ask(client, "add a note on SH010_COMP: edges are soft on the left")
        assert (
            confirm(client, note["proposal_id"]).json()["answer"]["card"]["result"] == "Added the note to SH010_COMP."
        )
    today = datetime.now(UTC).date().isoformat()
    assert site.hub.writes[1:] == [
        ("POST", "/api/v1/timelogs/", {"task_id": _id(11), "duration_hours": "2.00", "date": today}),
        ("POST", f"/api/organizations/projects/{MIRAGE}/notes/", {
            "subject": "edges are soft on the left", "body": "", "category": "General", "task_id": _id(11),
            "links": [{"entity_type": "Shot", "entity_id": _id(1)}],
        }),
    ]  # fmt: skip


def test_another_person_cannot_confirm_and_a_made_up_id_is_gone(tmp_path):
    site = Site(tmp_path, STATUS)
    site.hub.people["bo"]["sees"].add(MIRAGE)
    with TestClient(site.app) as client:
        offered = ask(client, "move SH010_COMP to pending review")
        stolen = confirm(client, offered["proposal_id"], who="bo")
        assert stolen.status_code == 404 and stolen.json() == {"error": "gone"}
        assert confirm(client, "x" * 32).status_code == 404
        assert confirm(client, "../../etc").status_code == 404
        assert site.hub.writes == []
        # The asker still can: Bo's attempt used nothing up.
        assert confirm(client, offered["proposal_id"]).json()["answer"]["card"]["state"] == "done"


def test_a_card_older_than_ten_minutes_is_expired(tmp_path):
    site = Site(tmp_path, STATUS)
    with TestClient(site.app) as client:
        offered = ask(client, "move SH010_COMP to pending review")
        old = (datetime.now(UTC) - timedelta(minutes=11)).isoformat(timespec="seconds")
        with sqlite3.connect(site.file) as db:
            db.execute("UPDATE proposal SET created_at = ?", (old,))
        late = confirm(client, offered["proposal_id"])
        assert late.status_code == 410 and late.json() == {"error": "expired"}
        assert site.hub.writes == []


def test_the_proposal_id_never_reaches_the_conversation_or_the_model(tmp_path):
    site = Site(tmp_path, STATUS, {"action": "list_tasks"})
    with TestClient(site.app) as client:
        offered = ask(client, "move SH010_COMP to pending review")
        proposal = offered["proposal_id"]
        kept = client.get(f"/assistant/v1/conversations/{offered['conversation_id']}", headers=sign("ana")).text
        assert proposal not in kept and json.loads(kept)["messages"][0]["answer"]["card"]["state"] == "offered"
        ask(client, "and the tasks", conversation_id=offered["conversation_id"])
        assert proposal not in json.dumps(site.asked)
        # What the record says never reaches the model either: only the person's words and the actions chosen.
        assert "In Progress" not in json.dumps(site.asked[-1][1:])


def test_a_record_that_changed_first_is_not_written_and_a_new_card_is_offered(tmp_path):
    site = Site(tmp_path, STATUS)
    with TestClient(site.app) as client:
        offered = ask(client, "move SH010_COMP to pending review")
        task(site, 11)["status"] = "Retake"  # somebody else, meanwhile
        changed = confirm(client, offered["proposal_id"]).json()
        assert site.hub.writes == []
        assert changed["answer"]["text"] == (
            "SH010_COMP changed since I asked, so nothing was changed. Shall I move SH010_COMP from Retake to Pending Review?"
        )
        assert changed["answer"]["card"]["rows"] == [["Status", "Retake", "Pending Review"]]
        assert changed["proposal_id"] != offered["proposal_id"]
        assert confirm(client, changed["proposal_id"]).json()["answer"]["card"]["state"] == "done"
        assert site.hub.writes == [("PATCH", TASK, {"status": "Pending Review"})]


def test_studiohub_refusing_is_said_in_its_words_and_never_retried(tmp_path):
    site = Site(tmp_path, STATUS)
    site.hub.refuse[TASK.removeprefix("/api/v1/")] = httpx.Response(
        403, json={"detail": "You may change only tasks assigned to you.", "error": {"code": "not_your_task"}}
    )
    with TestClient(site.app) as client:
        offered = ask(client, "move SH010_COMP to pending review")
        card = confirm(client, offered["proposal_id"]).json()["answer"]["card"]
        assert card["state"] == "refused"
        assert card["result"] == "StudioHub refused: You may change only tasks assigned to you."
        assert sum(request.method == "PATCH" for request in site.hub.requests) == 1


@pytest.mark.parametrize(("made", "state"), [(True, "done"), (False, "unknown")])
def test_a_lost_answer_is_read_back_never_sent_again(tmp_path, made, state):
    site = Site(tmp_path, STATUS)
    site.hub.lose[TASK.removeprefix("/api/v1/")] = made
    with TestClient(site.app) as client:
        offered = ask(client, "move SH010_COMP to pending review")
        card = confirm(client, offered["proposal_id"]).json()["answer"]["card"]
        assert card["state"] == state
        assert sum(request.method == "PATCH" for request in site.hub.requests) == 1
        if not made:
            assert card["result"].startswith(
                "StudioHub did not answer, so I can't tell whether SH010_COMP was changed."
            )


def test_a_lost_answer_to_a_new_note_is_said_unknown(tmp_path):
    site = Site(tmp_path, NOTE)
    site.hub.lose[f"/api/organizations/projects/{MIRAGE}/notes/"] = True
    with TestClient(site.app) as client:
        offered = ask(client, "add a note on SH010_COMP: edges are soft on the left")
        assert confirm(client, offered["proposal_id"]).json()["answer"]["card"]["state"] == "unknown"
        assert len(site.hub.writes) == 1


def test_cancel_writes_nothing_and_the_card_cannot_be_confirmed_after(tmp_path):
    site = Site(tmp_path, STATUS)
    with TestClient(site.app) as client:
        offered = ask(client, "move SH010_COMP to pending review")
        cancelled = client.post(f"/assistant/v1/changes/{offered['proposal_id']}/cancel", headers=sign("ana"))
        assert cancelled.json()["answer"]["card"]["state"] == "cancelled"
        assert confirm(client, offered["proposal_id"]).json()["answer"]["card"]["state"] == "cancelled"
        kept = client.get(f"/assistant/v1/conversations/{offered['conversation_id']}", headers=sign("ana")).json()
        assert kept["messages"][0]["answer"]["card"]["state"] == "cancelled"
    assert site.hub.writes == []


@pytest.mark.parametrize(
    ("action", "text"),
    [
        (STATUS, "You can't change tasks in StudioHub, so I can't do it for you."),
        (ASSIGN, "You can't assign tasks in StudioHub, so I can't do it for you."),
        (TIME, "You can't log time in StudioHub, so I can't do it for you."),
        (NOTE, "You can't add notes in StudioHub, so I can't do it for you."),
    ],
)
def test_no_card_for_a_change_the_persons_permissions_exclude(tmp_path, action, text):
    site = Site(tmp_path, action)
    words = {"set_task_status": "move SH010_COMP to pending review", "assign_task": "assign SH020_FX to Bo",
             "log_time": "log 2 hours on SH010_COMP", "add_note": "add a note on SH010_COMP: edges are soft on the left"}  # fmt: skip
    with TestClient(site.app) as client:
        answer = ask(client, words[action["action"]], who="bo")
        assert answer["answer"]["text"] == text and answer["answer"]["card"] is None and "proposal_id" not in answer


def test_no_card_when_it_is_already_so(tmp_path):
    site = Site(tmp_path, {**STATUS, "status": "In Progress"})
    with TestClient(site.app) as client:
        answer = ask(client, "move SH010_COMP to in progress")
        assert answer["answer"]["text"] == "SH010_COMP is already In Progress." and "proposal_id" not in answer


def test_a_hidden_task_gets_no_card(tmp_path):
    site = Site(tmp_path, {**STATUS, "task": "GO010_COMP"})
    site.hub.people["bo"]["permissions"].append("task.update")
    with TestClient(site.app) as client:
        answer = ask(client, "move GO010_COMP to pending review", who="bo")
        assert answer["answer"]["text"] == "I can't find task GO010_COMP in MIRAGE."
        assert "proposal_id" not in answer and site.hub.writes == []


def test_a_change_is_logged_without_its_values(tmp_path, caplog):
    site = Site(tmp_path, NOTE)
    with TestClient(site.app) as client, caplog.at_level("INFO", logger="assistant"):
        offered = ask(client, "add a note on SH010_COMP: edges are soft on the left")
        confirm(client, offered["proposal_id"])
    lines = [json.loads(record.getMessage()) for record in caplog.records if "change" in record.getMessage()]
    assert lines[-1] == {"event": "change", "person": lines[-1]["person"], "action": "add_note", "outcome": "done"}
    assert "edges" not in caplog.text and "SH010" not in caplog.text


def test_a_proposal_still_being_carried_out_is_not_carried_out_again(tmp_path):
    site = Site(tmp_path, STATUS)
    with TestClient(site.app) as client:
        offered = ask(client, "move SH010_COMP to pending review")
        with sqlite3.connect(site.file) as db:
            db.execute("UPDATE proposal SET used_at = created_at")  # the first press, not finished yet
        busy = confirm(client, offered["proposal_id"])
        assert busy.status_code == 409 and busy.json() == {"error": "used"}
        assert site.hub.writes == []
