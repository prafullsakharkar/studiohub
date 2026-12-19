"""One card for several records, and for new ones: what it lists, what it leaves out, and what Confirm sends."""

from __future__ import annotations

import json

import pytest
from starlette.testclient import TestClient

from studiohub_assistant import follow
from tests.fake_studiohub import ANA, BO, MIRAGE, _id, _task
from tests.test_app import Site, ask, sign
from tests.test_changes import confirm, task

UPDATE, CREATE = "/api/v1/tasks/bulk-update/", "/api/v1/{}/bulk-create/"
EVERY = [
    "assistant.use",
    "task.update",
    "shot.update",
    "task.create",
    "shot.create",
    "asset.create",
    "sequence.create",
    "episode.create",
]


def many(**values) -> dict:
    return {"action": "change_many", "kind": "task", **values}


def new(kind: str, names: str | None = None) -> dict:
    return {"action": "create_records", "kind": kind, "names": names}


def site(tmp_path, *answers) -> Site:
    tmp_path.mkdir(exist_ok=True)
    made = Site(tmp_path, *answers)
    made.hub.people["ana"]["permissions"] = EVERY
    return made


def asked(tmp_path, words: str, action: dict, change=None) -> tuple[Site, dict]:
    """One question, and nothing written by asking it."""
    one = site(tmp_path, action)
    if change:
        change(one.hub)
    with TestClient(one.app) as client:
        answer = ask(client, words)["answer"]
    assert one.hub.writes == []
    return one, answer


def listed(answer: dict) -> list[str]:
    return [row[0] for row in (answer["card"] or {"rows": []})["rows"]]


def test_one_card_lists_every_task_and_confirm_sends_them_once(tmp_path):
    one = site(tmp_path, many(status="Pending Review"))
    with TestClient(one.app) as client:
        offered = ask(client, "set SH010_COMP and SH010_FX to pending review")
        card = offered["answer"]["card"]
        assert offered["answer"]["text"] == "Shall I move these 2 tasks to Pending Review?"
        assert card["rows"] == [
            ["SH010_COMP", "In Progress", "Pending Review"],
            ["SH010_FX", "Not Started", "Pending Review"],
        ]
        assert one.hub.writes == []
        done = confirm(client, offered["proposal_id"]).json()["answer"]["card"]
        assert (done["state"], done["result"]) == ("done", "2 tasks are now Pending Review.")
        items = [{"id": _id(n), "status": "Pending Review"} for n in (11, 13)]
        assert one.hub.writes == [
            ("POST", UPDATE, {"project_id": MIRAGE, "items": items, "dry_run": False, "atomic": True})
        ]
        confirm(client, offered["proposal_id"])
        assert len(one.hub.writes) == 1, "a second press writes nothing"
    assert task(one, 11)["status"] == task(one, 13)["status"] == "Pending Review"


@pytest.mark.parametrize(
    ("words", "new", "codes", "text"),
    [
        ("assign all unassigned fx tasks in SQ010 to Bo", {"person": "Bo"}, ["SH020_FX"], "Shall I assign SH020_FX to Bo Rao?"),
        ("assign all comp tasks to Bo", {"person": "Bo"}, ["SH010_COMP", "SH020_COMP"], "Shall I assign 2 Compositing tasks in MIRAGE to Bo Rao?"),
        ("set the priority of Ana's and Bo Rao's tasks to high", {"priority": "High"}, ["SH010_COMP", "SH010_FX", "SH010_LGT", "SH020_COMP"], None),
        ("make all my tasks critical", {"priority": "Critical"}, ["SH010_COMP", "SH020_COMP"], None),
        ("move all of Bo's fx tasks to in progress", {"status": "In Progress"}, ["SH010_FX"], None),
        ("mark all my comp tasks as ready for review", {"status": "Pending Review"}, ["SH010_COMP", "SH020_COMP"], None),
        ("Please set the following tasks in progress: SH010_FX, SH020_FX", {"status": "In Progress"}, ["SH010_FX", "SH020_FX"], None),
        ("bulk update SH010_FX and SH020_FX to in progress", {"status": "In Progress"}, ["SH010_FX", "SH020_FX"], None),
        ("due date for SH010_FX and SH020_FX should be 5 Jan 2030", {"due": "5 Jan 2030"}, ["SH010_FX", "SH020_FX"], None),
        ("all FX tasks in this project should go to Ana", {"person": "Ana"}, ["SH010_FX", "SH020_FX"], None),
        ("set every task on SH010 to high", {"priority": "High"}, ["SH010_COMP", "SH010_FX", "SH010_LGT"], None),
        ("set tasks on SH010 to SH020 to high", {"priority": "High"}, ["SH010_COMP", "SH010_FX", "SH010_LGT", "SH020_COMP", "SH020_FX"], None),
        ("set all unfinished tasks in SQ010 to high", {"priority": "High"}, ["SH010_COMP", "SH010_FX", "SH020_COMP", "SH020_FX"], None),
        ("move all in progress or retake tasks to pending review", {"status": "Pending Review"}, ["SH010_COMP", "SH020_COMP"], None),
    ],
)  # fmt: skip
def test_the_tasks_described_are_the_ones_listed(tmp_path, words, new, codes, text):
    _, answer = asked(tmp_path, words, many(**new))
    assert listed(answer) == codes and (text is None or answer["text"] == text)


@pytest.mark.parametrize(
    ("words", "new", "says"),
    [
        ("approve all blue tasks", {"status": "Approved"}, "I can't tell what “blue” means here"),
        ("assign SH010_COMP and SH010_FX to nobody", {"person": "nobody"}, "not take them off one"),
        ("approve SH010_COMP but not SH010_FX", {"status": "Approved"}, "I can't leave something out of a change yet"),
        (
            "approve only SH010_COMP, not SH010_FX",
            {"status": "Approved"},
            "I can't tell what “not” means here",
        ),
        ("approve several comp tasks", {"status": "Approved"}, "I can't tell what “several” means here"),
        ("approve SH010_COMP and SH010_FX sideways", {"status": "Approved"}, "I can't tell what “sideways” means here"),
        ("approve the first comp task", {"status": "Approved"}, "I can't tell what “first” means here"),
        ("approve all comp tasks except SH010_COMP", {"status": "Approved"}, "can't leave something out"),
        ("approve SH010_COMP and SH099_COMP", {"status": "Approved"}, "I can't find SH099_COMP in MIRAGE"),
        ("approve SH010_COMP and all fx tasks", {"status": "Approved"}, "You named SH010_COMP and also described"),
        ("don't approve SH010_COMP and SH010_FX", {"status": "Approved"}, "I changed nothing"),
        ("approve all roto tasks", {"status": "Approved"}, "There are no Roto tasks in MIRAGE to change."),
        ("assign all comp tasks to Priya", {"person": "Priya"}, "I don't know anyone called Priya"),
        ("set all approved tasks to approved", {"status": "Approved"}, "already set that way"),
    ],
)
def test_what_is_not_understood_is_said_and_nothing_is_offered(tmp_path, words, new, says):
    _, answer = asked(tmp_path, words, many(**new))
    assert says in answer["text"] and answer["card"] is None


def test_a_kind_of_task_is_known_where_it_is_no_department(tmp_path):
    def typed(hub):
        hub.data["tasks"][4].update(code="SH020_ROTO", task_type_id=_id(403), department="Paint")

    _, answer = asked(tmp_path, "assign all comp and roto tasks on SH020 to Bo", many(person="Bo"), typed)
    assert listed(answer) == ["SH020_COMP", "SH020_ROTO"]
    assert answer["text"] == "Shall I assign 2 Compositing and Roto tasks on SH020 in MIRAGE to Bo Rao?"


def test_without_the_right_nothing_is_looked_up(tmp_path):
    _, answer = asked(
        tmp_path, "set SH010_COMP and SH010_FX to approved", many(status="Approved"),
        lambda hub: hub.people["ana"].update(permissions=["assistant.use"]),
    )  # fmt: skip
    assert answer["text"] == "You can't change tasks in StudioHub, so I can't do it for you."


def test_without_the_right_to_add_nothing_is_offered(tmp_path):
    _, answer = asked(
        tmp_path, "create shots SH040 and SH050 in SQ010", new("shot"),
        lambda hub: hub.people["ana"].update(permissions=["assistant.use", "shot.update"]),
    )  # fmt: skip
    assert answer["text"] == "You can't add shots in StudioHub, so I can't do it for you."


def test_these_is_not_taken_for_the_part_of_a_list_that_was_shown(tmp_path):
    one = site(tmp_path, {"action": "list_tasks", "department": "Lighting"}, many(priority="High"))
    one.hub.data["tasks"] += [_task(200 + n, f"X{n:03d}_LGT", "In Progress", "Lighting", BO, None) for n in range(40)]
    with TestClient(one.app) as client:
        first = ask(client, "lighting tasks")
        second = ask(client, "set these to high", conversation_id=first["conversation_id"])["answer"]
    assert second["card"] is None and second["text"].startswith("That list has 41 tasks and I showed")


def test_the_ones_studiohub_would_refuse_are_left_out_with_its_reason(tmp_path):
    one = site(tmp_path, many(status="Approved"))
    one.hub.refuse_rows["SH010_FX"] = "You worked on this task."
    with TestClient(one.app) as client:
        offered = ask(client, "approve SH010_COMP, SH010_FX and SH020_FX")
        assert listed(offered["answer"]) == ["SH010_COMP", "SH020_FX"]
        assert offered["answer"]["card"]["left_out"] == [["SH010_FX", "You worked on this task."]]
        assert offered["answer"]["text"].endswith("I left out SH010_FX: You worked on this task.")
        confirm(client, offered["proposal_id"])
        assert [item["id"] for item in one.hub.writes[0][2]["items"]] == [_id(11), _id(15)]


def test_all_refused_is_no_card(tmp_path):
    reason = "Only a supervisor can approve."
    _, answer = asked(
        tmp_path, "approve SH010_COMP and SH010_FX", many(status="Approved"),
        lambda hub: hub.refuse_rows.update(SH010_COMP=reason, SH010_FX=reason),
    )  # fmt: skip
    assert answer["text"] == f"I can't do that: {reason}" and answer["card"] is None


def test_all_or_nothing_when_one_is_refused_at_the_last_moment(tmp_path):
    one = site(tmp_path, many(status="Approved"))
    with TestClient(one.app) as client:
        offered = ask(client, "approve SH010_COMP and SH010_FX")
        one.hub.refuse_rows["SH010_FX"] = "Not now."
        card = confirm(client, offered["proposal_id"]).json()["answer"]["card"]
    assert card["state"] == "refused"
    assert card["result"] == "StudioHub refused SH010_FX, so nothing was changed: Not now."
    assert one.hub.writes == [] and task(one, 11)["status"] == "In Progress"


def test_one_that_changed_meanwhile_stops_them_all(tmp_path):
    one = site(tmp_path, many(status="Approved"))
    with TestClient(one.app) as client:
        offered = ask(client, "approve SH010_COMP and SH010_FX")
        task(one, 13)["status"] = "On Hold"
        answer = confirm(client, offered["proposal_id"]).json()
    assert answer["answer"]["card"]["state"] == "changed" and "proposal_id" not in answer
    assert "SH010_FX changed since I asked" in answer["answer"]["card"]["result"]
    assert one.hub.writes == []


@pytest.mark.parametrize(("made", "state"), [(True, "done"), (False, "unknown")])
def test_a_lost_answer_is_read_back_and_never_sent_again(tmp_path, made, state):
    for at, (action, words, path) in enumerate(
        [
            (many(status="Approved"), "approve SH010_COMP and SH010_FX", "tasks/bulk-update/"),
            (new("shot"), "create shots SH040 to SH060 in SQ010", "shots/bulk-create/"),
        ]
    ):
        (tmp_path / str(at)).mkdir()
        one = site(tmp_path / str(at), action)
        with TestClient(one.app) as client:
            offered = ask(client, words)
            one.hub.lose[path] = made
            card = confirm(client, offered["proposal_id"]).json()["answer"]["card"]
            assert card["state"] == state
            sent = [
                r
                for r in one.hub.requests
                if r.url.path.endswith(path) and b'"dry_run":false' in r.content.replace(b" ", b"")
            ]
            assert len(sent) == 1


def test_one_task_by_the_model_is_all_the_person_named(tmp_path):
    # The model can take the first code alone; the words say three.
    _, answer = asked(
        tmp_path, "set SH010_COMP, SH010_FX and SH020_FX to pending review",
        {"action": "set_task_status", "task": "SH010_COMP", "status": "Pending Review"},
    )  # fmt: skip
    assert listed(answer) == ["SH010_COMP", "SH010_FX", "SH020_FX"]


def test_these_tasks_are_the_ones_listed_before(tmp_path):
    one = site(tmp_path, {"action": "list_tasks", "department": "FX"}, many(priority="High"), many(priority="Low"))
    with TestClient(one.app) as client:
        first = ask(client, "fx tasks")
        second = ask(client, "set these to high", conversation_id=first["conversation_id"])
        assert listed(second["answer"]) == ["SH010_FX", "SH020_FX"]
        third = ask(client, "set those tasks to low", conversation_id=first["conversation_id"])
        assert listed(third["answer"]) == ["SH010_FX", "SH020_FX"]
    (tmp_path / "new").mkdir()
    _, answer = asked(tmp_path / "new", "set these to high", many(priority="High"))
    assert answer["text"].startswith("Which tasks do you mean?")


def test_more_than_fifty_is_too_many(tmp_path):
    def add(hub):
        hub.data["tasks"] += [_task(200 + n, f"X{n:03d}_LGT", "In Progress", "Lighting", BO, None) for n in range(51)]

    _, answer = asked(tmp_path, "approve all in progress lighting tasks", many(status="Approved"), add)
    assert answer["text"].startswith("That is 51 tasks, and I can change 50 at a time.")


def test_due_dates_and_shots(tmp_path):
    one = site(tmp_path, many(due="2 Mar 2030"), {**many(status="In Progress"), "kind": "shot"})
    with TestClient(one.app) as client:
        offered = ask(client, "set the due date of SH010_COMP and SH020_FX to 2 Mar 2030")
        assert offered["answer"]["card"]["rows"] == [
            ["SH010_COMP", "2 Jan 2020", "Sat 2 Mar 2030"], ["SH020_FX", "None", "Sat 2 Mar 2030"],
        ]  # fmt: skip
        done = confirm(client, offered["proposal_id"]).json()["answer"]["card"]
        assert done["result"] == "2 tasks are now due Sat 2 Mar 2030."
        assert task(one, 15)["due_date"] == "2030-03-02"
        offered = ask(client, "set shots SH010 and SH020 to in progress")
        confirm(client, offered["proposal_id"])
        assert one.hub.writes[1][1] == "/api/v1/shots/bulk-update/"


# -- new records


def test_shots_are_made_in_their_sequence_with_whole_codes(tmp_path):
    one = site(tmp_path, new("shot", "SH040 to SH060"))
    with TestClient(one.app) as client:
        offered = ask(client, "create shots SH040 to SH060 in SQ010, step 10")
        assert offered["answer"]["text"] == "Shall I create these 3 shots in SQ010?"
        codes = ["MIRAGE_SH040", "MIRAGE_SH050", "MIRAGE_SH060"]
        assert listed(offered["answer"]) == codes
        done = confirm(client, offered["proposal_id"]).json()["answer"]["card"]
        assert done["result"] == "Created 3 shots in SQ010."
        assert one.hub.writes == [("POST", CREATE.format("shots"), {
            "project_id": MIRAGE, "items": [{"code": code, "data": {"sequence_id": _id(50)}} for code in codes],
            "dry_run": False, "atomic": True,
        })]  # fmt: skip


def test_tasks_for_several_shots_leave_out_the_ones_that_are_there(tmp_path):
    def typed(hub):
        hub.data["tasks"][0]["task_type_id"] = _id(400)

    _, answer = asked(
        tmp_path, "create comp and lighting tasks for SH010 and SH020", new("task", "comp and lighting"), typed
    )
    assert listed(answer) == ["MIRAGE_SH010_LIGHTING", "MIRAGE_SH020_COMP", "MIRAGE_SH020_LIGHTING"]
    assert answer["card"]["left_out"] == [["MIRAGE_SH010_COMP", "SH010 already has a Compositing task, SH010_COMP."]]


def test_tasks_for_every_shot_of_a_sequence(tmp_path):
    _, answer = asked(tmp_path, "add a roto task to all shots in SQ010", new("task", "roto"))
    assert listed(answer) == ["MIRAGE_SH010_ROTO", "MIRAGE_SH020_ROTO"]


def test_tasks_for_an_asset_by_its_name(tmp_path):
    _, answer = asked(tmp_path, "create a roto task for castle gate", new("task"))
    assert listed(answer) == ["MIRAGE_AST001_ROTO"] and answer["text"].startswith("Shall I create the task")


def test_assets_and_sequences(tmp_path):
    one = site(tmp_path, new("asset", "Dragon, Magic Sword"), new("sequence", "SQ020, SQ030"))
    with TestClient(one.app) as client:
        offered = ask(client, "create the props Dragon and Magic Sword")
        offered = offered if offered["answer"]["card"] else pytest.fail(offered["answer"]["text"])
        assert offered["answer"]["card"]["rows"][1] == ["MIRAGE_MAGIC_SWORD", None, "Magic Sword, Prop"]
        offered = ask(client, "add sequences SQ020 and SQ030")
        assert listed(offered["answer"]) == ["MIRAGE_SQ020", "MIRAGE_SQ030"]


@pytest.mark.parametrize(
    ("words", "action", "says"),
    [
        ("create shots SH040 to SH060", new("shot"), "Which sequence should the shots go into?"),
        ("create episode E001", new("episode"), "MIRAGE has no episodes: only an episodic project has them."),
        ("create sequence SQ020 in episode E001", new("sequence"), "MIRAGE has no episodes, so its sequences stand"),
        ("create shots SH040 and SH050 in SQ010 called Roof", new("shot"), "“Roof” would be the name of 2"),
        ("create shots in SQ010", new("shot"), "Which codes should the shots get?"),
        ("create 5 shots SH040 and SH050 in SQ010", new("shot"), "You asked for 5 shots and named 2 codes"),
        ("create shot SH040 in SQ010 with 1001-1100 frames", new("shot"), "leave out the frames"),
        ("create shots SH010 to SH090 step 1 in SQ010", new("shot"), "is 81 codes. I can take 50 at a time."),
        ("create sparkle tasks for SH010", new("task"), "no kind of task called “sparkle”"),
        ("create a comp task for SQ010", new("task"), "SQ010 is a sequence."),
        ("create comp tasks", new("task"), "Which shots or assets are the tasks for?"),
        ("create an asset called Dragon", new("asset", "Dragon"), "Which category"),
        ("create two props", new("asset", "Dragon"), "What should the assets be called?"),
        ("don't create shots SH040 and SH050 in SQ010", new("shot"), "I changed nothing"),
    ],
)
def test_what_is_missing_is_asked_and_nothing_is_made_up(tmp_path, words, action, says):
    _, answer = asked(tmp_path, words, action)
    assert says in answer["text"] and answer["card"] is None


def test_a_code_that_exists_is_left_out(tmp_path):
    def there(hub):
        hub.data["shots"].append({**hub.data["shots"][0], "id": _id(99), "code": "MIRAGE_SH050"})

    _, answer = asked(tmp_path, "create shots SH040 to SH060 in SQ010", new("shot"), there)
    assert listed(answer) == ["MIRAGE_SH040", "MIRAGE_SH060"]
    assert answer["card"]["left_out"] == [["MIRAGE_SH050", "A record with this code already exists."]]


# -- episodes, and what goes into them (the owner's own conversation of 2026-12-19)


def episodic(hub):
    hub.data["projects"][0]["workflow_type"] = "episodic"
    hub.data["episodes"].append({"id": _id(40), "code": "EP101", "name": "", "project_id": MIRAGE, "status": "Not Started"})  # fmt: skip
    hub.data["sequences"].clear()
    for shot in hub.data["shots"]:
        shot |= {"sequence_id": None, "sequence_code": ""}


def numbered(hub):
    """As MUS is: MUS_100, MUS_100_001, MUS_100_001_0010."""
    episodic(hub)
    hub.data["episodes"][0]["code"] = "MIRAGE_100"
    hub.data["sequences"].append({"id": _id(50), "code": "MIRAGE_100_001", "name": "", "project_id": MIRAGE, "status": "Not Started", "episode_id": _id(40)})  # fmt: skip


@pytest.mark.parametrize(
    "words",
    ["create episode E001", "create new episode E001", "ok create episode E001", "first create episode E001"],
)
@pytest.mark.parametrize("kind", ["episode", "sequence"])
def test_an_episode_is_made_whatever_the_model_takes_it_for(tmp_path, words, kind):
    one = site(tmp_path, new(kind, "E001"))
    episodic(one.hub)
    with TestClient(one.app) as client:
        offered = ask(client, words)
        assert offered["answer"]["text"] == "Shall I create the episode MIRAGE_E001?"
        card = confirm(client, offered["proposal_id"]).json()["answer"]["card"]
    assert (card["state"], card["result"], card["link"]) == ("done", "Created 1 episode.", "/episodes")
    items = [{"code": "MIRAGE_E001", "data": {}}]
    assert one.hub.writes == [
        ("POST", CREATE.format("episodes"), {"project_id": MIRAGE, "items": items, "dry_run": False, "atomic": True})
    ]


@pytest.mark.parametrize(
    ("words", "kind", "codes", "data"),
    [
        ("create episodes E001 to E020", "episode", ["MIRAGE_E001", "MIRAGE_E020"], {}),
        ("create 5 episodes starting at E010", "episode", ["MIRAGE_E010", "MIRAGE_E014"], {}),
        ("create episode E001 called Pilot in season 2", "episode", ["MIRAGE_E001"] * 2, {"season_number": 2, "name": "Pilot"}),
        ("new sequence 001 in EP101", "sequence", ["MIRAGE_EP101_001"] * 2, {"episode_id": _id(40)}),
        ("new sequence SQ010 in episode EP101", "sequence", ["MIRAGE_SQ010"] * 2, {"episode_id": _id(40)}),
        ("create sequence EP101_001", "sequence", ["MIRAGE_EP101_001"] * 2, {"episode_id": _id(40)}),
    ],
)  # fmt: skip
def test_codes_in_an_episodic_project(tmp_path, words, kind, codes, data):
    one, answer = asked(tmp_path, words, new(kind), episodic)
    assert answer["card"], answer["text"]
    assert [listed(answer)[0], listed(answer)[-1]] == codes
    sent = [json.loads(r.content)["items"][0]["data"] for r in one.hub.requests if r.method == "POST"]
    assert sent == [data]


def test_codes_follow_the_projects_own_numbering(tmp_path):
    _, answer = asked(tmp_path, "create sequence 002 in episode 100", new("sequence"), numbered)
    assert listed(answer) == ["MIRAGE_100_002"]
    _, answer = asked(tmp_path / "b", "create shots 0010 to 0030 in sequence 001 in episode 100", new("shot"), numbered)
    assert listed(answer) == ["MIRAGE_100_001_0010", "MIRAGE_100_001_0020", "MIRAGE_100_001_0030"]


def test_a_place_that_could_be_two_is_asked_about(tmp_path):
    def two(hub):
        numbered(hub)
        hub.data["episodes"].append({**hub.data["episodes"][0], "id": _id(41), "code": "MIRAGE_200"})
        hub.data["sequences"].append({**hub.data["sequences"][0], "id": _id(51), "code": "MIRAGE_200_001", "episode_id": _id(41)})  # fmt: skip

    _, answer = asked(tmp_path, "create shot 0010 in sequence 001", new("shot"), two)
    assert answer["text"] == "Which 001 do you mean: MIRAGE_100_001, MIRAGE_200_001?"
    _, answer = asked(tmp_path / "b", "create shot 0010 in sequence 001 of episode 200", new("shot"), two)
    assert listed(answer) == ["MIRAGE_200_001_0010"]


def test_which_episode_names_the_ones_there_and_its_code_is_the_answer(tmp_path):
    one = site(tmp_path, new("sequence", "001"))
    episodic(one.hub)
    with TestClient(one.app) as client:
        first = ask(client, "new sequence 001")
        assert first["answer"]["text"] == "Which episode should the sequence go into? MIRAGE has EP101."
        again = ask(client, "EP101", conversation_id=first["conversation_id"])
        assert listed(again["answer"]) == ["MIRAGE_EP101_001"]
    assert len(one.asked) == 1, "the model is not asked what EP101 means"


def test_nothing_there_yet_says_what_to_make_first(tmp_path):
    def empty(hub):
        episodic(hub)
        hub.data["episodes"].clear()

    _, answer = asked(tmp_path, "new sequence 001", new("sequence"), empty)
    assert "MIRAGE has no episodes yet" in answer["text"] and "“create episode E001”" in answer["text"]
    _, answer = asked(tmp_path / "b", "create shot 0010 to 0050", new("shot"), episodic)
    assert "no sequences in MIRAGE yet" in answer["text"]
    _, answer = asked(tmp_path / "c", "create shots 0010 to 0050 in sequence 001", new("shot"), episodic)
    assert "write which episode it goes into" in answer["text"] and answer["text"].endswith("MIRAGE has EP101.")


def test_create_it_goes_back_to_what_was_asked(tmp_path):
    one = site(tmp_path, new("episode", "E001"), new("sequence", "E001"))
    episodic(one.hub)
    with TestClient(one.app) as client:
        first = ask(client, "ok create episode E001")
        again = ask(client, "create it", conversation_id=first["conversation_id"])
    assert listed(again["answer"]) == ["MIRAGE_E001"] and again["answer"]["card"]["title"] == "Create 1 episode"


def test_what_is_missing_on_the_way_is_offered_first_and_go_on_goes_on(tmp_path):
    words = "create shots 0010 to 0030 in sequence 001 in episode E002"
    one = site(tmp_path, new("shot", "0010 to 0030"))
    episodic(one.hub)
    with TestClient(one.app) as client:
        said, made = ask(client, words), []
        assert said["answer"]["text"] == (
            "I can't find episode E002 in MIRAGE. Shall I create MIRAGE_E002 first? After Confirm, write “go on” for the shots."
        )
        for _ in range(3):
            made += listed(said["answer"])
            waits = ask(client, "yes", conversation_id=said["conversation_id"])["answer"]
            assert (waits["text"], waits["card"]) == (follow.PRESS, None), "only the button confirms"
            assert confirm(client, said["proposal_id"]).json()["answer"]["card"]["state"] == "done"
            said = ask(client, "ok go on", conversation_id=said["conversation_id"]) if len(made) < 3 else said
    shots = [f"MIRAGE_E002_001_{n:04d}" for n in (10, 20, 30)]
    assert made == ["MIRAGE_E002", "MIRAGE_E002_001", *shots]
    assert [path for _, path, _ in one.hub.writes] == [CREATE.format(one) for one in ("episodes", "sequences", "shots")]
    assert len(one.asked) == 1


def test_a_missing_sequence_needs_the_right_to_make_one(tmp_path):
    def no_sequences(hub):
        hub.people["ana"]["permissions"] = [one for one in EVERY if one != "sequence.create"]

    _, answer = asked(tmp_path, "create shots SH040 to SH060 in SQ999", new("shot"), no_sequences)
    assert answer["card"] is None and "add sequences" in answer["text"]
    _, answer = asked(tmp_path / "b", "create shots SH040 to SH060 in SQ999", new("shot"))
    assert listed(answer) == ["MIRAGE_SQ999"] and answer["text"].startswith("I can't find sequence SQ999 in MIRAGE.")


@pytest.mark.parametrize("words", ["go on", "yes", "EP101"])
def test_a_short_reply_to_anything_else_is_for_the_model(tmp_path, words):
    one = site(tmp_path, new("shot"), new("shot"))
    with TestClient(one.app) as client:
        first = ask(client, "create shots in SQ010")
        assert "Which codes" in first["answer"]["text"]
        ask(client, words, conversation_id=first["conversation_id"])
    assert len(one.asked) == (1 if words == "EP101" else 2)  # a bare code opens a record, as before


def test_another_person_cannot_confirm(tmp_path):
    one = site(tmp_path, many(person="Bo"))
    with TestClient(one.app) as client:
        offered = ask(client, "assign SH010_COMP and SH020_COMP to Bo")
        assert (
            client.post(f"/assistant/v1/changes/{offered['proposal_id']}/confirm", headers=sign("bo")).status_code
            == 404
        )
    assert one.hub.writes == [] and task(one, 11)["assignee_id"] == ANA
