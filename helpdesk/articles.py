"""Help articles: Markdown files with a title and a category, and an HTML view that remembers source positions.

Every rendered sentence carries ``data-s`` / ``data-e``: its character range in the Markdown body. A citation is a
range in the same body, so the page can mark exactly the sentences an answer rests on.
"""

from __future__ import annotations

import html
import re
from dataclasses import dataclass
from pathlib import Path

CONTENT_DIR = Path(__file__).resolve().parent.parent / "content" / "articles"
CATEGORY_ORDER = ("Booking and visits", "Prices and payment", "Treatments", "At the studio")

_FRONT_MATTER = re.compile(r"\A---\n(.*?)\n---\n", re.S)
_SENTENCE_END = re.compile(r"(?<=[.!?])\s+(?=[A-Z0-9*€$])")
_BOLD = re.compile(r"\*\*(.+?)\*\*")


@dataclass(frozen=True)
class Article:
    slug: str
    title: str
    category: str
    body: str
    answered: str = ""  # the date the owner wrote it, for an answer that is not one of the pages


def load_articles(directory: Path = CONTENT_DIR, *, any_category: bool = False) -> list[Article]:
    """All articles, in category order and then by title, so ids are the same on every start. The demo knows its
    categories; the pages of a company may have any, and then the order is alphabetical."""
    out = []
    for path in sorted(directory.glob("*.md")):
        raw = path.read_text(encoding="utf-8").replace("\r\n", "\n")
        match = _FRONT_MATTER.match(raw)
        if not match:
            raise ValueError(f"{path.name}: front matter is missing")
        meta = dict(line.split(": ", 1) for line in match.group(1).splitlines())
        if not any_category and meta["category"] not in CATEGORY_ORDER:
            raise ValueError(f"{path.name}: unknown category {meta['category']!r}")
        out.append(Article(path.stem, meta["title"].strip(), meta["category"], raw[match.end():].strip()))
    order = sorted({a.category for a in out}) if any_category else CATEGORY_ORDER
    return sorted(out, key=lambda a: (order.index(a.category), a.title))


def split_sentences(text: str, start: int, end: int) -> list[tuple[int, int]]:
    """Character ranges of the sentences in ``text[start:end]``, without the space between them."""
    out, pos = [], start
    for gap in _SENTENCE_END.finditer(text, start, end):
        out.append((pos, gap.start()))
        pos = gap.end()
    if pos < end:
        out.append((pos, end))
    return out


def _inline(text: str) -> str:
    return _BOLD.sub(r"<strong>\1</strong>", html.escape(text, quote=False))


def _spans(body: str, start: int, end: int) -> str:
    return " ".join(
        f'<span data-s="{s}" data-e="{e}">{_inline(body[s:e])}</span>' for s, e in split_sentences(body, start, end))


def render_html(body: str) -> str:
    """The small Markdown subset the articles use: ``##``, ``###``, ``-`` lists, paragraphs and bold text."""
    out: list[str] = []
    in_list = False
    pos = 0
    for line in body.splitlines(keepends=True):
        start, text = pos, line.rstrip("\n")
        pos += len(line)
        is_item = text.startswith("- ")
        if in_list and not is_item:
            out.append("</ul>")
            in_list = False
        if not text.strip():
            continue
        end = start + len(text)
        if text.startswith("## "):
            out.append(f"<h3>{_spans(body, start + 3, end)}</h3>")
        elif text.startswith("### "):
            out.append(f"<h4>{_spans(body, start + 4, end)}</h4>")
        elif is_item:
            if not in_list:
                out.append("<ul>")
                in_list = True
            out.append(f"<li>{_spans(body, start + 2, end)}</li>")
        else:
            out.append(f"<p>{_spans(body, start, end)}</p>")
    if in_list:
        out.append("</ul>")
    return "\n".join(out)
