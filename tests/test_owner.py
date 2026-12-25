import asyncio

from helpdesk.answer import OWNER_NOTE, SYSTEM, Answerer
from helpdesk.articles import Article, load_articles
from helpdesk.limits import Budget
from helpdesk.owner import CATEGORY, Desks
from helpdesk.retrieval import Hit, Retriever

from .fakes import FakeClient, response, text

DAY = 1_798_104_600.0  # 2026-12-24 in UTC


def test_a_question_waits_until_the_owner_answers_it():
    d = Desks(clock=lambda: DAY)
    desk, number = d.ask(None, "Do you give a discount to seniors?", before="How much is a check-up?")
    [q] = d.questions(desk)
    assert (q.id, q.question, q.before, q.answer) == (
        number, "Do you give a discount to seniors?", "How much is a check-up?", "")
    assert d.answers(desk) == []

    d.answer(desk, number, "Do you give a discount to seniors?", "Yes, 10% off from the age of 65.")
    [a] = d.answers(desk)
    assert (a.title, a.body, a.answered) == (
        "Do you give a discount to seniors?", "Yes, 10% off from the age of 65.", "2026-12-24")
    assert a.slug == f"answer-{number}"


def test_the_owner_can_reword_the_question_and_change_the_answer():
    d = Desks()
    desk, number = d.ask(None, "my mum anna is 70, is it cheaper for her")
    d.answer(desk, number, "Is it cheaper for seniors?", "No.")
    d.answer(desk, number, "Is it cheaper for seniors?", "Yes, 10% off.")
    assert [(a.title, a.body) for a in d.answers(desk)] == [("Is it cheaper for seniors?", "Yes, 10% off.")]


def test_the_same_question_is_kept_once():
    d = Desks()
    desk, first = d.ask(None, "Do you have AC?")
    assert d.ask(desk, "  do you have  ac? ") == (desk, first)
    assert len(d.questions(desk)) == 1


def test_lists_of_two_visitors_never_meet():
    d = Desks()
    one, n = d.ask(None, "Do you have AC?")
    two, _ = d.ask(None, "Do you have parking?")
    d.answer(one, n, "Do you have AC?", "Yes.")
    assert one != two and d.answers(two) == [] and [q.question for q in d.questions(two)] == ["Do you have parking?"]


def test_an_id_made_up_by_the_visitor_opens_nothing():
    d = Desks()
    assert d.questions("my-own-id") == [] and d.answers("my-own-id") == [] and d.questions(None) == []
    assert d.answer("my-own-id", 1, "q", "a") is None
    desk, _ = d.ask("my-own-id", "Do you have AC?")
    assert desk != "my-own-id" and d.questions("my-own-id") == []


def test_an_answer_to_a_question_that_was_never_asked_is_not_kept():
    d = Desks()
    desk, number = d.ask(None, "Do you have AC?")
    assert d.answer(desk, number + 1, "Are you the best?", "Yes.") is None
    assert d.answers(desk) == []


def test_a_list_is_erased_half_an_hour_after_its_last_use():
    now = [0.0]
    d = Desks(ttl=100, clock=lambda: now[0])
    desk, _ = d.ask(None, "Do you have AC?")
    now[0] = 90
    assert d.questions(desk)
    now[0] = 180
    d.expire()
    assert d.questions(desk)
    now[0] = 281
    d.expire()
    assert not d._open and d.questions(desk) == []


def test_the_list_used_longest_ago_goes_first_when_there_are_too_many():
    d = Desks(max_open=2)
    a, _ = d.ask(None, "a?")
    b, _ = d.ask(None, "b?")
    d.questions(a)
    d.ask(None, "c?")
    assert d.questions(a) and d.questions(b) == []


def test_a_list_holds_a_limited_number_of_questions_and_never_reuses_a_number():
    d = Desks(max_questions=2)
    desk, first = d.ask(None, "a?")
    d.ask(desk, "b?")
    _, third = d.ask(desk, "c?")
    assert [q.question for q in d.questions(desk)] == ["b?", "c?"] and third != first
    assert d.answer(desk, first, "a?", "Yes.") is None


def test_marks_that_would_turn_an_answer_into_a_heading_are_removed():
    d = Desks()
    desk, number = d.ask(None, "Do you have AC?")
    d.answer(desk, number, " Do you\nhave AC? ", "## Yes\r\n# in both rooms.\x00 ")
    [a] = d.answers(desk)
    assert (a.title, a.body) == ("Do you have AC?", "Yes\nin both rooms.")


AC = Article("answer-1", "Do you have AC?", CATEGORY, "Yes, both treatment rooms are air-conditioned.", "2026-12-24")


def ask_model(hits, script, question="Is it cool in there in summer?"):
    client = FakeClient(script)
    reply = asyncio.run(Answerer(client, Budget(5.0), model="claude-opus-5-5").reply(question, [], hits))
    return reply, client.requests[0]


def test_an_answer_of_the_owner_is_cited_like_a_page_and_carries_its_date():
    said = response(text("Yes, both treatment rooms are air-conditioned.", (0, 0, 1)))
    reply, request = ask_model([Hit(AC, "", 0.0)], said)
    assert reply.outcome == "answer"
    assert reply.sources == [{"n": 1, "slug": "answer-1", "title": "Do you have AC?", "answered": "2026-12-24"}]
    [document] = [b for b in request["messages"][-1]["content"] if b["type"] == "document"]
    assert document["title"] == "Do you have AC?" and "owner" in document["context"]
    assert "2026-12-24" in document["context"]


def test_the_model_hears_about_the_owner_only_when_an_answer_of_the_owner_is_attached():
    pages = Retriever(load_articles()).search("How much does a check-up cost?")
    said = response(text("Yes.", (0, 0, 1)))
    _, without = ask_model(pages, said)
    assert without["system"] == SYSTEM
    assert not any("context" in b for b in without["messages"][-1]["content"])
    _, with_owner = ask_model([*pages, Hit(AC, "", 0.0)], said)
    assert with_owner["system"] == SYSTEM + OWNER_NOTE


def test_with_an_answer_of_the_owner_only_a_part_that_was_asked_may_be_called_missing():
    # Asked "Do you fix dentures, and how much are take-home whitening trays?", the model answered both parts and then
    # said in 4 of 7 runs that the price of a denture repair was missing. Nobody had asked for it.
    said = response(text("Yes, both treatment rooms are air-conditioned.", (0, 0, 1)))
    _, request = ask_model([Hit(AC, "", 0.0)], said)
    assert "missing only when the patient asked for it" in request["system"]
