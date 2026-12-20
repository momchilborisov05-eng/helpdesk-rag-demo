"""Checks whether an answer claims more than its sources: sentences without a citation and numbers nobody wrote.

The checks are plain text rules. They catch a sentence that has no source and a number that is not in the cited
articles. They do not understand meaning: a sentence that cites the right place and misreads it passes.
"""

from __future__ import annotations

import re
from collections.abc import Iterable

from .articles import split_sentences
from .text import content_stems

NOT_COVERED = "I couldn't find this in our patient pages."

_ONES = dict(zip("one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen"
                 " seventeen eighteen nineteen".split(), range(1, 20), strict=True))
_TENS = dict(zip("twenty thirty forty fifty sixty seventy eighty ninety".split(), range(20, 100, 10), strict=True))
_UNITS = (r"(?:days?|weeks?|months?|years?|hours?|minutes?|seconds?|percent|per cent|euros?|dollars?|cents?|km"
          r"|(?:kilo|centi|milli)?met(?:er|re)s?|volts?|watts?|amps?|kilos?|kilograms?|grams?|times|cycles?|charges?|pins?|bolts?|visits?|payments?)")
_WORDS = (rf"(?:(?P<tens>{'|'.join(_TENS)})(?:[- ](?P<unit>{'|'.join(list(_ONES)[:9])}))?|(?P<ones>{'|'.join(_ONES)})"
          r"|(?P<hundred>(?:a|one) hundred))")
_WORD_NUMBER = re.compile(rf"\b{_WORDS}[- ](?:(?:full|whole|more|working|business|calendar)[- ])?{_UNITS}\b")
_ANY_WORD_NUMBER = re.compile(rf"\b(?!one\b(?! hundred)){_WORDS}\b")
_DIGITS = re.compile(r"\d+(?:[.,]\d+)*")
_THOUSANDS = re.compile(r"\d{1,3}(?:,\d{3})+(?:\.\d+)?")
_DENIAL = re.compile(r"\b(?:no|not|never|cannot|neither|nor|instead)\b|n't\b", re.I)
_YES_NO = re.compile(r"(?:yes|no|unfortunately|sorry)\b", re.I)
_OPENERS = {"yes", "sorry", "unfortunate"}
_DEPENDS = re.compile(r"(?:it|that|this) depends\b", re.I)


def _normal(digits: str) -> str:
    """"1,000", "1000" and "1000.0" are one number, and so are "€9" and "€9.00"."""
    digits = digits.replace(",", "") if _THOUSANDS.fullmatch(digits) else digits.replace(",", ".")
    if digits.count(".") == 1:
        digits = digits.rstrip("0").rstrip(".")
    return digits.lstrip("0") or "0" if not digits.startswith("0.") else digits


def numbers(text: str, *, any_word: bool = False) -> set[str]:
    """Numbers in digits, and numbers in words when a unit follows ("two years", but not "one of them").

    ``any_word`` also reads the other number words except "one". It is for the articles: "two visits" there makes
    "2 visits" in the answer correct.
    """
    found = {_normal(d) for d in _DIGITS.findall(text)}
    for pattern in (_WORD_NUMBER, _ANY_WORD_NUMBER) if any_word else (_WORD_NUMBER,):
        for m in pattern.finditer(text.lower()):
            value = 100 if m["hundred"] else _TENS.get(m["tens"], 0) + _ONES.get(m["unit"] or m["ones"], 0)
            found.add(str(value))
    return found


def sentences(text: str) -> list[tuple[int, int]]:
    """Character ranges of the sentences and list items of an answer."""
    out, pos = [], 0
    for line in text.splitlines(keepends=True):
        body = line.strip()
        start = pos + line.find(body) if body else pos
        pos += len(line)
        if body.startswith("- "):
            start, body = start + 2, body[2:]
        if body:
            out += split_sentences(text, start, start + len(body))
    return out


def says_not_covered(sentence: str) -> bool:
    return NOT_COVERED.rstrip(".").lower() in sentence.lower()


def _needs_no_source(sentence: str, question: set[str]) -> bool:
    """A bare yes or no, "It depends on ...", or a line that only introduces a list. None of them may hold a number."""
    if numbers(sentence):
        return False
    stems = set(content_stems(sentence))
    if not stems or (sentence.endswith(":") and len(stems) <= 6) or (_DEPENDS.match(sentence) and len(stems) <= 5):
        return True
    return bool(_YES_NO.match(sentence)) and stems - _OPENERS <= question


def problem_with(text: str, cited: list[tuple[int, int]], sources: Iterable[str], question: str,
                 earlier: Iterable[str] = ()) -> str:
    """Why this answer must not be shown, or "" when nothing speaks against it.

    ``cited`` are the parts of ``text`` that carry a citation, ``sources`` the full text of the cited articles.
    A number that only the customer wrote is accepted next to a number from the articles or in a denial ("not 60
    days"). On its own it would let the answer confirm whatever the customer assumed.
    """
    asked = set(content_stems(question))
    in_articles = set().union(*(numbers(s, any_word=True) for s in sources))
    from_customer = numbers(question).union(*(numbers(t) for t in earlier))
    names_missing_part = False
    for start, end in sentences(text):
        sentence = text[start:end]
        found = numbers(sentence)
        if says_not_covered(sentence) or (names_missing_part and len(content_stems(sentence)) <= 10):
            if found - in_articles - from_customer:
                return "number_not_in_articles"
            names_missing_part = says_not_covered(sentence)
            continue
        names_missing_part = False
        unknown = found - in_articles
        if unknown - from_customer or (unknown and not (found & in_articles or _DENIAL.search(sentence))):
            return "number_not_in_articles"
        has_source = any(re.search(r"\w", text[max(start, s):min(end, e)]) for s, e in cited if s < end and e > start)
        if not has_source and not _needs_no_source(sentence, asked):
            return "sentence_without_source"
    return ""
