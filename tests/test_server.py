import asyncio
import json
import re

import httpx2
import pytest

from helpdesk import server, wire
from helpdesk.answer import NOT_COVERED
from helpdesk.config import Settings
from helpdesk.server import HEADERS, create_app

from .fakes import FakeClient, response, text


def make(script=None, **settings):
    client = FakeClient(script or response(text("Yes, it is covered.", (0, 0, 1))))
    return create_app(Settings(**settings), client), client


def events(body):
    return [(m[1], json.loads(m[2])) for m in re.finditer(r"event: (\w+)\ndata: (.*)\n\n", body)]


def run(app, *messages, headers=None, conversation=None):
    """Sends the messages one after another in the same conversation and returns the raw responses."""
    async def go():
        nonlocal conversation
        out = []
        async with httpx2.AsyncClient(transport=httpx2.ASGITransport(app=app), base_url="http://test") as c:
            for m in messages:
                r = await c.post("/api/chat", json={"message": m, "conversation": conversation}, headers=headers)
                out.append(r)
                if r.status_code == 200:
                    conversation = events(r.text)[-1][1]["conversation"]
        return out
    return asyncio.run(go())


def get(app, path):
    async def go():
        async with httpx2.AsyncClient(transport=httpx2.ASGITransport(app=app), base_url="http://test") as c:
            return await c.get(path)
    return asyncio.run(go())


def test_a_question_streams_the_articles_first_and_then_the_answer():
    app, _ = make()
    (name1, reading), (name2, answer) = events(run(app, "How do payment plans work?")[0].text)
    assert (name1, name2) == ("reading", "answer")
    assert reading["articles"][0]["slug"] == "payment-plans"
    assert answer["outcome"] == "answer" and answer["sources"][0]["slug"] == "payment-plans"


def test_a_follow_up_is_searched_and_sent_with_the_question_before_it():
    app, client = make(response(text(NOT_COVERED)))
    run(app, "How much does a check-up cost?", "and for kids?")
    sent = client.requests[1]["messages"]
    assert sent[0]["content"] == "How much does a check-up cost?"
    assert "Children" in [b.get("title") for b in sent[-1]["content"]]


def test_greetings_and_unknown_words_do_not_call_the_model():
    app, client = make()
    replies = [events(r.text)[-1][1] for r in run(app, "Hi there!", "thanks", "Can you do it?", "???", "qwzx plorf")]
    assert [r["outcome"] for r in replies] == ["hello", "hello", "unclear", "unclear", "refusal"]
    assert client.requests == []


@pytest.mark.parametrize("message", ["Колко струва доставката?", "送料はいくらですか", "Гаранция 36?"])
def test_a_question_in_another_script_is_told_about_the_language(message):
    app, client = make()
    assert events(run(app, message)[0].text)[-1][1]["outcome"] == "language"
    assert client.requests == []


def test_a_short_follow_up_reaches_back_to_the_last_question_with_a_topic():
    app, client = make(response(text(NOT_COVERED)))
    replies = run(app, "How do payment plans work?", "why?", "Can you do it?")
    assert [events(r.text)[-1][1]["outcome"] for r in replies] == ["refusal"] * 3
    assert all("Payment plans" in [b.get("title") for b in req["messages"][-1]["content"]]
               for req in client.requests)


@pytest.mark.parametrize("body,status", [
    ({"message": "x" * 501}, 413), ({"message": "y" * 20_000}, 413), ({"message": "   "}, 400), ({"nope": 1}, 400),
    ([1], 400)])
def test_bad_requests_are_explained_and_cost_nothing(body, status):
    app, client = make()

    async def go():
        async with httpx2.AsyncClient(transport=httpx2.ASGITransport(app=app), base_url="http://test") as c:
            return await c.post("/api/chat", json=body), await c.post("/api/chat", content="message=hi")
    r, form = asyncio.run(go())
    assert r.status_code == status and r.json()["message"]
    assert form.status_code == 415 and client.requests == []


def post(app, receive, ip="9.9.9.9"):
    """One raw request, for bodies and disconnects that a normal client does not produce. Returns the status."""
    status = []

    async def send(message):
        if message["type"] == "http.response.start":
            status.append(message["status"])

    async def go():
        await app({"type": "http", "asgi": {"version": "3.0"}, "http_version": "1.1", "method": "POST",
                   "scheme": "http", "path": "/api/chat", "raw_path": b"/api/chat", "query_string": b"",
                   "client": (ip, 1), "server": ("test", 80),
                   "headers": [(b"content-type", b"application/json")]}, receive, send)
        return status[0]
    return go()


def test_a_body_that_never_ends_is_given_up(monkeypatch):
    monkeypatch.setattr(wire, "BODY_SECONDS", 0.05)
    app, client = make()

    async def stuck():
        await asyncio.sleep(60)

    async def go():
        first = asyncio.gather(post(app, stuck), post(app, stuck))
        await asyncio.sleep(0.01)
        over = await post(app, stuck)  # a third one at the same time is turned away before its body is read
        return over, await first

    assert asyncio.run(go()) == (429, [408, 408])
    assert run(app, "crown")[0].status_code == 200 and len(client.requests) == 1


def test_a_visitor_who_hangs_up_gets_the_place_back_when_the_model_is_done():
    release = asyncio.Event()

    async def slow(_):
        await release.wait()
        return response(text(NOT_COVERED))

    app, client = make(slow)

    async def one(hang_up):
        sent = False

        async def receive():
            nonlocal sent
            if not sent:
                sent = True
                return {"type": "http.request", "body": b'{"message": "crown"}', "more_body": False}
            await hang_up.wait()
            return {"type": "http.disconnect"}
        return await post(app, receive)

    async def go():
        gone = asyncio.Event()
        both = [asyncio.create_task(one(gone)) for _ in range(2)]
        await asyncio.sleep(0.05)
        gone.set()
        await asyncio.gather(*both)
        waiting = await one(gone)  # both visitors left, but the model still works for them
        release.set()
        await asyncio.sleep(0.05)
        return len(client.requests), waiting, await one(asyncio.Event())

    assert asyncio.run(go()) == (2, 429, 200)


def test_old_conversations_and_visitors_are_removed_without_a_new_question(monkeypatch):
    monkeypatch.setattr(server, "SWEEP_SECONDS", 0.01)
    app, _ = make()
    swept = []
    app.state.conversations.expire = lambda: swept.append("conversations")
    app.state.limiter.expire = lambda: swept.append("visitors")
    app.state.desks.expire = lambda: swept.append("desks")

    async def go():
        async with app.router.lifespan_context(app):
            await asyncio.sleep(0.05)
    asyncio.run(go())
    assert {"conversations", "visitors", "desks"} <= set(swept)


def test_the_answer_names_the_model_and_its_cost():
    app, _ = make()
    answer = events(run(app, "How do payment plans work?")[0].text)[-1][1]
    assert answer["model"] == "claude-opus-5-5" and answer["usd"] == pytest.approx(0.012)


def test_the_visitor_limit_holds_even_with_an_invented_address():
    app, _ = make(per_minute=2, trusted_proxy_hops=1)
    codes = [run(app, "crown", headers={"x-forwarded-for": f"1.1.1.{i}, 203.0.113.9"})[0].status_code
             for i in range(3)]
    assert codes == [200, 200, 429]
    blocked = run(app, "crown", headers={"x-forwarded-for": "203.0.113.9"})[0]
    assert int(blocked.headers["retry-after"]) == blocked.json()["retry_after"] > 0
    assert run(app, "crown", headers={"x-forwarded-for": "203.0.113.10"})[0].status_code == 200


def test_without_a_model_the_chat_offers_the_closest_articles():
    app = create_app(Settings(live=False))
    answer = events(run(app, "How do payment plans work?")[0].text)[-1][1]
    assert answer["outcome"] == "search_only" and answer["parts"] == []
    assert answer["closest"][0]["slug"] == "payment-plans"
    assert get(app, "/api/info").json()["live"] is False


def test_an_unexpected_error_still_ends_with_an_answer_event():
    app, _ = make(RuntimeError("boom"))
    answer = events(run(app, "How do payment plans work?")[0].text)[-1][1]
    assert (answer["outcome"], answer["reason"]) == ("search_only", "internal")


def test_a_closed_tab_still_counts_the_cost():
    async def slow(_):
        await asyncio.sleep(0.05)
        return response(text(NOT_COVERED))

    app, _ = make(slow)
    stream = next(r for r in app.routes if getattr(r, "path", "") == "/api/chat").endpoint

    async def go():
        async def receive():
            return {"type": "http.request", "body": b'{"message": "crown"}', "more_body": False}
        from starlette.requests import Request
        scope = {"type": "http", "method": "POST", "path": "/api/chat", "query_string": b"", "client": ("9.9.9.9", 1),
                 "headers": [(b"content-type", b"application/json")]}
        body = (await stream(Request(scope, receive))).body_iterator
        await anext(body)  # "reading"
        waiting = asyncio.create_task(anext(body))
        await asyncio.sleep(0.01)
        waiting.cancel()
        await asyncio.sleep(0.1)
    asyncio.run(go())
    assert app.state.budget.spent_today == pytest.approx(0.012)


def test_pages_articles_and_headers():
    app, _ = make()
    home = get(app, "/")
    assert home.text.count("data-article=") == 24
    assert all(home.headers[k] == v for k, v in HEADERS.items())
    page = get(app, "/help/payment-plans")
    assert page.status_code == 200 and "data-s=" in page.text
    assert get(app, "/help/../etc/passwd").status_code == 404
    assert get(app, "/help/nope").status_code == get(app, "/api/articles/nope").status_code == 404
    assert get(app, "/api/articles/payment-plans").json()["category"] == "Prices and payment"
    assert get(app, "/healthz").json() == {"ok": True}


def test_the_log_never_contains_the_question(caplog):
    app, _ = make()
    with caplog.at_level("INFO"):
        run(app, "Can my secretword crown go on a payment plan?")
    assert "outcome=answer" in caplog.text and "secretword" not in caplog.text
