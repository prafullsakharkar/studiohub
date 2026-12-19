"""Which records several changes are about, and what is to be made: read from the words alone, nothing left out."""

from __future__ import annotations

from datetime import date

import pytest

from evals.questions import SEVERAL
from studiohub_assistant.days import days_ahead
from studiohub_assistant.many import (
    MOST,
    Span,
    Unclear,
    cut_name,
    full_code,
    kind_made,
    making,
    names_in,
    selection_of,
    several_meant,
)
from studiohub_assistant.tools import ChangeMany, CreateMany, parse

TODAY = date(2026, 12, 18)  # a Friday


def meant(said, kind="task", **new):
    said = [said] if isinstance(said, str) else said
    wanted, due = selection_of(ChangeMany(action="change_many", kind=kind, **new), said, TODAY)
    found = {name: getattr(wanted, name) for name in wanted.__slots__ if getattr(wanted, name)}
    return found | ({"new_due": due} if due else {})


def unclear(said, **new) -> str:
    with pytest.raises(Unclear) as reason:
        meant(said, **new)
    return str(reason.value)


@pytest.mark.parametrize(
    ("said", "new", "found"),
    [
        ("Set SH010_COMP, SH020_COMP and SH030_COMP to In Progress", {"status": "In Progress"}, {"codes": ("SH010_COMP", "SH020_COMP", "SH030_COMP")}),
        ("Assign all unassigned lighting tasks in SQ010 to Priya", {"person": "Priya"}, {"codes": ("SQ010",), "everything": True, "unassigned": True, "rest": (("lighting",),)}),
        ("set all in progress comp tasks to pending review", {"status": "Pending Review"}, {"everything": True, "statuses": ("In Progress",), "rest": (("comp",),)}),
        ("approve all pending review tasks in SQ010", {"status": "Approved"}, {"codes": ("SQ010",), "everything": True, "statuses": ("Pending Review",)}),
        ("start all not started roto tasks", {"status": "In Progress"}, {"everything": True, "statuses": ("Not Started",), "rest": (("roto",),)}),
        ("set the due date of SH010_COMP to 24 dec", {"due": "24 dec"}, {"codes": ("SH010_COMP",), "new_due": date(2026, 12, 24)}),
        ("move the tasks due this week to next monday", {"due": "next monday"}, {"due": (date(2026, 12, 14), date(2026, 12, 20), "this week"), "new_due": date(2026, 12, 21)}),
        ("make all overdue tasks critical", {"priority": "Critical"}, {"everything": True, "overdue": True}),
        ("change the high priority comp tasks to medium", {"priority": "Medium"}, {"priorities": ("High",), "rest": (("comp",),)}),
        ("reassign Dev's fx tasks to Priya Nair", {"person": "Priya Nair"}, {"rest": (("Dev", "fx"),)}),
        ("reassign tasks from Dev to Meera", {"person": "Meera"}, {"rest": (("Dev",),)}),
        ("give Priya all the roto tasks on SH010 to SH050", {"person": "Priya"}, {"spans": (Span("SH010", "SH050"),), "everything": True, "rest": (("roto",),)}),
        ("assign all my tasks to Bo", {"person": "Bo"}, {"everything": True, "mine": True}),
        ("assign MUS_ALEX_TEXTURING and MUS_ALEX_MODELING to me", {"person": "me"}, {"codes": ("MUS_ALEX_TEXTURING", "MUS_ALEX_MODELING")}),
        ("put SH010 and SH020 on hold", {"status": "On Hold", "kind": "shot"}, {"codes": ("SH010", "SH020")}),
        (["set SH010_COMP and SH020_COMP", "approved"], {"status": "Approved"}, {"codes": ("SH010_COMP", "SH020_COMP")}),
        (["approve all tasks in SQ010", "only the comp ones"], {"status": "Approved"}, {"codes": ("SQ010",), "everything": True, "rest": (("comp",),)}),
        # A number, "some", "first": no word that limits is taken for filler.
        ("set 5 comp tasks to approved", {"status": "Approved"}, {"rest": (("5", "comp"),)}),
        ("assign all new comp tasks to Bo", {"person": "Bo"}, {"everything": True, "rest": (("new", "comp"),)}),
        ("set a new due date of 24 dec on all overdue tasks", {"due": "24 dec"}, {"everything": True, "overdue": True, "new_due": date(2026, 12, 24)}),
        ("approve the first comp task", {"status": "Approved"}, {"rest": (("first", "comp"),)}),
        ("approve all comp tasks and log 2 hours", {"status": "Approved"}, {"everything": True, "rest": (("comp",), ("log", "2", "hours"))}),
    ],
)  # fmt: skip
def test_the_records_meant(said, new, found):
    assert meant(said, **new) == found


@pytest.mark.parametrize(
    ("said", "new", "says"),
    [
        ("set all comp tasks to in progress and assign them to Bo", {"status": "In Progress"}, "“to Bo”"),
        (
            "set SH010_COMP to in progress and SH020_COMP to approved",
            {"status": "In Progress"},
            "one new status at a time",
        ),
        ("set SH010_COMP to high and SH020_COMP to low", {"priority": "Low"}, "one new priority at a time"),
        ("approve all comp tasks except SH010_COMP", {"status": "Approved"}, "can't leave something out"),
        ("set the tasks to approved", {"status": "Approved"}, "Which tasks do you mean?"),
        ("push the due dates of all comp tasks by 2 days", {"due": "2 days"}, "Which day should they be due?"),
        ("set all comp tasks due friday", {"due": "friday"}, "Which day should they be due?"),
    ],
)
def test_words_that_can_be_read_in_two_ways_are_asked_about(said, new, says):
    assert says in unclear(said, **new)


def test_several_are_told_from_one():
    assert several_meant("set SH010_COMP and SH020_COMP") and several_meant("approve every comp task")
    assert several_meant("SH010 to SH050") and not several_meant("set SH010_COMP to approved")


@pytest.mark.parametrize(
    ("words", "day"),
    [
        ("tomorrow", date(2026, 12, 19)), ("monday", date(2026, 12, 21)), ("next friday", date(2026, 12, 25)),
        ("friday", None), ("this monday", None), ("in 3 days", date(2026, 12, 21)), ("2027-01-04", date(2027, 1, 4)),
        ("10 jan", date(2027, 1, 10)), ("12 dec", None), ("31 feb", None), ("dec 24", date(2026, 12, 24)),
        ("20/12/2026", date(2026, 12, 20)), ("06/21/2027", date(2027, 6, 21)), ("5.5.27", date(2027, 5, 5)), ("5/1/2027", None),
    ],
)  # fmt: skip
def test_a_day_to_come(words, day):
    assert [one for _, one in days_ahead(words, TODAY)] == [day]


def test_ranges():
    assert Span("SH010", "SH050").codes(None) == ["SH010", "SH020", "SH030", "SH040", "SH050"]
    assert Span("SH001", "SH003").codes(None) == ["SH001", "SH002", "SH003"]
    assert Span("0030", "0040").codes(5) == ["0030", "0035", "0040"]
    for span, step in ((Span("SH010", "SH055"), None), (Span("SH010", "SH045"), 10), (Span("SH001", "SH999"), 1)):
        with pytest.raises(Unclear):
            span.codes(step)
    assert len(Span("SH001", f"SH{MOST:03d}").codes(1)) == MOST


@pytest.mark.parametrize(
    ("kind", "text", "found"),
    [
        ("shot", "Create shots SH010 to SH050 in SQ010, step 10", {"codes": ("SQ010",), "places": ("SQ010",), "spans": (Span("SH010", "SH050"),), "step": 10}),
        ("shot", "create 5 shots in SQ010 starting at SH010", {"codes": ("SQ010", "SH010"), "places": ("SQ010",), "count": 5}),
        ("shot", "create shots 0030-0050 by 5 in MUS_100_001", {"codes": ("MUS_100_001",), "places": ("MUS_100_001",), "spans": (Span("0030", "0050"),), "step": 5}),
        ("task", "Create comp and lighting tasks for SH010 and SH020", {"codes": ("SH010", "SH020"), "places": ("SH010",), "rest": (("comp",), ("lighting",))}),
        ("task", "add a roto task to every shot in SQ010", {"codes": ("SQ010",), "places": ("SQ010",), "shots_of": True, "rest": (("roto",),)}),
        ("sequence", "add sequences SQ030 and SQ040", {"codes": ("SQ030", "SQ040")}),
        ("sequence", "create sequence SQ030 with 5 shots", {"codes": ("SQ030",), "count": 5, "rest": (("shots",),)}),
    ],
)  # fmt: skip
def test_what_is_to_be_made(kind, text, found):
    read = making(kind, text)
    assert {name: getattr(read, name) for name in read.__slots__ if getattr(read, name)} == found


def test_a_value_a_new_record_cannot_take_is_said():
    with pytest.raises(Unclear, match="leave out the frames"):
        making("shot", "make shot SH070 with frames 1001-1100 in SQ010")


def test_names_and_whole_codes():
    assert names_in("Dragon, Sword and Castle Gate") == ["Dragon", "Sword", "Castle Gate"]
    assert full_code("sh010", "MIRAGE", "MIRAGE_SQ010", by_sequence=False) == "MIRAGE_SH010"
    assert full_code("0010", "MUS", "MUS_100_001", by_sequence=True) == "MUS_100_001_0010"
    assert full_code("100_001_0010", "MUS", "MUS_100_001", by_sequence=True) == "MUS_100_001_0010"
    assert full_code("MUS_100_001_0010", "MUS", "MUS_100_001", by_sequence=True) == "MUS_100_001_0010"


@pytest.mark.parametrize(
    ("text", "kind"),
    [
        ("create new episode E001", "episode"), ("please add 5 new shots", "shot"), ("new seq 001", "sequence"),
        ("create shot tasks for SH010", None), ("add SH070 to episode E001", None), ("create it", None),
    ],
)  # fmt: skip
def test_what_stands_after_create_is_what_is_made(text, kind):
    assert kind_made(text) == kind


def test_a_name_is_cut_out_and_a_code_is_not_a_name():
    assert cut_name("create episode E001 called Pilot in season 2")[1] == "Pilot"
    assert cut_name("create episode E001 named “The End, part 2”")[1] == "The End, part 2"
    assert cut_name("create a sequence called SQ030") == ("create a sequence called SQ030", None)


def test_every_question_of_the_set_can_be_read():
    """With what the model should choose: the records of each are found in the words, and nothing is left over."""
    known = {"lighting", "comp", "roto", "fx", "dev", "prop", "props", "environment"}
    for said, expected in SEVERAL:
        action = parse(
            {
                key: None if value is ... else value
                for key, value in (expected[0] if isinstance(expected, list) else expected).items()
            }
        )
        if isinstance(action, ChangeMany):
            # "Friday", said on a Friday, can be two days.
            wanted, _ = selection_of(action, [said], date(2026, 12, 17))
            assert not wanted.empty, said
            rest = wanted.rest
        else:
            assert isinstance(action, CreateMany)
            text = said
            for name in names_in(action.names or ""):
                text = text.replace(name, " | ")
            rest = making(action.kind, text).rest
        assert {word.casefold() for group in rest for word in group} <= known, (said, rest)
