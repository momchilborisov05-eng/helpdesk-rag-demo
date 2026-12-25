"""The company's one list: questions the pages could not answer and what the owner wrote back, kept in a file on disk.

``ask`` gives the visitor a receipt. With it, and only with it, the same visitor can leave an email address for that
question; the list itself and its numbers never go to visitors.
"""

from __future__ import annotations

import secrets
import sqlite3
import threading
import time
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path

from .articles import Article
from .owner import one_line
from .text import content_stems

RECEIPT_SECONDS = 86_400.0  # how long a visitor can still leave an address
SETTLE_SECONDS = 60  # a question is mailed after this time, so an address that follows it goes along
IN_A_LETTER = 50
WITH_A_QUESTION = 20  # the most owner's answers that are read with one question

_TABLES = """
CREATE TABLE IF NOT EXISTS questions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    asked_as TEXT NOT NULL UNIQUE,
    question TEXT NOT NULL,
    before TEXT NOT NULL,
    answer TEXT NOT NULL DEFAULT '',
    answered TEXT NOT NULL DEFAULT '',
    asked REAL NOT NULL,
    times INTEGER NOT NULL DEFAULT 1,
    mailed INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS askings (
    receipt TEXT PRIMARY KEY,
    question INTEGER NOT NULL REFERENCES questions (id) ON DELETE CASCADE,
    at REAL NOT NULL,
    email TEXT NOT NULL DEFAULT '',
    mailed INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS askings_by_question ON askings (question);
"""


def _key(question: str) -> str:
    return one_line(question).casefold().rstrip("?!. ")


def _day(at: float) -> str:
    return datetime.fromtimestamp(at, UTC).date().isoformat()


class AnswerBook:
    """``max_open``: how many open questions are kept. Past it the oldest goes, and first one that nobody waits for."""

    def __init__(self, path: Path, *, category: str, max_open: int = 1000, clock: Callable[[], float] = time.time):
        path.parent.mkdir(parents=True, exist_ok=True)
        self._category, self._max_open, self._clock = category, max_open, clock
        self._lock = threading.Lock()  # the mail goes out from a thread of its own
        self._db = sqlite3.connect(path, check_same_thread=False, isolation_level=None, timeout=10)
        self._db.row_factory = sqlite3.Row
        self._db.execute("PRAGMA foreign_keys = ON")
        self._db.execute("PRAGMA secure_delete = ON")  # what the owner deletes is overwritten in the file as well
        self._db.executescript(_TABLES)

    def close(self) -> None:
        with self._lock:
            self._db.close()

    def _run(self, sql: str, *values) -> sqlite3.Cursor:
        with self._lock, self._db:
            return self._db.execute(sql, values)

    def _all(self, sql: str, *values) -> list[sqlite3.Row]:
        with self._lock:
            return self._db.execute(sql, values).fetchall()

    # What visitors do

    def ask(self, question: str, before: str = "") -> str:
        now, receipt = self._clock(), secrets.token_urlsafe(16)
        self._run("INSERT INTO questions (asked_as, question, before, asked) VALUES (?, ?, ?, ?) "
                  "ON CONFLICT (asked_as) DO UPDATE SET times = times + 1",
                  _key(question), one_line(question), one_line(before), now)
        self._run("INSERT INTO askings (receipt, question, at) SELECT ?, id, ? FROM questions WHERE asked_as = ?",
                  receipt, now, _key(question))
        self._run("DELETE FROM questions WHERE answer = '' AND id NOT IN (SELECT q.id FROM questions q "
                  "WHERE q.answer = '' ORDER BY EXISTS (SELECT 1 FROM askings a WHERE a.question = q.id "
                  "AND a.email != '') DESC, q.id DESC LIMIT ?)", self._max_open)
        return receipt

    def contact(self, receipt: str, email: str) -> bool:
        """The visitor who holds ``receipt`` wants the answer at ``email``."""
        return self._run("UPDATE askings SET email = ?, mailed = 0 WHERE receipt = ? AND at > ?",
                         email, receipt, self._clock() - RECEIPT_SECONDS).rowcount == 1

    def answers(self, question: str) -> list[Article]:
        """The published answers, or the ones closest to ``question`` when there are many."""
        found = [Article(f"answer-{r['id']}", r["question"], self._category, r["answer"], r["answered"])
                 for r in self._all("SELECT * FROM questions WHERE answered != '' ORDER BY answered DESC, id DESC")]
        if len(found) > WITH_A_QUESTION:
            asked = set(content_stems(question))
            found.sort(key=lambda a: -len(asked & set(content_stems(f"{a.title} {a.body}"))))
        return found[:WITH_A_QUESTION]

    def article(self, slug: str) -> Article | None:
        for r in self._all("SELECT * FROM questions WHERE answered != '' AND 'answer-' || id = ?", slug):
            return Article(slug, r["question"], self._category, r["answer"], r["answered"])
        return None

    # What the owner does

    def questions(self) -> list[dict]:
        """Waiting questions first, the newest on top, each with the visitors who left an address."""
        contacts: dict[int, list[dict]] = {}
        for r in self._all("SELECT question, email, at FROM askings WHERE email != '' ORDER BY at DESC"):
            contacts.setdefault(r["question"], []).append({"email": r["email"], "asked": _day(r["at"])})
        rows = self._all("SELECT * FROM questions ORDER BY answered != '', id DESC")
        return [{"id": r["id"], "question": r["question"], "before": r["before"], "answer": r["answer"],
                 "answered": r["answered"], "asked": _day(r["asked"]), "times": r["times"],
                 "contacts": contacts.get(r["id"], [])} for r in rows]

    def publish(self, number: int, question: str, answer: str) -> bool:
        return self._run("UPDATE questions SET question = ?, answer = ?, answered = ? WHERE id = ?",
                         question, answer, _day(self._clock()), number).rowcount == 1

    def unpublish(self, number: int) -> bool:
        """The chat stops using the answer; its text stays on the owner's page."""
        return self._run("UPDATE questions SET answered = '' WHERE id = ?", number).rowcount == 1

    def delete(self, number: int) -> bool:
        """Gone for good, together with the addresses that visitors left for it."""
        return self._run("DELETE FROM questions WHERE id = ?", number).rowcount == 1

    # What the postman does

    def unsent(self) -> list[dict]:
        """Open questions and customers' addresses that the owner has not got by email yet, the oldest first."""
        before = self._clock() - SETTLE_SECONDS
        waiting = "SELECT question FROM askings WHERE email != '' AND mailed = 0 AND at < ?"
        rows = self._all("SELECT * FROM questions WHERE (answer = '' AND mailed = 0 AND asked < ?) "
                         f"OR id IN ({waiting}) ORDER BY id LIMIT ?", before, before, IN_A_LETTER)
        return [{"id": r["id"], "question": r["question"], "before": r["before"], "times": r["times"],
                 "contacts": [dict(c) for c in self._all(
                     "SELECT receipt, email FROM askings WHERE question = ? AND email != '' AND mailed = 0", r["id"])]}
                for r in rows]

    def mark_sent(self, items: list[dict]) -> None:
        """Only what was in the letter: an address that was changed since then goes with the next one."""
        for item in items:
            self._run("UPDATE questions SET mailed = 1 WHERE id = ?", item["id"])
            for c in item["contacts"]:
                self._run("UPDATE askings SET mailed = 1 WHERE receipt = ? AND email = ?", c["receipt"], c["email"])

    def expire(self) -> None:
        """Forgets the receipts nobody used."""
        self._run("DELETE FROM askings WHERE email = '' AND at < ?", self._clock() - RECEIPT_SECONDS)
