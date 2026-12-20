import pytest

from helpdesk.articles import load_articles
from helpdesk.evidence import NOT_COVERED, numbers, problem_with, sentences

ARTICLE = "You can cancel for free up to 48 hours ahead. A crown costs $1,150. A check-up costs $85."


def check(text, *cited, question="How much is a crown?", earlier=()):
    """``cited`` are pieces of ``text`` that carry a citation."""
    return problem_with(text, [(text.index(c), text.index(c) + len(c)) for c in cited], [ARTICLE], question, earlier)


@pytest.mark.parametrize("text,expected", [
    ("1,000 charges, 1000 charges", {"1000"}),
    ("€9 or €9.00", {"9"}),
    ("€12,90", {"12.9"}),
    ("0.5 A at 09:00", {"0.5", "9", "0"}),
    ("between 10–20 km", {"10", "20"}),
    ("sixty days, twenty-five km, Two years, a hundred euros", {"60", "25", "2", "100"}),
    ("a two-year warranty and fourteen working days", {"2", "14"}),
    ("one of them, two batteries, none", set()),
    ("$85 or $85.00, and $1,150", {"85", "1150"}),
    ("forty dollars, a hundred dollars, three visits", {"40", "100", "3"}),
])
def test_numbers_are_read_in_digits_and_in_words(text, expected):
    assert numbers(text) == expected


def test_sentences_are_the_lines_and_list_items_of_the_answer():
    text = "You need two things:\n- Your insurance card.\n- A photo\n\nBring both. Then wait."
    assert [text[s:e] for s, e in sentences(text)] == [
        "You need two things:", "Your insurance card.", "A photo", "Bring both.", "Then wait."]


def test_a_sentence_without_a_source_is_found_even_when_another_one_has_a_source():
    good = "A crown costs $1,150."
    assert check(good, good) == ""
    assert check(f"{good} Implants are covered too.", good) == "sentence_without_source"
    assert check(f"It is free. {good}", good) == "sentence_without_source"
    assert check(f"{good}\n- Implants are included", good) == "sentence_without_source"


@pytest.mark.parametrize("opening", ["Yes.", "No, you can't.", "It depends on the tooth.", "Yes, a crown is expensive.",
                                     "These rules apply:"])
def test_a_bare_yes_or_no_or_a_lead_in_needs_no_source(opening):
    good = "A crown costs $1,150."
    assert check(f"{opening} {good}", good, question="Is a crown expensive?") == ""


def test_punctuation_alone_does_not_give_a_sentence_a_source():
    text = "Implants are covered too. A crown costs $1,150."
    assert check(text, ". A crown costs $1,150.") == "sentence_without_source"


@pytest.mark.parametrize("text", ["You can cancel up to 24 hours ahead.",
                                  "You can cancel up to twenty-four hours ahead.", "It ends after sixty days."])
def test_a_number_that_no_article_has_is_found_in_digits_and_words(text):
    assert check(text, text) == "number_not_in_articles"


def test_a_number_from_the_customer_is_accepted_only_next_to_the_rule_or_in_a_denial():
    q = "I can cancel up to 24 hours ahead, right? My visit is in 30 hours."
    for text in ("Yes, up to 24 hours ahead.", "Yes, twenty-four hours."):
        assert check(text, text, question=q) == "number_not_in_articles"
    for text in ("No, it is not 24 hours.", "The limit is 48 hours, so 30 hours is too late."):
        assert check(text, text, question=q) == ""
    later = "With 30 hours to go it isn't free."
    assert check(later, later, question="And now?", earlier=["My visit is in 30 hours."]) == ""
    assert check(later, later, question="And now?") == "number_not_in_articles"


def test_the_missing_part_may_be_named_without_a_source():
    good = "A check-up costs $85."
    assert check(f"{good}\n{NOT_COVERED} Home visits are not mentioned.", good) == ""
    assert check(f"{good}\n{NOT_COVERED} Home visits are not mentioned. We open on Sundays.", good) \
        == "sentence_without_source"
    assert check(f"{good}\n{NOT_COVERED} Home visits cost $70.", good) == "number_not_in_articles"


def test_number_words_in_the_articles_count_in_front_of_any_word():
    assert numbers("two crowns for one patient, a six-month gap", any_word=True) == {"2", "6"}
    assert numbers("two crowns for one patient, a six-month gap") == {"6"}
    articles = {a.slug: a.body for a in load_articles()}
    parking = articles["getting-here-and-parking"]
    assert numbers(parking, any_word=True) - numbers(parking) == {"2"}
    assert "3" in numbers(articles["book-an-appointment"], any_word=True)
