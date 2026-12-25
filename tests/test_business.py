"""The chat for a real company: its own pages, one list of questions that stays, and an owner's page with a password."""

import asyncio

import pytest

from helpdesk.answer import instructions
from helpdesk.book import AnswerBook
from helpdesk.business import load_business
from helpdesk.gate import Gate

from .shop import CHILD_SEAT, PASSWORD, TOML, YES, Browser, open_shop, shop, write_shop

# The file that describes the company

def test_the_file_describes_the_company(tmp_path):
    b = shop(tmp_path)
    assert (b.name, b.sites[0]) == ("Wheelhouse Cycles", "https://www.wheelhouse.example")
    assert b.articles == tmp_path / "pages" and b.data == tmp_path / "data"
    assert b.mail is None


@pytest.mark.parametrize("old, new, says", [
    ('name = "Wheelhouse Cycles"', "", "name"),
    ("sites =", "site =", "site"),
    ("https://www.wheelhouse.example", "https://www.wheelhouse.example/shop", "https://www.wheelhouse.example/shop"),
    ("https://www.wheelhouse.example", "https://*.example", "https://*.example"),
    ("https://www.wheelhouse.example", "http://www.wheelhouse.example", "http://www.wheelhouse.example"),
    ("https://www.wheelhouse.example", "https://a.example; script-src *", "script-src"),
    ('articles = "pages"', 'articles = "missing"', "missing"),
    ('name = "Wheelhouse Cycles"', 'name = "Wheelhouse Cycles"\ncolour = "yellow"', "colour"),
    ('name = "Wheelhouse Cycles"', 'name = "Wheelhouse Cycles"\ncolour = "#ffee00"', "colour"),
    ('suggestions = ["What does a service cost?"]', 'suggestions = "What does a service cost?"', "suggestions"),
])
def test_a_mistake_in_the_file_stops_the_start_and_names_the_mistake(tmp_path, old, new, says):
    with pytest.raises(ValueError, match="business.toml") as error:
        shop(tmp_path, TOML.replace(old, new, 1))
    assert says in str(error.value)


@pytest.mark.parametrize("password", ["", "short", "           x"])
def test_the_chat_does_not_start_without_a_long_password(tmp_path, password):
    with pytest.raises(ValueError, match="HELPDESK_OWNER_PASSWORD"):
        load_business(write_shop(tmp_path), {"HELPDESK_OWNER_PASSWORD": password})


def test_a_page_of_the_shop_on_this_computer_may_use_http(tmp_path):
    b = shop(tmp_path, TOML.replace("https://www.wheelhouse.example", "http://localhost:8080"))
    assert b.sites[0] == "http://localhost:8080"


def test_secrets_do_not_show_when_the_settings_are_printed(tmp_path):
    assert PASSWORD not in repr(shop(tmp_path))


def test_the_instructions_speak_of_the_company_and_not_of_the_demo(tmp_path):
    written = instructions(shop(tmp_path), owner_wrote=True)
    assert "front desk chat of Wheelhouse Cycles, a bicycle shop and repair workshop." in written
    for word in ("patient", "Ollander", "dental", "dentist", "teeth", "studio", "fictional"):
        assert word.lower() not in written.lower(), word


# The questions and the answers on disk

@pytest.fixture
def book(tmp_path):
    return AnswerBook(tmp_path / "answers.db", category="Answered by Wheelhouse Cycles")


def test_the_answers_are_still_there_after_a_restart(tmp_path, book):
    book.ask(CHILD_SEAT)
    book.publish(book.questions()[0]["id"], CHILD_SEAT, YES)
    book.close()
    again = AnswerBook(tmp_path / "answers.db", category="Answered by Wheelhouse Cycles")
    assert [(a.title, a.body, a.category) for a in again.answers(CHILD_SEAT)] == [
        (CHILD_SEAT, YES, "Answered by Wheelhouse Cycles")]


def test_the_same_question_is_listed_once_and_counted(book):
    receipts = {book.ask(CHILD_SEAT), book.ask("  do you fit CHILD seats? "), book.ask("Do you fit child seats")}
    assert len(receipts) == 3
    [q] = book.questions()
    assert (q["question"], q["times"]) == (CHILD_SEAT, 3)


def test_an_answer_can_be_corrected_taken_back_and_deleted(book):
    book.ask(CHILD_SEAT)
    number = book.questions()[0]["id"]
    assert book.publish(number, "Do you fit seats for children?", "Yes.")
    assert book.publish(number, "Do you fit seats for children?", YES)
    assert [a.body for a in book.answers(CHILD_SEAT)] == [YES]
    assert book.unpublish(number)
    assert book.answers(CHILD_SEAT) == [] and book.questions()[0]["answer"] == YES
    assert book.delete(number)
    assert book.questions() == []
    assert not (book.publish(number, "x", "y") or book.unpublish(number) or book.delete(number))


def test_a_question_that_the_owner_reworded_is_still_recognised(book):
    book.ask("child seats u fit?")
    book.publish(book.questions()[0]["id"], CHILD_SEAT, YES)
    book.ask("child seats u fit?")
    assert len(book.questions()) == 1


def test_waiting_questions_come_first_and_the_newest_of_them_on_top(book):
    for q in ("First question here?", "Second question here?", "Third question here?"):
        book.ask(q)
    book.publish(book.questions()[-1]["id"], "First question here?", "Yes.")
    assert [q["question"][:5] for q in book.questions()] == ["Third", "Secon", "First"]


def test_with_many_answers_only_the_closest_go_to_the_model(book):
    for i in range(30):
        book.ask(f"Do you repair brand number{i}?")
        book.publish(book.questions()[0]["id"], f"Do you repair brand number{i}?", "Yes.")
    book.ask(CHILD_SEAT)
    book.publish(book.questions()[0]["id"], CHILD_SEAT, YES)
    book.ask("Can I bring my dog?")
    book.publish(book.questions()[0]["id"], "Can I bring my dog?", "Yes.")
    found = book.answers("is there a seat for a child")
    assert len(found) == 20 and found[0].title == CHILD_SEAT


def test_the_list_has_an_end_and_drops_the_oldest_question_nobody_waits_for(tmp_path):
    book = AnswerBook(tmp_path / "small.db", category="x", max_open=2)
    book.contact(book.ask("Who waits for this one?"), "ana@mail.example")
    for q in ("Second question here?", "Third question here?"):
        book.ask(q)
    assert [q["question"][:5] for q in book.questions()] == ["Third", "Who w"]


# The password

def test_only_the_right_password_opens_and_a_session_ends():
    now = [1000.0]
    gate = Gate(PASSWORD, hours=1, clock=lambda: now[0])
    assert gate.enter("wrong") is None and gate.enter("") is None and gate.enter("пароль") is None
    key = gate.enter(PASSWORD)
    assert gate.knows(key) and not gate.knows("x" * len(key)) and not gate.knows(None)
    now[0] += 3601
    assert not gate.knows(key)
    key = gate.enter(PASSWORD)
    gate.leave(key)
    assert not gate.knows(key)


# Over HTTP

@pytest.fixture
def app(tmp_path):
    return open_shop(shop(tmp_path))


def test_a_question_goes_to_the_owner_and_the_answer_to_every_customer(app):
    first, owner, second = Browser(app), Browser(app), Browser(app)
    said = first.ask(CHILD_SEAT)
    assert said["outcome"] == "refusal" and said["asked"] and said["desk"] is None
    assert "patient" not in said["parts"][0]["text"]
    owner.sign_in()
    [q] = owner.list()
    assert owner.do("publish", id=q["id"], question=q["question"], answer=YES).status_code == 200
    reply = second.ask(CHILD_SEAT)
    assert reply["outcome"] == "answer" and reply["parts"][0]["text"] == YES
    page = second.send("GET", f"/api/articles/{reply['sources'][0]['slug']}")
    assert page.status_code == 200 and page.json()["category"] == "Answered by Wheelhouse Cycles"
    assert owner.do("unpublish", id=q["id"]).status_code == 200
    assert second.ask(CHILD_SEAT)["outcome"] == "refusal"
    assert owner.do("delete", id=q["id"]).status_code == 200 and owner.list() == []


def test_nothing_about_the_list_is_shown_without_the_password(app):
    visitor = Browser(app)
    visitor.ask(CHILD_SEAT)
    assert visitor.send("GET", "/api/owner/questions").status_code == 401
    for action in ("publish", "unpublish", "delete"):
        r = visitor.do(action, id=1, question="x", answer="y")
        assert r.status_code == 401, action
    assert visitor.send("GET", "/api/desk", headers={"x-desk": "x"}).status_code == 404
    assert visitor.send("POST", "/api/desk", json={}).status_code in (404, 405)
    page = visitor.send("GET", "/owner")
    assert page.status_code == 200 and CHILD_SEAT not in page.text


def test_the_key_of_the_owner_is_out_of_reach_for_scripts_and_other_sites(app):
    r = Browser(app).sign_in()
    cookie = r.headers["set-cookie"].lower()
    for word in ("__host-", "httponly", "secure", "samesite=strict", "path=/"):
        assert word in cookie
    assert PASSWORD not in r.text + cookie and r.headers["cache-control"] == "no-store"


def test_signing_out_closes_the_list_on_the_server_too(app):
    owner = Browser(app)
    owner.sign_in()
    stolen = Browser(app)
    stolen.cookies = owner.cookies
    assert owner.do("logout").status_code == 200
    assert stolen.send("GET", "/api/owner/questions").status_code == 401


def test_guessing_the_password_is_slowed_down(app):
    thief = Browser(app)
    codes = [thief.sign_in(f"guess-number-{i}").status_code for i in range(7)]
    assert codes == [401] * 5 + [429] * 2
    assert thief.sign_in().status_code == 429


@pytest.mark.parametrize("headers", [
    {"sec-fetch-site": "same-site"}, {"sec-fetch-site": "cross-site"}, {"origin": "https://www.wheelhouse.example"},
    {"origin": "null"},
])
def test_a_page_of_another_site_cannot_act_as_the_owner(app, headers):
    owner = Browser(app)
    owner.ask(CHILD_SEAT)
    owner.sign_in()
    number = owner.list()[0]["id"]
    r = owner.send("POST", "/api/owner/delete", json={"id": number}, headers=headers)
    assert r.status_code == 403 and len(owner.list()) == 1


def test_an_answer_that_is_empty_or_too_long_is_not_published(app):
    owner = Browser(app)
    owner.ask(CHILD_SEAT)
    owner.sign_in()
    number = owner.list()[0]["id"]
    assert owner.do("publish", id=number, question=CHILD_SEAT, answer="  ").status_code == 400
    assert owner.do("publish", id=number, question=CHILD_SEAT, answer="x" * 601).status_code == 413
    assert owner.do("publish", id=999, question=CHILD_SEAT, answer=YES).status_code == 404
    assert owner.do("publish", id=2**70, question=CHILD_SEAT, answer=YES).status_code == 400


def test_the_chat_searches_the_pages_of_the_company(app):
    said = Browser(app).ask("What does a service cost?")
    assert said["closest"][0]["title"] == "What a service costs"


def test_a_customer_can_leave_an_email_for_the_question_they_asked(app):
    visitor, owner = Browser(app), Browser(app)
    receipt = visitor.ask(CHILD_SEAT)["asked"]
    leave = lambda **data: visitor.send("POST", "/api/contact", json=data).status_code  # noqa: E731
    assert leave(receipt="made-up", email="ana@mail.example") == 404
    assert leave(receipt=receipt, email="ana@mail.example\r\nBcc: all@mail.example") == 400
    assert leave(receipt=receipt, email="ana at mail") == 400
    assert leave(receipt=receipt, email=" ana@mail.example ") == 200
    owner.sign_in()
    assert [c["email"] for c in owner.list()[0]["contacts"]] == ["ana@mail.example"]


def test_the_demo_has_no_owner_page_with_a_password():
    from helpdesk.config import Settings
    from helpdesk.server import create_app
    demo = Browser(create_app(Settings()))
    for path in ("/owner", "/api/owner/questions", "/embed", "/embed.js"):
        assert demo.send("GET", path).status_code == 404, path


def test_old_tries_at_the_password_are_forgotten(tmp_path, monkeypatch):
    monkeypatch.setattr("helpdesk.server.SWEEP_SECONDS", 0.01)
    app = open_shop(shop(tmp_path))
    swept = []
    app.state.logins.expire = lambda: swept.append(True)

    async def run():
        async with app.router.lifespan_context(app):
            await asyncio.sleep(0.1)
    asyncio.run(run())
    assert swept
