"""What the independent review of the importer found: values under the wrong name, and text lost without a word."""

import http.server
import io
import threading

import docx
import pytest
from docx.opc.constants import RELATIONSHIP_TYPE
from docx.opc.packuri import PackURI
from docx.opc.part import Part
from docx.oxml import OxmlElement
from docx.oxml.ns import nsdecls, qn

import importer
from importer import CannotRead, import_source, main, read_docx, read_html, read_pdf
from tests.pdf_maker import make_pdf
from tests.test_importer import LEFT, html, paragraph, word


def table(*rows: str, before: str = ""):
    return read_html(html("<h1>T</h1><table>" + before + "".join(f"<tr>{r}</tr>" for r in rows) + "</table>"))


def word_table(*rows: tuple[str, ...], change=None):
    def build(d):
        d.add_heading("Prices", 0)
        t = d.add_table(rows=len(rows), cols=len(rows[0]))
        for row, texts in zip(t.rows, rows, strict=True):
            for cell, text in zip(row.cells, texts, strict=True):
                cell.text = text
        if change:
            change(t)
    return read_docx(word(build))


def pdf_table(rows, top: int = 100):
    """The text and the rules of a table with 120-point columns and 20-point rows."""
    text = [(80 + 120 * c, top + 4 + 20 * r, 11, False, value) for r, row in enumerate(rows)
            for c, value in enumerate(row) if value]
    width, height = 72 + 120 * len(rows[0]), top + 20 * len(rows)
    rules = ([(72, top + 20 * r, width, top + 20 * r) for r in range(len(rows) + 1)]
             + [(72 + 120 * c, top, 72 + 120 * c, height) for c in range(len(rows[0]) + 1)])
    return text, rules


# Tables

def test_a_cell_over_two_rows_names_both():
    got = table("<th>Day</th><th>Open</th><th>Close</th>", "<td rowspan=2>Monday</td><td>8:00</td><td>12:00</td>",
                "<td>13:00</td><td>18:00</td>")
    assert got.body == "- Monday: Open 8:00; Close 12:00\n- Monday: Open 13:00; Close 18:00"


def test_a_cell_over_two_columns_counts_for_both():
    got = table("<th>Visit</th><th>Adult</th><th>Child</th>", "<td>Exam</td><td colspan=2>$50</td>")
    assert got.body == "- Exam: Adult $50; Child $50"


def test_two_header_rows_are_read_together():
    got = table("<th rowspan=2>Visit</th><th colspan=2>Adults</th><th colspan=2>Children</th>",
                "<th>Cash</th><th>Card</th><th>Cash</th><th>Card</th>",
                "<td>Exam</td><td>10</td><td>11</td><td>5</td><td>6</td>")
    assert got.body == "- Exam: Adults Cash 10; Adults Card 11; Children Cash 5; Children Card 6"


def test_a_row_over_the_whole_table_stands_on_its_own():
    got = table("<th>Visit</th><th>Price</th><th>Time</th>", "<td colspan=10>Children</td>",
                "<td>Exam</td><td>$50</td><td>20 min</td>")
    assert got.body == "- Children\n- Exam: Price $50; Time 20 min"


def test_a_row_longer_than_the_header_loses_nothing():
    got = table("<th>Visit</th><th>Price</th>", "<td>Exam</td><td>$50</td><td>cash only</td>")
    assert got.body == "- Exam: Price $50; cash only"


def test_a_list_inside_a_cell_does_not_break_the_row():
    got = table("<th>Service</th><th>Price</th>", "<td><p>Exam</p><ul><li>x-ray</li></ul></td><td>50</td>")
    assert got.body == "- Exam x-ray: Price 50"
    got = table("<td>Exam <ul><li>x-ray</li></ul></td><td>$50</td>", "<td>Cleaning</td><td>$120</td>")
    assert got.body == "- Exam x-ray: $50\n- Cleaning: $120"


def test_the_caption_of_a_table_is_kept():
    got = table("<td>Exam</td><td>$50</td>", before="<caption>Prices for members</caption>")
    assert got.body == "Prices for members\n\n- Exam: $50"


@pytest.mark.parametrize("value", ["Closed", "free", "By appointment"])
def test_a_first_row_with_a_value_is_not_taken_for_column_names(value):
    got = table(f"<td>Sunday</td><td>{value}</td>", "<td>Monday</td><td>8 to 5</td>", "<td>Tuesday</td><td>8 to 5</td>")
    assert got.body == f"- Sunday: {value}\n- Monday: 8 to 5\n- Tuesday: 8 to 5"


def test_column_names_may_hold_a_number():
    got = word_table(("Service", "Under 12", "Over 12"), ("Whitening", "", "$200"), ("Exam", "$40", "$50"))
    assert got.body == "- Whitening: Over 12 $200\n- Exam: Under 12 $40; Over 12 $50"


def test_a_missing_value_in_a_table_without_column_names_is_reported():
    got = word_table(("Whitening", "", "$200"), ("Exam", "$40", "$50"))
    assert got.body == "- Whitening: $200\n- Exam; $40; $50"
    assert any("empty cell" in w and "Whitening" in w for w in got.warnings)


def test_merged_cells_in_word_count_for_every_place_they_cover():
    def merge(t):
        t.cell(1, 1).merge(t.cell(1, 2))
        t.cell(2, 0).merge(t.cell(3, 0))

    got = word_table(("Visit", "Adult", "Child"), ("Exam", "$50", ""), ("Crown", "$900", "$700"),
                     ("", "$950", "$750"), change=merge)
    assert got.body == ("- Exam: Adult $50; Child $50\n- Crown: Adult $900; Child $700\n"
                        "- Crown: Adult $950; Child $750")


def test_a_pdf_table_keeps_its_column_names_on_the_next_page():
    first, rules = pdf_table([("Service", "Under 12", "Over 12"), ("Exam", "$40", "$50"), ("Crown", "$700", "$900")])
    second, _ = pdf_table([("Whitening", "", "$200"), ("Filling", "$60", "$80"), ("Cleaning", "$90", "$120")])
    got = read_pdf(io.BytesIO(make_pdf([first, second], rules)))
    assert got.body == ("- Exam: Under 12 $40; Over 12 $50\n- Crown: Under 12 $700; Over 12 $900\n"
                        "- Whitening: Over 12 $200\n- Filling: Under 12 $60; Over 12 $80\n"
                        "- Cleaning: Under 12 $90; Over 12 $120")


def test_a_header_repeated_on_the_next_page_of_a_pdf_is_read_once():
    first, rules = pdf_table([("Service", "Price", "Time"), ("Exam", "$50", "20 min")])
    second, _ = pdf_table([("Service", "Price", "Time"), ("Crown", "$900", "60 min")])
    got = read_pdf(io.BytesIO(make_pdf([first, second], rules)))
    assert got.body == "- Exam: Price $50; Time 20 min\n- Crown: Price $900; Time 60 min"


def test_a_merged_cell_in_a_pdf_counts_for_every_place_it_covers():
    text, _ = pdf_table([("Visit", "Adult", "Child"), ("Exam", "$50", ""), ("Crown", "$900", "$700")])
    rules = [(72, y, 432, y) for y in (100, 120, 140, 160)] + [(x, 100, x, 160) for x in (72, 192, 432)]
    rules += [(312, 100, 312, 120), (312, 140, 312, 160)]  # no line between Adult and Child in the row of the exam
    got = read_pdf(io.BytesIO(make_pdf([text], rules)))
    assert got.body == "- Exam: Adult $50; Child $50\n- Crown: Adult $900; Child $700"


def test_the_corner_of_a_table_is_reported_when_it_says_something():
    got = table("<th>Prices in EUR, without VAT</th><th>Adult</th><th>Child</th>",
                "<td>Exam</td><td>50</td><td>40</td>", "<td>Crown</td><td>900</td><td>700</td>")
    assert got.body == "- Exam: Adult 50; Child 40\n- Crown: Adult 900; Child 700"
    assert any("Prices in EUR, without VAT" in w for w in got.warnings)


def test_a_header_row_marked_in_word_is_used_even_when_it_looks_like_a_value():
    def mark(t):
        t.rows[0]._tr.get_or_add_trPr().append(OxmlElement("w:tblHeader"))

    got = word_table(("Service", "1 visit", "2 visits"), ("Whitening", "$200", "$350"), change=mark)
    assert got.body == "- Whitening: 1 visit $200; 2 visits $350"


def test_a_single_row_on_the_next_page_of_a_pdf_keeps_its_column_names():
    first, rules = pdf_table([("Service", "Under 12", "Over 12"), ("Exam", "$40", "$50")])
    second, below = pdf_table([("Whitening", "", "$200")])
    pages = make_pdf([first, second], [rules, below])
    assert read_pdf(io.BytesIO(pages)).body == "- Exam: Under 12 $40; Over 12 $50\n- Whitening: Over 12 $200"


def test_another_table_on_the_next_page_of_a_pdf_keeps_its_own_column_names():
    first, rules = pdf_table([("Service", "Under 12", "Over 12"), ("Exam", "$40", "$50")])
    second, _ = pdf_table([("Day", "Open", "Close"), ("Monday", "8:00", "18:00")])
    got = read_pdf(io.BytesIO(make_pdf([first, second], rules)))
    assert got.body == "- Exam: Under 12 $40; Over 12 $50\n- Monday: Open 8:00; Close 18:00"
    assert any("page 2" in w and "new table" in w for w in got.warnings)


# Text that used to disappear

@pytest.mark.parametrize(("source", "body"), [
    ("<ul><li>A</li><ul><li>Sub item</li></ul></ul>", "- A\n- Sub item"),
    ("<ul><div><li>One</li></div><li>Two</li></ul>", "- One\n- Two"),
    ("<ul><p>Note</p><li>Two</li></ul>", "- Note\n- Two"),
    ("<ol>First, <li>Call us</li><div><li>Come in</li></div></ol>", "- First,\n- 1) Call us\n- 2) Come in"),
])
def test_everything_inside_a_list_is_kept(source, body):
    assert read_html(html("<h1>T</h1>" + source)).body == body


def test_a_small_article_does_not_replace_the_page():
    got = read_html(html("<div><p>Cancel a day ahead or pay the fee.</p></div>"
                         "<article><p>Latest news: new chairs.</p></article>"))
    assert got.body == "Cancel a day ahead or pay the fee.\n\nLatest news: new chairs."


def test_text_outside_the_main_part_is_reported():
    got = read_html(html("<div>Members pay nothing for the first visit.</div>"
                         "<main><h1>T</h1><p>We open at 8.</p></main>"))
    assert got.body == "We open at 8."
    assert any("Members pay nothing" in w for w in got.warnings)


def test_a_page_wrapped_in_one_form_is_still_read():
    got = read_html(html("<form><h1>T</h1><div><p>We open at 8 every day.</p></div></form>"))
    assert got.body == "We open at 8 every day."


@pytest.mark.parametrize("old", ["<del>$90</del>", "<s>$90</s>", "<strike>$90</strike>",
                                 '<span style="text-decoration: line-through">$90</span>'])
def test_a_struck_out_price_on_a_page_is_left_out_and_reported(old):
    got = read_html(html(f"<h1>T</h1><p>Cleaning {old} <ins>$70</ins></p>"))
    assert got.body == "Cleaning $70"
    assert [w for w in got.warnings if "$90" in w]
    assert len(got.warnings) == 1


def test_struck_out_and_hidden_text_in_word_is_left_out_and_reported():
    def build(d):
        d.add_heading("Prices", 0)
        p = d.add_paragraph("Cleaning ")
        p.add_run("$90").font.strike = True
        p.add_run(" $70")
        p.add_run(" internal: cost 5").font.hidden = True
        p.add_run(" today").font.strike = False

    got = read_docx(word(build))
    assert got.body == "Cleaning $70 today"
    assert any("$90" in w and "internal: cost 5" in w for w in got.warnings)


def test_a_line_drawn_through_text_in_a_pdf_is_reported():
    page = [*paragraph(100, "Cleaning $90"), *paragraph(140, "Exam $50")]
    got = read_pdf(io.BytesIO(make_pdf([page], rules=[(LEFT + 48, 106, LEFT + 70, 106), (LEFT, 153, LEFT + 50, 153)])))
    assert [w for w in got.warnings if "line is drawn through" in w and "Cleaning $90" in w and "Exam" not in w]


def test_word_headers_footers_and_footnotes_are_reported():
    def build(d):
        d.add_paragraph("We open at 8.")
        d.sections[0].header.paragraphs[0].text = "Call the front desk"
        d.sections[0].footer.paragraphs[0].text = "Prices in EUR, valid from 2026"
        notes = (f"<w:footnotes {nsdecls('w')}><w:footnote w:id='1'><w:p><w:r><w:t>Only for members</w:t></w:r></w:p>"
                 "</w:footnote></w:footnotes>").encode()
        kind = "application/vnd.openxmlformats-officedocument.wordprocessingml.footnotes+xml"
        d.part.relate_to(Part(PackURI("/word/footnotes.xml"), kind, notes, d.part.package), RELATIONSHIP_TYPE.FOOTNOTES)

    told = " ".join(read_docx(word(build)).warnings)
    assert all(text in told for text in ("Call the front desk", "valid from 2026", "Only for members"))


def test_a_page_number_in_a_word_footer_is_not_worth_a_warning():
    def build(d):
        d.add_paragraph("We open at 8.")
        d.sections[0].footer.paragraphs[0].text = "Page 1"

    assert read_docx(word(build)).warnings == ()


def test_a_line_repeated_on_every_page_of_a_pdf_is_reported():
    pages = [[*paragraph(100, text), (LEFT, 760, 9, False, "All prices are for members only.")]
             for text in ("We open at 8.", "Parking is free.")]
    got = read_pdf(io.BytesIO(make_pdf(pages)))
    assert "members" not in got.body
    assert any("All prices are for members only." in w for w in got.warnings)


def test_skipped_columns_in_word_do_not_move_the_values():
    def skip(t):
        row = t.rows[1]._tr
        row.remove(row.findall(qn("w:tc"))[0])
        before = OxmlElement("w:gridBefore")
        before.set(qn("w:val"), "1")
        row.get_or_add_trPr().append(before)

    got = word_table(("Visit", "Adult", "Child"), ("gone", "$50", "$40"), ("Crown", "$900", "$700"), change=skip)
    assert got.body == "- Adult $50; Child $40\n- Crown: Adult $900; Child $700"
    assert any("no name" in w for w in got.warnings)


# Web addresses

@pytest.fixture
def site():
    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            if self.path == "/close":
                return
            page = f"<h1>T</h1><p>You asked for {self.path}</p>".encode()
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.end_headers()
            self.wfile.write(page)

        def log_message(self, *args):
            pass

    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_port}"
    server.shutdown()
    server.server_close()


@pytest.mark.parametrize(("path", "asked"), [("/цени", "/%D1%86%D0%B5%D0%BD%D0%B8"),
                                             ("/price list?a=b c", "/price%20list?a=b%20c"),
                                             ("/already%20fine", "/already%20fine")])
def test_an_address_with_spaces_or_cyrillic_opens(site, path, asked):
    assert import_source(site + path).body == f"You asked for {asked}"


@pytest.mark.parametrize("address", ["{site}/close", "http://[bad", "http://", "http://127.0.0.1:99999/"])
def test_an_address_that_does_not_open_is_refused_in_plain_words(site, address):
    with pytest.raises(CannotRead, match="did not open"):
        import_source(address.format(site=site))


def test_one_file_that_breaks_the_reader_does_not_stop_the_others(tmp_path, capsys, monkeypatch):
    good = tmp_path / "hours.html"
    good.write_text(html("<h1>Hours</h1><p>We open at 8.</p>"), encoding="utf-8")
    bad = tmp_path / "bad.docx"
    docx.Document().save(str(bad))

    def broken(*args):
        raise RuntimeError("unexpected inside")

    monkeypatch.setattr(importer, "read_docx", broken)
    out = tmp_path / "out"
    assert main([str(bad), str(good), "--out", str(out), "--category", "Prices and payment"]) == 1
    assert (out / "hours.md").exists()
    assert "unexpected inside" in capsys.readouterr().out


def test_the_items_of_a_list_inside_a_cell_stay_apart():
    got = table("<th>Service</th><th>Includes</th>", "<td>Exam</td><td><ul><li>X-ray</li><li>Cleaning</li></ul></td>")
    assert got.body == "- Exam: Includes X-ray, Cleaning"

    def bullets(t):
        t.cell(0, 1).paragraphs[0].style = "List Bullet"
        t.cell(0, 1).add_paragraph("Cleaning", style="List Bullet")

    got = word_table(("Exam", "X-ray"), ("Filling", "Shade check"), change=bullets)
    assert got.body == "- Exam: X-ray, Cleaning\n- Filling: Shade check"
