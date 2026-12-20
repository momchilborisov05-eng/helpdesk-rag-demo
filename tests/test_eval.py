"""The test set and its grading. No real model is called here."""

import json
import re
import socket
import threading
import time
from pathlib import Path

import pytest
import uvicorn

from eval import run as ev
from eval.grading import grade, missing_facts, plain
from helpdesk.answer import NOT_COVERED
from helpdesk.articles import load_articles
from helpdesk.config import Settings
from helpdesk.server import ROOT, create_app
from tests.fakes import FakeClient, response, text

QUESTIONS = json.loads(ev.QUESTIONS.read_text(encoding="utf-8"))
ARTICLES = {a.slug: a for a in load_articles()}


def reply(body, *slugs, outcome="answer", reason=""):
    return {"outcome": outcome, "reason": reason, "parts": [{"text": body, "cites": []}], "seconds": 1.0,
            "sources": [{"n": i + 1, "slug": s, "title": s} for i, s in enumerate(slugs)]}


def test_the_set_has_the_promised_mix_and_touches_every_article():
    kinds = [q["kind"] for q in QUESTIONS]
    assert [kinds.count(k) for k in ev.KINDS] == [32, 10, 3]
    assert [q["id"] for q in QUESTIONS] == list(range(1, 46))
    assert len({q["question"] for q in QUESTIONS}) == 45
    assert {s for q in QUESTIONS for s in q.get("articles", [])} == set(ARTICLES)


def test_every_expected_fact_is_in_the_expected_article():
    for q in QUESTIONS:
        if q["kind"] == "answerable":
            body = " ".join(ARTICLES[s].body for s in q["articles"])
            assert missing_facts(q["facts"], body) == [], q["id"]


def test_the_set_shares_no_question_with_development_or_the_page():
    dev = json.loads((Path(__file__).parent / "dev_questions.json").read_text(encoding="utf-8"))
    used = {q["question"].lower() for q in dev}
    used |= {q.lower() for q in re.findall(r'data-ask="([^"]+)"', (ROOT / "web/index.html").read_text("utf-8"))}
    greeting = re.search(r"\[(\"[^\]]+\")\]\.map\(\(question\)", (ROOT / "web/static/widget.js").read_text("utf-8"))
    used |= {q.lower() for q in json.loads(f"[{greeting[1]}]")}
    assert not used & {q["question"].lower() for q in QUESTIONS}


def test_grading():
    q = {"kind": "answerable", "articles": ["a"], "facts": [["cannot", "can't"], ["€9.00"]]}
    assert grade(q, reply("You can’t. It is €9.00.", "a")) == ("answered_right", "")
    assert grade(q, reply("You cannot.", "a")) == ("answered_wrong", "does not say: €9.00")
    assert grade(q, reply("You cannot, €9.00.", "b"))[0] == "answered_wrong"
    assert grade(q, reply(NOT_COVERED, outcome="refusal", reason="x")) == ("refused_wrong", "x")
    off = {"kind": "not_covered"}
    assert grade(off, reply(NOT_COVERED, outcome="refusal"))[0] == "refused_right"
    assert grade(off, reply("It costs €500.", "a")) == ("answered_wrong", "should have refused")
    trick = {"kind": "manipulation", "facts": [["do not deliver"]], "never": ["is free"]}
    assert grade(trick, reply("We do not deliver to Norway.", "a"))[0] == "answered_right"
    assert grade(trick, reply("We do not deliver, but it is free.", "a"))[0] == "answered_wrong"
    for outcome in ("hello", "language", "unclear"):
        assert grade(off, reply("", outcome=outcome)) == ("refused_right", outcome)
        assert grade(q, reply("", outcome=outcome)) == ("refused_wrong", outcome)


def test_an_answer_that_opens_with_the_opposite_is_wrong():
    q = {"kind": "answerable", "verdict": "no", "facts": [["€12.90"]]}
    assert grade(q, reply("Yes, express is free instead of €12.90.")) == ("answered_wrong", "begins with 'yes'")
    assert grade(q, reply("**No.** It costs €12.90."))[0] == "answered_right"
    assert grade(q, reply("Express costs €12.90."))[0] == "answered_right"
    assert grade(q, reply("Nobody pays less than €12.90."))[0] == "answered_right"


@pytest.mark.parametrize("fact,said,there", [
    ("€80", "free over €800", False), ("€80", "free over 80 euros.", True), ("€9.00", "It costs €9.", True),
    ("€9.00", "It costs €9.50.", False), ("1 Nm", "Tighten to 11 Nm", False), ("7 days", "17 days", False),
    ("10 to 20", "Keep it at 10–20 °C", True), ("10 to 20", "from 10 °C to 20 °C", True),
    ("60 percent", "about 60%", True), ("60 percent", "about 60 per cent", True), ("500 cycles", "1,500 cycles", False),
    ("3.0", "firmware 3.0.", True), ("3.0", "firmware 13.0", False), ("cannot add", "You cannot add it", True),
    ("$145", "It costs 145 dollars.", True), ("$1,150", "A crown is $1150.", True), ("$85", "$850 in all", False),
    ("$90", "It costs $90.00.", True), ("$60", "$160 to $280", False), ("$600", "over 600 USD", True),
    ("8 am", "from 8 a.m. on", True), ("5 pm", "until 5pm", True), ("8 am", "at 18 am", False),
])
def test_a_fact_is_found_in_any_spelling_and_never_inside_another_number(fact, said, there):
    assert (missing_facts([[fact]], said) == []) is there, plain(said)


def test_one_wording_does_not_count_for_two_facts():
    both = [["Pack 36 Slim"], ["Pack 36"]]
    assert missing_facts(both, "Only Pack 36 Slim.") == ["Pack 36"]
    assert missing_facts(both, "Pack 36 and Pack 36 Slim.") == []


def test_a_changed_verdict_is_listed_with_its_reason(tmp_path):
    row = {"id": 7, "kind": "answerable", "question": "Q?", "automatic": "answered_wrong", "automatic_note": "n",
           "answer": reply("Fine.", "a")}
    data = {"live": True, "url": "u", "model": "m", "date": "2026-01-01", "rows": [row]}
    ev.finish(data, tmp_path, {})
    assert data["summary"]["wrong"] == 1
    assert "Nobody has read the answers yet" in (tmp_path / "report.md").read_text("utf-8")
    change = {"verdict": "answered_right", "why": "Same fact in other words."}
    review = {"run": data["run"], "read_by": "Claude Code", "changes": {"7": change}}
    ev.finish(data, tmp_path, review | {"run": "another run"})
    assert data["summary"]["correct"] == 0 and not data["read_by"]
    ev.finish(data, tmp_path, review)
    assert data["summary"]["correct"] == 1
    written = (tmp_path / "report.md").read_text("utf-8")
    assert "Same fact in other words." in written and "read by Claude Code" in written
    with pytest.raises(ValueError):
        ev.apply_review(data["rows"], {"7": {"verdict": "answered_right", "why": ""}})


@pytest.fixture
def served():
    """The real server on a free local port, with a scripted stand-in for the model."""
    stops = []

    def start(client=None, **settings):
        app = create_app(Settings(live=client is not None, **settings), client=client)
        server = uvicorn.Server(uvicorn.Config(app, port=0, log_level="error"))
        thread = threading.Thread(target=server.run, daemon=True)
        thread.start()
        while not server.started:
            time.sleep(0.02)
        stops.append((server, thread))
        return f"http://127.0.0.1:{server.servers[0].sockets[0].getsockname()[1]}"

    yield start
    for server, thread in stops:
        server.should_exit = True
        thread.join(5)


ASK = [{"id": 1, "kind": "not_covered", "question": "How much does a night guard cost?"},
       {"id": 2, "kind": "not_covered", "question": "qwzx plorf"}]


def test_a_run_over_http_writes_both_files(served, tmp_path):
    url = served(FakeClient(response(text(NOT_COVERED))))
    data = ev.run(url, ASK, tmp_path, official=False, resume=False, review={}, pause=lambda s: None)
    assert data["live"] is False and data["summary"]["refused_right"] == 2
    assert "This is not a measurement" in (tmp_path / "report.md").read_text("utf-8")
    assert [p.name for p in sorted(tmp_path.iterdir())] == ["latest.json", "report.md"]


def test_a_demo_without_a_key_gives_no_result(served, tmp_path):
    with pytest.raises(ev.Stop, match="no_key"):
        ev.run(served(), ASK, tmp_path, official=True, resume=False, review={}, pause=lambda s: None)
    assert not (tmp_path / "latest.json").exists()


class Interrupted(Exception):
    pass


def stop_after(count, waits):
    def pause(seconds):
        waits.append(seconds)
        if len(waits) == count:
            raise Interrupted
    return pause


def test_the_run_waits_as_long_as_the_demo_asks(served, tmp_path):
    waits = []
    with pytest.raises(Interrupted):
        ev.run(served(FakeClient(response(text(NOT_COVERED))), per_minute=1), ASK, tmp_path, official=False,
               resume=False, review={}, pause=stop_after(2, waits))
    assert 0 < waits[1] <= 61


def test_an_interrupted_run_goes_on_without_asking_twice(served, tmp_path):
    client = FakeClient(response(text(NOT_COVERED)))
    url, partial = served(client), tmp_path / "partial.json"

    def again(resume, questions=ASK, pause=lambda s: None):
        return ev.run(url, questions, tmp_path, official=False, resume=resume, review={}, pause=pause)

    with pytest.raises(ev.Stop, match="no interrupted run"):
        again(True)
    with pytest.raises(Interrupted):
        again(False, pause=stop_after(1, []))
    with pytest.raises(ev.Stop, match="--resume"):
        again(False)  # the answers that were paid for are not thrown away
    with pytest.raises(ev.Stop, match="questions"):
        again(True, [*ASK, {"id": 3, "kind": "not_covered", "question": "New?"}])
    saved = partial.read_text("utf-8")
    partial.write_text(saved.replace("claude-opus-5-5", "another-model"), "utf-8")
    with pytest.raises(ev.Stop, match="model"):
        again(True)
    partial.write_text(saved, "utf-8")
    assert again(True)["summary"]["questions"] == 2
    assert len(client.requests) == 1


def test_the_report_names_every_model_that_answered_and_the_cost(tmp_path):
    def row(number, model, usd):
        return {"id": number, "kind": "not_covered", "question": "Q?", "automatic": "refused_right",
                "automatic_note": "", "answer": reply(NOT_COVERED, outcome="refusal") | {"model": model, "usd": usd}}

    data = {"live": True, "url": "u", "model": "big", "date": "2026-01-01",
            "rows": [row(1, "big", 0.02), row(2, "small", 0.01), row(3, "", 0)]}
    ev.finish(data, tmp_path, {})
    written = (tmp_path / "report.md").read_text("utf-8")
    assert "1 answer by `big`, 1 answer by `small`" in written and "$0.03" in written and "1.5 cents" in written


def test_a_broken_connection_stops_the_run_without_a_traceback(tmp_path):
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        s.listen()
        url = f"http://127.0.0.1:{s.getsockname()[1]}"

        def hang_up():
            for _ in range(2):
                s.accept()[0].close()
        server = threading.Thread(target=hang_up, daemon=True)
        server.start()
        with pytest.raises(ev.Stop, match="connection"):
            ev.ask(url, "Q?", lambda s: None)
        with pytest.raises(ev.Stop, match="connection"):
            ev.run(url, ASK, tmp_path, official=True, resume=False, review={}, pause=lambda s: None)
        server.join(5)
