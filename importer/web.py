"""Web pages: the main text as blocks. Menus, footers, forms and scripts are left out."""

from __future__ import annotations

import http.client
import re
import urllib.request
from urllib.parse import quote, urlsplit, urlunsplit

from bs4 import BeautifulSoup, Comment, NavigableString, Tag

from .blocks import (
    Block,
    CannotRead,
    Covered,
    Imported,
    cell_text,
    clean,
    is_value,
    lost_numbers_warning,
    notes,
    quoted,
    table_blocks,
    to_markdown,
)

MAX_BYTES = 10_000_000
NEVER = ["script", "style", "noscript", "template", "svg", "iframe", "select", "textarea", "input", "head"]
CHROME = ["nav", "header", "footer", "aside", "form", "dialog"]
BLOCKS = {"address", "article", "blockquote", "body", "dd", "details", "div", "dl", "dt", "fieldset", "figcaption",
          "figure", "h1", "h2", "h3", "h4", "h5", "h6", "hr", "li", "main", "ol", "p", "pre", "section", "summary",
          "table", "ul", "header"}
HEADINGS = {"h1": "h2", "h2": "h2", "h3": "h3", "h4": "h3", "h5": "h3", "h6": "h3", "dt": "h3", "summary": "h3"}
_TITLE_TAIL = re.compile(r"\s+[|–—-]\s+[^|–—]+$")


def fetch(url: str) -> tuple[bytes, str]:
    """The page and its content type."""
    try:
        request = urllib.request.Request(_address(url),
                                         headers={"User-Agent": "Mozilla/5.0 (compatible; page-importer)"})
        with urllib.request.urlopen(request, timeout=20) as response:  # noqa: S310 (http and https only, see import_source)
            raw = response.read(MAX_BYTES + 1)
            kind = response.headers.get("Content-Type", "")
    except (OSError, http.client.HTTPException, ValueError) as e:
        raise CannotRead(f"the page did not open ({e or type(e).__name__})") from e
    if len(raw) > MAX_BYTES:
        raise CannotRead("the page is over 10 MB")
    return raw, kind


def _address(url: str) -> str:
    """The address as a browser would send it: spaces and letters outside the Latin alphabet are encoded."""
    parts = urlsplit(url)
    if not parts.hostname:
        raise ValueError("there is no site name in the address")
    host = f"[{parts.hostname}]" if ":" in parts.hostname else parts.hostname.encode("idna").decode()
    path, query = (quote(re.sub(r"%(?![0-9a-fA-F]{2})", "%25", part), safe="/?%:@!$&'()*+,;=~")
                   for part in (parts.path, parts.query))
    return urlunsplit((parts.scheme, host + (f":{parts.port}" if parts.port else ""), path, query, ""))


def read_html(source: bytes | str, encoding: str | None = None) -> Imported:
    soup = BeautifulSoup(source, "lxml", from_encoding=encoding if isinstance(source, bytes) else None)
    page_title = clean(soup.title.get_text()) if soup.title else ""
    for tag in soup(NEVER):
        tag.decompose()
    for comment in soup.find_all(string=lambda s: isinstance(s, Comment)):
        comment.extract()
    body = soup.body or soup
    struck = []
    for tag in body.find_all(_is_struck):
        if not tag.decomposed:
            struck.append(tag.get_text(" "))
            tag.decompose()
    everything = body.get_text(" ")

    main = body.find("main") or body.find(attrs={"role": "main"})
    for tag in body.find_all(CHROME):
        if not (tag.decomposed or tag.name == "header" and tag.find_parent(["article", "section"])
                or main in tag.descendants or tag.name == "form" and _wraps_the_page(tag, everything)):
            tag.decompose()
    h1 = body.find("h1")
    title = clean(h1.get_text(" ")) if h1 else ""
    if h1:
        h1.decompose()
    articles = body.find_all("article")
    if main is None and len(articles) == 1 and _words(articles[0]) >= _words(body) / 2:
        main = articles[0]
    warnings = []
    if struck and quoted(struck):
        warnings.append(f"struck-out text is left out: {quoted(struck)}")
    if main is None:
        main = body
    else:
        outside = clean(" ".join(s for s in body.find_all(string=True) if main not in s.parents))
        if len(outside.split()) > 4:  # shorter ones are links like "Skip to content"
            warnings.append(f"text outside the main part of the page is left out: {quoted([outside])}")

    hidden = [t for t in main.find_all(_is_hidden) if len(t.get_text(" ").split()) >= 2]
    if hidden:
        warnings.append(f"{len(hidden)} hidden part{'s' * (len(hidden) > 1)} of the page kept, usually answers that "
                        "open with a click: check that they are meant for customers")
    pictures = len(main.find_all(["img", "picture"]))
    out: list[Block] = []
    _walk(main, out)
    text = to_markdown(out)
    title = title or _TITLE_TAIL.sub("", page_title) or "Untitled page"
    if len(text.split()) < 30 and pictures:
        warnings.append(f"little text and {pictures} picture{'s' * (pictures > 1)}: text inside pictures is not read")
    if not text:
        warnings.append("almost no text: the page is probably built in the browser. Open it, save it as a PDF, "
                        "and import the PDF")
    warnings += notes(out)
    warnings += lost_numbers_warning(everything, f"{title}\n{text}", "outside the main text (menu, footer, forms)")
    return Imported(title, text, tuple(warnings))


def _words(tag: Tag) -> int:
    return len(tag.get_text(" ").split())


def _wraps_the_page(form: Tag, everything: str) -> bool:
    """Some systems put the whole page inside one form. Any other form is a form."""
    return form.find(["h1", "main", "nav", "header", "footer", "article"]) is not None \
        or _words(form) >= 0.9 * len(everything.split())


def _is_struck(tag: Tag) -> bool:
    return tag.name in ("del", "s", "strike") or "line-through" in str(tag.get("style", "")).lower()


def _is_hidden(tag: Tag) -> bool:
    style = str(tag.get("style", "")).replace(" ", "").lower()
    return tag.has_attr("hidden") or "display:none" in style or (
        tag.name in BLOCKS and tag.get("aria-hidden") == "true")


def _has_blocks(tag: Tag) -> bool:
    return tag.find(list(BLOCKS)) is not None


def _walk(node: Tag, out: list[Block], kind: str = "p", prefix: str = "") -> None:
    """Block tags start a new block; the text between them collects into one."""
    line: list[str] = []

    def flush() -> None:
        nonlocal prefix
        text = clean("".join(line))
        line.clear()
        if text:
            out.append(Block(kind, prefix + text))
            prefix = ""

    def visit(parent: Tag) -> None:
        for child in parent.children:
            if isinstance(child, NavigableString):
                line.append(str(child))
            elif not isinstance(child, Tag):
                continue
            elif child.name == "br":
                flush()
            elif child.name == "table":
                flush()
                _table(child, out)
            elif child.name in ("ul", "ol"):
                flush()
                _list(child, out)
            elif child.name in HEADINGS:
                flush()
                out.append(Block(HEADINGS[child.name], child.get_text(" ")))
            elif child.name in BLOCKS:
                flush()
                _walk(child, out, kind if kind == "li" else "p")
            else:
                visit(child)

    visit(node)
    flush()


def _list(tag: Tag, out: list[Block]) -> None:
    number = int(tag["start"]) if str(tag.get("start", "")).isdigit() else 1

    def visit(parent: Tag) -> None:
        nonlocal number
        for child in parent.children:
            if isinstance(child, NavigableString):
                if clean(str(child)):
                    out.append(Block("li", str(child)))
            elif child.name == "li":
                _walk(child, out, "li", f"{number}) " if tag.name == "ol" else "")
                number += 1
            elif child.name in ("ul", "ol"):
                _list(child, out)
            elif child.find("li"):  # a wrapper around some of the items
                visit(child)
            else:
                _walk(child, out, "li")

    visit(tag)


def _table(tag: Tag, out: list[Block]) -> None:
    caption = tag.find("caption", recursive=False)
    if caption:
        _walk(caption, out)
    rows = [row for row in tag.find_all("tr") if row.find_parent("table") is tag]
    cells = [row.find_all(["th", "td"], recursive=False) for row in rows]
    names = any(cell.name == "th" for row in cells for cell in row) or tag.find("thead", recursive=False)
    values = any(len(text) <= 40 and is_value(text) for row in cells for text in (clean(c.get_text(" ")) for c in row))
    if tag.find("table") or not (names or values) and any(
            cell.find(["h1", "h2", "h3", "ul", "ol"]) for row in cells for cell in row):
        for row in cells:  # a table used for layout, not for data
            for cell in row:
                _walk(cell, out)
        return
    header = 0
    while header < len(rows) and (rows[header].parent.name == "thead"
                                  or cells[header] and all(c.name == "th" for c in cells[header])):
        header += 1
    named_rows = bool(cells) and len(cells[0]) > 1 and cells[0][0].name == "th"  # Monday, Tuesday: no column names
    out.extend(table_blocks(_grid(rows, cells), header if header or named_rows else None))


def _grid(rows: list[Tag], cells: list[list[Tag]]) -> list[list[str]]:
    """The texts by row and column. A cell over several rows or columns is repeated in each place it covers."""
    places: dict[tuple[int, int], str] = {}
    width = 0
    for r, row in enumerate(rows):
        group_end = r + 1  # a cell does not reach out of its thead or tbody
        while group_end < len(rows) and rows[group_end].parent is row.parent:
            group_end += 1
        column = 0
        for cell in cells[r]:
            while (r, column) in places:
                column += 1
            inside: list[Block] = []
            _walk(cell, inside)
            text = cell_text(inside)
            across = min(_span(cell, "colspan") or 1, 100)
            end = min(r + (_span(cell, "rowspan") or len(rows)), group_end)
            for y in range(r, end):
                for x in range(column, column + across):
                    places.setdefault((y, x), Covered(text) if x > column else text)
            width = max(width, column + 1)  # a cell may claim more columns than the table has
            column += across
    return [[places.get((r, x), "") for x in range(width)] for r in range(len(rows))]


def _span(cell: Tag, name: str) -> int:
    value = str(cell.get(name, "1")).strip()
    return int(value) if value.isdecimal() else 1
