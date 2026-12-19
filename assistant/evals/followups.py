"""
Follow-up questions: each conversation is messages with the action expected for each (invented, as in questions.py).

    uv run python -m evals.followups --model qwen3.8:27b [--cpu]
"""

from __future__ import annotations

import argparse
import asyncio
import time
from collections.abc import AsyncIterator
from typing import Any

from evals.questions import ASK, NO, PROJECTS, Expected, a, find, make, matches, metric, shots, tasks, versions
from studiohub_assistant.choose import Turn, choose
from studiohub_assistant.config import Settings
from studiohub_assistant.model import ModelClient, ModelError

TALKS: list[list[tuple[str, Expected]]] = [
    [("my tasks", tasks(assignee="me")), ("only the retakes", tasks(assignee="me", status="Retake")), ("and Priya's?", [tasks(assignee="priya", status="Retake"), tasks(assignee="priya")])],
    [("how many tasks are overdue", metric("overdue_task_count")), ("per department", metric("overdue_task_count", "department")), ("and per person?", metric("overdue_task_count", "person"))],
    [("shots in SQ010", shots(sequence="SQ010")), ("which of them are approved", shots(sequence="SQ010", status="Approved")), ("same for SQ020", shots(sequence="SQ020", status="Approved"))],
    [("show SH010", find("shot", "SH010")), ("its tasks", tasks(shot="SH010")), ("and the versions", versions(shot="SH010"))],
    [("log time on SH010_COMP", ASK), ("2 hours", a("log_time", task="SH010_COMP", hours=2))],
    [("assign SH030_ANIM", ASK), ("to Meera", a("assign_task", task="SH030_ANIM", person="meera"))],
    [("lighting tasks in progress", tasks(department="lighting", status="In Progress")), ("what's the capital of Spain", NO), ("ok, and in FX?", tasks(department="fx", status="In Progress"))],
    [("how many shots are on hold", [metric("shot_count", status="On Hold")]), ("show them", shots(status="On Hold"))],
    [("versions waiting for my review", [versions(reviewer="me"), versions(reviewer="me", status="Pending Review")]), ("how many tasks do I have", metric("task_count", person="me"))],
    [("overdue tasks in GOA", tasks(overdue=True, project="GOA")), ("and in MIRAGE?", tasks(overdue=True, project="MIRAGE")), ("only comp", tasks(overdue=True, project="MIRAGE", department="comp"))],
    [("retakes in GOA", tasks(status="Retake", project="GOA")), ("how many shots are approved?", metric("shot_count", status="Approved")), ("Which tasks are overdue?", tasks(overdue=True))],
    [("Priya's tasks in lighting", tasks(assignee="priya", department="lighting")), ("show me all shots in SQ030", shots(sequence="SQ030")), ("How many versions are waiting for review?", metric("version_count", status="Pending Review"))],
    [("hours logged last week", metric("hours_logged", period="last_week")), ("and this week?", metric("hours_logged", period="this_week")), ("per person", metric("hours_logged", "person", period="this_week"))],
    [("retakes per department", metric("retake_count", "department")), ("only last month", metric("retake_count", "department", period="last_month")), ("which tasks are in retake now?", tasks(status="Retake"))],
    # The owner's own conversation of 2026-12-19.
    [("create shot 0010 to 0050", make("shot")), ("new sequence 001", make("sequence")), ("ok create episode E001", make("episode")), ("create it", make("episode"))],
    [("new sequence 001", make("sequence")), ("in EP101", make("sequence")), ("now create shots 0010 to 0050 in it", make("shot"))],
    [("set the due date of SH010_COMP", [ASK, a("change_many", kind="task")]), ("20/12/2026", a("change_many", kind="task", due="20/12/2026"))],
    *[[row] for row in PROJECTS],
]  # fmt: skip


class Processor(ModelClient):
    """Leaves the graphics card alone."""

    def stream(self, messages: list[dict[str, Any]], **options: Any) -> AsyncIterator[str]:
        return super().stream(messages, extra_options={"num_gpu": 0, "num_thread": 40}, **options)


async def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--url", default="http://127.0.0.1:11434")
    parser.add_argument("--model", required=True)
    parser.add_argument("--cpu", action="store_true")
    args = parser.parse_args()
    settings = Settings(model_url=args.url, model=args.model, silence_timeout=600, total_timeout=600)
    client = (Processor if args.cpu else ModelClient)(settings)
    right = asked = 0
    try:
        for talk in TALKS:
            earlier: list[Turn] = []
            for message, expected in talk:
                started = time.monotonic()
                try:
                    chosen = (await choose(client, message, earlier=earlier)).action.model_dump(exclude_none=True)
                except ModelError as error:
                    chosen = {"action": error.code}
                good = matches(chosen, expected)
                right, asked = right + good, asked + 1
                print(
                    "ok  " if good else "MISS",
                    f"{time.monotonic() - started:5.1f}s",
                    " > ".join([*(said for said, _ in earlier), message]),
                    "" if good else chosen,
                    flush=True,
                )
                earlier.append((message, chosen))
    finally:
        await client.close()
    print(f"{right} of {asked}")


if __name__ == "__main__":
    asyncio.run(main())
