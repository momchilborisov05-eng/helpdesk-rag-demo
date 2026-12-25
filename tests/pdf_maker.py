"""Writes small, valid PDF files for the importer tests, so no binary fixtures sit in the repository."""

from __future__ import annotations

Line = tuple[float, float, int, bool, str]  # x, distance from the top of the page, font size, bold, text
Rule = tuple[float, float, float, float]  # x0, top0, x1, top1


def make_pdf(pages: list[list[Line]], rules: list[Rule] | list[list[Rule]] = (),
             dots: list[tuple[float, float]] = ()) -> bytes:
    """One text object per line. ``rules`` are straight lines: one list for every page, or a list per page. ``dots`` are
    small filled circles on every page (x, top of the circle), the way browsers draw list bullets."""
    each = rules if rules and isinstance(rules[0], list) else [rules] * len(pages)
    height = 792
    objects = ["<< /Type /Catalog /Pages 2 0 R >>", "",
               "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>",
               "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Bold /Encoding /WinAnsiEncoding >>"]
    kids = []
    for lines, drawn in zip(pages, each, strict=True):
        ops = [f"{x0} {height - t0} m {x1} {height - t1} l S" for x0, t0, x1, t1 in drawn]
        for x, top in dots:
            y, r, k = height - top - 2, 2, 1.1  # a circle from four curves
            ops.append(f"{x} {y} m {x} {y + k} {x + r - k} {y + r} {x + r} {y + r} c "
                       f"{x + r + k} {y + r} {x + 2 * r} {y + k} {x + 2 * r} {y} c "
                       f"{x + 2 * r} {y - k} {x + r + k} {y - r} {x + r} {y - r} c "
                       f"{x + r - k} {y - r} {x} {y - k} {x} {y} c f")
        for x, top, size, bold, text in lines:
            safe = text.replace("\\", r"\\").replace("(", r"\(").replace(")", r"\)")
            ops.append(f"BT /F{2 if bold else 1} {size} Tf {x} {height - top - size} Td ({safe}) Tj ET")
        stream = "\n".join(ops)
        kids.append(f"{len(objects) + 1} 0 R")
        objects.append(f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 {height}] /Contents {len(objects) + 2} 0 R "
                       "/Resources << /Font << /F1 3 0 R /F2 4 0 R >> >> >>")
        objects.append(f"<< /Length {len(stream.encode('cp1252'))} >>\nstream\n{stream}\nendstream")
    objects[1] = f"<< /Type /Pages /Kids [{' '.join(kids)}] /Count {len(kids)} >>"

    out, offsets = b"%PDF-1.4\n", []
    for number, content in enumerate(objects, 1):
        offsets.append(len(out))
        out += f"{number} 0 obj\n{content}\nendobj\n".encode("cp1252")
    xref = len(out)
    out += f"xref\n0 {len(objects) + 1}\n0000000000 65535 f \n".encode()
    out += b"".join(f"{o:010d} 00000 n \n".encode() for o in offsets)
    return out + f"trailer << /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode()
