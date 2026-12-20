"""Heading-aware Markdown chunking.

A note is split at headings into sections; each section becomes one chunk, or several when it is longer than
``max_chars`` (split on blank lines, then on lines, never inside a fenced code block). Every chunk keeps:

- ``text``: the exact slice ``body[start_char:end_char]`` (so a citation can highlight the passage),
- ``heading``: the heading path ("Lisbon – what to see › Day 3 – Sintra day trip"),
- 0-based inclusive ``start_line`` / ``end_line`` for the preview highlight,
- ``content_hash``: sha256 of the text that gets embedded (title + heading path + text). Incremental re-indexing
  compares these hashes, so editing one section re-embeds only that section's chunk.
"""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass

HEADING = re.compile(r"^(#{1,6})\s+(.+?)\s*#*\s*$")
FENCE = re.compile(r"^\s*(```|~~~)")
HEADING_SEP = " › "


@dataclass(frozen=True)
class Chunk:
    ord: int
    heading: str
    text: str
    start_char: int
    end_char: int
    start_line: int
    end_line: int
    content_hash: str

    def embedding_text(self, title: str) -> str:
        return embedding_text(title, self.heading, self.text)


def embedding_text(title: str, heading: str, text: str) -> str:
    return f"{title.strip()}\n{heading.strip()}\n{text.strip()}"


def content_hash(title: str, heading: str, text: str) -> str:
    return hashlib.sha256(embedding_text(title, heading, text).encode("utf-8")).hexdigest()


@dataclass
class _Section:
    path: list[str]
    start: int  # char offset of the section start (heading line included)
    end: int


def _line_offsets(body: str) -> list[int]:
    offsets, pos = [], 0
    for line in body.splitlines(keepends=True):
        offsets.append(pos)
        pos += len(line)
    offsets.append(pos)
    return offsets


def _sections(body: str) -> list[_Section]:
    lines = body.splitlines(keepends=True)
    offsets = _line_offsets(body)
    sections: list[_Section] = []
    stack: list[tuple[int, str]] = []
    current = _Section(path=[], start=0, end=len(body))
    in_fence = False
    for i, line in enumerate(lines):
        if FENCE.match(line):
            in_fence = not in_fence
            continue
        m = None if in_fence else HEADING.match(line.rstrip("\r\n"))
        if not m:
            continue
        level, title = len(m.group(1)), m.group(2).strip()
        current.end = offsets[i]
        sections.append(current)
        while stack and stack[-1][0] >= level:
            stack.pop()
        stack.append((level, title))
        current = _Section(path=[t for _, t in stack], start=offsets[i], end=len(body))
    sections.append(current)
    return sections


def _blocks(body: str, start: int, end: int) -> list[tuple[int, int]]:
    """Paragraph-ish blocks (separated by blank lines, code fences kept whole) inside [start, end)."""
    blocks: list[tuple[int, int]] = []
    pos, block_start, in_fence = start, None, False
    for line in body[start:end].splitlines(keepends=True):
        stripped = line.strip()
        if FENCE.match(line):
            in_fence = not in_fence
        if not stripped and not in_fence:
            if block_start is not None:
                blocks.append((block_start, pos))
                block_start = None
        elif block_start is None:
            block_start = pos
        pos += len(line)
    if block_start is not None:
        blocks.append((block_start, pos))
    return blocks


def _split_long(body: str, start: int, end: int, max_chars: int) -> list[tuple[int, int]]:
    """Split one oversized block on line boundaries."""
    out, cur, pos = [], start, start
    for line in body[start:end].splitlines(keepends=True):
        if pos + len(line) - cur > max_chars and pos > cur:
            out.append((cur, pos))
            cur = pos
        pos += len(line)
    out.append((cur, end))
    return out


def _trim(body: str, start: int, end: int) -> tuple[int, int]:
    while start < end and body[start].isspace():
        start += 1
    while end > start and body[end - 1].isspace():
        end -= 1
    return start, end


def chunk_markdown(body: str, title: str = "", *, max_chars: int = 900) -> list[Chunk]:
    """Split a Markdown note into heading-aware chunks. Empty sections (a heading directly followed by a
    sub-heading) are skipped; the sub-heading's path still contains the parent heading."""
    body = body.replace("\r\n", "\n")
    spans: list[tuple[list[str], int, int]] = []
    for sec in _sections(body):
        s, e = _trim(body, sec.start, sec.end)
        if s >= e:
            continue
        text = body[s:e]
        first_line = text.split("\n", 1)[0]
        is_heading_only = HEADING.match(first_line) and "\n" not in text
        if is_heading_only:
            continue
        if e - s <= max_chars:
            spans.append((sec.path, s, e))
            continue
        cur_s, cur_e = None, None
        for bs, be in _blocks(body, s, e):
            pieces = _split_long(body, bs, be, max_chars) if be - bs > max_chars else [(bs, be)]
            for ps, pe in pieces:
                if cur_s is None:
                    cur_s, cur_e = ps, pe
                elif pe - cur_s <= max_chars:
                    cur_e = pe
                else:
                    spans.append((sec.path, cur_s, cur_e))
                    cur_s, cur_e = ps, pe
        if cur_s is not None:
            spans.append((sec.path, cur_s, cur_e))

    chunks = []
    for i, (path, s, e) in enumerate(spans):
        s, e = _trim(body, s, e)
        text = body[s:e]
        heading = HEADING_SEP.join(path)
        chunks.append(
            Chunk(
                ord=i,
                heading=heading,
                text=text,
                start_char=s,
                end_char=e,
                start_line=body.count("\n", 0, s),
                end_line=body.count("\n", 0, e),
                content_hash=content_hash(title, heading, text),
            )
        )
    return chunks
