"""
"How do I" questions and the guide topic that answers each (``studiohub_assistant/guide/``).

Written before the guide, in the words a person would use, so that neither is fitted to them.
``None``: the guide must say it has nothing, because StudioHub does not do it or the guide does not cover it.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import random
import subprocess
import time
from pathlib import Path

from evals.questions import rows
from studiohub_assistant.choose import choose
from studiohub_assistant.config import Settings
from studiohub_assistant.guide import look_up, pick
from studiohub_assistant.model import ModelClient, ModelError
from studiohub_assistant.tools import AskPerson, Decline, SearchHelp

HOW_TO: list[tuple[str, str | None]] = [
    # The question set's own (questions.py, HOW).
    ("How do I submit an image sequence for review?", "submit-sequence"),
    ("how can I log my time", "log-time"),
    ("what does Pending Review mean?", "statuses"),
    ("where do I change my password", "password"),
    ("how do I split a task between two artists", "split-task"),
    ("what's the difference between a retake and on hold", "statuses"),
    ("how to add a person to a project", "add-member"),
    ("what is a playlist used for here", "playlist"),
    ("why can't I approve my own task?", "approve-rules"),
    ("how does the default reviewer work", "default-reviewer"),
    ("where can I see archived shots", "archive"),
    ("how do I turn on the morning summary email", "morning-summary"),
    ("what can you do?", "assistant"),
    ("is there a StudioHub panel for Nuke and how do I sign in to it", "dcc-panel"),
    # An artist's day.
    ("how do I send my comp to the supervisor", "submit"),
    ("how do I submit my work for review", "submit"),
    ("how can I upload a quicktime for dailies", "submit"),
    ("my render is on the server, how do I submit it without uploading", "submit-storage"),
    ("how do I submit an EXR sequence", "submit-sequence"),
    ("where do I see what I have to do today", "my-work"),
    ("where are the tasks assigned to me", "my-work"),
    ("how do I start the timer", "timer"),
    ("I started the timer on the wrong task, what now", "timer"),
    ("how do I stop the stopwatch and save the hours", "timer"),
    ("how do I fix a wrong time log", "change-time"),
    ("can I edit hours after they were approved", "change-time"),
    ("my hours were rejected, how do I send them again", "change-time"),
    ("where is the folder for my shot", "what-you-need"),
    ("where can I find the plates and references for my task", "what-you-need"),
    ("how do I change the status of a task", "change-status"),
    ("how do I mark a task as started", "change-status"),
    ("where do I read the notes on my shot", "read-notes"),
    ("how do I reply to a note", "read-notes"),
    ("how do I add a note to a shot", "add-note"),
    ("how do I attach a file to a task", "attach-file"),
    ("how do I get told when my shot is approved", "notifications"),
    ("how to turn off notifications", "notifications"),
    ("can I get a popup on my desktop when work comes back", "desktop-notices"),
    ("how do I ask for holidays", "leave"),
    ("how do I request time off", "leave"),
    ("why is my task back in retake", "statuses"),
    ("what is the difference between keep going and retake", "decide"),
    # Leads and supervisors.
    ("how do I assign a task to someone", "assign"),
    ("how do I assign several tasks at once", "assign"),
    ("how do I approve time logs", "approve-time"),
    ("how do I approve everyone's hours in one go", "approve-time"),
    ("how do I review a version", "decide"),
    ("how do I send a version back with a note", "decide"),
    ("how do I pass a version to the supervisor", "pass-on"),
    ("where do I see the work waiting for my review", "my-reviews"),
    ("how do I run dailies", "dailies"),
    ("when do artists hear about dailies notes", "dailies"),
    ("how do I make a playlist", "playlist"),
    ("how do I put versions in a playlist", "playlist"),
    ("how do I approve a shot", "sign-off"),
    ("why can't I approve this shot", "sign-off"),
    ("how do I reopen an approved task", "reopen"),
    ("how do I send an approved shot back", "reopen"),
    ("who in my team is free", "my-team"),
    ("where do I see what is late in my department", "my-team"),
    ("how do I find work that is stuck or late on the project", "attention"),
    ("who reviews a task when nobody is set", "default-reviewer"),
    # Coordinators and administrators.
    ("how do I create a task", "create-task"),
    ("how do I make a new shot", "create-shot"),
    ("how do I add many shots at once", "bulk"),
    ("how to bulk create", "bulk"),
    ("how to create episode", "create-episode"),
    ("how do I add a sequence", "create-episode"),
    ("how to bulk create episode", "bulk"),
    ("how do I bulk add tasks", "bulk"),
    ("how to bulk update shots", "bulk"),
    ("how do I upload an excel of shots", "bulk"),
    ("can I import tasks from a csv", "bulk"),
    ("how to create multiple assets", "bulk"),
    ("how do I switch to another project", "switch-project"),
    ("why don't I see my project", "no-project"),
    ("I can't see a shot, what is wrong", "no-project"),
    ("how do I take someone off a project", "add-member"),
    ("how do I archive a shot", "archive"),
    ("how do I bring back something I archived", "archive"),
    ("how do I give someone a role", "give-role"),
    ("how do I let somebody use the AI assistant", "give-role"),
    ("how do I export the task list", "export"),
    ("how do I download a list as csv", "export"),
    ("how do I publish a version", "publish"),
    ("what is a hero version", "publish"),
    # Their own account.
    ("how do I switch on two factor authentication", "two-factor"),
    ("I lost my phone, how do I sign in", "two-factor"),
    ("how do I sign out everywhere", "sessions"),
    ("how do I make an access token", "dcc-panel"),
    ("how do I change to the light theme", "theme"),
    ("how do I log time on a task for yesterday", "log-time"),
    # Not in the guide: say so.
    ("how do I connect StudioHub to Deadline", None),
    ("how do I set up the render farm", None),
    ("how do I import a budget from Excel", None),
    ("how do I send an invoice to the client", None),
    ("how do I change the company logo", None),
    ("how do I book a meeting room in Outlook", None),
    ("how do I print a call sheet", None),
    ("how do I use the node graph", None),
    ("how do I restart the server", None),
    ("what does the farm status in the header mean", None),
]

# Written by the local model (qwen3.8:27b, 2026-12-18) from the pages' titles alone: it saw neither their text nor
# their other names. The pages that answer each were settled before the page choice was first run.
WRITTEN_BY_MODEL: list[tuple[str, tuple[str | None, ...]]] = [
    ("What's on my plate today?", ("my-work", "morning-summary")),
    ("Where do I see my current assignments?", ("my-work",)),
    ("How do I see what I'm supposed to be doing right now?", ("my-work",)),
    ("Where are the source plates for this shot?", ("what-you-need",)),
    ("I can't find the ref pack, where is it?", ("what-you-need",)),
    ("Which folder has the assets I need for this?", ("what-you-need",)),
    ("How do I mark this as done?", ("change-status",)),
    ("I'm stuck, how do I flag this as blocked?", ("change-status", "add-note", None)),
    ("Can I move this back to in-progress?", ("change-status",)),
    ("How do I start the clock?", ("timer",)),
    ("Is the timer running in the background?", ("timer",)),
    ("Where is the stop button?", ("timer",)),
    ("How do I record my hours for this shot?", ("log-time",)),
    ("I forgot to start the timer, can I still enter time?", ("log-time",)),
    ("Where do I put in my daily hours?", ("log-time",)),
    ("I logged 5 hours but it was only 2, how do I fix that?", ("change-time",)),
    ("I sent the time report to the wrong shot, how do I resend it?", ("change-time",)),
    ("How do I edit my previous entry?", ("change-time",)),
    ("Where are the notes from the supervisor?", ("read-notes",)),
    ("How do I reply to a comment?", ("read-notes",)),
    ("Did anyone leave feedback on my last pass?", ("read-notes",)),
    ("How do I leave a comment for the lead?", ("add-note",)),
    ("Can I add a question to this shot?", ("add-note",)),
    ("Where do I type my query?", ("add-note",)),
    ("How do I upload my render?", ("attach-file", "submit", "submit-sequence", "submit-storage")),
    ("Where do I add my version files?", ("attach-file",)),
    ("I want to share a reference, how do I attach it?", ("attach-file",)),
    ("How do I request next week off?", ("leave",)),
    ("I need to take a day off, where do I say it?", ("leave",)),
    ("How do I block out my vacation?", ("leave",)),
    ("How do I send this to the lead for review?", ("submit",)),
    ("I'm ready for sign-off, what's the next step?", ("submit", "submit-sequence", "submit-storage")),
    ("How do I push my final version out?", ("submit", "publish")),
    ("How do I upload the full exr stack?", ("submit-sequence", "submit-storage")),
    ("Where do I send the image sequence?", ("submit-sequence",)),
    ("I have the frames, how do I deliver them?", ("submit-sequence",)),
    ("How do I get this local file onto the shared drive for the team?", ("submit-storage", "submit", None)),
    (
        "I finished my render, what's the next step to get it in the system?",
        ("submit-storage", "submit", "submit-sequence"),
    ),
    ("Is there a button to push my completed shot to the project folder?", ("submit-storage", "submit", None)),
    ("What does 'WIP' actually stand for?", ("statuses", None)),
    ("Is 'QC' different from 'Review'?", ("statuses", None)),
    ("Why is my shot showing as 'Hold'?", ("statuses",)),
    ("Where do I see the clips that need my sign-off?", ("my-reviews", "sign-off", "dailies")),
    ("I don't see anything in my queue, am I missing something?", ("my-reviews",)),
    ("How do I check if there are new items assigned to me?", ("my-reviews", "my-work", "notifications")),
    ("How do I tell the artist it looks good?", ("decide", "add-note")),
    ("I want to send this back with notes, how do I do that?", ("decide",)),
    ("Can I mark this as 'Needs Change'?", ("decide",)),
    ("I don't think I'm the right person for this, how do I send it up?", ("pass-on", "assign", "my-reviews")),
    ("Can I forward this review to the supervisor?", ("pass-on",)),
    ("How do I escalate this to a higher level of review?", ("pass-on",)),
    ("Why is the 'Approve' button greyed out?", ("approve-rules",)),
    ("I have permission, so why can't I sign this off?", ("approve-rules", "sign-off")),
    ("What's blocking me from accepting this version?", ("approve-rules", "decide")),
    ("How do I set up the morning review session?", ("dailies", "playlist")),
    ("I need to create a show for the client call later, how do I do it?", ("dailies", "playlist", None)),
    ("Where is the tool to schedule the daily check-in?", ("dailies", None)),
    ("How do I bundle these clips into a custom sequence?", ("playlist",)),
    ("I want to make a highlight reel, where do I start?", ("playlist",)),
    ("Can I create a specific order for these shots to play together?", ("playlist",)),
    ("How do I officially close out this shot?", ("sign-off",)),
    ("I'm happy with it, how do I mark it as final?", ("sign-off", "decide", "publish")),
    ("What is the process to lock in this version?", ("sign-off", "decide", "publish")),
    ("We found a bug after approval, how do I kick it back?", ("reopen",)),
    ("I need to change something on a signed-off shot, is that allowed?", ("reopen",)),
    ("How do I undo an approval if I made a mistake?", ("reopen",)),
    ("How do I make this version the main one everyone uses?", ("publish",)),
    ("I want to set this as the final output, how do I do that?", ("publish",)),
    ("Is there a way to promote this draft to the hero version?", ("publish",)),
    ("Who's falling behind on their assigned shots?", ("my-team", "attention")),
    ("How is the workload looking across the group?", ("my-team",)),
    ("Can I see a summary of what my team has finished vs. pending?", ("my-team",)),
    ("Which shots are past due?", ("attention", "my-team")),
    ("Show me everything stalled for over 3 days.", ("attention",)),
    ("What’s blocking our delivery this week?", ("attention",)),
    ("Who should I put on this render?", ("assign", "my-team")),
    ("I need to give this cleanup job to someone.", ("assign",)),
    ("How do I link this work item to a specific artist?", ("assign",)),
    ("Can we break this layout into two parts?", ("split-task",)),
    ("I want to share this animation task with my partner.", ("split-task",)),
    ("How do I divide this compositing job between two people?", ("split-task",)),
    ("I need to sign off on the team’s hours.", ("approve-time",)),
    ("How do I confirm these logged days are correct?", ("approve-time", "change-time")),
    ("Where do I rubber-stamp the weekly timesheets?", ("approve-time",)),
    ("Who automatically gets the first look at my shots?", ("default-reviewer",)),
    ("Why did my supervisor get pinged instead of the producer?", ("default-reviewer", "notifications")),
    ("How does the system pick the first approver?", ("default-reviewer",)),
    ("I need to log a new cleanup job.", ("create-task", "log-time")),
    ("How do I add a task for this specific effect?", ("create-task",)),
    ("Can I start a new work item from the main board?", ("create-task",)),
    ("I need to set up shot 010 for production.", ("create-shot",)),
    ("How do I add a new shot to the sequence?", ("create-shot",)),
    ("Where do I register a new camera shot?", ("create-shot",)),
    ("I deleted a shot by accident, can I bring it back?", ("archive",)),
    ("I want to hide this old campaign from the view.", ("archive",)),
    ("How do I move finished work out of the active list?", ("archive",)),
    ("I need this list for the client report.", ("export",)),
    ("Can I pull these numbers into Excel?", ("export",)),
    ("How do I download the current status sheet?", ("export",)),
    ("I need to hop over to the movie project.", ("switch-project",)),
    ("How do I change the context to the other show?", ("switch-project",)),
    ("I’m working on the commercial now, where do I go?", ("switch-project",)),
    ("I can’t find the show I’m supposed to be on.", ("no-project",)),
    ("Why is my dashboard empty?", ("no-project",)),
    ("I don’t see my assigned work anywhere.", ("no-project", "my-work")),
    ("I need to bring the new intern onto the show.", ("add-member",)),
    ("How do I give the freelancer access?", ("add-member", "give-role")),
    ("I want to remove someone who left the team.", ("add-member", "give-role", None)),
    ("How do I stop getting pinged for every single file move? I can’t focus.", ("notifications",)),
    ("Can I filter out the status updates from the lighting team? It’s just noise for me.", ("notifications",)),
    ("I keep missing critical alerts. How do I make sure only high-priority stuff comes through?", ("notifications",)),
    (
        "My screen is cluttered with pop-ups. How do I get these to show on my desktop instead?",
        ("desktop-notices", "notifications"),
    ),
    (
        "Is there a way to have the app notify me directly on my OS so I don’t have to look at the browser?",
        ("desktop-notices",),
    ),
    ("Why am I not seeing the pop-up on my machine? I thought I enabled desktop alerts.", ("desktop-notices",)),
    ("Does this email come in at 8 AM or 9 AM? I’m always late to check my inbox.", ("morning-summary", None)),
    (
        "Can I customize what’s in that daily email? I don’t need the asset list, just the deadlines.",
        ("morning-summary", None),
    ),
    ("I missed today’s summary. Can I get it sent to me again or view an archive?", ("morning-summary", None)),
    ("I’m locked out. How do I reset my login credentials?", ("password",)),
    ("My old password is getting flagged as weak. Where do I update it?", ("password",)),
    ("I think I have the wrong password. Can you tell me the link to change it?", ("password",)),
    ("My phone isn’t getting the code. How do I set up 2FA properly?", ("two-factor",)),
    ("I lost my phone. How do I log in without the second factor?", ("two-factor",)),
    ("Is 2FA mandatory for all artists now? Where do I turn it on?", ("two-factor",)),
    ("Something looks off. How do I check if my account is logged in elsewhere?", ("sessions",)),
    ("I think someone else might be using my session. Can I see active logins and kill them?", ("sessions",)),
    ("Why does it say I have multiple active sessions? I only have one laptop.", ("sessions",)),
    ("The white background is giving me a headache. How do I switch to dark mode?", ("theme",)),
    ("My eyes are straining in the dark studio. Is there a light mode?", ("theme",)),
    ("How do I match my StudioHub colors to my DCC settings?", ("theme", None)),
    ("The plugin isn’t showing up in Nuke. How do I enable the StudioHub tab?", ("dcc-panel",)),
    ("Can I update the shot status without leaving Maya? Where’s the panel?", ("dcc-panel",)),
    ("I’m in Houdini and I can’t find the button to sync my render stats.", ("dcc-panel", None)),
    ("I need to let the new intern view the project. How do I set their permissions?", ("give-role", "add-member")),
    (
        "Can I make someone a supervisor for just this one sequence?",
        ("give-role", "add-member", "default-reviewer", None),
    ),
    ("How do I promote my team member to lead on the next project?", ("give-role", "add-member")),
    ("What can this auto-assistant actually do for me? Can it clean up my task list?", ("assistant", None)),
    ("Does the assistant pull the latest versions automatically? I’m tired of doing it manually.", ("assistant", None)),
    ("I’ve got a backlog. Can the assistant prioritize my to-dos for me?", ("assistant", None)),
]


async def main() -> None:
    """
    uv run python -m evals.how_to --model qwen3.8:27b --out evals/results/phase-5/how-to --whole

    Every answer is added to ``<out>.jsonl`` as it comes and a run started again asks only what is left. The order is
    shuffled, the same way each time, so that a run stopped half way is still a fair sample. Pauses while this
    machine's card is at ``--hot`` degrees, until it is back at ``--cool``.
    """
    parser = argparse.ArgumentParser()
    parser.add_argument("--url", default="http://127.0.0.1:11434")
    parser.add_argument("--model", required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--whole", action="store_true", help="as a person asks it: the action first, then the page")
    parser.add_argument("--hot", type=int)
    parser.add_argument("--cool", type=int, default=85)
    args = parser.parse_args()
    asked = [("own", words, (page,)) for words, page in HOW_TO]
    asked += [("written_by_model", words, right) for words, right in WRITTEN_BY_MODEL]
    # What is not about StudioHub must not get a page either.
    asked += [("off_topic", row["message"], (None,)) for row in rows() if row["set"] == "off_topic"]
    random.Random(1).shuffle(asked)  # noqa: S311
    args.out.parent.mkdir(parents=True, exist_ok=True)
    progress = args.out.with_suffix(".jsonl")
    lines = [json.loads(line) for line in progress.read_text().splitlines()] if progress.exists() else []
    done = {line["question"] for line in lines}
    client = ModelClient(Settings(model_url=args.url, model=args.model, silence_timeout=600, total_timeout=600))
    try:
        for name, words, right in asked:
            if words in done:
                continue
            if args.hot and degrees() >= args.hot:
                while degrees() > args.cool:
                    await asyncio.sleep(5)
            started = time.monotonic()
            try:
                if args.whole:
                    action, page = await look_up(client, await choose(client, words), words, follows=False)
                    other = not isinstance(action, SearchHelp | AskPerson | Decline)
                else:
                    page, other = await pick(client, words), False
                # A page beside a question counts: the person sees it.
                chose = f"action: {action.action}" if other else page.id if page else None  # type: ignore[attr-defined]
            except ModelError as error:
                chose = f"error: {error.code}"
            line = {"set": name, "question": words, "right": right, "chose": chose}
            line |= {"good": chose in right, "seconds": round(time.monotonic() - started, 2)}
            lines.append(line)
            with progress.open("a") as file:
                file.write(json.dumps(line, ensure_ascii=False) + "\n")
            print("ok  " if line["good"] else "MISS", line["seconds"], words, "->", chose, flush=True)
    finally:
        await client.close()
    result = {}
    for name in ("own", "written_by_model", "off_topic"):
        part = [line for line in lines if line["set"] == name]
        seconds = sorted(line["seconds"] for line in part)
        result[name] = {
            "right": sum(line["good"] for line in part),
            "of": len(part),
            "seconds": {"half": seconds[len(seconds) // 2], "slowest": seconds[-1]},
            "misses": [{key: line[key] for key in ("question", "right", "chose")} for line in part if not line["good"]],
        }
        print(name, result[name]["right"], "of", result[name]["of"], result[name]["seconds"])
    args.out.with_suffix(".json").write_text(json.dumps(result, indent=1, ensure_ascii=False) + "\n")


def degrees() -> int:
    asked = ["nvidia-smi", "--query-gpu=temperature.gpu", "--format=csv,noheader"]
    return int(subprocess.run(asked, capture_output=True, text=True, check=True).stdout.split()[0])  # noqa: S603


if __name__ == "__main__":
    asyncio.run(main())
