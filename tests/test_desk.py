"""The owner's side over HTTP: a question the pages could not answer, the owner's answer, and the next customer."""

import asyncio

import httpx2
import pytest

from helpdesk.answer import NOT_COVERED
from helpdesk.config import Settings
from helpdesk.server import create_app

from .fakes import FakeClient, response, text
from .test_server import events

SENIORS = "Do you give a discount to seniors?"
ANSWER = "Yes, 10% off check-ups from the age of 65."


def by_the_documents(request):
    """A stand-in model that knows only what is attached: it cites the owner's answer or says it found nothing."""
    documents = [b for b in request["messages"][-1]["content"] if b["type"] == "document"]
    for i, d in enumerate(documents):
        if d.get("context") and d["title"] == SENIORS:
            return response(text(d["source"]["content"][0]["text"], (i, 0, 1)))
    return response(text(NOT_COVERED))


class Visitor:
    """One browser: it remembers its conversation and its list, as the chat does."""

    def __init__(self, app):
        self.app, self.conversation, self.desk = app, None, None

    def send(self, method, path, **kw):
        async def go():
            transport = httpx2.ASGITransport(app=self.app)
            async with httpx2.AsyncClient(transport=transport, base_url="http://test") as c:
                return await c.request(method, path, **kw)
        return asyncio.run(go())

    def ask(self, message):
        r = self.send("POST", "/api/chat", json={
            "message": message, "conversation": self.conversation, "desk": self.desk})
        self.reading, self.last = dict(events(r.text)).get("reading"), events(r.text)[-1][1]
        self.conversation, self.desk = self.last["conversation"], self.last["desk"]
        return self.last

    def questions(self):
        return self.send("GET", "/api/desk", headers={"x-desk": self.desk or ""}).json()["questions"]

    def write(self, number, answer=ANSWER, question=SENIORS, **kw):
        return self.send("POST", "/api/desk", **(kw or {"json": {
            "desk": self.desk, "id": number, "question": question, "answer": answer}}))


@pytest.fixture
def app():
    return create_app(Settings(), FakeClient(by_the_documents))


def test_the_next_customer_gets_what_the_owner_wrote(app):
    v = Visitor(app)
    first = v.ask(SENIORS)
    assert first["outcome"] == "refusal" and first["asked"]
    assert [q["question"] for q in v.questions()] == [SENIORS]

    saved = v.write(first["asked"])
    assert saved.status_code == 200 and saved.json()["answer"] == ANSWER

    v.conversation = None  # a new chat, so a new customer
    second = v.ask(SENIORS)
    assert second["outcome"] == "answer" and second["asked"] is None
    assert second["sources"][0]["slug"] == "answer-1" and second["sources"][0]["answered"]
    assert v.reading["articles"] == [] and v.reading["answers"] == 1


def test_another_visitor_does_not_get_it(app):
    v, other = Visitor(app), Visitor(app)
    v.write(v.ask(SENIORS)["asked"])
    assert other.ask(SENIORS)["outcome"] == "refusal"
    assert other.desk != v.desk
    assert other.send("GET", "/api/articles/answer-1").status_code == 404
    assert other.send("GET", "/api/articles/answer-1", headers={"x-desk": other.desk}).status_code == 404


def test_the_owners_answer_opens_like_a_page_and_is_never_stored_by_the_browser(app):
    v = Visitor(app)
    v.write(v.ask(SENIORS)["asked"], "Yes.<script>alert(1)</script>")
    r = v.send("GET", "/api/articles/answer-1", headers={"x-desk": v.desk})
    assert r.json()["title"] == SENIORS and r.json()["answered"] and "<script>" not in r.json()["html"]
    assert "no-store" in r.headers["cache-control"]
    assert "no-store" in v.send("GET", "/api/desk", headers={"x-desk": v.desk}).headers["cache-control"]


def test_a_question_that_was_answered_or_not_understood_is_not_put_on_the_list():
    app = create_app(Settings(), FakeClient(response(text("Yes, it is covered.", (0, 0, 1)))))
    v = Visitor(app)
    for message in ("How do payment plans work?", "hello", "Yes.", "Имате ли климатик?"):
        assert v.ask(message)["asked"] is None
    assert v.desk is None and v.questions() == []


def test_a_question_answered_in_part_is_put_on_the_list_with_the_one_before_it():
    app = create_app(Settings(), FakeClient(response(
        text("Yes, it is covered.", (0, 0, 1)), text(f"\n{NOT_COVERED} Interest is not mentioned."))))
    v = Visitor(app)
    v.ask("How do payment plans work?")
    v.ask("Do payment plans have interest?")
    assert [(q["question"], q["before"]) for q in v.questions()] == [
        ("How do payment plans work?", ""), ("Do payment plans have interest?", "How do payment plans work?")]


@pytest.mark.parametrize("change,status,code", [
    ({"answer": "  "}, 400, "empty"),
    ({"question": " "}, 400, "empty"),
    ({"answer": "a" * 601}, 413, "too_long"),
    ({"question": "a" * 501}, 413, "too_long"),
    ({"answer": "Да, 10% отстъпка."}, 400, "language"),
    ({"question": "Имате ли отстъпка?"}, 400, "language"),
])
def test_an_answer_that_cannot_be_used_is_refused_with_a_reason(app, change, status, code):
    v = Visitor(app)
    r = v.write(v.ask(SENIORS)["asked"], **change)
    assert (r.status_code, r.json()["error"]) == (status, code)
    assert v.questions()[0]["answer"] == ""


def test_an_answer_for_a_list_that_was_erased_says_so(app):
    v = Visitor(app)
    number = v.ask(SENIORS)["asked"]
    app.state.desks._open.clear()
    r = v.write(number)
    assert (r.status_code, r.json()["error"]) == (404, "gone")


def test_only_a_small_json_body_is_read(app):
    v = Visitor(app)
    v.ask(SENIORS)
    assert v.write(1, content=b"{}", headers={"content-type": "text/plain"}).status_code == 415
    assert v.write(1, content=b"{}", headers={"content-type": "application/json"}).status_code == 400
    big = v.write(1, content=b"x" * 9000, headers={"content-type": "application/json"})
    assert (big.status_code, "answer" in big.json()["message"]) == (413, True)


def test_neither_the_question_nor_the_answer_reaches_the_log(app, caplog):
    v = Visitor(app)
    with caplog.at_level("INFO"):
        v.write(v.ask("Do you give a secretword discount?")["asked"], "Yes, hiddenword.", "Any secretword?")
    assert "outcome=refusal" in caplog.text
    assert "secretword" not in caplog.text and "hiddenword" not in caplog.text and v.desk not in caplog.text


def test_when_the_model_is_not_available_the_answers_of_the_owner_are_still_offered():
    app = create_app(Settings(live=False))
    v = Visitor(app)
    assert v.ask(SENIORS)["asked"]
    v.write(1)
    again = v.ask(SENIORS)
    assert again["outcome"] == "search_only" and [c["slug"] for c in again["closest"]] == ["answer-1"]
