"""Small, dependency-free text utilities shared by the local embedder and the reranker.

Everything here is deterministic: the same text always produces the same tokens on every machine and every
Python process (no use of the salted built-in ``hash``).
"""

from __future__ import annotations

import re
import unicodedata
from functools import lru_cache

STOPWORDS = frozenset(
    """
    a about above after again against all am an and any are aren as at be because been before being below between
    both but by can cannot could did didn do does doesn doing don down during each few for from further had hadn has
    hasn have haven having he her here hers herself him himself his how i if in into is isn it its itself just let
    me more most my myself no nor not now of off on once only or other ought our ours ourselves out over own same
    she should shouldn so some such than that the their theirs them themselves then there these they this those
    through to too under until up very was wasn we were weren what when where which while who whom why will with
    won would wouldn you your yours yourself yourselves also get got one two us via vs etc s t ll re ve d m per
    tell told say said much many lot lots thing things way ways use used using want wanted need needs like
    """.split()
)

# Polite filler that says nothing about the topic of a support question.
QUESTION_NOISE = frozenset({"please", "hi", "hello", "hey", "thanks", "thank", "know", "find", "show", "give", "help",
                            "question", "anything", "something", "possible", "wondering", "maybe", "ollander"})

GREETINGS = frozenset({"hi", "hello", "hey", "thanks", "thank", "cheers", "ok", "okay", "great", "perfect", "bye",
                       "goodbye", "morning", "evening"})

_TOKEN = re.compile(r"[a-z0-9]+(?:['’][a-z]+)?")
_SUFFIXES = (
    ("ational", "ate"), ("isation", "ize"), ("ization", "ize"), ("ations", "ate"), ("ation", "ate"),
    ("iveness", "ive"), ("fulness", "ful"), ("ments", ""), ("ment", ""),
    ("ages", ""), ("age", ""), ("ness", ""), ("ings", ""), ("ing", ""),
    ("ies", "y"), ("ied", "y"), ("ers", ""), ("er", ""), ("es", ""), ("ed", ""), ("ly", ""), ("s", ""),
)


def fold(text: str) -> str:
    """Lowercase and strip accents (é -> e, ã -> a) so 'Belém' and 'Belem' match."""
    text = unicodedata.normalize("NFKD", text.lower())
    return "".join(c for c in text if not unicodedata.combining(c))


@lru_cache(maxsize=50_000)
def stem(word: str) -> str:
    """A deliberately tiny suffix stripper (Porter-lite). Good enough to merge plural/verb forms."""
    if len(word) <= 3 or word.isdigit():
        return word
    word = word.replace("’", "'").split("'")[0]
    for suffix, repl in _SUFFIXES:
        if word.endswith(suffix) and len(word) - len(suffix) >= 3:
            word = word[: -len(suffix)] + repl
            break
    if len(word) >= 4 and word[-1] == word[-2] and word[-1] not in "lsz":
        word = word[:-1]  # running -> runn -> run
    return word


_UNIT = re.compile(r"(?<=\d)(?=(?:am|pm|h|hrs?|hours?|mins?|minutes?|days?|weeks?|months?|yrs?|years?)\b)")


# "No-show", "didn't show up" and "don't turn up" all mean a missed visit; as one word they can join a concept.
_NO_SHOW = re.compile(r"\bno[\s-]?shows?\b|\b(?:turn|show)(?:s|ed|ing)?\s+up\b")


def words(text: str) -> list[str]:
    """Lowercase tokens; a unit written without a space ("6pm", "48h") is split off so it matches "6 pm"."""
    return _TOKEN.findall(_NO_SHOW.sub("noshow", _UNIT.sub(" ", fold(text))))


def is_greeting(text: str) -> bool:
    """"Hi there!" or "ok thanks": at least one greeting word and nothing else that carries meaning."""
    found = words(text)
    return any(w in GREETINGS for w in found) and all(w in GREETINGS or w in STOPWORDS or w == "good" for w in found)


def is_other_script(text: str) -> bool:
    """Letters, but none from a to z: a question in Bulgarian, Greek or Chinese, say."""
    folded = fold(text)
    return any(c.isalpha() for c in folded) and not re.search("[a-z]", folded)


def content_stems(text: str, *, drop_question_noise: bool = False) -> list[str]:
    """Stemmed tokens without stopwords, in order (duplicates kept)."""
    out = []
    for w in words(text):
        w = w.replace("’", "'").split("'")[0]
        if w in STOPWORDS or (len(w) < 2 and not w.isdigit()):
            continue
        if drop_question_noise and w in QUESTION_NOISE:
            continue
        out.append(stem(w))
    return out


# ---------------------------------------------------------------------------------------------------------------
# Concept lexicon: a hand-written, domain-general synonym table that lets the local embedder match paraphrases
# ("plane tickets" ~ "flights", "how much did it cost" ~ "budget"). It is the stand-in for what a trained
# embedding model learns from data; see README "Embeddings: trade-offs". Words are stemmed at import time.
# ---------------------------------------------------------------------------------------------------------------


# Words that patients and the patient pages use for the same thing. Written by hand from the vocabulary of the 24
# pages and checked against the 12 development questions in tests/dev_questions.json, before the 45 test questions
# existed. The table stands in for what a trained embedding model would know.
_CONCEPT_SOURCE: dict[str, str] = {
    "cost": "cost costs price prices priced fee fees charge charges charged expensive cheap cheaper free",
    "pay": "pay paid paying payment payments card cards cash debit credit hsa fsa apple google checks cheque",
    "plan": "plan plans installment installments instalment instalments monthly split spread finance financing "
            "interest",
    "insurance": "insurance insurer insurers insured coverage covered network medicaid medicare claim claims "
                 "reimburse reimbursed reimbursement policy",
    "cancel": "cancel cancels cancelled canceled cancellation cancellations reschedule rescheduling move moving "
              "postpone",
    "miss": "miss missed misses forgot forget skip skipped noshow",
    "late": "late lateness running delay delayed behind wait waiting",
    "book": "book booking booked appointment appointments schedule scheduled reserve slot slots availability",
    "hours": "open opening hours closed weekend weekends saturday sunday holiday holidays",
    "emergency": "emergency emergencies urgent pain painful hurts hurt toothache ache aching broke broken cracked "
                 "chipped swelling swollen bleeding knocked abscess",
    "cleaning": "cleaning cleanings clean hygienist hygiene tartar plaque polish scale scaling",
    "checkup": "check checkup checkups exam exams examination",
    "xray": "ray rays xray xrays radiograph radiographs",
    "child": "child children kid kids son daughter baby toddler teen teens teenager teenagers minor pediatric",
    "nervous": "nervous anxious anxiety scared afraid fear terrified frightened phobia worried panic sedation sedate "
               "relax gas",
    "whitening": "whitening whiten whitened bleach bleaching brighter yellow stain stains stained",
    "filling": "filling fillings cavity cavities hole decay amalgam composite",
    "crown": "crown crowns cap caps bridge bridges",
    "estimate": "estimate estimates quote quotes quotation",
    "refer": "refer referral referred referring specialist specialists orthodontist surgeon",
    "braces": "braces brace aligners invisalign straighten straightening orthodontic crooked",
    "removal": "removal remove removed extraction extract extractions pull pulled",
    "access": "wheelchair wheelchairs accessible accessibility disabled disability stairs steps step elevator lift "
              "ramp walker mobility",
    "parking": "park parking car cars drive driving lot",
    "language": "language languages spanish english interpreter translator translate deaf",
    "records": "records record file files copy copies transfer history privacy private confidential data",
    "receipt": "receipt receipts invoice invoices statement statements itemized bill bills tax taxes",
    "refund": "refund refunds refunded overpaid overpayment overpayments deposit deposits",
    "reminder": "reminder reminders remind text texts sms message messages notification notifications confirm "
                "confirmation",
    "bring": "bring bringing documents id license passport medicines medication medications",
}


def _build_concepts() -> dict[str, tuple[str, ...]]:
    table: dict[str, set[str]] = {}
    for concept, vocab in _CONCEPT_SOURCE.items():
        for w in vocab.split():
            for part in content_stems(w):
                table.setdefault(part, set()).add(concept)
    return {k: tuple(sorted(v)) for k, v in table.items()}


CONCEPTS: dict[str, tuple[str, ...]] = _build_concepts()
CONCEPT_WORDS = frozenset(w for vocab in _CONCEPT_SOURCE.values() for w in vocab.split() if len(w) > 3)


def concepts_for(stems: list[str]) -> list[str]:
    out: list[str] = []
    for s in stems:
        out.extend(CONCEPTS.get(s, ()))
    return out


def expanded_terms(text: str, *, drop_question_noise: bool = False) -> set[str]:
    """Stems plus concept ids: the vocabulary used for overlap/coverage checks."""
    stems = content_stems(text, drop_question_noise=drop_question_noise)
    return set(stems) | {"c:" + c for c in concepts_for(stems)}
