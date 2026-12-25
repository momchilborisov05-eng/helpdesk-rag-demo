"""Checks whether an answer claims more than its sources: sentences without a citation and numbers nobody wrote.

The checks are plain text rules. They find a sentence that has no source, which is then left out, and a number that is
not in the cited articles, which stops the answer. They do not understand meaning: a sentence that cites the right
place and misreads it passes.
"""

from __future__ import annotations

import re
from collections.abc import Iterable

from .articles import split_sentences
from .text import content_stems

NOT_COVERED = "I couldn't find this in our patient pages."
NOT_IN_PAGES = "I couldn't find this in our pages."  # the same sentence for a company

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


def lines(text: str) -> dict[int, list[tuple[int, int]]]:
    """The sentences of an answer by the start of their line, for lines that have any."""
    found: dict[int, list[tuple[int, int]]] = {}
    for s, e in sentences(text):
        found.setdefault(text.rfind("\n", 0, s) + 1, []).append((s, e))
    return found


def _lists_left_empty(text: str, left_out: list[tuple[int, int]]) -> list[tuple[int, int]]:
    """The last sentence of each line that introduces a list ("Prices:") when every item of the list is left out."""
    by_line = lines(text)
    gone, starts, out = set(left_out), sorted(by_line), []
    for i, start in enumerate(starts):
        last = by_line[start][-1]
        if last in gone or not text[last[0]:last[1]].endswith(":"):
            continue
        items = []
        for nxt in starts[i + 1:]:
            if not text[nxt:].lstrip(" \t").startswith("- "):
                break
            items += by_line[nxt]
        if items and gone.issuperset(items):
            out.append(last)
    return out


def says_not_covered(sentence: str) -> bool:
    return any(s.rstrip(".").lower() in sentence.lower() for s in (NOT_COVERED, NOT_IN_PAGES))


def _needs_no_source(sentence: str, question: set[str]) -> bool:
    """A bare yes or no, "It depends on ...", or a line that only introduces a list. None of them may hold a number."""
    if numbers(sentence):
        return False
    stems = set(content_stems(sentence))
    if not stems or (sentence.endswith(":") and len(stems) <= 6) or (_DEPENDS.match(sentence) and len(stems) <= 5):
        return True
    return bool(_YES_NO.match(sentence)) and stems - _OPENERS <= question


def problem_with(text: str, cited: list[tuple[int, int]], sources: Iterable[str], question: str,
                 earlier: Iterable[str] = ()) -> tuple[str, list[tuple[int, int]]]:
    """Why this answer must not be shown ("" when nothing speaks against it), and the sentences to leave out of it.

    ``cited`` are the parts of ``text`` that carry a citation, ``sources`` the full text of the cited articles.
    A sentence without a source is left out, and so is a line that introduces a list when all of the list goes. The
    answer is refused instead when a sentence without a source introduces a list, which can mean the opposite without
    its first line, or when no sentence with a source and words of its own would be left.
    A number that no cited article has refuses the answer even in a sentence that would be left out: the model made it
    up. A number that only the customer wrote is accepted next to a number from the articles or in a denial ("not 60
    days"). On its own it would let the answer confirm whatever the customer assumed.
    """
    asked = set(content_stems(question))
    in_articles = set().union(*(numbers(s, any_word=True) for s in sources))
    from_customer = numbers(question).union(*(numbers(t) for t in earlier))
    names_missing_part = False
    left_out, with_source = [], []
    for start, end in sentences(text):
        sentence = text[start:end]
        found = numbers(sentence)
        if says_not_covered(sentence) or (names_missing_part and len(content_stems(sentence)) <= 10):
            if found - in_articles - from_customer:
                return "number_not_in_articles", []
            names_missing_part = says_not_covered(sentence)
            continue
        names_missing_part = False
        unknown = found - in_articles
        if unknown - from_customer or (unknown and not (found & in_articles or _DENIAL.search(sentence))):
            return "number_not_in_articles", []
        if any(re.search(r"\w", text[max(start, s):min(end, e)]) for s, e in cited if s < end and e > start):
            if set(content_stems(sentence)) - _OPENERS:
                with_source.append((start, end))
        elif not _needs_no_source(sentence, asked):
            if sentence.endswith(":"):
                return "sentence_without_source", []
            left_out.append((start, end))
    left_out = sorted(left_out + _lists_left_empty(text, left_out))
    if left_out and set(with_source) <= set(left_out):
        return "sentence_without_source", []
    return "", left_out
