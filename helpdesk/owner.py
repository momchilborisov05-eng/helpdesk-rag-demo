"""Questions the pages could not answer, and what the owner of the practice wrote back.

In this demo every visitor has a list of their own, so nobody reads what another visitor typed. A list lives in memory
only and is erased half an hour after its last use.
"""

from __future__ import annotations

import re
import secrets
import time
from collections import OrderedDict
from collections.abc import Callable
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime

from .articles import Article

CATEGORY = "Answered by the practice"
_HEADING_MARK = re.compile(r"^[ \t]*#+[ \t]*", re.M)


@dataclass(frozen=True)
class Question:
    id: int
    question: str
    before: str = ""  # the question asked just before it, for "and on Sunday?"
    answer: str = ""
    answered: str = ""  # the date of the answer, empty while the question waits


@dataclass
class _Desk:
    used: float
    questions: list[Question] = field(default_factory=list)
    last_id: int = 0


def one_line(text: str) -> str:
    return " ".join(text.replace("\x00", "").split())


def plain_answer(text: str) -> str:
    """The owner writes sentences, not pages: a line that starts with # would otherwise become a heading."""
    return _HEADING_MARK.sub("", text.replace("\x00", "").replace("\r\n", "\n")).strip()


class Desks:
    def __init__(self, *, max_questions: int = 20, ttl: float = 1800, max_open: int = 500,
                 clock: Callable[[], float] = time.time):
        self._max_questions, self._ttl, self._max_open, self._clock = max_questions, ttl, max_open, clock
        self._open: OrderedDict[str, _Desk] = OrderedDict()

    def _use(self, desk: str | None) -> _Desk | None:
        self.expire()
        if desk not in self._open:
            return None
        self._open[desk].used = self._clock()
        self._open.move_to_end(desk)
        return self._open[desk]

    def questions(self, desk: str | None) -> list[Question]:
        found = self._use(desk)
        return list(found.questions) if found else []

    def ask(self, desk: str | None, question: str, before: str = "") -> tuple[str, int]:
        """Puts a question on the visitor's list. An unknown id is never adopted from the visitor."""
        found = self._use(desk)
        if not found:
            desk, found = secrets.token_urlsafe(16), _Desk(self._clock())
            self._open[desk] = found
            while len(self._open) > self._max_open:
                self._open.popitem(last=False)
        question = one_line(question)
        for q in found.questions:
            if q.question.lower() == question.lower():
                return desk, q.id
        found.last_id += 1
        found.questions = [*found.questions, Question(found.last_id, question, one_line(before))][-self._max_questions:]
        return desk, found.last_id

    def answer(self, desk: str | None, number: int, question: str, answer: str) -> Question | None:
        """The owner's answer, under the question as the owner worded it. None if the list or the question is gone."""
        found = self._use(desk)
        for i, q in enumerate(found.questions if found else []):
            if q.id == number:
                today = datetime.fromtimestamp(self._clock(), UTC).date().isoformat()
                found.questions[i] = replace(
                    q, question=one_line(question), answer=plain_answer(answer), answered=today)
                return found.questions[i]
        return None

    def answers(self, desk: str | None) -> list[Article]:
        """What the owner has answered, as small articles that the chat can read and cite like any page.

        The list is short, so all of it goes with every question: no wording can then miss an answer in it.
        """
        return [Article(f"answer-{q.id}", q.question, CATEGORY, q.answer, q.answered)
                for q in self.questions(desk) if q.answer]

    def expire(self) -> None:
        """Forgets what is too old. The server also calls it every minute."""
        limit = self._clock() - self._ttl
        while self._open:
            key, desk = next(iter(self._open.items()))
            if desk.used > limit:
                return
            del self._open[key]
