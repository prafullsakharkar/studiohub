"""
Conversations, in the assistant's own file. It holds no StudioHub table and no token.

Every statement names the person: a conversation of somebody else does not exist for them.

A proposal is a change waiting for Confirm: its id is a random token that only the person's browser is given, once.
Confirm claims it, and a claim succeeds once, for the person who asked, within ``PROPOSAL_MINUTES``.
"""

from __future__ import annotations

import json
import secrets
import sqlite3
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any, Literal

from studiohub_assistant.choose import Turn

_TABLES = """
CREATE TABLE IF NOT EXISTS conversation (
    id TEXT PRIMARY KEY, person TEXT NOT NULL, title TEXT NOT NULL, created_at TEXT NOT NULL, updated_at TEXT NOT NULL
) STRICT;
CREATE INDEX IF NOT EXISTS conversation_of_person ON conversation (person, updated_at);
CREATE TABLE IF NOT EXISTS message (
    id INTEGER PRIMARY KEY,
    conversation TEXT NOT NULL REFERENCES conversation (id) ON DELETE CASCADE,
    question TEXT NOT NULL, action TEXT NOT NULL, answer TEXT NOT NULL, created_at TEXT NOT NULL
) STRICT;
CREATE INDEX IF NOT EXISTS message_of_conversation ON message (conversation, id);
CREATE TABLE IF NOT EXISTS proposal (
    id TEXT PRIMARY KEY,
    person TEXT NOT NULL,
    message INTEGER NOT NULL REFERENCES message (id) ON DELETE CASCADE,
    plan TEXT NOT NULL, action TEXT NOT NULL, project TEXT, created_at TEXT NOT NULL, used_at TEXT
) STRICT;
"""

PROPOSAL_MINUTES = 10


@dataclass(frozen=True, slots=True)
class Claimed:
    message: int
    plan: dict[str, Any]
    action: dict[str, Any]
    project: str | None


Unclaimed = Literal["gone", "used", "expired"]


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


class Store:
    def __init__(self, path: str, keep_days: int) -> None:
        # One process and short statements: they run where they are called, without a pool or a thread.
        self._db = sqlite3.connect(path, isolation_level=None, check_same_thread=False)
        self._db.row_factory = sqlite3.Row
        self._db.executescript(
            "PRAGMA journal_mode = WAL; PRAGMA foreign_keys = ON; PRAGMA secure_delete = ON;" + _TABLES
        )
        self._keep = timedelta(days=keep_days)

    def close(self) -> None:
        self._db.close()

    def forget_old(self) -> int:
        """Delete what nobody has touched for the kept time (Q-102-5). Returns how many conversations went."""
        before = (datetime.now(UTC) - self._keep).isoformat(timespec="seconds")
        return self._db.execute("DELETE FROM conversation WHERE updated_at < ?", (before,)).rowcount

    def mine(self, person: str) -> list[dict[str, Any]]:
        self.forget_old()
        rows = self._db.execute(
            "SELECT id, title, updated_at FROM conversation WHERE person = ?"
            " ORDER BY updated_at DESC, rowid DESC LIMIT 100",
            (person,),
        )
        return [dict(row) for row in rows]

    def messages(self, person: str, conversation: str) -> list[dict[str, Any]] | None:
        """Its questions and answers, oldest first; ``None`` when there is no such conversation of this person."""
        if not self._owns(person, conversation):
            return None
        rows = self._db.execute(
            "SELECT id, question, answer, created_at FROM message WHERE conversation = ? ORDER BY id", (conversation,)
        )
        return [{**dict(row), "answer": json.loads(row["answer"])} for row in rows]

    def turns(self, person: str, conversation: str) -> list[Turn] | None:
        if not self._owns(person, conversation):
            return None
        rows = self._db.execute(
            "SELECT question, action FROM message WHERE conversation = ? ORDER BY id", (conversation,)
        )
        return [(row["question"], json.loads(row["action"])) for row in rows]

    def add(
        self, person: str, conversation: str | None, question: str, action: dict[str, Any], answer: dict[str, Any]
    ) -> tuple[str, int]:
        """Keep a finished question, in a new conversation when none is given. Returns the conversation and message."""
        now = _now()
        with self._db:
            self._db.execute("BEGIN")
            if conversation is None or not self._owns(person, conversation):
                conversation = str(uuid.uuid4())
                title = question if len(question) <= 80 else question[:79] + "…"
                self._db.execute(
                    "INSERT INTO conversation VALUES (?, ?, ?, ?, ?)", (conversation, person, title, now, now)
                )
            self._db.execute("UPDATE conversation SET updated_at = ? WHERE id = ?", (now, conversation))
            kept = self._db.execute(
                "INSERT INTO message (conversation, question, action, answer, created_at) VALUES (?, ?, ?, ?, ?)",
                (conversation, question, json.dumps(action), json.dumps(answer), now),
            )
        return conversation, int(kept.lastrowid or 0)

    def propose(
        self, person: str, message: int, plan: dict[str, Any], action: dict[str, Any], project: str | None
    ) -> str:
        """Keep a change until Confirm. Returns its id, which only the person's browser is given."""
        proposal = secrets.token_urlsafe(24)
        self._db.execute(
            "INSERT INTO proposal (id, person, message, plan, action, project, created_at)"
            " VALUES (?, ?, ?, ?, ?, ?, ?)",
            (proposal, person, message, json.dumps(plan), json.dumps(action), project, _now()),
        )
        return proposal

    def claim(self, person: str, proposal: str) -> Claimed | Unclaimed:
        """
        Take a proposal to carry it out: once, by the person who asked, while it is fresh.

        One statement marks it used, so a second press, a second tab or a retried request finds it used.
        """
        fresh = (datetime.now(UTC) - timedelta(minutes=PROPOSAL_MINUTES)).isoformat(timespec="seconds")
        taken = self._db.execute(
            "UPDATE proposal SET used_at = ? WHERE id = ? AND person = ? AND used_at IS NULL AND created_at >= ?"
            " RETURNING message, plan, action, project",
            (_now(), proposal, person, fresh),
        ).fetchone()
        if taken is not None:
            return Claimed(taken["message"], json.loads(taken["plan"]), json.loads(taken["action"]), taken["project"])
        row = self._db.execute(
            "SELECT used_at FROM proposal WHERE id = ? AND person = ?", (proposal, person)
        ).fetchone()
        if row is None:
            return "gone"
        return "used" if row["used_at"] else "expired"

    def message_of(self, person: str, proposal: str) -> int | None:
        row = self._db.execute(
            "SELECT message FROM proposal WHERE id = ? AND person = ?", (proposal, person)
        ).fetchone()
        return None if row is None else int(row["message"])

    def answer_of(self, person: str, message: int) -> dict[str, Any] | None:
        row = self._db.execute(
            "SELECT m.answer FROM message m JOIN conversation c ON c.id = m.conversation"
            " WHERE m.id = ? AND c.person = ?",
            (message, person),
        ).fetchone()
        return None if row is None else json.loads(row["answer"])

    def settle(self, person: str, message: int, answer: dict[str, Any]) -> None:
        """Write where a card ended into its answer, so the conversation shows it when it is opened again."""
        self._db.execute(
            "UPDATE message SET answer = ? WHERE id = ?"
            " AND conversation IN (SELECT id FROM conversation WHERE person = ?)",
            (json.dumps(answer), message, person),
        )

    def delete(self, person: str, conversation: str) -> bool:
        done = self._db.execute("DELETE FROM conversation WHERE id = ? AND person = ?", (conversation, person))
        return done.rowcount == 1

    def _owns(self, person: str, conversation: str) -> bool:
        found = self._db.execute("SELECT 1 FROM conversation WHERE id = ? AND person = ?", (conversation, person))
        return found.fetchone() is not None
