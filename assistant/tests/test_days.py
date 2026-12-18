"""The day time is logged for, read from the person's words. Today is Friday 18 December 2026."""

from __future__ import annotations

from datetime import date

import pytest

from studiohub_assistant.days import day_written, without_day

TODAY = date(2026, 12, 18)
TASK = "SH010_COMP"


def read(*said: str, today: date = TODAY) -> str | None:
    day = day_written(TASK, said, today)
    return day and day.isoformat()


@pytest.mark.parametrize(
    ("words", "expected"),
    [
        ("log 2 hours on SH010_COMP", "2026-12-18"),
        ("log 2 hours on SH010_COMP today", "2026-12-18"),
        ("2 hours this morning on SH010_COMP", "2026-12-18"),
        ("log 2 hours on SH010_COMP yesterday", "2026-12-17"),
        ("Yesterday I spent 5 hours on SH010_COMP", "2026-12-17"),
        ("log 2h on SH010_COMP for the day before yesterday", "2026-12-16"),
        ("log 2h on SH010_COMP, 3 days ago", "2026-12-15"),
        ("log 2h on SH010_COMP two days ago", "2026-12-16"),
        ("I worked 3 hours on SH010_COMP on Monday", "2026-12-14"),
        ("log 3h on SH010_COMP for last Thursday", "2026-12-17"),
        ("log 3h on SH010_COMP last friday", "2026-12-11"),
        ("log 3h on SH010_COMP this friday", "2026-12-18"),
        ("log 3h on SH010_COMP on tue", "2026-12-15"),
        ("log 3h on SH010_COMP for 12 Dec, roto cleanup", "2026-12-12"),
        ("log 3h on SH010_COMP for December 12th", "2026-12-12"),
        ("log 3h on SH010_COMP 12th of December 2026", "2026-12-12"),
        ("log 3h on SH010_COMP 2026-12-01", "2026-12-01"),
        ("log 3h on SH010_COMP on 30 Nov 2025", "2025-11-30"),
        ("log 2 hours on SH010_COMP yesterday, the notes from Monday", "2026-12-17"),
        # Nothing about a day.
        ("log 2 hours on SH010_COMP, 2nd pass on the sun flare", "2026-12-18"),
        ("log 2 hours on SH010_COMP, the last 10 frames", "2026-12-18"),
        ("log 1/2 hour on SH010_COMP", "2026-12-18"),
        ("log 2 hours on SH010_COMP, on the 2nd pass", "2026-12-18"),
        # Asked, not guessed.
        ("log 3h on SH010_COMP on friday", None),
        ("log 2 hours on SH010_COMP, fixed the notes from Monday", None),
        ("log 2 hours on SH010_COMP, yesterday's notes", None),
        ("log 2 hours on SH010_COMP yesterday and today", None),
        ("log 6 hours on SH010_COMP last week", None),
        ("log 6 hours on SH010_COMP on monday last week", None),
        ("log 6 hours on SH010_COMP in November", None),
        ("log 6 hours on SH010_COMP for 12/10", None),
        ("log 6 hours on SH010_COMP on the 12th", None),
        ("log 6 hours on SH010_COMP on 31 Feb", None),
        # A day to come.
        ("log 6 hours on SH010_COMP tomorrow", None),
        ("log 6 hours on SH010_COMP next monday", None),
        ("log 6 hours on SH010_COMP this saturday", None),
        ("log 6 hours on SH010_COMP for 20 Dec", None),
        ("log 6 hours on SH010_COMP 2027-01-01", None),
    ],
)
def test_the_day_in_one_message(words, expected):
    assert read(words) == expected


def test_a_day_without_a_year_just_after_new_year():
    assert read("log 2h on SH010_COMP for 30 Dec", today=date(2027, 1, 4)) == "2026-12-30"


def test_the_day_carries_over_until_the_task_is_named_again():
    first = "log time on SH010_COMP yesterday"
    assert read(first, "2 hours") == "2026-12-17"
    assert read(first, "2 hours", "make it 3 hours") == "2026-12-17"
    assert read(first, "2 hours", "no, today") == "2026-12-18"
    assert read(first, "2 hours", "log 3 hours on sh010_comp") == "2026-12-18"
    assert read("hours logged yesterday", "log 3 hours on SH010_COMP") == "2026-12-18"


@pytest.mark.parametrize(
    ("note", "left"),
    [
        (None, None),
        ("yesterday", None),
        ("for last Friday", None),
        ("12 Dec, roto cleanup", "roto cleanup"),
        ("roto cleanup on Monday", "roto cleanup"),
        ("fixed the notes from Monday", "fixed the notes from Monday"),
        ("yesterday's notes", "yesterday's notes"),
        ("matched Monday plates to the new grade", "matched Monday plates to the new grade"),
    ],
)
def test_the_note_loses_the_day_the_model_copied_into_it(note, left):
    assert without_day(note, TODAY) == left
