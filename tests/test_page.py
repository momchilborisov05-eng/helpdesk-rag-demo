"""The page a client opens: marked as a demo, no contact details, nothing the security policy would block."""

import json
import re

import pytest
from fastapi.testclient import TestClient

from helpdesk.articles import load_articles
from helpdesk.config import Settings
from helpdesk.retrieval import Retriever
from helpdesk.server import ROOT, create_app


@pytest.fixture(scope="module")
def client():
    with TestClient(create_app(Settings(live=False))) as c:
        yield c


def test_home_is_marked_as_a_demo_and_lists_every_article(client):
    html = client.get("/").text
    assert "Demo practice" in html and "Nobody here can treat you" in html
    assert len(set(re.findall(r'data-article="([a-z0-9-]+)"', html))) == 24
    assert not re.search(r"\$\{?[a-z_]", html)  # every placeholder was filled in


@pytest.mark.parametrize("path", ["/", "/help/book-an-appointment"])
def test_no_contact_details_and_nothing_inline(client, path):
    html = client.get(path).text
    for banned in ("mailto:", "tel:", "linkedin", "github", "upwork", "<style", ' style="', "onclick="):
        assert banned not in html.lower(), banned
    assert not re.search(r"<script(?![^>]*\ssrc=)", html)
    assert 'name="robots" content="noindex"' in html


def test_every_stop_has_its_room_and_pin_on_the_plan(client):
    html = client.get("/").text
    svg = html[html.index("<svg"):html.index("</svg>")]
    stops = re.findall(r'<button type="button" data-room="([a-z]+)" data-ask="[^"]+"', html)
    assert len(stops) == len(set(stops)) == 6
    assert set(stops) == set(re.findall(r'data-room="([a-z]+)"', svg))
    assert all(len(re.findall(f'data-room="{room}"', svg)) == 2 for room in stops)  # the room and its pin


@pytest.mark.parametrize("path", ["/", "/healthz"])
def test_uptime_checks_may_use_head(client, path):
    assert client.head(path).status_code == 200


def test_no_numbers_are_shown_before_a_real_run(client, monkeypatch, tmp_path):
    results = tmp_path / "latest.json"
    monkeypatch.setattr("helpdesk.server.RESULTS", results)
    assert client.get("/api/results").json() == {"measured": False}
    results.write_text('{"live": false, "summary": {"questions": 45}}', encoding="utf-8")
    assert client.get("/api/results").json() == {"measured": False}
    results.write_text('{"live": true, "read_by": "", "summary": {"questions": 45}}', encoding="utf-8")
    assert client.get("/api/results").json() == {"measured": False}  # nobody has read the answers yet
    results.write_text('{"live": true, "read_by": "Claude Code", "summary": {"questions": 45}}', encoding="utf-8")
    assert client.get("/api/results").json() == {"measured": True, "read_by": "Claude Code", "questions": 45}


def test_the_page_can_list_every_answer_of_the_run(client, monkeypatch, tmp_path):
    results = tmp_path / "latest.json"
    monkeypatch.setattr("helpdesk.server.RESULTS", results)
    row = {
        "id": 7, "kind": "answerable", "verdict": "answered_right", "question": "Is it free?",
        "note": "model_found_nothing", "automatic": "x", "automatic_note": "y",
        "answer": {
            "outcome": "answer", "reason": "", "model": "m", "usd": 0.01, "seconds": 2, "conversation": "c",
            "parts": [{"text": "Yes.", "cites": [{"n": 1, "ranges": [[0, 4]]}]}],
            "sources": [{"n": 1, "slug": "prices", "title": "Prices"}], "closest": [],
        },
    }
    run = {"live": True, "read_by": "Claude Code", "summary": {"questions": 1}, "rows": [row]}
    results.write_text(json.dumps(run), encoding="utf-8")
    assert client.get("/api/results").json()["rows"] == [{
        "id": 7, "kind": "answerable", "verdict": "answered_right", "question": "Is it free?",
        "parts": [{"text": "Yes.", "cites": [1]}],
        "sources": [{"n": 1, "slug": "prices", "title": "Prices"}],
        "note": "",  # a code, not a note somebody wrote
    }]


def test_the_contact_ban_covers_every_file_we_serve():
    for file in [*ROOT.glob("web/**/*.html"), *ROOT.glob("web/**/*.js"), *ROOT.glob("content/articles/*.md")]:
        text = file.read_text(encoding="utf-8").lower()
        text = text.replace("href: `mailto:${", "")  # an address that a customer left, not one of ours
        assert not re.search(r"mailto:|tel:|linkedin|github|upwork", text), file.name


def test_home_page_prices_have_a_single_dollar_sign(client):
    page = client.get("/").text
    assert "$$" not in page
    assert "a crown costs $200." in page


def test_the_owners_part_starts_from_a_question_the_pages_do_not_cover(client):
    html = client.get("/").text
    part = html[html.index('id="gaps"'):]
    part = part[:part.index("</section>")]
    [question] = re.findall(r'data-ask="([^"]+)"', part)
    assert part.count(f">{question}<") == 3  # asked, on the owner's list, asked again
    assert Retriever(load_articles()).search(question) == []
    assert "An example written for this page" in part


def test_the_page_says_what_is_kept_when_the_owner_answers(client):
    footer = client.get("/").text.split("<footer>")[1]
    assert "Questions it cannot answer go on a list that only you see" in footer
    assert "about 30 minutes" in footer


def test_a_click_inside_the_chat_is_not_taken_for_a_button_on_the_page():
    """The page sees every click in the chat as a click on its host element. If the host carries an attribute that
    also marks a button, clicking a field in the chat reopens the chat and the cursor jumps out of the field."""
    widget = (ROOT / "web/static/widget.js").read_text(encoding="utf-8")
    page = (ROOT / "web/static/page.js").read_text(encoding="utf-8")
    on_the_host = re.findall(r'host\.toggleAttribute\("([\w-]+)"', widget)
    assert on_the_host
    for name in on_the_host:
        assert f'closest("[{name}]")' not in page
