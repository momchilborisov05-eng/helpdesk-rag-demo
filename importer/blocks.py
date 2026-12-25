"""What every reader produces: a title, a flat list of blocks, and warnings about anything it could not carry over."""

from __future__ import annotations

import re
from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass
from typing import Literal, NamedTuple

WORDS_PER_PAGE = 500  # how the offer counts a page

_SPACE = re.compile(r"\s+")
_INVISIBLE = re.compile("[\u00ad\u200b\u200c\u200d\u2060\ufeff]")
_MARKDOWN_START = re.compile(r"^(?:#{1,6}\s+|```+|~~~+)")
_NUMBER = re.compile(r"\d+(?:[.,:]\d+)*")
_DIGIT = re.compile(r"\d")
# what stands under a column name and not in one: an amount, a time, or a word like "closed"
_VALUE = re.compile(
    r"[~≈<>+-]?\s*(?:[€$£]|лв\.?|eur|usd|bgn)?\s*\d"
    r"|.*\d\s*(?:[€$£%]|(?:лв|eur|usd|bgn|min(?:ute)?s?|h|hours?|am|pm|a\.m|p\.m|мин|ч|час(?:а|ове)?)\b)"
    r"|(?:closed|free|included|by appointment|on request|yes|no|none|n/?a|[-–—]"
    r"|затворено|почив(?:ен|ни) (?:ден|дни)|безплатно|включено|по договаряне|по заявка|да|не|няма)$", re.I)
_PAGE_NUMBER = re.compile(
    r"(?:(?:page|страница|стр\.?)\s*)?[-–]?\s*\d+\s*[-–]?(?:\s*(?:of|от|/)\s*\d+)?$", re.I)


class CannotRead(Exception):
    """The file cannot be used. The message is written for the person who sent it."""


class Block(NamedTuple):
    kind: Literal["h2", "h3", "li", "p", "note"]  # a note is for the person importing, not for the article
    text: str


class Covered(str):
    """The text of a merged cell, in the second and further columns it covers."""


@dataclass(frozen=True)
class Imported:
    title: str
    body: str
    warnings: tuple[str, ...] = ()

    @property
    def words(self) -> int:
        return len(self.body.split())

    @property
    def pages(self) -> int:
        return max(1, -(-self.words // WORDS_PER_PAGE))


def clean(text: str) -> str:
    """One line of plain text that Markdown cannot misread."""
    text = _SPACE.sub(" ", _INVISIBLE.sub("", text).replace("**", " ")).strip()
    return _MARKDOWN_START.sub("", text).strip()


def is_value(text: str) -> bool:
    return bool(_VALUE.match(text.strip()))


def is_page_number(text: str) -> bool:
    return bool(_PAGE_NUMBER.match(text.strip()))


def quoted(texts: list[str], most: int = 5) -> str:
    """The texts in quotation marks, shortened, each one once."""
    texts = list(dict.fromkeys(t for t in map(clean, texts) if t))
    shown = ", ".join(f"“{t[:80]}{'…' * (len(t) > 80)}”" for t in texts[:most])
    return shown + (f" and {len(texts) - most} more" if len(texts) > most else "")


def notes(blocks: list[Block]) -> list[str]:
    return [block.text for block in blocks if block.kind == "note"]


def has_column_names(rows: list[list[str]]) -> bool:
    """Whether the first row looks like names for the columns below it. When unsure the answer is no."""
    first, rest = rows[0], rows[1:]
    names = [clean(cell) for cell in first[1:]]
    if not rest or not names or not all(names) or len(set(names)) < len(names) or any(map(is_value, first)):
        return False
    if len(first) == 2 and (len(rest) < 2 or any(map(_DIGIT.search, first))):
        return False
    return any(_DIGIT.search(cell) for row in rest for cell in row)


def table_blocks(rows: list[list[str]], header: int | None = None) -> list[Block]:
    """One list item per row. Each item repeats the column names, so a quoted row makes sense on its own.

    header is the number of rows with column names, None when the file does not say."""
    width = max(map(len, rows), default=0)
    lines, names_in = [], []  # each line: its cells, and how many columns its first cell covers
    for index, row in enumerate(rows):
        cells = [Covered(clean(c)) if isinstance(c, Covered) else clean(c) for c in row] + [""] * (width - len(row))
        if not any(cells):
            continue
        label = 1
        while label < width and isinstance(cells[label], Covered):
            label += 1
        in_header = index < (header or 0)
        if not any(cells[label:]) and width > 1 and (label > 1 or in_header):
            label = 0  # one text over the whole table, like the name of a group
        elif in_header:
            names_in.append(cells)
            continue
        lines.append((cells, label))
    body = [cells for cells, label in lines if label]
    if header is None and body and has_column_names(body):
        names_in = [body[0]]
        lines.remove(next(line for line in lines if line[0] is body[0]))
        body = body[1:]
    if width == 1 or not body:  # nothing for the names to name
        lines, names_in = [(cells, 1) for cells in names_in] + lines, []
    names = [" ".join(dict.fromkeys(filter(None, column))) for column in zip(*names_in, strict=True)]

    out: list[Block] = []
    nameless, gaps = [], []
    for cells, label in lines:
        if not label:
            out.append(Block("li", cells[0]))
        elif names:
            told = [f"{names[i]} {cells[i]}".strip() for i in range(label, width) if cells[i]
                    and not (isinstance(cells[i], Covered) and names[i] == names[i - 1])]
            out.append(Block("li", ": ".join(part for part in (cells[0], "; ".join(told)) if part)))
            if not cells[0]:
                nameless.append(out[-1].text)
        else:
            own = [cell for cell in cells if not isinstance(cell, Covered)]
            filled = [cell for cell in own if cell]
            out.append(Block("li", (": " if len(filled) == 2 else "; ").join(filled)))
            if width > 2 and "" in own[:own.index(filled[-1])]:
                gaps.append(out[-1].text)
    if names and len(names[0].split()) > 2:
        out.append(Block("note", f"the corner of a table is left out: {quoted([names[0]])}"))
    if nameless:
        out.append(Block("note", f"a table row has no name in its first cell: {quoted(nameless)}"))
    if gaps:
        out.append(Block("note", "a table without column names has an empty cell, so it is not clear which column "
                                 f"the values are from: {quoted(gaps)}"))
    return out


def cell_text(blocks: Iterable[Block]) -> str:
    """One line for a table cell. Items of a list get a comma between them, or they would read as one item."""
    text = ""
    last = ""
    for block in blocks:
        words = clean(block.text)
        if words:
            listed = last == block.kind == "li" and text[-1] not in ".,;:!?"
            text += (", " if listed else " " if text else "") + words
            last = block.kind
    return text


def to_markdown(blocks: list[Block]) -> str:
    out, previous = [], None
    third = "### " if any(b.kind == "h2" for b in blocks) else "## "  # a page may skip a heading level
    prefix = {"h2": "## ", "h3": third, "li": "- ", "p": ""}
    for block in blocks:
        text = clean(block.text)
        if not text or block.kind == "note":
            continue
        if previous:
            out.append("\n" if previous == block.kind == "li" else "\n\n")
        out.append(prefix[block.kind] + text)
        previous = block.kind
    return "".join(out)


def missing_numbers(source: str, result: str) -> list[str]:
    """Numbers that appear more often in the source than in the result: prices and times are what must not get lost."""
    lost = Counter(_NUMBER.findall(source)) - Counter(_NUMBER.findall(result))
    return list(dict.fromkeys(n for n in _NUMBER.findall(source) if n in lost))


def lost_numbers_warning(source: str, imported_text: str, where: str) -> list[str]:
    lost = missing_numbers(source, imported_text)
    if not lost:
        return []
    shown = ", ".join(lost[:15]) + (f" and {len(lost) - 15} more" if len(lost) > 15 else "")
    return [f"numbers {where} that are not in the result: {shown}"]
