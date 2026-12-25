import io

import docx
import pytest
from docx.oxml import OxmlElement, parse_xml
from docx.oxml.ns import nsdecls

from helpdesk.articles import load_articles, render_html
from importer import CannotRead, import_source, main, read_docx, read_html, read_pdf
from tests.pdf_maker import make_pdf


def html(body: str) -> str:
    return f"<html><head><title>Prices | Sample Practice</title></head><body>{body}</body></html>"


# Web pages

def test_a_web_page_keeps_headings_paragraphs_and_lists():
    got = read_html(html("""<nav>Home About</nav><main><h1>Prices</h1><p>An exam   comes
        <b>first</b>.</p><h2>Visits</h2><ul><li>Check-up: $85</li><li>Cleaning: $120</li></ul>
        <h3>Children</h3><p>Under 4 is free.</p></main><script>var x = 1</script>"""))
    assert got.title == "Prices"
    assert got.body == ("An exam comes first.\n\n## Visits\n\n- Check-up: $85\n- Cleaning: $120\n\n"
                        "### Children\n\nUnder 4 is free.")


def test_a_page_that_skips_a_heading_level_starts_at_the_second():
    got = read_html(html("<h1>Hours</h1><h3>On Fridays</h3><p>We close at 1 pm.</p>"))
    assert got.body == "## On Fridays\n\nWe close at 1 pm."


def test_the_title_comes_from_the_title_tag_when_there_is_no_h1():
    assert read_html(html("<p>An exam comes first.</p>")).title == "Prices"


def test_every_table_row_carries_its_column_names():
    got = read_html(html("""<h1>P</h1><table><tr><th>Treatment</th><th>Price</th><th>Time</th></tr>
        <tr><td>Crown</td><td>$1,150</td><td>60 min</td></tr></table>"""))
    assert got.body == "- Crown: Price $1,150; Time 60 min"


def test_lines_split_with_br_stay_apart():
    got = read_html(html("<h1>Hours</h1><p>Monday 8 to 5<br>Friday 8 to 1</p>"))
    assert got.body == "Monday 8 to 5\n\nFriday 8 to 1"


def test_numbered_steps_keep_their_numbers():
    got = read_html(html("<h1>How</h1><ol><li>Call us</li><li>Bring your card</li></ol>"))
    assert got.body == "- 1) Call us\n- 2) Bring your card"


def test_text_behind_a_click_is_kept_and_reported():
    got = read_html(html('<h1>FAQ</h1><h2><button>Do you take cards?</button></h2><div hidden><p>Yes, all.</p></div>'))
    assert got.body == "## Do you take cards?\n\nYes, all."
    assert any("hidden" in w for w in got.warnings)


def test_numbers_that_stand_only_in_the_footer_are_reported():
    got = read_html(html("<main><h1>Hours</h1><p>We open at 8.</p></main><footer>Fridays until 13:30</footer>"))
    assert "13:30" not in got.body
    assert any("13:30" in w for w in got.warnings)


def test_a_page_built_in_the_browser_is_reported():
    got = read_html(html('<div id="root"></div><script src="app.js"></script>'))
    assert any("almost no text" in w for w in got.warnings)


def test_source_text_cannot_turn_into_markdown():
    got = read_html(html("<h1>T</h1><p># not a heading</p><p>```</p><p>a ** b</p>"))
    assert got.body == "not a heading\n\na b"


# Word

def word(build) -> io.BytesIO:
    document = docx.Document()
    build(document)
    out = io.BytesIO()
    document.save(out)
    out.seek(0)
    return out


def test_a_word_file_keeps_headings_lists_and_tables():
    def build(d):
        d.add_heading("Prices", 0)
        d.add_paragraph("An exam comes first.")
        d.add_heading("Visits", 1)
        d.add_paragraph("Check-up: $85", style="List Bullet")
        table = d.add_table(rows=3, cols=2)
        for row, (a, b) in zip(table.rows, [("Treatment", "Price"), ("Crown", "$1,150"), ("Tray", "$290")],
                               strict=True):
            row.cells[0].text, row.cells[1].text = a, b

    got = read_docx(word(build))
    assert got.title == "Prices"
    assert got.body == ("An exam comes first.\n\n## Visits\n\n- Check-up: $85\n- Crown: Price $1,150\n"
                        "- Tray: Price $290")
    assert got.warnings == ()


def test_a_short_bold_line_in_word_is_a_heading():
    def build(d):
        d.add_heading("Hours", 0)
        d.add_paragraph().add_run("On Fridays").bold = True
        d.add_paragraph("We close at 1 pm.")

    assert read_docx(word(build)).body == "## On Fridays\n\nWe close at 1 pm."


def test_tracked_insertions_count_and_deletions_do_not():
    def build(d):
        p = d.add_paragraph("The fee is ")
        p._p.append(parse_xml(f'<w:del {nsdecls("w")}><w:r><w:delText>$30</w:delText></w:r></w:del>'))
        p._p.append(parse_xml(f'<w:ins {nsdecls("w")}><w:r><w:t>$45</w:t></w:r></w:ins>'))

    assert read_docx(word(build)).body == "The fee is $45"


def test_text_inside_a_word_content_control_is_kept():
    def build(d):
        p = d.add_paragraph("Parking is free.")
        sdt, content = OxmlElement("w:sdt"), OxmlElement("w:sdtContent")
        p._p.addprevious(sdt)
        sdt.append(content)
        content.append(p._p)

    assert read_docx(word(build)).body == "Parking is free."


# PDF

LEFT = 72


def paragraph(top: float, *lines: str, x: float = LEFT) -> list:
    return [(x, top + 14 * i, 11, False, text) for i, text in enumerate(lines)]


def test_a_pdf_gets_its_paragraphs_and_headings_back():
    got = read_pdf(io.BytesIO(make_pdf([[
        (LEFT, 60, 22, True, "Prices"),
        *paragraph(100, "An exam comes first, and you always get a written estimate", "before anything is done."),
        *paragraph(142, "Ask the front desk."),
        (LEFT, 175, 15, True, "Visits"),
        *paragraph(200, "• Check-up: $85", "• Cleaning with the hygienist, once or twice a year: $120,"),
        *paragraph(228, "about 45 minutes", x=LEFT + 10),
    ]])))
    assert got.title == "Prices"
    assert got.body == ("An exam comes first, and you always get a written estimate before anything is done.\n\n"
                        "Ask the front desk.\n\n## Visits\n\n- Check-up: $85\n"
                        "- Cleaning with the hygienist, once or twice a year: $120, about 45 minutes")
    assert got.warnings == ()


def test_running_headers_and_page_numbers_are_left_out_of_a_pdf():
    def page(number, text):
        return [(LEFT, 20, 9, False, "Sample Practice, patient guide"), *paragraph(100, text),
                (300, 760, 9, False, f"Page {number} of 3")]

    got = read_pdf(io.BytesIO(make_pdf([page(1, "We open at 8 and the last"), page(2, "visit starts at 4."),
                                        page(3, "Parking is free.")])))
    assert got.body == "We open at 8 and the last visit starts at 4.\n\nParking is free."


def test_bullets_drawn_as_small_circles_make_a_list():
    got = read_pdf(io.BytesIO(make_pdf([[
        (LEFT, 80, 22, True, "What to bring"), (LEFT, 120, 11, False, "Bring these to your visit:"),
        (LEFT + 30, 140, 11, False, "A photo ID, such as a passport or a driver's license, which we need to see on"),
        (LEFT + 30, 154, 11, False, "the first visit, and one more proof of your address if you moved here from"),
        (LEFT + 30, 168, 11, False, "Oregon."), (LEFT + 30, 182, 11, False, "Your insurance card.")]],
        dots=[(LEFT + 18, 144), (LEFT + 18, 186)])))
    assert got.body == ("Bring these to your visit:\n\n- A photo ID, such as a passport or a driver's license, which "
                        "we need to see on the first visit, and one more proof of your address if you moved here from "
                        "Oregon.\n- Your insurance card.")


def test_the_lines_a_browser_prints_around_a_page_are_left_out_of_a_pdf():
    got = read_pdf(io.BytesIO(make_pdf([[
        (24, 16, 8, False, "12/25/26, 10:39 AM"), (300, 16, 8, False, "Hours | Sample Practice"),
        (LEFT, 60, 22, True, "Hours"), *paragraph(100, "We open at 8 on 12/27/26, 9:00 AM at the latest."),
        (24, 768, 8, False, "https://example.com/hours"), (570, 768, 8, False, "1/1")]])))
    assert (got.title, got.body) == ("Hours", "We open at 8 on 12/27/26, 9:00 AM at the latest.")
    assert got.warnings == ()


def test_a_price_list_in_a_pdf_keeps_one_line_per_price():
    rows = [("Check-up", "$85"), ("Cleaning", "$120"), ("Crown", "$1,150")]
    lines = [item for i, (name, price) in enumerate(rows)
             for item in ((LEFT, 100 + 14 * i, 11, False, name), (400, 100 + 14 * i, 11, False, price))]
    got = read_pdf(io.BytesIO(make_pdf([lines])))
    assert got.body == "- Check-up: $85\n- Cleaning: $120\n- Crown: $1,150"
    assert any("side by side" in w for w in got.warnings)


def test_a_table_with_lines_in_a_pdf_is_read_by_rows():
    cells = [("Treatment", "Price", "Time"), ("Crown", "$1,150", "60 min"), ("Tray", "$290", "20 min")]
    text = [(80 + 120 * c, 104 + 20 * r, 11, False, value) for r, row in enumerate(cells)
            for c, value in enumerate(row)]
    rules = ([(72, 100 + 20 * r, 432, 100 + 20 * r) for r in range(4)]
             + [(72 + 120 * c, 100, 72 + 120 * c, 160) for c in range(4)])
    got = read_pdf(io.BytesIO(make_pdf([text], rules)))
    assert got.body == "- Crown: Price $1,150; Time 60 min\n- Tray: Price $290; Time 20 min"


def test_a_scanned_pdf_is_refused_and_a_scanned_page_is_reported():
    with pytest.raises(CannotRead, match="no text"):
        read_pdf(io.BytesIO(make_pdf([[]])))
    got = read_pdf(io.BytesIO(make_pdf([paragraph(100, "Parking is free."), []])))
    assert any("page 2" in w for w in got.warnings)


# Files on disk and the command

def test_unknown_and_broken_files_are_refused_in_plain_words(tmp_path):
    old = tmp_path / "prices.doc"
    old.write_bytes(b"\xd0\xcf\x11\xe0")
    broken = tmp_path / "prices.pdf"
    broken.write_bytes(b"not a pdf")
    with pytest.raises(CannotRead, match=r"\.docx"):
        import_source(str(old))
    with pytest.raises(CannotRead):
        import_source(str(broken))
    with pytest.raises(CannotRead, match="not found"):
        import_source(str(tmp_path / "missing.pdf"))


def test_the_command_writes_articles_the_chatbot_can_load(tmp_path, capsys):
    source = tmp_path / "in"
    source.mkdir()
    (source / "prices.html").write_text(html("<h1>Prices: 2026</h1><p>A check-up is $85.</p>"), encoding="utf-8")
    (source / "scan.pdf").write_bytes(make_pdf([[]]))
    out = tmp_path / "articles"
    files = [str(source / "prices.html"), str(source / "scan.pdf")]
    assert main([*files, "--out", str(out), "--category", "Prices and payment"]) == 1  # one file could not be read
    report = capsys.readouterr().out
    assert "prices-2026.md" in report
    assert "scan.pdf" in report
    article, = load_articles(out)
    assert (article.title, article.body) == ("Prices: 2026", "A check-up is $85.")


def test_the_command_never_overwrites_an_article(tmp_path):
    page = tmp_path / "prices.html"
    page.write_text(html("<h1>Prices</h1><p>A check-up is $85.</p>"), encoding="utf-8")
    out = tmp_path / "articles"
    out.mkdir()
    (out / "prices.md").write_text("mine", encoding="utf-8")
    assert main([str(page), "--out", str(out), "--category", "Prices and payment"]) == 0
    assert (out / "prices.md").read_text(encoding="utf-8") == "mine"
    assert (out / "prices-2.md").exists()


def test_a_third_level_heading_is_shown_as_a_heading():
    assert render_html("### Children\n\nFree.").startswith('<h4><span data-s="4"')
