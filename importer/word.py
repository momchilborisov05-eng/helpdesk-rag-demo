"""Word files (.docx): paragraphs, headings, lists and tables, with tracked changes read as accepted."""

from __future__ import annotations

import re
import zipfile
from typing import IO

import docx
from docx.opc.exceptions import PackageNotFoundError
from docx.oxml import parse_xml
from docx.oxml.ns import qn

from .blocks import (
    Block,
    CannotRead,
    Covered,
    Imported,
    cell_text,
    clean,
    is_page_number,
    lost_numbers_warning,
    notes,
    quoted,
    table_blocks,
    to_markdown,
)

_FALLBACK = "{http://schemas.openxmlformats.org/markup-compatibility/2006}Fallback"  # an older copy of the same shape
_SKIP = {qn("w:del"), qn("w:moveFrom"), qn("w:txbxContent"), qn("w:instrText"), _FALLBACK}
_OFF = ("0", "false", "off")


def read_docx(source: str | IO[bytes], name: str = "") -> Imported:
    try:
        document = docx.Document(source)
    except (PackageNotFoundError, zipfile.BadZipFile, KeyError, ValueError) as e:
        raise CannotRead("this is not a readable .docx file (it may be damaged or protected with a password)") from e
    styles = {style.style_id: (style.name or "") for style in document.styles}
    body = document.element.body
    title = ""
    out: list[Block] = []
    for element in _elements(body):
        if element.tag == qn("w:tbl"):
            out.extend(_table(element, styles))
            continue
        lines = [line for line in _text(element).split("\n") if clean(line)]
        if not lines:
            continue
        style = styles.get(_attribute(element, "w:pPr/w:pStyle"), "")
        level = re.match(r"heading (\d)", style, re.I)
        if style.lower().startswith("toc"):
            continue
        whole = " ".join(lines)
        if not title and not out and (style == "Title" or (level and level[1] == "1")):
            title = clean(whole)
        elif style == "Title" or level or _looks_like_heading(element, whole):
            out.append(Block("h3" if level and int(level[1]) > 2 else "h2", whole))
        elif _is_listed(element, styles):
            out.append(Block("li", whole))
        else:
            out.extend(Block("p", line) for line in lines)

    text = to_markdown(out)
    title = title or clean(document.core_properties.title or "") or name or "Untitled document"
    warnings = []
    unseen = [_run_text(run) for run in body.iter(qn("w:r")) if _left_out(run)]
    if any(map(clean, unseen)):
        warnings.append(f"struck-out or hidden text is left out: {quoted(unseen)}")
    around = [line for line in _around_the_page(document.part) if not is_page_number(line)]
    if around:
        warnings.append(f"text in the page header, footer or notes is left out: {quoted(around)}")
    boxes = " ".join(t.text or "" for box in body.iter(qn("w:txbxContent")) for t in box.iter(qn("w:t")))
    if boxes.strip():
        warnings.append(f"text in a text box is not read: “{clean(boxes)[:80]}”")
    pictures = sum(1 for _ in body.iter(qn("w:drawing"), qn("w:pict")))
    if pictures and not boxes.strip():
        warnings.append(f"{pictures} picture{'s' * (pictures > 1)}: text inside pictures is not read")
    warnings += notes(out)
    source_text = "\n".join(_text(p) for p in body.iter(qn("w:p")))
    warnings += lost_numbers_warning(source_text, f"{title}\n{text}", "in the file")
    if not text:
        raise CannotRead("there is no text in this file")
    return Imported(title, text, tuple(warnings))


def _elements(parent):
    """Paragraphs and tables in order, also those inside content controls. A table of contents is left out."""
    for child in parent:
        if child.tag in (qn("w:p"), qn("w:tbl")):
            yield child
        elif child.tag == qn("w:sdt"):
            gallery = child.find(".//" + qn("w:docPartGallery"))
            content = child.find(qn("w:sdtContent"))
            if content is not None and (gallery is None or "Table of Contents" not in gallery.get(qn("w:val"), "")):
                yield from _elements(content)
        elif child.tag in (qn("w:ins"), qn("w:customXml")):
            yield from _elements(child)


def _around_the_page(part) -> list[str]:
    """The text of the headers, footers, footnotes and endnotes, which are stored outside the page."""
    out = []
    for link in part.rels.values():
        if not link.is_external and link.reltype.rsplit("/", 1)[-1] in ("header", "footer", "footnotes", "endnotes"):
            out += [clean(_text(p)) for p in parse_xml(link.target_part.blob).iter(qn("w:p"))]
    return [line for line in out if line]


def _attribute(element, path: str) -> str:
    found = element.find("/".join(qn(part) for part in path.split("/")))
    return found.get(qn("w:val"), "") if found is not None else ""


def _left_out(run) -> bool:
    """Struck-out text is an old price more often than not, and hidden text is not for the reader."""
    if run.tag != qn("w:r"):
        return False
    marks = [run.find(qn("w:rPr") + "/" + qn(tag)) for tag in ("w:strike", "w:dstrike", "w:vanish")]
    return any(mark is not None and mark.get(qn("w:val"), "1") not in _OFF for mark in marks)


def _run_text(run) -> str:
    return "".join(t.text or "" for t in run.iter(qn("w:t")))


def _text(element) -> str:
    out = []
    for child in element:
        if child.tag in _SKIP or not isinstance(child.tag, str) or _left_out(child):
            continue
        if child.tag == qn("w:t"):
            out.append(child.text or "")
        elif child.tag == qn("w:tab"):
            out.append(" ")
        elif child.tag in (qn("w:br"), qn("w:cr")):
            out.append("\n")
        elif child.tag == qn("w:noBreakHyphen"):
            out.append("-")
        elif child.tag != qn("w:pPr"):
            out.append(_text(child))
    return "".join(out)


def _looks_like_heading(element, text: str) -> bool:
    """A short line, all of it bold, without a full stop: how people make headings without using a style."""
    runs = [r for r in element.iter(qn("w:r")) if _text(r).strip() and not _left_out(r)]
    bold = [r.find(qn("w:rPr") + "/" + qn("w:b")) for r in runs]
    return bool(runs) and len(text) <= 80 and text.strip()[-1] not in ".:;,!" and all(
        b is not None and b.get(qn("w:val"), "1") not in _OFF for b in bold)


def _is_listed(element, styles: dict[str, str]) -> bool:
    style = styles.get(_attribute(element, "w:pPr/w:pStyle"), "")
    return element.find(qn("w:pPr") + "/" + qn("w:numPr")) is not None or style.startswith("List")


def _table(element, styles: dict[str, str]) -> list[Block]:
    rows: list[list[str]] = []
    header = 0
    for row in element.iter(qn("w:tr")):
        if next(row.iterancestors(qn("w:tbl"))) is not element:
            continue
        marked = row.find(qn("w:trPr") + "/" + qn("w:tblHeader"))
        if marked is not None and marked.get(qn("w:val"), "1") not in _OFF and header == len(rows):
            header += 1
        skipped = _attribute(row, "w:trPr/w:gridBefore")
        cells = [""] * (int(skipped) if skipped.isdigit() else 0)
        for cell in row.iter(qn("w:tc")):
            if next(cell.iterancestors(qn("w:tr"))) is not row:
                continue
            text = cell_text(Block("li" if _is_listed(p, styles) else "p", _text(p)) for p in cell.iter(qn("w:p")))
            merged = cell.find(qn("w:tcPr") + "/" + qn("w:vMerge"))
            if merged is not None and merged.get(qn("w:val")) != "restart" and rows and len(cells) < len(rows[-1]):
                text = str(rows[-1][len(cells)])  # a cell merged with the one above
            span = _attribute(cell, "w:tcPr/w:gridSpan")
            cells += [text] + [Covered(text)] * (int(span) - 1 if span.isdigit() else 0)
        rows.append(cells)
    return table_blocks(rows, header or None)
