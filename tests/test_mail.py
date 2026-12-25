"""The questions without an answer reach the owner by email: once, in one letter, and later when the mail is down."""

import asyncio
import logging

import pytest

from helpdesk import book as book_module
from helpdesk import mail as mail_module
from helpdesk.book import AnswerBook
from helpdesk.business import Mail
from helpdesk.mail import Postman, main

from .post_office import PostOffice
from .shop import CHILD_SEAT, YES, Browser, open_shop, shop, write_shop


@pytest.fixture
def post():
    with PostOffice() as office:
        yield office


class Desk:
    """An answer book and its postman with a clock that the test moves."""

    def __init__(self, folder, post, **mail):
        self.now = 1_000_000.0
        self.book = AnswerBook(folder / "answers.db", category="x", clock=lambda: self.now)
        settings = {"host": "127.0.0.1", "port": post.port, "security": "none", "sender": "chat@wheelhouse.example",
                    "to": "owner@wheelhouse.example", **mail}
        self.postman = Postman(self.book, Mail(**settings), company="Wheelhouse Cycles",
                               address="https://chat.wheelhouse.example", clock=lambda: self.now)

    def round(self, later=61.0):
        self.now += later
        asyncio.run(self.postman.round())


@pytest.fixture
def desk(tmp_path, post):
    d = Desk(tmp_path, post)
    yield d
    d.book.close()


def test_one_letter_holds_all_the_new_questions(desk, post):
    desk.book.ask("What does a service cost?")
    receipt = desk.book.ask(CHILD_SEAT, before="Колко струва?")
    desk.book.ask(CHILD_SEAT)
    desk.book.contact(receipt, "ana@mail.example")
    desk.round()
    (letter,) = post.letters
    assert letter["Subject"] == "2 new questions in the chat of Wheelhouse Cycles"
    assert letter["To"] == "owner@wheelhouse.example"
    assert letter["From"].addresses[0].addr_spec == "chat@wheelhouse.example"
    assert letter["Auto-Submitted"] == "auto-generated" and letter["Date"] and letter["Message-ID"]
    text = letter.get_content()
    for part in ("What does a service cost?", CHILD_SEAT, "Колко струва?", "ana@mail.example", "Asked 2 times",
                 "https://chat.wheelhouse.example/owner"):
        assert part in text
    assert "—" not in text


def test_nothing_new_means_no_letter(desk, post):
    desk.round()
    desk.book.ask(CHILD_SEAT)
    desk.round()
    desk.book.ask(CHILD_SEAT)
    desk.round(later=5000)
    assert len(post.letters) == 1


def test_a_question_waits_a_minute_so_that_the_address_goes_with_it(desk, post):
    receipt = desk.book.ask(CHILD_SEAT)
    desk.round(later=30)
    assert not post.letters
    desk.book.contact(receipt, "ana@mail.example")
    desk.round()
    assert "ana@mail.example" in post.letters[0].get_content()


def test_the_next_letter_comes_at_least_ten_minutes_later(desk, post):
    desk.book.ask("First question?")
    desk.round()
    desk.book.ask("Second question?")
    desk.round(later=300)
    assert len(post.letters) == 1
    desk.round(later=301)
    assert len(post.letters) == 2 and "First question?" not in post.letters[1].get_content()


def test_an_address_for_a_question_that_was_already_sent_is_sent_too(desk, post):
    desk.book.ask(CHILD_SEAT)
    desk.round()
    desk.book.contact(desk.book.ask(CHILD_SEAT), "ana@mail.example")
    desk.round(later=700)
    desk.round(later=700)
    assert len(post.letters) == 2 and "ana@mail.example" in post.letters[1].get_content()


def test_a_question_that_is_already_answered_is_not_sent_but_its_address_is(desk, post):
    desk.book.ask("What does a service cost?")
    receipt = desk.book.ask(CHILD_SEAT)
    desk.book.contact(receipt, "ana@mail.example")
    for q in desk.book.questions():
        desk.book.publish(q["id"], q["question"], YES)
    desk.round()
    text = post.letters[0].get_content()
    assert "service cost" not in text and "ana@mail.example" in text


def test_a_reply_goes_to_the_customer_only_when_the_letter_is_about_nobody_else(desk, post):
    desk.book.contact(desk.book.ask(CHILD_SEAT), "ana@mail.example")
    desk.round()
    assert post.letters[0]["Reply-To"] == "ana@mail.example"
    desk.book.contact(desk.book.ask("Do you rent bikes?"), "ben@mail.example")
    desk.book.ask("Do you sell helmets?")
    desk.round(later=700)
    assert post.letters[1]["Reply-To"] is None


def test_questions_are_kept_while_the_mail_does_not_work(desk, post, caplog):
    desk.book.ask(CHILD_SEAT)
    post.refuse = True
    with caplog.at_level(logging.DEBUG):
        desk.round()
    assert desk.postman.state == "failing" and not post.letters
    assert "mail_error type=SMTPRecipientsRefused" in caplog.text
    assert "child" not in caplog.text and "owner@" not in caplog.text
    post.refuse = False
    desk.round(later=700)
    assert desk.postman.state == "ok" and CHILD_SEAT in post.letters[0].get_content()


def test_a_long_list_goes_in_several_letters(desk, post):
    for i in range(60):
        desk.book.ask(f"Question number {i} here?")
    desk.round()
    desk.round(later=700)
    assert [letter["Subject"].split()[0] for letter in post.letters] == ["50", "10"]


def test_the_password_is_not_sent_to_a_server_without_encryption(tmp_path, post):
    desk = Desk(tmp_path, post, security="starttls", user="chat", password="hidden-hidden")
    desk.book.ask(CHILD_SEAT)
    desk.round()
    desk.book.close()
    assert desk.postman.state == "failing"
    assert not [line for line in post.said if line.startswith(("AUTH", "MAIL"))]


def test_the_server_gets_the_name_and_password_when_there_are_any(tmp_path, post):
    desk = Desk(tmp_path, post, user="chat", password="hidden-hidden")
    desk.book.ask(CHILD_SEAT)
    desk.round()
    desk.book.close()
    assert len(post.letters) == 1 and any(line.startswith("AUTH PLAIN") for line in post.said)


# In the app

def mail_section(post):
    return (f'\n[mail]\nhost = "127.0.0.1"\nport = {post.port}\nsecurity = "none"\n'
            'sender = "chat@wheelhouse.example"\nto = "owner@wheelhouse.example"\n')


def test_the_running_app_sends_the_letter_and_tells_the_owner_that_mail_works(tmp_path, post, monkeypatch):
    monkeypatch.setattr(book_module, "SETTLE_SECONDS", -1)
    monkeypatch.setattr(mail_module, "ROUND_SECONDS", 0.01)
    app = open_shop(shop(tmp_path, extra=mail_section(post)))
    owner = Browser(app)
    owner.ask(CHILD_SEAT)
    owner.sign_in()
    assert owner.send("GET", "/api/owner/questions").json()["mail"] == "ok"

    async def run():
        async with app.router.lifespan_context(app):
            for _ in range(300):
                if post.letters:
                    return
                await asyncio.sleep(0.01)
    asyncio.run(run())
    assert CHILD_SEAT in post.letters[0].get_content()


def test_without_a_mail_section_the_owner_sees_that_mail_is_off(tmp_path):
    owner = Browser(open_shop(shop(tmp_path)))
    owner.sign_in()
    assert owner.send("GET", "/api/owner/questions").json()["mail"] == "off"


def test_a_command_sends_a_first_letter_to_check_the_settings(tmp_path, post, capsys):
    path = write_shop(tmp_path, extra=mail_section(post))
    env = {"HELPDESK_OWNER_PASSWORD": "seven-green-bicycles"}
    assert main([str(path)], env) == 0
    assert post.letters[0]["To"] == "owner@wheelhouse.example" and "owner@wheelhouse.example" in capsys.readouterr().out
    post.refuse = True
    assert main([str(path)], env) == 1 and "SMTPRecipientsRefused" in capsys.readouterr().out
