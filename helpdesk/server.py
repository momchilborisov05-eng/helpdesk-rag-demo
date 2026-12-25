"""The web app: the demo practice page, its patient pages and the chat endpoint."""

from __future__ import annotations

import asyncio
import contextlib
import html
import json
import logging
import time
from collections.abc import AsyncIterator
from dataclasses import asdict
from pathlib import Path
from string import Template

import anthropic
from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ValidationError
from starlette.requests import ClientDisconnect

from .answer import Answerer, Reply, Turn, card, refusal
from .articles import CATEGORY_ORDER, Article, load_articles, render_html
from .config import Settings
from .conversations import Conversations
from .limits import Budget, VisitorLimiter, visitor_key
from .owner import Desks, one_line, plain_answer
from .retrieval import Hit, Retriever
from .text import content_stems, is_greeting, is_other_script

ROOT = Path(__file__).resolve().parent.parent
WEB = ROOT / "web"
RESULTS = ROOT / "eval" / "results" / "latest.json"
MAX_MESSAGE = 500
MAX_ANSWER = 600
MAX_BODY = 8_192
BODY_SECONDS = 10.0
QUEUE_SECONDS = 20.0
SWEEP_SECONDS = 60.0

HEADERS = {
    "content-security-policy": (
        "default-src 'none'; script-src 'self'; style-src 'self'; font-src 'self'; img-src 'self' data:; "
        "connect-src 'self'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'"),
    "x-content-type-options": "nosniff",
    "referrer-policy": "no-referrer",
    "permissions-policy": "camera=(), microphone=(), geolocation=()",
    "strict-transport-security": "max-age=31536000",
    "x-robots-tag": "noindex",
}

NOT_STORED = {"cache-control": "no-store"}

log = logging.getLogger("helpdesk")


class HeadersMiddleware:
    """Adds the security headers without touching the body, so streamed answers are not held back."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        async def send_with_headers(message):
            if message["type"] == "http.response.start":
                path = scope.get("path", "")
                cache = "public, max-age=86400" if path.startswith("/static/fonts/") else "no-cache"
                extra = {**HEADERS, "cache-control": cache}
                present = {k.lower() for k, _ in message["headers"]}
                message["headers"] = [*message["headers"], *(
                    (k.encode(), v.encode()) for k, v in extra.items() if k.encode() not in present)]
            await send(message)

        await self.app(scope, receive, send_with_headers if scope["type"] == "http" else send)


class ChatRequest(BaseModel):
    message: str
    conversation: str | None = None
    desk: str | None = None  # the visitor's list of questions that the pages could not answer


class OwnerAnswer(BaseModel):
    desk: str
    id: int
    question: str
    answer: str


def problem(status: int, code: str, message: str, retry_after: int = 0) -> JSONResponse:
    headers = {"retry-after": str(retry_after)} if retry_after else None
    return JSONResponse({"error": code, "message": message, "retry_after": retry_after}, status, headers)


async def read_json(request: Request, model: type[BaseModel], what: str, limit: int) -> BaseModel | JSONResponse:
    """The body as ``model``, or the problem to answer with. Reads no more than it accepts and does not wait long."""
    unreadable = f"The {what} could not be read."
    if request.headers.get("content-type", "").split(";")[0].strip().lower() != "application/json":
        return problem(415, "bad_request", unreadable)
    body = b""
    try:
        async with asyncio.timeout(BODY_SECONDS):
            async for chunk in request.stream():
                body += chunk
                if len(body) > MAX_BODY:
                    return problem(413, "too_long", f"Please keep the {what} under {limit} characters.")
    except TimeoutError:
        return problem(408, "too_slow", f"The {what} did not arrive in time. Please send it again.")
    except ClientDisconnect:
        return problem(400, "bad_request", unreadable)
    try:
        return model.model_validate_json(body)
    except ValidationError:
        return problem(400, "bad_request", unreadable)


async def read_owner_answer(request: Request) -> OwnerAnswer | JSONResponse:
    data = await read_json(request, OwnerAnswer, "answer", MAX_ANSWER)
    if isinstance(data, JSONResponse):
        return data
    data.question, data.answer = one_line(data.question), plain_answer(data.answer)
    for text, what, limit in (data.question, "question", MAX_MESSAGE), (data.answer, "answer", MAX_ANSWER):
        if not text:
            return problem(400, "empty", f"Please write the {what}.")
        if len(text) > limit:
            return problem(413, "too_long", f"Please keep the {what} under {limit} characters.")
        if is_other_script(text):
            return problem(400, "language", f"Please write the {what} in English. This demo works in English only.")
    return data


async def read_chat_request(request: Request) -> ChatRequest | JSONResponse:
    data = await read_json(request, ChatRequest, "question", MAX_MESSAGE)
    if isinstance(data, JSONResponse):
        return data
    data.message = data.message.replace("\x00", "").strip()
    if not data.message:
        return problem(400, "empty", "Please type a question.")
    if len(data.message) > MAX_MESSAGE:
        return problem(413, "too_long", f"Please keep the question under {MAX_MESSAGE} characters.")
    return data


class Visit:
    """One question of one visitor. It holds a place until the request is over and the model has finished with it."""

    def __init__(self, limiter: VisitorLimiter, visitor: str):
        self._limiter, self._visitor = limiter, visitor
        self.model_call: asyncio.Task | None = None

    def end(self) -> None:
        if self.model_call and not self.model_call.done():  # the visitor left, the answer is still being written
            self.model_call.add_done_callback(lambda _: self._limiter.leave(self._visitor))
        else:
            self._limiter.leave(self._visitor)


class AnswerStream(StreamingResponse):
    def __init__(self, events: AsyncIterator[str], visit: Visit):
        super().__init__(events, media_type="text/event-stream", headers={"x-accel-buffering": "no"})
        self._visit = visit

    async def __call__(self, scope, receive, send):
        try:
            await super().__call__(scope, receive, send)
        finally:
            self._visit.end()


def last_topic(history: list[Turn]) -> str:
    """The earlier questions back to the newest one that names a topic ("why?" alone gives nothing to search for)."""
    wanted: list[str] = []
    for turn in reversed(history):
        wanted.insert(0, turn.question)
        if content_stems(turn.question, drop_question_noise=True):
            break
    return " ".join(wanted)


def sse(event: str, data: dict) -> str:
    return f"event: {event}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"


def article_index(articles: list[Article]) -> str:
    """The table of contents of the patient pages, as HTML for the home page."""
    out = []
    for category in CATEGORY_ORDER:
        items = "".join(f'<li><a href="/help/{a.slug}" data-article="{a.slug}">{html.escape(a.title)}</a></li>'
                        for a in articles if a.category == category)
        out.append(f"<section><h3>{html.escape(category)}</h3><ul>{items}</ul></section>")
    return "\n".join(out)


# Short codes the run writes for a refusal; the page shows only notes a person wrote.
_CODES = {"model_found_nothing", "no_matching_words", "no_valid_citation", "sentence_without_source"}


def _shown(row: dict) -> dict:
    """One question of the run as the page lists it: the question, the answer word for word, its pages, the verdict."""
    answer = row.get("answer") or {}
    note = str(row.get("note") or "")
    return {
        "id": row.get("id"),
        "kind": row.get("kind"),
        "verdict": row.get("verdict"),
        "question": row.get("question"),
        "parts": [
            {"text": str(part.get("text") or ""), "cites": [c.get("n") for c in part.get("cites") or []]}
            for part in answer.get("parts") or []
        ],
        "sources": [
            {"n": s.get("n"), "slug": s.get("slug"), "title": s.get("title")} for s in answer.get("sources") or []
        ],
        "note": "" if note in _CODES else note,
    }


def create_app(settings: Settings | None = None, client=None) -> FastAPI:
    settings = settings or Settings.from_env()
    if client is None and settings.live:
        client = anthropic.AsyncAnthropic(timeout=45.0, max_retries=0)
    articles = load_articles()
    by_slug = {a.slug: a for a in articles}
    retriever = Retriever(articles)
    budget = Budget(settings.daily_budget_usd)
    answerer = Answerer(client, budget, model=settings.model, effort=settings.effort)
    limiter = VisitorLimiter(settings.per_minute, settings.per_day)
    conversations = Conversations()
    desks = Desks()
    slots = asyncio.Semaphore(settings.concurrent_calls)
    running: set[asyncio.Task] = set()
    home = Template((WEB / "index.html").read_text(encoding="utf-8")).substitute(
        article_index=article_index(articles))
    article_page = Template((WEB / "article.html").read_text(encoding="utf-8"))

    async def sweep() -> None:
        while True:
            await asyncio.sleep(SWEEP_SECONDS)
            conversations.expire()
            desks.expire()
            limiter.expire()

    @contextlib.asynccontextmanager
    async def lifespan(_: FastAPI):
        task = asyncio.create_task(sweep())
        yield
        task.cancel()

    app = FastAPI(title="Ollander Dental Studio front desk demo", docs_url=None, redoc_url=None, openapi_url=None,
                  lifespan=lifespan)
    app.add_middleware(HeadersMiddleware)
    app.state.budget, app.state.conversations, app.state.limiter = budget, conversations, limiter
    app.state.desks = desks

    async def ask_model(question: str, history: list[Turn], hits: list[Hit]) -> Reply:
        try:
            async with asyncio.timeout(QUEUE_SECONDS):
                await slots.acquire()
        except TimeoutError:
            return Reply("search_only", reason="busy")
        try:
            return await answerer.reply(question, history, hits)
        except Exception:
            log.exception("answer_failed")
            return Reply("search_only", reason="internal")
        finally:
            slots.release()

    async def answer_events(data: ChatRequest, visit: Visit) -> AsyncIterator[str]:
        started = time.monotonic()
        question, desk, asked = data.message, data.desk, None
        conversation, history = conversations.get(data.conversation)
        hits: list[Hit] = []
        if is_greeting(question):
            reply = Reply("hello")
        elif is_other_script(question):
            reply = Reply("language")
        else:
            pages = retriever.search(question, previous=last_topic(history))
            understood = pages or content_stems(question, drop_question_noise=True)
            # The search over the pages stays as it was tested. What the owner wrote is added after its results.
            written = desks.answers(desk) if understood else []
            hits = [*pages, *(Hit(a, "", 0.0) for a in written)]
            if hits:
                yield sse("reading", {"articles": [card(h.article) for h in pages], "answers": len(written)})
                # The call runs as its own task: when a visitor closes the tab it still ends and its cost is counted.
                task = visit.model_call = asyncio.create_task(ask_model(question, history, hits))
                running.add(task)
                task.add_done_callback(running.discard)
                reply = await asyncio.shield(task)
            elif understood:
                reply = refusal("no_matching_words")
            else:
                reply = Reply("unclear")
        if reply.outcome in ("answer", "partial", "refusal"):
            conversations.add(conversation, Turn(question, reply.text))
        if reply.outcome in ("partial", "refusal"):
            desk, asked = desks.ask(desk, question, before=history[-1].question if history else "")
        log.info("chat outcome=%s reason=%s ms=%d in=%d out=%d usd=%.4f today=%.2f model=%s", reply.outcome,
                 reply.reason or "-", (time.monotonic() - started) * 1000, reply.tokens_in, reply.tokens_out,
                 reply.cost_usd, budget.spent_today, reply.model or "-")
        yield sse("answer", {
            "outcome": reply.outcome,
            "reason": reply.reason,
            "parts": reply.parts,
            "sources": reply.sources,
            "closest": [card(h.article) for h in hits[:3]],
            "conversation": conversation,
            "desk": desk,
            "asked": asked,
            "model": reply.model,
            "usd": round(reply.cost_usd, 5),
        })

    @app.post("/api/chat")
    async def chat(request: Request):
        peer = request.client.host if request.client else ""
        # A proxy may send the header more than once; the list is read in order, like one joined header.
        forwarded = ",".join(request.headers.getlist("x-forwarded-for"))
        visitor = visitor_key(peer, forwarded, settings.trusted_proxy_hops)
        if not limiter.enter(visitor):
            return problem(429, "one_at_a_time", "Your last question is still being answered.", 5)
        visit, answering = Visit(limiter, visitor), False
        try:
            data = await read_chat_request(request)
            if isinstance(data, JSONResponse):
                return data
            wait = limiter.take(visitor)
            if wait:
                return problem(429, "too_many", "That was a lot of questions. This demo limits each visitor.", wait)
            answering = True
            return AnswerStream(answer_events(data, visit), visit)
        finally:
            if not answering:
                visit.end()

    @app.get("/api/articles/{slug}")
    async def article_json(slug: str, request: Request):
        a = by_slug.get(slug)
        if a is None:  # an answer of the owner opens only for the visitor whose list it is on
            a = next((x for x in desks.answers(request.headers.get("x-desk")) if x.slug == slug), None)
        if a is None:
            return problem(404, "not_found", "There is no such patient page.")
        return JSONResponse({**card(a), "category": a.category, "html": render_html(a.body)},
                            headers=NOT_STORED if a.answered else None)

    @app.get("/api/desk")
    async def desk_questions(request: Request):
        """The id comes in a header, so it does not end up in an access log the way an address would."""
        found = desks.questions(request.headers.get("x-desk"))
        return JSONResponse({"questions": [asdict(q) for q in found]}, headers=NOT_STORED)

    @app.post("/api/desk")
    async def desk_answer(request: Request):
        data = await read_owner_answer(request)
        if isinstance(data, JSONResponse):
            return data
        saved = desks.answer(data.desk, data.id, data.question, data.answer)
        if saved is None:
            return problem(404, "gone", "This question was erased. The demo keeps questions for 30 minutes.")
        return JSONResponse(asdict(saved), headers=NOT_STORED)

    @app.get("/api/info")
    async def info():
        return {"live": answerer.available, "model": settings.model, "articles": len(articles),
                "per_minute": settings.per_minute, "per_day": settings.per_day}

    @app.get("/api/results")
    async def results():
        """Measured results, only from a run against the real model whose answers somebody has read."""
        if RESULTS.exists():
            data = json.loads(RESULTS.read_text(encoding="utf-8"))
            if data.get("live") is True and data.get("read_by"):
                measured = {"measured": True, "read_by": data["read_by"], **data["summary"]}
                rows = [_shown(row) for row in data.get("rows") or []]
                if rows:
                    measured["rows"] = rows
                return measured
        return {"measured": False}

    @app.api_route("/healthz", methods=["GET", "HEAD"])
    async def healthz():
        return {"ok": True}

    @app.api_route("/", methods=["GET", "HEAD"], response_class=HTMLResponse)
    async def index():
        return home

    @app.get("/help/{slug}", response_class=HTMLResponse)
    async def article_view(slug: str):
        a = by_slug.get(slug)
        if a is None:
            return HTMLResponse(article_page.substitute(
                title="No such page", category="Patient pages",
                body="<p>This patient page does not exist. The chat can look for the right one.</p>"), 404)
        return article_page.substitute(title=html.escape(a.title), category=html.escape(a.category),
                                       body=render_html(a.body))

    app.mount("/static", StaticFiles(directory=WEB / "static"), name="static")
    return app


def main() -> None:
    import os

    import uvicorn

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    logging.getLogger("httpx2").setLevel(logging.WARNING)
    uvicorn.run(create_app(), host=os.environ.get("HOST", "127.0.0.1"), port=int(os.environ.get("PORT", "8000")),
                proxy_headers=False, access_log=False, limit_concurrency=1000, server_header=False)


if __name__ == "__main__":
    main()
