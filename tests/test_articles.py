import re
from html import unescape

from helpdesk.articles import load_articles, render_html, split_sentences

ARTICLES = load_articles()


def test_the_help_centre_has_24_articles_in_four_categories():
    assert len(ARTICLES) == 24
    assert len({a.slug for a in ARTICLES}) == 24
    assert len({a.category for a in ARTICLES}) == 4
    assert all(a.title and a.body and not a.body.startswith("---") for a in ARTICLES)


def test_articles_contain_no_contact_details():
    for a in ARTICLES:
        assert "@" not in a.body
        assert not re.search(r"https?://|\+\d{6,}", a.body), a.slug


def test_rendered_sentences_keep_their_source_position():
    for a in ARTICLES:
        spans = re.findall(r'<span data-s="(\d+)" data-e="(\d+)">(.*?)</span>', render_html(a.body))
        assert spans, a.slug
        for s, e, inner in spans:
            shown = unescape(re.sub(r"</?strong>", "", inner))
            assert a.body[int(s):int(e)].replace("**", "") == shown


def test_every_word_of_the_article_is_rendered():
    for a in ARTICLES:
        shown = unescape(re.sub(r"<[^>]+>", " ", re.sub(r"</?strong>", "", render_html(a.body))))
        source = re.sub(r"^(## |- )", "", a.body, flags=re.M).replace("**", "")
        assert shown.split() == source.split(), a.slug


def test_html_in_an_article_is_escaped():
    out = render_html('Use <script>alert("x")</script> & more.')
    assert "<script>" not in out
    assert "&lt;script&gt;" in out


def test_sentences_do_not_break_decimals_or_prices():
    text = "It costs €4.90 today. Output is 42.0 V. Done."
    assert [text[s:e] for s, e in split_sentences(text, 0, len(text))] == [
        "It costs €4.90 today.", "Output is 42.0 V.", "Done."]


def test_a_sentence_may_start_with_a_dollar_price():
    text = "A check-up is $85. $1,150 covers a crown. Opens at 8 am Tuesday."
    assert [text[s:e] for s, e in split_sentences(text, 0, len(text))] == [
        "A check-up is $85.", "$1,150 covers a crown.", "Opens at 8 am Tuesday."]
