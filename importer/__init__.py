"""Turns the files a client sends (PDF, Word, web pages) into the Markdown articles the chatbot answers from.

    pip install -r requirements-import.txt
    python -m importer prices.pdf policy.docx https://example.com/faq --out content/articles --category "Treatments"

It runs on the developer's computer, before the chatbot is built. The chatbot itself reads only the Markdown.
Every number in a source is compared with the result, and the ones that are missing are listed. That catches lost
prices and times. It does not prove that the text is in the right order, so read each article before using it.
"""

from __future__ import annotations

import argparse
import re
import unicodedata
from pathlib import Path
from urllib.parse import unquote, urlsplit

from helpdesk.articles import CATEGORY_ORDER

from .blocks import CannotRead, Imported
from .pdf import read_pdf
from .web import fetch, read_html
from .word import read_docx

__all__ = ["CannotRead", "Imported", "import_source", "main", "read_docx", "read_html", "read_pdf", "write_article"]


def import_source(source: str) -> Imported:
    """Reads one file or one web address."""
    if re.match(r"https?://", source, re.I):
        raw, kind = fetch(source)
        name = _readable(unquote(urlsplit(source).path).rstrip("/").rsplit("/", 1)[-1])
        if raw.startswith(b"%PDF-"):
            import io
            return read_pdf(io.BytesIO(raw), name)
        if "html" not in kind.lower():
            raise CannotRead(f"this address does not open a web page or a PDF ({kind or 'unknown type'})")
        charset = re.search(r"charset=[\"']?([\w-]+)", kind, re.I)
        return read_html(raw, charset[1] if charset else None)
    path = Path(source)
    if not path.is_file():
        raise CannotRead("file not found")
    kind = path.suffix.lower()
    if kind == ".pdf":
        return read_pdf(str(path), _readable(path.stem))
    if kind == ".docx":
        return read_docx(str(path), _readable(path.stem))
    if kind in (".html", ".htm"):
        return read_html(path.read_bytes())
    if kind == ".doc":
        raise CannotRead("this is the old Word format. Open it in Word and save it as .docx")
    raise CannotRead(f"files of type {kind or 'unknown'} are not supported, only .pdf, .docx and .html")


def _readable(stem: str) -> str:
    return re.sub(r"[-_\s]+", " ", stem).strip().capitalize()


def write_article(page: Imported, directory: Path, category: str) -> Path:
    """Writes the article under a free name. An existing file is never replaced."""
    directory.mkdir(parents=True, exist_ok=True)
    plain = unicodedata.normalize("NFKD", page.title).encode("ascii", "ignore").decode().lower()
    slug = re.sub(r"[^a-z0-9]+", "-", plain).strip("-")[:60].rstrip("-") or "page"
    number, path = 1, directory / f"{slug}.md"
    while path.exists():
        number += 1
        path = directory / f"{slug}-{number}.md"
    path.write_text(f"---\ntitle: {page.title}\ncategory: {category}\n---\n{page.body}\n", encoding="utf-8",
                    newline="\n")
    return path


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m importer", description="PDF, Word and web pages to articles")
    parser.add_argument("sources", nargs="+", help="files or web addresses")
    parser.add_argument("--out", type=Path, required=True, help="the folder for the articles")
    parser.add_argument("--category", required=True, choices=CATEGORY_ORDER)
    options = parser.parse_args(argv)
    failed = pages = 0
    for source in options.sources:
        try:
            page = import_source(source)
            if not page.body:
                raise CannotRead(page.warnings[0] if page.warnings else "there is no text")
            path = write_article(page, options.out, options.category)
        except Exception as e:  # one unusual file must not stop the rest
            failed += 1
            reason = e if isinstance(e, CannotRead) else f"it could not be read ({type(e).__name__}: {e})"
            print(f"NOT READ  {source}\n          {reason}")
            continue
        pages += page.pages
        print(f"OK        {source}\n          {path.name}: {page.words} words, "
              f"{page.pages} page{'s' * (page.pages > 1)} of up to 500 words")
        for warning in page.warnings:
            print(f"          check: {warning}")
    print(f"\n{len(options.sources) - failed} read, {failed} not read, {pages} pages in total.")
    return 1 if failed else 0
