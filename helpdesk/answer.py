"""Asks Claude to answer from the found articles and checks the answer before anybody sees it.

Each sentence of an article is sent as one citable block, so a citation from the API is an exact sentence of an exact
article. An answer is not shown when one of its sentences has no citation or when it holds a number that the cited
articles do not have: the visitor gets the refusal and can leave a question for the team instead.
"""

from __future__ import annotations

import asyncio
import logging
import re
from dataclasses import dataclass, field

import anthropic

from .articles import Article, split_sentences
from .business import Business
from .evidence import NOT_COVERED, lines, problem_with, says_not_covered
from .limits import Budget, call_cost, worst_case_cost
from .retrieval import Hit
from .voice import DEMO, Voice, owner_note, rules, voice_of

log = logging.getLogger("helpdesk")

MAX_TOKENS = 3000
BUSY = {429, 503, 529}  # the API turned the request away before it generated anything, so asking again is safe

SYSTEM, OWNER_NOTE = rules(DEMO), owner_note(DEMO)


def instructions(business: Business, owner_wrote: bool) -> str:
    voice = voice_of(business.name, business.about)
    return rules(voice) + (owner_note(voice) if owner_wrote else "")


@dataclass(frozen=True)
class Turn:
    question: str
    answer: str


@dataclass
class Reply:
    """``outcome``: answer, partial, refusal or search_only (the model was not available)."""

    outcome: str
    parts: list[dict] = field(default_factory=list)  # {"text": str, "cites": [{"n": 1, "ranges": [[start, end]]}]}
    sources: list[dict] = field(default_factory=list)  # {"n": 1, "slug": str, "title": str}, see ``card``
    reason: str = ""  # for the log and the test report, never shown to visitors
    model: str = ""
    cost_usd: float = 0.0
    tokens_in: int = 0
    tokens_out: int = 0

    @property
    def text(self) -> str:
        return "".join(p["text"] for p in self.parts)


def card(article: Article) -> dict:
    """What the page needs to name an article. Only an answer of the owner has a date."""
    dated = {"answered": article.answered} if article.answered else {}
    return {"slug": article.slug, "title": article.title, **dated}


def refusal(reason: str, sentence: str = NOT_COVERED) -> Reply:
    return Reply("refusal", [{"text": sentence, "cites": []}], reason=reason)


@dataclass(frozen=True)
class _Block:
    text: str
    start: int
    end: int
    heading: bool


def article_blocks(article: Article) -> list[_Block]:
    """The article as headings and single sentences, each with its character range in the Markdown body."""
    out: list[_Block] = []
    pos = 0
    for line in article.body.splitlines(keepends=True):
        start, text = pos, line.rstrip("\n")
        pos += len(line)
        if not text.strip():
            continue
        skip = 3 if text.startswith("## ") else 2 if text.startswith("- ") else 0
        for s, e in split_sentences(article.body, start + skip, start + len(text)):
            out.append(_Block(article.body[s:e].replace("**", ""), s, e, skip == 3))
    return out


def owner_context(article: Article, voice: Voice = DEMO) -> str:
    return f"Written by the owner of the {voice.place} on {article.answered}, in answer to the question in the title."


def build_messages(question: str, history: list[Turn], hits: list[Hit],
                   voice: Voice = DEMO) -> tuple[list[dict], list[list[_Block]]]:
    """The conversation for the API, and the blocks of each attached article to resolve the citations with."""
    messages: list[dict] = []
    for turn in history:
        messages += [{"role": "user", "content": turn.question}, {"role": "assistant", "content": turn.answer}]
    blocks = [article_blocks(h.article) for h in hits]
    documents = [{
        "type": "document",
        "title": h.article.title,
        **({"context": owner_context(h.article, voice)} if h.article.answered else {}),
        "source": {"type": "content", "content": [{"type": "text", "text": b.text} for b in doc]},
        "citations": {"enabled": True},
    } for h, doc in zip(hits, blocks, strict=True)]
    messages.append({"role": "user", "content": [
        *documents, {"type": "text", "text": f"The {voice.person}'s message:\n\n{question}"}]})
    return messages, blocks


def _plain(text: str) -> str:
    return text.replace("’", "'").replace("**", "")


def _sentences_at(doc: list[_Block], start: int, end: int) -> list[_Block]:
    """The article sentences a citation points to. A citation of nothing but a heading means the section below it."""
    start, end = max(0, start), min(end, len(doc))
    found = [b for b in doc[start:end] if not b.heading]
    if not found and start < end:
        for b in doc[end:]:
            if b.heading:
                break
            found.append(b)
    return found


def _leave_out(parts: list[dict], spans: list[tuple[int, int]]) -> list[dict]:
    """``parts`` without the sentences at ``spans`` (places in the joined text) and the space next to them. A line
    that loses all its sentences goes with its list marker and its line break."""
    text = "".join(p["text"] for p in parts)
    drop = [False] * len(text)

    def cut(start: int, end: int) -> None:
        drop[max(start, 0):end] = [True] * (end - max(start, 0))

    gone = set(spans)
    for start, line in lines(text).items():
        end = text.find("\n", start)
        end = len(text) if end < 0 else end
        if all(r in gone for r in line):
            if end < len(text):
                cut(start, end + 1)
            else:
                cut(start - 1, end)
            continue
        for s, e in (r for r in line if r in gone):
            after = end - len(text[e:end].lstrip(" \t"))  # the space after the sentence goes with it,
            if after < end:
                cut(s, after)
            else:  # or the space before it, at the end of the line
                cut(start + len(text[start:s].rstrip(" \t")), end)
    kept = [i for i in range(len(text)) if not drop[i]]
    shown = "".join(text[i] for i in kept)
    for m in re.finditer(r"^\s+|(?<=\n\n)\n+|\s+$", shown):
        for j in range(m.start(), m.end()):
            drop[kept[j]] = True

    out, pos = [], 0
    for p in parts:
        rest = "".join(c for i, c in enumerate(p["text"], pos) if not drop[i])
        pos += len(p["text"])
        if rest:
            out.append({**p, "text": rest})
    return out


def check_response(response, question: str, hits: list[Hit], blocks: list[list[_Block]],
                   history: list[Turn] | None = None) -> Reply:
    """Turns the API response into what is shown, keeping only claims that can be traced to an article sentence."""
    if response.stop_reason == "refusal":
        return refusal("model_declined")
    if response.stop_reason != "end_turn":
        return refusal(f"stopped_{response.stop_reason}")

    parts: list[dict] = []
    numbers: dict[int, int] = {}  # document index -> source number
    for block in response.content:
        if block.type != "text" or not block.text:
            continue
        cites: dict[int, list[list[int]]] = {}
        for c in block.citations or []:
            if c.type != "content_block_location" or not 0 <= c.document_index < len(blocks):
                continue
            for b in _sentences_at(blocks[c.document_index], c.start_block_index, c.end_block_index):
                ranges = cites.setdefault(c.document_index, [])
                if [b.start, b.end] not in ranges:
                    ranges.append([b.start, b.end])
        for doc in cites:
            numbers.setdefault(doc, len(numbers) + 1)
        parts.append({"text": _plain(block.text), "cites": [{"n": numbers[d], "ranges": r} for d, r in cites.items()]})

    text = "".join(p["text"] for p in parts)
    missing = says_not_covered(text)
    if not numbers:
        return refusal("model_found_nothing" if missing else "no_valid_citation")
    cited, pos = [], 0
    for p in parts:
        if p["cites"]:
            cited.append((pos, pos + len(p["text"])))
        pos += len(p["text"])
    sources = [_plain(f"{hits[d].article.title}\n{hits[d].article.body}") for d in numbers]
    earlier = [t for turn in history or [] for t in (turn.question, turn.answer)]
    problem, left_out = problem_with(text, cited, sources, _plain(question), earlier)
    if problem:
        return refusal(problem)
    if left_out:  # a source cited only in a sentence that was left out is no longer listed
        parts = _leave_out(parts, left_out)
        still = {n: i for i, n in enumerate(dict.fromkeys(c["n"] for p in parts for c in p["cites"]), 1)}
        parts = [{**p, "cites": [{**c, "n": still[c["n"]]} for c in p["cites"]]} for p in parts]
        numbers = {d: still[n] for d, n in numbers.items() if n in still}

    parts[0]["text"] = parts[0]["text"].lstrip()
    parts[-1]["text"] = parts[-1]["text"].rstrip()
    sources = [{"n": n, **card(hits[d].article)} for d, n in numbers.items()]
    return Reply("partial" if missing else "answer", parts, sources,
                 reason="removed_sentence_without_source" if left_out else "")


class Answerer:
    """The client must not retry on its own: a retry after a lost answer is billed twice and counted once."""

    def __init__(self, client: anthropic.AsyncAnthropic | None, budget: Budget, *, model: str, effort: str = "low",
                 retry_seconds: float = 1.5, voice: Voice = DEMO):
        self._client = client
        self._budget = budget
        self._retry_seconds = retry_seconds
        self.model = model
        self.effort = effort
        self.voice = voice

    @property
    def available(self) -> bool:
        return self._client is not None

    async def reply(self, question: str, history: list[Turn], hits: list[Hit]) -> Reply:
        if self._client is None:
            return Reply("search_only", reason="no_key")
        messages, blocks = build_messages(question, history, hits, self.voice)
        owner_wrote = any(h.article.answered for h in hits)
        system = rules(self.voice) + (owner_note(self.voice) if owner_wrote else "")
        size = len(system) + len(question) + sum(len(t.question) + len(t.answer) for t in history)
        size += sum(len(h.article.title) for h in hits) + sum(len(b.text) for doc in blocks for b in doc)
        ticket = self._budget.reserve(worst_case_cost(size, MAX_TOKENS))
        if ticket is None:
            return Reply("search_only", reason="daily_budget")
        cost: float | None = None  # unknown until the API answers; the budget then keeps the whole reservation
        try:
            response = await self._ask(system, messages)
            cost = call_cost(response.model, response.usage)
        except anthropic.APIStatusError as e:  # the API turned the request down, so nothing was generated
            cost = 0.0
            log.warning("claude_error status=%s type=%s", e.status_code, type(e).__name__)
            return Reply("search_only", reason=f"api_{e.status_code}")
        except anthropic.APIConnectionError as e:  # includes timeouts
            log.warning("claude_error type=%s", type(e).__name__)
            return Reply("search_only", reason="api_connection")
        finally:
            self._budget.settle(ticket, cost)
        reply = check_response(response, question, hits, blocks, history)
        if reply.outcome == "refusal":
            reply.parts = refusal(reply.reason, self.voice.missing).parts
        reply.model, reply.cost_usd = response.model, cost
        reply.tokens_in, reply.tokens_out = response.usage.input_tokens, response.usage.output_tokens
        return reply

    async def _ask(self, system: str, messages: list[dict]):
        def call():
            return self._client.beta.messages.create(
                model=self.model,
                max_tokens=MAX_TOKENS,
                system=system,
                messages=messages,
                output_config={"effort": self.effort},
                betas=["server-side-fallback-2026-07-01"],
                fallbacks="default",
            )

        try:
            return await call()
        except anthropic.APIStatusError as e:
            if e.status_code not in BUSY:
                raise
        await asyncio.sleep(self._retry_seconds)
        return await call()
