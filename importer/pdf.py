"""PDF files with selectable text. A PDF stores letters at positions, so paragraphs and headings are worked out here."""

from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass
from statistics import median
from typing import IO

import pdfplumber
import pypdfium2
from pdfminer.pdfdocument import PDFPasswordIncorrect
from pdfplumber.utils.exceptions import PdfminerException

from .blocks import (
    Block,
    CannotRead,
    Covered,
    Imported,
    clean,
    has_column_names,
    is_page_number,
    lost_numbers_warning,
    notes,
    quoted,
    table_blocks,
    to_markdown,
)

_BULLET = re.compile(r"^(?:[•●○▪■◦‣∙·–\uf0b7\uf0a7]|\(cid:\d+\)|[-*o](?=\s))\s*")
_STEP = re.compile(r"^(\d{1,2})[.)]\s+")
# what a browser prints around a page: the date, time and title above it, the address and page number below it
_PRINTED = re.compile(r"^\d{1,4}[./-]\d{1,2}[./-]\d{2,4}(?: г\.)?,?\s+\d{1,2}:\d{2}\b|^(?:https?|file)://\S+\s+\d+/\d+$")
_END = re.compile(r"[.!?:;…][\"”’)]?$")
_MARGIN = 0.1  # the share of the page where running headers and footers stand


@dataclass
class _Line:
    text: str
    size: float
    bold: bool
    x0: float
    x1: float
    top: float
    bottom: float
    page: int
    margin: bool  # stands where a running header or footer would
    cells: tuple[str, ...]  # the parts, when wide gaps split the line
    dot: bool  # a list bullet is drawn in front of it as a small shape, not typed


@dataclass
class _Table:
    rows: list[list[str]]
    top: float
    page: int
    columns: tuple[float, ...]  # how far each column starts from the first one


def read_pdf(source: str | IO[bytes], name: str = "") -> Imported:
    items: list[_Line | _Table] = []
    empty: list[int] = []
    pictures = 0
    crossed: list[str] = []
    try:
        with pdfplumber.open(source) as document:
            pages = len(document.pages)
            for number, page in enumerate(document.pages, 1):
                letters = page.dedupe_chars()  # some programs print a letter twice to make it bold
                found = _page_items(letters, number)
                items += found
                struck = _crossed_out(letters)
                if struck:
                    crossed.append(f"a line is drawn through {quoted(struck)} on page {number}, but the text is kept: "
                                   "delete it from the article if it is no longer true")
                pictures += len(page.images)
                if not found:
                    empty.append(number)
                page.close()
            meta_title = clean(str((document.metadata or {}).get("Title") or ""))
        raw = _second_reading(source)
    except PdfminerException as e:
        if e.args and isinstance(e.args[0], PDFPasswordIncorrect):
            raise CannotRead("the PDF is protected with a password") from e
        raise CannotRead("this is not a readable PDF file") from e
    if not items:
        raise CannotRead("there is no text in this PDF: it is a scan or a picture. Please send the original "
                         "document, or a PDF where the text can be selected")

    printed = [i for i in items if isinstance(i, _Line) and i.margin and _PRINTED.search(i.text)]
    items, repeated = _without_running_lines([i for i in items if i not in printed], pages)
    items, unsure = _joined_tables(items)
    lines = [i for i in items if isinstance(i, _Line)]
    warnings = crossed + unsure
    if empty:
        warnings.append(f"no text on page {', '.join(map(str, empty))}: a scan or a picture, not read")
    elif pictures:
        warnings.append(f"{pictures} picture{'s' * (pictures > 1)}: text inside pictures is not read")
    split = sorted({ln.page for ln in lines if ln.cells and sum(1 for o in lines if o.page == ln.page and o.cells) > 2})
    if split:
        warnings.append(f"text stands side by side on page {', '.join(map(str, split))}: read across, line by line. "
                        "If the page has two columns of text, the sentences are mixed up")

    title, out = _blocks(items)
    text = to_markdown(out)
    title = title or (meta_title if not re.search(r"\.\w{2,4}$|^untitled|^microsoft word", meta_title, re.I) else "")
    repeated = [line for line in repeated if clean(line) not in f"{title}\n{text}"]
    if repeated:
        warnings.append(f"a line repeated on the pages is left out: {quoted(repeated)}")
    warnings += notes(out)
    kept = "\n".join([title, text, *(line.text for line in printed), *repeated])
    warnings += lost_numbers_warning(raw, kept, "in the file, page numbers included,")
    return Imported(title or name or "Untitled document", text, tuple(warnings))


def _second_reading(source: str | IO[bytes]) -> str:
    """The plain text from another PDF engine. It is used only to notice numbers that got lost on the way."""
    if not isinstance(source, str):
        source.seek(0)
        source = source.read()
    document = pypdfium2.PdfDocument(source)
    try:
        return "\n".join(document[i].get_textpage().get_text_bounded() for i in range(len(document)))
    finally:
        document.close()


def _page_items(page, number: int) -> list[_Line | _Table]:
    out: list[_Line | _Table] = []
    boxes = []
    for table in page.find_tables():
        rows, columns = _grid(table)
        filled = sum(1 for row in rows for cell in row if cell.strip())
        # one row alone is the rest of a table from the page before, or just a frame around some text
        enough = len(columns) > 1 if len(rows) > 1 else len(columns) > 2 and all(len(cell) <= 40 for cell in rows[0])
        if enough and filled >= 0.6 * len(rows) * len(columns):
            boxes.append(table.bbox)
            out.append(_Table(rows, table.bbox[1], number, columns))

    def outside(obj) -> bool:
        x, y = (obj["x0"] + obj["x1"]) / 2, (obj["top"] + obj["bottom"]) / 2
        return not any(x0 <= x <= x1 and top <= y <= bottom for x0, top, x1, bottom in boxes)

    dots = [s for s in (*page.curves, *page.rects) if s.get("fill") and max(s["width"], s["height"]) < 9]
    for line in page.filter(outside).extract_text_lines(return_chars=True):
        chars = [c for c in line["chars"] if c["text"].strip()]
        if not chars:
            continue
        size = round(median(c["size"] for c in chars), 1)
        middle = (line["top"] + line["bottom"]) / 2 / page.height
        out.append(_Line(line["text"], size, all(_is_bold(c["fontname"]) for c in chars), line["x0"], line["x1"],
                         line["top"], line["bottom"], number, not _MARGIN < middle < 1 - _MARGIN,
                         _cells(page, line, size), any(_in_front(d, line, size) for d in dots)))
    return sorted(out, key=lambda i: i.top)


def _grid(table) -> tuple[list[list[str]], tuple[float, ...]]:
    """The cells of a table, and where its columns start. A merged cell counts for every place it covers."""
    boxes, texts = [row.cells for row in table.rows], table.extract()
    lefts = [min(box[0] for box in column if box) for column in zip(*boxes, strict=True)]
    filled = [(box, text or "") for places, line in zip(boxes, texts, strict=True)
              for box, text in zip(places, line, strict=True) if box]
    rows = []
    for row, line in zip(table.rows, texts, strict=True):
        cells = []
        for left, box, text in zip(lefts, row.cells, line, strict=True):
            if box is None:
                x, y = left + 1, row.bbox[1] + 1
                over = [(b, t) for b, t in filled if b[0] <= x < b[2] and b[1] <= y < b[3]]
                if over:
                    (start, *_), text = over[0]
                    text = Covered(text) if start < left - 1 else text
            cells.append(text or "")
        rows.append(cells)
    return rows, tuple(left - lefts[0] for left in lefts)


def _crossed_out(page) -> list[str]:
    """Lines of text with a rule drawn through them: often an old price."""
    rules = [(r["x0"], r["x1"], (r["top"] + r["bottom"]) / 2) for r in (*page.lines, *page.rects)
             if r["height"] < 2 < r["width"]]
    out = []
    for line in page.extract_text_lines(return_chars=True) if rules else ():
        near = [r for r in rules if line["top"] < r[2] < line["bottom"]]
        if any(x0 <= (c["x0"] + c["x1"]) / 2 <= x1 and 0.3 < (y - c["top"]) / max(c["height"], 1) < 0.75
               for x0, x1, y in near for c in line["chars"] if c["text"].strip()):
            out.append(line["text"])
    return out


def _in_front(dot: dict, line: dict, size: float) -> bool:
    return 0 < line["x0"] - dot["x1"] < 2.5 * size and dot["width"] < 0.7 * size and dot["height"] < 0.7 * size \
        and line["top"] <= (dot["top"] + dot["bottom"]) / 2 <= line["bottom"]


def _is_bold(font: str) -> bool:
    return bool(re.search(r"bold|black|heavy|semibd|demi", font, re.I))


def _cells(page, line: dict, size: float) -> tuple[str, ...]:
    """The parts of a line with gaps far wider than a space, like a name and its price."""
    words = page.crop((max(line["x0"] - 1, 0), max(line["top"] - 0.5, 0), min(line["x1"] + 1, page.width),
                       min(line["bottom"] + 0.5, page.height))).extract_words()
    parts: list[list[str]] = []
    end = None
    for word in words:
        if end is None or word["x0"] - end > 2.2 * size:
            parts.append([])
        parts[-1].append(word["text"])
        end = word["x1"]
    texts = [" ".join(part).strip(" .…_") for part in parts]
    if len(texts) > 1 and _BULLET.fullmatch(texts[0] + " "):
        texts = texts[1:]
    return tuple(texts) if len(texts) > 1 else ()


def _without_running_lines(items: list[_Line | _Table], pages: int) -> tuple[list[_Line | _Table], list[str]]:
    """Takes out page numbers and lines that repeat at the top or bottom of at least half of the pages.

    Returns the rest, and each repeated line once."""
    def key(line: _Line) -> str:
        return re.sub(r"\d+", "#", line.text)

    seen = Counter(k for k, _ in {(key(i), i.page) for i in items if isinstance(i, _Line) and i.margin})
    kept, repeated = [], {}
    for item in items:
        if not isinstance(item, _Line) or not item.margin:
            kept.append(item)
        elif is_page_number(item.text):
            continue
        elif pages > 1 and seen[key(item)] > max(1, pages / 2 - 0.5):
            repeated.setdefault(key(item), item.text)
        else:
            kept.append(item)
    return kept, list(repeated.values())


def _joined_tables(items: list[_Line | _Table]) -> tuple[list[_Line | _Table], list[str]]:
    """A table that goes on at the top of the next page is one table, so its rows keep their column names."""
    out: list[_Line | _Table] = []
    unsure = []
    for item in items:
        last = out[-1] if out else None
        if isinstance(item, _Table) and isinstance(last, _Table) and item.page == last.page + 1 \
                and len(item.columns) == len(last.columns) \
                and all(abs(a - b) < 3 for a, b in zip(item.columns, last.columns, strict=True)):
            same = 0  # column names printed again
            while same < min(len(item.rows), len(last.rows)) and item.rows[same] == last.rows[same]:
                same += 1
            if same or not has_column_names(item.rows):
                out[-1] = _Table(last.rows + item.rows[same:], last.top, item.page, last.columns)
                continue
            unsure.append(f"the table at the top of page {item.page} is read as a new table with the column names "
                          f"{quoted(item.rows[0])}")
        out.append(item)
    return out, unsure


def _blocks(items: list[_Line | _Table]) -> tuple[str, list[Block]]:
    lines = [i for i in items if isinstance(i, _Line)]
    if not lines:
        return "", [b for i in items for b in table_blocks(i.rows)]
    sizes = Counter()
    for line in lines:
        sizes[line.size] += len(line.text)
    body = sizes.most_common(1)[0][0]
    all_bold = sum(len(ln.text) for ln in lines if ln.bold) > 0.5 * sum(len(ln.text) for ln in lines)
    gaps = [b.top - a.bottom for a, b in zip(lines, lines[1:], strict=False)
            if a.page == b.page and a.size == b.size == body and b.top > a.bottom]
    gap = median(gaps) if gaps else 0.3 * body
    # the usual distance inside a paragraph: the smallest one that repeats, not the median of a page of short lines
    repeated = [g for g, n in Counter(round(g) for g in gaps).items() if n > 1]
    gap = min(gap, min(repeated)) if repeated else gap
    right = max(ln.x1 for ln in lines)
    big = sorted({ln.size for ln in lines if ln.size >= 1.15 * body}, reverse=True)

    def heading(line: _Line) -> str:
        if line.cells or line.dot or len(line.text) > 120 or _BULLET.match(line.text):
            return ""
        if line.size in big:
            level = big.index(line.size)
            return "h2" if level < 2 or len(big) < 3 else "h3"
        if line.bold and not all_bold and len(line.text) <= 80 and line.text[-1] not in ".:;,!":
            return "h3" if big[1:] else "h2"
        return ""

    title, out = "", []
    previous: _Line | None = None
    hang = 0.0  # where the text of the open list item starts
    for item in items:
        if isinstance(item, _Table):
            out += table_blocks(item.rows)
            previous = None
            continue
        kind = heading(item)
        near = previous is not None and previous.page == item.page and item.top - previous.bottom <= gap + 0.45 * body
        text = item.text
        if kind:
            same = near or (previous is not None and previous.page == item.page
                            and item.top - previous.bottom <= 0.6 * item.size)
            if previous is not None and same and heading(previous) == kind and previous.size == item.size:
                if out:
                    out[-1] = Block(kind, _join(out[-1].text, text))
                else:
                    title = _join(title, text)
            elif not title and not out and item.size == (big[0] if big else None):
                title = clean(text)
            else:
                out.append(Block(kind, text))
        elif item.cells:
            out.append(Block("li", ": ".join(item.cells) if len(item.cells) == 2 else "; ".join(item.cells)))
        elif item.dot or _BULLET.match(text) or _STEP.match(text):
            hang = item.x0 - 3 * item.dot  # a drawn bullet stands before the text, a typed one is its first letter
            out.append(Block("li", _STEP.sub(r"\1) ", _BULLET.sub("", text))))
        elif out and previous is not None and not heading(previous) and not previous.cells \
                and _continues(out[-1], previous, item, near, right, hang):
            out[-1] = Block(out[-1].kind, _join(out[-1].text, text))
        else:
            out.append(Block("p", text))
        previous = item
    return title, out


def _continues(block: Block, previous: _Line, line: _Line, near: bool, right: float, hang: float) -> bool:
    if previous.page != line.page:  # over a page break: only when the sentence is clearly unfinished
        return line.page == previous.page + 1 and not _END.search(previous.text) and line.text[:1].islower()
    if not near:
        return False
    if block.kind == "li":
        return line.x0 > hang + 2 or line.text[:1].islower()
    ended_early = previous.x1 < right - 0.25 * (right - previous.x0)
    return not (ended_early and _END.search(previous.text))


def _join(first: str, second: str) -> str:
    """A hyphen at the end of a line stays: Word, Google Docs and browsers break lines only at real hyphens."""
    if first.endswith("\u00ad"):
        return first[:-1] + second
    return first + second if re.search(r"\w-$", first) else f"{first} {second}"
