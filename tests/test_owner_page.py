"""The owner's page: it shows nothing before the sign-in, and it runs under the strict content policy."""

import re

import pytest

from .shop import CHILD_SEAT, Browser, open_shop, shop


@pytest.fixture
def owner(tmp_path):
    return Browser(open_shop(shop(tmp_path)))


def test_the_page_says_nothing_about_the_questions_before_the_sign_in(owner):
    owner.ask(CHILD_SEAT)
    r = owner.send("GET", "/owner")
    assert r.status_code == 200 and "child" not in r.text and "Wheelhouse" not in r.text
    assert 'type="password"' in r.text and 'autocomplete="current-password"' in r.text


def test_every_file_of_the_page_is_there_and_nothing_is_inline(owner):
    r = owner.send("GET", "/owner")
    files = re.findall(r'(?:src|href)="([^"]+)"', r.text)
    assert {"/static/owner.js", "/static/owner.css"} <= set(files)
    assert all(owner.send("GET", f).status_code == 200 for f in files)
    assert not re.search(r"<script(?![^>]*\bsrc=)|<style|\sstyle=|\son\w+=", r.text)
    assert "script-src 'self'" in r.headers["content-security-policy"]


def test_what_a_customer_wrote_never_becomes_part_of_the_page_as_html(owner):
    r = owner.send("GET", "/static/owner.js")
    script = r.text
    assert r.status_code == 200
    assert not re.search(r"innerHTML|outerHTML|insertAdjacentHTML|document\.write|eval\(", script)


def test_the_words_on_the_page_are_plain(owner):
    for path in ("/owner", "/static/owner.js"):
        r = owner.send("GET", path)
        assert r.status_code == 200 and "—" not in r.text


def test_an_answer_that_was_taken_back_waits_again_with_its_text(owner):
    """The text of a withdrawn answer stays, so only the day of publishing says whether the chat uses it."""
    script = owner.send("GET", "/static/owner.js").text
    assert "q.answered ? answeredSlip(q) : waitingSlip(q)" in script
    assert "!q.answered)" in script and "value: q.answer," in script
    assert not re.search(r"!q\.answer\b|q\.answer \?", script)
