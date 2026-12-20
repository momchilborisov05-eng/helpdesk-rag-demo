import json
from pathlib import Path

import pytest

from helpdesk.articles import load_articles
from helpdesk.chunking import chunk_markdown
from helpdesk.retrieval import Retriever

ARTICLES = load_articles()
R = Retriever(ARTICLES)
DEV = json.loads((Path(__file__).parent / "dev_questions.json").read_text(encoding="utf-8"))


def test_a_section_is_an_exact_slice_of_its_article():
    for a in ARTICLES:
        for c in chunk_markdown(a.body, a.title):
            assert a.body[c.start_char:c.end_char] == c.text


@pytest.mark.parametrize("q", DEV, ids=lambda q: q["question"][:40])
def test_dev_questions_reach_the_right_article(q):
    found = [h.article.slug for h in R.search(q["question"])]
    assert set(q["articles"]) <= set(found), found


def test_results_are_unique_articles_and_deterministic():
    a = [h.article.slug for h in R.search("crown payment cost", k=4)]
    assert len(a) == len(set(a)) == 4
    assert a == [h.article.slug for h in Retriever(ARTICLES).search("crown payment cost", k=4)]


@pytest.mark.parametrize("q", ["", "   ", "???", "the of and", "qwzx plorf"])
def test_questions_without_a_known_word_find_nothing(q):
    assert R.search(q) == []


def test_search_syntax_in_a_question_is_harmless():
    for q in ['"crown" OR NOT (', "crown* AND NEAR(", "title:crown; DROP TABLE x", "a'b crown \x00"]:
        assert R.search(q)


def test_a_follow_up_uses_the_previous_question():
    hits = R.search("and for kids?", previous="How much does a check-up cost?")
    assert "children" in [h.article.slug for h in hits]
    assert R.search("and for kids?")  # still finds something on its own


def test_a_complete_new_question_is_not_pulled_back_to_the_old_topic():
    hits = R.search("Do you take Apple Pay at the front desk?", previous="How much does a crown cost?", k=4)
    assert hits[0].article.slug == "ways-to-pay"


@pytest.mark.parametrize("question,slug", [
    ("insurence?", "dental-insurance"),
    ("How much is teeth whitning?", "teeth-whitening"),
    ("When do I get my refnud?", "receipts-deposits-and-refunds"),
    ("Will I be reimbursed?", "dental-insurance"),
    ("What if I'm a no-show?", "missed-and-late-appointments"),
    ("Can I come in after work at 6pm on Tuesday?", "opening-hours"),
])
def test_a_misspelled_or_unusual_word_still_finds_the_article(question, slug):
    assert slug in [h.article.slug for h in R.search(question)]


def test_only_unknown_words_are_corrected():
    assert R.correct("my insurence and the fillng") == "my insurance and the filling"
    assert R.correct("cancelation") == "cancellation"
    for text in ("the insurance of a filling", "qwzx plorf", "6pm or 48h?", "volcano"):
        assert R.correct(text) == text


@pytest.mark.parametrize("question,slugs", [
    ("Is there a way in without steps?", ["accessibility"]),
    ("What should I bring to my first visit?", ["what-to-bring"]),
    ("What if the dentist is running behind?", ["missed-and-late-appointments"]),
    ("Do I pay extra for X-rays at a check-up?", ["check-ups-and-cleaning"]),
    ("How long does a check-up with a cleaning take?", ["check-ups-and-cleaning"]),
    ("Can I pay for a crown in monthly payments?", ["crowns-and-bridges", "payment-plans"]),
    ("My tooth broke this morning. Can I be seen today?", ["dental-emergencies"]),
    ("Does my 3-year-old's first visit cost anything?", ["children"]),
    ("I'm 17. Can I get my teeth whitened?", ["teeth-whitening"]),
    ("When are you open on Fridays?", ["opening-hours"]),
    ("How late can I cancel without paying?", ["cancel-or-move-a-visit"]),
])
def test_the_questions_on_the_page_reach_their_pages(question, slugs):
    assert set(slugs) <= {h.article.slug for h in R.search(question)}
