"""Strip borders from Quarto's caption-wrapper tables in a rendered DOCX.

Quarto wraps a captioned table in a 1x1 layout table that carries the same
`Table` style as the real data table. The style's top and bottom rules then draw
an extra box around the caption and the table, so the page shows five horizontal
rules instead of the three a three-line table should have (one above the caption,
one below the table, plus the data table's own three).

This script leaves data tables on the three-line `Table` style and forces every
wrapper table (a table that contains a nested table) to no borders.

Run it after `quarto render --to docx`:

    python fix_docx_tables.py output/report.docx
"""

import sys
from pathlib import Path

from docx import Document
from docx.oxml import OxmlElement
from docx.oxml.ns import qn

# CT_TblPr child order: tblBorders must sit after these ...
_BEFORE_BORDERS = (
    "tblStyle", "tblpPr", "tblOverlap", "bidiVisual", "tblStyleRowBandSize",
    "tblStyleColBandSize", "tblW", "jc", "tblCellSpacing", "tblInd",
)
# ... and before these.
_AFTER_BORDERS = (
    "shd", "tblLayout", "tblCellMar", "tblLook", "tblCaption", "tblDescription",
)

_EDGES = ("top", "left", "bottom", "right", "insideH", "insideV")


def _has_nested_table(tbl_element):
    """True if this table contains another table (i.e. it is a wrapper)."""
    return tbl_element.find(".//" + qn("w:tbl")) is not None


def _set_borderless(table):
    tbl_pr = table._tbl.tblPr

    old = tbl_pr.find(qn("w:tblBorders"))
    if old is not None:
        tbl_pr.remove(old)

    borders = OxmlElement("w:tblBorders")
    for edge in _EDGES:
        el = OxmlElement(f"w:{edge}")
        el.set(qn("w:val"), "none")
        el.set(qn("w:sz"), "0")
        el.set(qn("w:space"), "0")
        el.set(qn("w:color"), "auto")
        borders.append(el)

    # Insert at the schema-correct position; Word rejects out-of-order tblPr.
    anchor = None
    for child in tbl_pr:
        tag = child.tag.split("}")[-1]
        if tag in _AFTER_BORDERS:
            anchor = child
            break
    if anchor is not None:
        anchor.addprevious(borders)
    else:
        tbl_pr.append(borders)


def _ensure_tr_pr_flag(row, tag_name):
    """在 <w:trPr> 中幂等地添加标志位（如 w:cantSplit、w:tblHeader）。"""
    tr = row._tr
    tr_pr = tr.find(qn("w:trPr"))
    if tr_pr is None:
        tr_pr = OxmlElement("w:trPr")
        tr.insert(0, tr_pr)
    if tr_pr.find(qn(tag_name)) is None:
        tr_pr.append(OxmlElement(tag_name))


def _polish_data_table(table):
    """防止单行跨页腰斩（cantSplit），并为多行表设置跨页重复表头（tblHeader）。"""
    rows = table.rows
    if not rows:
        return False
    for row in rows:
        _ensure_tr_pr_flag(row, "w:cantSplit")
    if len(rows) > 1:
        _ensure_tr_pr_flag(rows[0], "w:tblHeader")
    return True


def fix(path):
    doc = Document(str(path))
    stripped = 0
    polished = 0
    for table in doc.tables:          # top-level tables only
        if _has_nested_table(table._tbl):
            _set_borderless(table)
            stripped += 1
            for nested in table._tbl.findall(".//" + qn("w:tbl")):
                from docx.table import Table
                if _polish_data_table(Table(nested, table._parent)):
                    polished += 1
        else:
            if _polish_data_table(table):
                polished += 1
    if stripped or polished:
        doc.save(str(path))
    return stripped


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("usage: python fix_docx_tables.py <file.docx> [more.docx ...]")
        raise SystemExit(2)
    for arg in sys.argv[1:]:
        p = Path(arg)
        n = fix(p)
        print(f"  [{'OK' if n else '--'}] {p}  (wrapper tables stripped: {n})")
