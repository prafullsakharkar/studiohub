"""
What the model may ask for: a short, fixed list. It chooses one and fills in its values; code does the rest.

Every option is on a list here because the API ignores a filter it does not know and returns no rows for a
name it cannot match: either would turn a slip of the model into a confident wrong number.
"""

from __future__ import annotations

from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, TypeAdapter

Text = Annotated[str, Field(min_length=1, max_length=200)]
Code = Annotated[str, Field(min_length=1, max_length=80)]

Project = Annotated[
    Code | None, Field(default=None, description="a project's code or name, only when the person names one")
]

TaskStatus = Literal["Not Started", "In Progress", "Pending Review", "Retake", "Approved"]
ShotStatus = Literal["Not Started", "In Progress", "Pending Review", "Retake", "Approved", "On Hold"]
Priority = Literal["Critical", "High", "Medium", "Low"]
# A time the person names. Code works out its dates, in the studio's time zone; weeks start on Monday.
Period = Literal[
    "today",
    "yesterday",
    "this_week",
    "last_week",
    "this_month",
    "last_month",
    "last_7_days",
    "last_30_days",
    "this_year",
]


class Action(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class FindRecord(Action):
    """Open one record the person names by its code or name."""

    action: Literal["find_record"]
    kind: Literal["project", "episode", "sequence", "shot", "asset", "task", "version", "person"] = Field(
        description="SH010 is a shot, SH010_COMP (a step of work on it) a task, SH010_COMP_v003 a version"
    )
    name: Code = Field(description="the code or name, as the person wrote it")
    project: Project


class ListTasks(Action):
    """List tasks, as rows. "My tasks" is assignee "me"."""

    action: Literal["list_tasks"]
    status: TaskStatus | None = None
    priority: Priority | None = None
    department: Text | None = Field(default=None, description="such as Compositing")
    assignee: Text | None = Field(default=None, description='a person\'s name, or "me"')
    shot: Code | None = None
    overdue: bool | None = Field(default=None, description="true for tasks past their due date")
    project: Project


class ListShots(Action):
    """List shots, as rows."""

    action: Literal["list_shots"]
    status: ShotStatus | None = None
    sequence: Code | None = None
    project: Project


class ListVersions(Action):
    """List versions, as rows: work submitted for review."""

    action: Literal["list_versions"]
    status: TaskStatus | None = Field(default=None, description='"waiting for review" is Pending Review')
    reviewer: Text | None = Field(default=None, description='a person\'s name, or "me"')
    shot: Code | None = None
    department: Text | None = None
    project: Project


class RunMetric(Action):
    """One figure, a total, a trend or a ranking: how many, how much, which has the most, per something."""

    action: Literal["run_metric"]
    metric: Literal[
        "task_count",
        "shot_count",
        "version_count",
        "overdue_task_count",
        "retake_count",
        "hours_logged",
        "completed_task_count",
        "submitted_version_count",
    ] = Field(
        description="the *_count of tasks, shots and versions counts them as they are now; retake_count, hours_logged, "
        "completed_task_count and submitted_version_count add up what happened, over a period or by week"
    )
    group_by: Literal["none", "status", "department", "person", "sequence", "project", "week"]
    status: ShotStatus | None = None
    department: Text | None = None
    person: Text | None = Field(default=None, description='a person\'s name, or "me"')
    sequence: Code | None = None
    period: Period | None = Field(default=None, description="only when the person names a time, such as last week")
    project: Project


class SearchHelp(Action):
    """How something is done in StudioHub, or what a word, status or screen in it means."""

    action: Literal["search_help"]
    query: Text


class SetTaskStatus(Action):
    """Propose a new status for a task."""

    action: Literal["set_task_status"]
    task: Code
    status: TaskStatus


class AssignTask(Action):
    """Propose giving a task to a person."""

    action: Literal["assign_task"]
    task: Code
    person: Text = Field(description='the name the person wrote, or "me" if they said so')


class LogTime(Action):
    """Propose logging hours on a task."""

    action: Literal["log_time"]
    task: Code
    hours: Annotated[float, Field(gt=0, le=24)]
    note: Text | None = None


class AddNote(Action):
    """Propose adding a note to a shot, asset or task."""

    action: Literal["add_note"]
    record: Code
    text: Annotated[str, Field(min_length=1, max_length=2000)]


class ChangeMany(Action):
    """Propose one and the same change for several tasks or shots, named or described ("all my comp tasks in SQ010"). \
Also for a new priority or due date, and for two changes together, when it is one task."""

    action: Literal["change_many"]
    kind: Literal["task", "shot"]
    status: ShotStatus | None = Field(default=None, description="the new status")
    person: Text | None = Field(default=None, description='who they go to, as the person wrote it, or "me"')
    priority: Priority | None = Field(default=None, description="the new priority")
    due: Text | None = Field(default=None, description="the new due date, as the person wrote it")


class CreateMany(Action):
    """Propose making new episodes, sequences, shots, assets or tasks in StudioHub, one or several."""

    action: Literal["create_records"]
    kind: Literal["episode", "sequence", "shot", "asset", "task"]
    names: Annotated[str, Field(min_length=1, max_length=1500)] | None = Field(
        default=None,
        description='what to make, as the person wrote it: "SH010 to SH050 step 10", "Dragon, Sword", or for tasks the '
        'work, "comp and lighting"',
    )


class AskPerson(Action):
    """Ask one short question, when the request is about StudioHub but a needed value is missing or unclear."""

    action: Literal["ask_person"]
    question: Text


class Decline(Action):
    """The request is not about StudioHub or the work tracked in it."""

    action: Literal["decline"]


READS = (FindRecord, ListTasks, ListShots, ListVersions, RunMetric, SearchHelp)
WRITES = (SetTaskStatus, AssignTask, LogTime, AddNote, ChangeMany, CreateMany)
OTHER = (AskPerson, Decline)
ACTIONS: tuple[type[Action], ...] = (*READS, *WRITES, *OTHER)

_BY_NAME = {cls.model_fields["action"].annotation.__args__[0]: cls for cls in ACTIONS}  # type: ignore[union-attr]
NAMES = tuple(_BY_NAME)


def is_write(action: Action) -> bool:
    """Whether it changes anything: decided by the class, never by the model."""
    return isinstance(action, WRITES)


def _properties(cls: type[Action]) -> tuple[dict[str, Any], list[str]]:
    """The fields as plain JSON schema, and the names of the ones that may not be left out."""
    schema = TypeAdapter(cls).json_schema()
    properties = {}
    for name, value in schema["properties"].items():
        if "anyOf" in value:
            value = {**value["anyOf"][0], **{k: v for k, v in value.items() if k == "description"}}
        # Lengths and limits are left to ``parse``: the model server turns them into slow, size-limited grammars.
        properties[name] = {k: v for k, v in value.items() if k in {"type", "enum", "const", "description"}}
    return properties, schema["required"]


def _or_null(value: dict[str, Any]) -> dict[str, Any]:
    value = {**value, "type": [value["type"], "null"]}
    return {**value, "enum": [*value["enum"], None]} if "enum" in value else value


def answer_schema() -> dict[str, Any]:
    """
    The schema the model's choice is held to while it writes: exactly one action with its own fields.

    Every field has to be written, ``null`` for "not mentioned". The model server makes the model write them in
    this order, so one that could be skipped could not be gone back to: "approved versions on SH220" skipped the
    status, and ended as the department "Approved" (the first run of 2026-12-17).
    """
    options = []
    for cls in ACTIONS:
        properties, required = _properties(cls)
        properties = {key: value if key in required else _or_null(value) for key, value in properties.items()}
        options.append(
            {"type": "object", "properties": properties, "required": list(properties), "additionalProperties": False}
        )
    return {"anyOf": options}


def catalogue() -> str:
    """The same list in words, for the instructions."""
    lines = []
    for name, cls in _BY_NAME.items():
        properties, required = _properties(cls)
        fields = []
        for key, value in properties.items():
            if key == "action":
                continue
            kind = " | ".join(value["enum"]) if "enum" in value else value.get("type", "")
            about = f", {value['description']}" if "description" in value else ""
            fields.append(f"    {key}{'' if key in required else ' (optional)'}: {kind}{about}")
        lines += [f"- {name}: {' '.join((cls.__doc__ or '').split())}", *fields]
    return "\n".join(lines)


def parse(data: dict[str, Any]) -> Action:
    """The checked action. Raises ``ValueError`` (pydantic's) for anything not on the list."""
    cls = _BY_NAME.get(str(data.get("action")))
    if cls is None:
        raise ValueError("unknown action")
    return cls.model_validate({key: value for key, value in data.items() if value is not None})
