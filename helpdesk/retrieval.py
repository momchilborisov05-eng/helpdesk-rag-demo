"""Finds the articles for a question: keyword search and vector search over sections, fused, reranked, then grouped.

Sections are what is searched; whole articles are what is returned. The articles here are short (under 200 words), and
an exception such as "express is never free" often sits one section away from the sentence that matched.
"""

from __future__ import annotations

import difflib
import hashlib
import math
import re
import sqlite3
import threading
from collections import Counter
from dataclasses import dataclass

import numpy as np

from .articles import Article
from .chunking import Chunk, chunk_markdown
from .text import (
    CONCEPT_WORDS,
    CONCEPTS,
    GREETINGS,
    QUESTION_NOISE,
    STOPWORDS,
    concepts_for,
    content_stems,
    expanded_terms,
    stem,
    words,
)

RRF_K = 60
CANDIDATES = 24
_CONNECTING = re.compile(
    r"^\W*(and|or|but|also|what about|how about|what if|then|so|is (it|that)|does (it|that)|can it)\b")


class HashingEmbedder:
    """Deterministic local vectors from word stems, the hand-written concepts, word pairs and letter groups.

    It is not a trained model: it catches synonyms only when the concept list has them, and typos through letter groups.
    """

    WEIGHTS = {"stem": 1.0, "concept": 0.85, "bigram": 0.45, "char": 0.5}

    def __init__(self, dim: int = 768):
        self.dim = dim

    def _bucket(self, feature: str) -> tuple[int, float]:
        h = int.from_bytes(hashlib.blake2b(feature.encode("utf-8"), digest_size=8).digest(), "little")
        return h % self.dim, (1.0 if (h >> 63) & 1 else -1.0)

    def _features(self, text: str) -> Counter:
        stems = content_stems(text)
        feats: Counter = Counter()
        for s, n in Counter(stems).items():
            feats["w:" + s] += self.WEIGHTS["stem"] * (1.0 + math.log(n))
        for c, n in Counter(concepts_for(stems)).items():
            feats["c:" + c] += self.WEIGHTS["concept"] * (1.0 + math.log(n))
        for a, b in zip(stems, stems[1:], strict=False):
            feats[f"b:{a}_{b}"] += self.WEIGHTS["bigram"]
        for s in set(stems):
            padded = f"#{s}#"
            grams = [padded[i:i + 4] for i in range(max(1, len(padded) - 3))]
            for g in grams:
                feats["g:" + g] += self.WEIGHTS["char"] / len(grams)
        return feats

    def embed(self, text: str) -> np.ndarray:
        v = np.zeros(self.dim, dtype=np.float64)
        for feature, weight in self._features(text).items():
            idx, sign = self._bucket(feature)
            v[idx] += sign * weight
        norm = np.linalg.norm(v)
        return (v / norm if norm else v).astype(np.float32)


@dataclass(frozen=True)
class Hit:
    article: Article
    heading: str  # the section that matched best; empty for the opening paragraph
    score: float


@dataclass(frozen=True)
class _Section:
    article: Article
    chunk: Chunk


def rrf_fuse(rankings: list[list[int]], k: int = RRF_K) -> list[int]:
    """Reciprocal rank fusion: score(d) = sum of 1 / (k + rank). Ties go to the best single rank, then the lower id."""
    scores: dict[int, float] = {}
    best: dict[int, int] = {}
    for ranking in rankings:
        for rank, doc in enumerate(ranking, start=1):
            scores[doc] = scores.get(doc, 0.0) + 1.0 / (k + rank)
            best[doc] = min(best.get(doc, rank), rank)
    return sorted(scores, key=lambda d: (-scores[d], best[d], d))


def search_text(question: str, previous: str = "") -> str:
    """A short follow-up ("and for kids?") means nothing alone, so it is searched with the question before it."""
    stems = content_stems(question, drop_question_noise=True)
    follows = len(stems) <= 2 or (len(stems) <= 5 and _CONNECTING.match(question.lower()))
    return f"{previous} {question}" if previous and follows else question


class Retriever:
    def __init__(self, articles: list[Article], embedder: HashingEmbedder | None = None):
        self._embedder = embedder or HashingEmbedder()
        self._sections = [_Section(a, c) for a in articles for c in chunk_markdown(a.body, a.title)]
        texts = [f"{s.article.title}\n{s.chunk.heading}\n{s.chunk.text}" for s in self._sections]
        self._matrix = np.stack([self._embedder.embed(t) for t in texts])
        self._terms = [expanded_terms(t) for t in texts]
        self._head_terms = [expanded_terms(f"{s.article.title} {s.chunk.heading}") for s in self._sections]
        self._article_terms: dict[str, set[str]] = {}
        for section, terms in zip(self._sections, self._terms, strict=True):
            self._article_terms.setdefault(section.article.slug, set()).update(terms)
        seen = Counter(t for terms in self._terms for t in terms)
        self._idf = {t: math.log(1 + len(texts) / n) for t, n in seen.items()}
        self._rare = math.log(1 + len(texts))
        self._spellings: dict[str, list[str]] = {}  # first letter -> words that the search knows
        in_articles = {w for t in texts for w in words(t) if w.isalpha() and len(w) > 3}
        for w in sorted((in_articles | CONCEPT_WORDS) - STOPWORDS):
            self._spellings.setdefault(w[0], []).append(w)
        self._lock = threading.Lock()
        self._db = sqlite3.connect(":memory:", check_same_thread=False)
        self._db.execute("CREATE VIRTUAL TABLE sections USING fts5(title, heading, body, tokenize='porter unicode61')")
        self._db.executemany(
            "INSERT INTO sections(rowid, title, heading, body) VALUES (?, ?, ?, ?)",
            [(i, s.article.title, s.chunk.heading, s.chunk.text) for i, s in enumerate(self._sections)])

    def _keyword_ranking(self, text: str) -> list[int]:
        terms = [w for w in dict.fromkeys(re.split(r"[^a-z0-9]+", " ".join(words(text))))
                 if w and w not in STOPWORDS and w not in QUESTION_NOISE]
        if not terms:
            return []
        query = " OR ".join(f'"{t}"' for t in terms[:40])
        with self._lock:
            rows = self._db.execute(
                "SELECT rowid FROM sections WHERE sections MATCH ?"
                " ORDER BY bm25(sections, 3.0, 2.0, 1.0), rowid LIMIT ?",
                (query, CANDIDATES)).fetchall()
        return [r[0] for r in rows]

    def _vector_ranking(self, text: str) -> list[int]:
        scores = self._matrix @ self._embedder.embed(text)
        return [int(i) for i in np.argsort(-scores, kind="stable")[:CANDIDATES] if scores[i] > 0]

    def _coverage(self, stems: list[str], terms: set[str]) -> float:
        """Share of the question's words found in ``terms``, directly or through a concept; rare words count more."""
        got = total = 0.0
        for s in stems:
            concepts = ["c:" + c for c in CONCEPTS.get(s, ())]
            weight = max([self._idf.get(t, 0.0) for t in [s, *concepts]]) or self._rare
            total += weight
            if s in terms:
                got += weight
            elif any(c in terms for c in concepts):
                got += 0.8 * weight
        return got / total if total else 0.0

    def _knows(self, s: str) -> bool:
        return s in self._idf or any("c:" + c in self._idf for c in CONCEPTS.get(s, ()))

    def correct(self, text: str) -> str:
        """Replaces words that no article uses with the closest known spelling ("insurence" becomes "insurance")."""
        def fix(match: re.Match) -> str:
            w = match[0].lower()
            if w in STOPWORDS or w in QUESTION_NOISE or w in GREETINGS or self._knows(stem(w)):
                return match[0]
            likeness = 0.8 if len(w) < 8 else 0.75
            return next(iter(difflib.get_close_matches(w, self._spellings.get(w[0], []), 1, likeness)), match[0])

        return re.sub(r"\b[A-Za-z]{4,}\b", fix, text)

    def search(self, question: str, previous: str = "", k: int = 5) -> list[Hit]:
        """The ``k`` best articles. Empty when no word of the question occurs anywhere in the help centre."""
        text = search_text(self.correct(question), self.correct(previous))
        stems = list(dict.fromkeys(content_stems(text, drop_question_noise=True)))
        if not any(self._knows(s) for s in stems):
            return []
        order = rrf_fuse([self._keyword_ranking(text), self._vector_ranking(text)])
        best: dict[str, Hit] = {}
        for rank, i in enumerate(order):
            section = self._sections[i]
            slug = section.article.slug
            score = (0.4 * (1 - rank / len(order))
                     + 0.25 * self._coverage(stems, self._terms[i])
                     + 0.20 * self._coverage(stems, self._head_terms[i])
                     + 0.15 * self._coverage(stems, self._article_terms[slug]))
            if slug not in best or score > best[slug].score:
                best[slug] = Hit(section.article, section.chunk.heading, round(score, 4))
        return sorted(best.values(), key=lambda h: (-h.score, h.article.slug))[:k]
