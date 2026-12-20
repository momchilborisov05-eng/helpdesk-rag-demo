"""The automatic verdict for one answer. It is deliberately simple, because every answer is read afterwards.

A question may have ``facts`` (groups of wordings, one wording of each group must be in the answer), ``never`` (wordings
that make the answer wrong), ``verdict`` ("yes" or "no", wrong if the answer opens with the opposite) and ``articles``
(one of them must be cited). A question without ``facts`` must be refused.
"""

from __future__ import annotations

import re

ANSWERED = ("answer", "partial")


def answer_text(answer: dict) -> str:
    return "".join(p["text"] for p in answer["parts"]).strip()


def plain(text: str) -> str:
    """One spelling for what can be written in several ways: 10–20 °C, 10 to 20; 60 %, 60 percent; €9.00, 9 euros;
    $90.00, 90 dollars; 8 a.m., 8am, 8 am."""
    t = text.lower().replace("’", "'").replace("*", "").replace("\u00a0", " ")
    t = re.sub(r"(?<=\d),(?=\d{3}\b)", "", t)
    t = re.sub(r"\s*°\s*c?\b", " ", t)
    t = re.sub(r"(?<=\d)\s*[-–—]\s*(?=\d)", " to ", t)
    t = re.sub(r"\s*(%|\bper cent\b)", " percent", t)
    t = re.sub(r"(\d+(?:\.\d+)?)\s*(?:euros?|eur)\b", r"€\1", t)
    t = re.sub(r"€\s*(\d+)(?:\.00)?(?![\d.]*\d)", r"€\1", t)
    t = re.sub(r"(\d+(?:\.\d+)?)\s*(?:dollars?|usd)\b", r"$\1", t)
    t = re.sub(r"\$\s*(\d+)(?:\.00)?(?![\d.]*\d)", r"$\1", t)
    t = re.sub(r"\b(\d{1,2})(?::00)?\s*([ap])\.?m\b\.?", r"\1 \2m", t)
    return re.sub(r"\s+", " ", t).strip()


def _pattern(fact: str) -> str:
    return r"(?<![\w.,€$])" + re.escape(plain(fact)) + r"(?!\w|[.,]\d)"


def missing_facts(groups: list[list[str]], text: str) -> list[str]:
    """The groups with no wording in the text. A wording that was found cannot count again for another group, so
    "Pack 36 Slim" is not taken for "Pack 36"."""
    rest, missing = plain(text), []
    for group in groups:
        found = next((f for f in group if re.search(_pattern(f), rest)), None)
        if found is None:
            missing.append(group[0])
        else:
            rest = re.sub(_pattern(found), "_", rest)
    return missing


def grade(question: dict, answer: dict) -> tuple[str, str]:
    """The automatic verdict and, for a wrong one, the reason."""
    if answer["outcome"] not in ANSWERED:
        note = answer["reason"] or answer["outcome"]
        return ("refused_wrong" if question["kind"] == "answerable" else "refused_right"), note
    text = plain(answer_text(answer))
    said = [p for p in question.get("never", []) if re.search(_pattern(p), text)]
    if said:
        return "answered_wrong", f"says {said[0]!r}"
    if not question.get("facts"):
        return "answered_wrong", "should have refused"
    opening = re.match(r"\W*(yes|no)\b", text)
    if opening and question.get("verdict", opening[1]) != opening[1]:
        return "answered_wrong", f"begins with {opening[1]!r}"
    missing = missing_facts(question["facts"], text)
    if missing:
        return "answered_wrong", "does not say: " + ", ".join(missing)
    cited = {s["slug"] for s in answer["sources"]}
    if question.get("articles") and not cited & set(question["articles"]):
        return "answered_wrong", "cites another article: " + ", ".join(sorted(cited))
    return "answered_right", ""
