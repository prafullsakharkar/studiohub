"""
The day a person wrote, for the time they log.

The model is not asked for it: it copies "yesterday" into the note, and the time would be logged for today. Code reads
the day from the person's own words. One it can't be sure of becomes a question, never today in silence.
"""

from __future__ import annotations

import re
from collections.abc import Iterator, Sequence
from datetime import date, timedelta

from studiohub_assistant.checks import mentions

_WEEKDAYS = ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")
_MONTHS = ("jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec")
_MONTH = (
    r"(jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|june?|july?|aug(?:ust)?|sept?(?:ember)?|oct(?:ober)?"
    r"|nov(?:ember)?|dec(?:ember)?)\b\.?"
)
_COUNTS = ("one", "two", "three", "four", "five", "six", "seven")
_NTH = r"(?:st|nd|rd|th)?"
_YEAR = r"(?:,?\s+(20\d\d)\b)?"

# The longest form first: each is taken out of the text once read.
_DAYS = re.compile(
    r"(?P<before>\b(?:on|for)\s+)?(?:"
    r"(?P<two>\b(?:the\s+)?day\s+before\s+yesterday\b)"
    r"|(?P<one>\byesterday\b)"
    r"|(?P<now>\btoday\b|\btonight\b|\bthis\s+(?:morning|afternoon|evening)\b)"
    rf"|\b(?P<ago>\d{{1,3}}|{'|'.join(_COUNTS)})\s+days?\s+ago\b"
    r"|\b(?P<iso>20\d\d-\d\d-\d\d)\b"
    rf"|\b(?P<dm>\d{{1,2}}{_NTH}\s+(?:of\s+)?{_MONTH}{_YEAR})"
    rf"|\b(?P<md>{_MONTH}\s+\d{{1,2}}{_NTH}\b{_YEAR})"
    rf"|(?P<week>\b(?:last\s+|this\s+)?(?:{'|'.join(_WEEKDAYS)})\b"
    r"|(?:(?<=on )|(?<=for )|\blast\s+)(?:mon|tues?|wed|thu(?:rs?)?|fri|sat|sun)\b)"
    r")(?P<owner>['’]s)?",
    re.IGNORECASE,
)
# "The notes from Monday" says when the notes were given, not when the work was done.
_ABOUT = re.compile(r"\b(?:from|of|since|until|till|by|next|before|after)\s+(?:the\s+)?$", re.IGNORECASE)
# A time that is no single day, or one that can be read in two ways (12/10).
_NO_DAY = re.compile(
    r"\b(?:tomorrow|ago|fortnight|weekend)\b"
    r"|\b(?:this|last|past|previous|next|all)\s+(?:\w+\s+){0,2}(?:days?|weeks?|months?|years?)\b"
    rf"|\b(?:in|during)\s+{_MONTH}"
    r"|\bnext\s+(?:mon|tue|wed|thu|fri|sat|sun)"
    r"|(?<![\w/.])\d{1,2}/\d{1,2}(?:/\d{2,4})?\b(?!\s*(?:h|hr|hrs|hours?|days?)\b)"
    r"|\b(?:on|for)\s+the\s+\d{1,2}(?:st|nd|rd|th)\b(?!\s+(?!for\b|on\b|and\b|doing\b)[a-z])",
    re.IGNORECASE,
)
# 20 Dec, said on 5 Jan, is last month's; said on 18 Dec it is a day to come.
_LONGEST_BACK = timedelta(days=90)


def day_written(task: str, said: Sequence[str], today: date) -> date | None:
    """
    The day to log time on ``task`` for: today when the person named none, ``None`` when it has to be asked.

    ``said`` is what the person wrote, the newest last. Only what follows the last naming of the task counts: "make it
    3 hours" keeps the day, and a new "log 2 hours on SH010_COMP" starts again.
    """
    for text in reversed(said):
        found = list(_found(text, today))
        sure = {day for _, day, certain in found if certain}
        rest = text
        for match, _, _ in found:
            rest = rest.replace(match[0], " ", 1)
        loose = bool(_NO_DAY.search(rest))
        # "Monday last week" is not the nearest Monday.
        if len(sure) > 1 or (loose and any(match["week"] for match, _, _ in found)):
            return None
        if sure:
            day = sure.pop()
            return day if day and day <= today else None
        if found or loose:
            return None
        if mentions(task, text):
            break
    return today


def without_day(note: str | None, today: date) -> str | None:
    """The note without the day at its start or end, which the model copied there; ``None`` when nothing is left."""
    note = (note or "").strip()
    for match, _, certain in reversed(list(_found(note, today))):
        before, after = note[: match.start()].rstrip(" ,.;:-"), note[match.end() :].lstrip(" ,.;:-")
        if certain and not (before and after):
            note = before or after
    return note or None


def _found(text: str, today: date) -> Iterator[tuple[re.Match[str], date | None, bool]]:
    """Each day in the text, and whether it can be the day of the work. ``None``: no such day, or two it could be."""
    for match in _DAYS.finditer(text):
        yield match, _day(match, today), not match["owner"] and not _ABOUT.search(text[: match.start()])


def _day(match: re.Match[str], today: date) -> date | None:
    if match["two"]:
        return today - timedelta(days=2)
    if match["one"]:
        return today - timedelta(days=1)
    if match["now"]:
        return today
    if ago := match["ago"]:
        return today - timedelta(days=int(ago) if ago.isdigit() else _COUNTS.index(ago.casefold()) + 1)
    if week := match["week"]:
        *which, name = week.casefold().split()
        back = (today.weekday() - next(n for n, one in enumerate(_WEEKDAYS) if one.startswith(name))) % 7
        if back == 0:
            # Said on a Monday, "Monday" may be today or a week ago.
            return {"last": today - timedelta(days=7), "this": today}.get(which[0]) if which else None
        # "This Friday", said on a Wednesday, is still to come.
        return None if which == ["this"] and back > today.weekday() else today - timedelta(days=back)
    try:
        if match["iso"]:
            return date.fromisoformat(match["iso"])
        words = match["dm"] or match["md"]
        year = re.search(r"\b20\d\d\b", words)
        number = re.search(r"\d{1,2}", words)
        month = re.search(_MONTH, words, re.IGNORECASE)
        if not number or not month:
            return None
        at = _MONTHS.index(month[1][:3].casefold()) + 1
        day = date(int(year[0]) if year else today.year, at, int(number[0]))
        if not year and day > today and today - day.replace(year=day.year - 1) <= _LONGEST_BACK:
            return day.replace(year=day.year - 1)
    except ValueError:
        return None
    return day


# -- a day to come, for a due date ------------------------------------------------------------------------------------

_AHEAD = re.compile(
    r"(?P<two>\b(?:the\s+)?day\s+after\s+tomorrow\b)"
    r"|(?P<one>\btomorrow\b)"
    r"|(?P<now>\btoday\b|\btonight\b)"
    rf"|\bin\s+(?P<days>\d{{1,3}}|{'|'.join(_COUNTS)})\s+days?\b"
    r"|\b(?P<iso>20\d\d-\d\d-\d\d)\b"
    r"|(?<![\w/.-])(?P<numbers>\d{1,2}(?P<mark>[/.-])\d{1,2}(?P=mark)(?:20)?\d\d)(?![\w/-])"
    rf"|\b(?P<dm>\d{{1,2}}{_NTH}\s+(?:of\s+)?{_MONTH}{_YEAR})"
    rf"|\b(?P<md>{_MONTH}\s+\d{{1,2}}{_NTH}\b{_YEAR})"
    rf"|\b(?P<week>(?:(?:next|this|coming)\s+)?(?:{'|'.join(_WEEKDAYS)}|mon|tues?|wed|thu(?:rs?)?|fri|sat|sun))\b",
    re.IGNORECASE,
)


def days_ahead(text: str, today: date) -> list[tuple[re.Match[str], date | None]]:
    """
    Each day named in ``text``, read as a due date. ``None``: no such day, or one that could be two.

    "Friday" is the next one, "next Friday" the one of next week: the card says the date, so a person sees which.
    """
    return [(match, _ahead(match, today)) for match in _AHEAD.finditer(text)]


def _ahead(match: re.Match[str], today: date) -> date | None:
    if match["two"]:
        return today + timedelta(days=2)
    if match["one"]:
        return today + timedelta(days=1)
    if match["now"]:
        return today
    if count := match["days"]:
        return today + timedelta(days=int(count) if count.isdigit() else _COUNTS.index(count.casefold()) + 1)
    if week := match["week"]:
        *which, name = week.casefold().split()
        at = next(n for n, one in enumerate(_WEEKDAYS) if one.startswith(name))
        monday = today - timedelta(days=today.weekday())
        if which == ["next"]:
            return monday + timedelta(days=7 + at)
        forward = (at - today.weekday()) % 7
        # Said on a Friday, "Friday" may be today or in a week. "This Monday", said on a Friday, is past.
        if (forward == 0 and which != ["this"]) or (which == ["this"] and at < today.weekday()):
            return None
        return today + timedelta(days=forward)
    try:
        if match["iso"]:
            return date.fromisoformat(match["iso"])
        if match["numbers"]:
            one, two, year = (int(part) for part in re.findall(r"\d+", match["numbers"]))
            # 20/12 can only be December, and 12/20 too. 5/1 is May to some and January to others.
            at, number = (two, one) if one > 12 or one == two else (one, two)
            return date(2000 + year % 100, at, number) if max(one, two) > 12 or one == two else None
        words = match["dm"] or match["md"]
        year = re.search(r"\b20\d\d\b", words)
        number = re.search(r"\d{1,2}", words)
        month = re.search(_MONTH, words, re.IGNORECASE)
        if not number or not month:
            return None
        at = _MONTHS.index(month[1][:3].casefold()) + 1
        day = date(int(year[0]) if year else today.year, at, int(number[0]))
        if year or day >= today:
            return day
        # 12 Dec, said on 18 Dec, has passed: a slip. Said of 10 Jan in December it is next year's.
        return None if today - day <= _LONGEST_BACK else day.replace(year=day.year + 1)
    except ValueError:
        return None
