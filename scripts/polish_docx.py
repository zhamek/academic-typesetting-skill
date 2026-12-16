# -*- coding: utf-8 -*-
"""Word 交付精修引擎：把 pandoc 生成的 DOCX 统一精修为正式中文学术版式。

解决原生 Pandoc reference.docx 的常见通病：
1. 彻底剥离 Word *Theme 属性（防止 Heading/Normal 退回 Aptos / 等线 Light）；
2. 显式归零标题/题注/图片段的 firstLine 与 firstLineChars（防止继承正文 2 字符缩进）；
3. 图片段落自动居中并设 keep_with_next=True（防止图与图题跨页分离）；
4. 表题设 keep_with_next=True，表格按内容宽度自适应算列宽 + tblLayout=fixed + 三线边线
   + w:cantSplit + w:tblHeader（告别硬编码列宽、单词劈断与跨页断行）；
5. 可选生成制式学术封面表格（底线对齐，不用全角空格居中凑数）与页眉页脚 PAGE 域。

用法：
    python polish_docx.py input.docx output.docx --config polish.yaml
    python polish_docx.py input.docx --in-place --title "标题" --author "张涛 202413250128"
"""
from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

import yaml
from docx import Document
from docx.enum.table import WD_ALIGN_VERTICAL, WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_BREAK, WD_TAB_ALIGNMENT
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt, RGBColor

CAPTION_RE = re.compile(
    r"^(?:(?:表|图)\s*\d+(?:[.\-]\d+)?(?:\s|　|$)|(?:Table|Figure)\s+\d+(?:[.\-]\d+)?(?:\s|:|\.|$))",
    re.I,
)
TABLE_CAP_RE = re.compile(r"^(?:表\s*\d+|Table\s+\d+)", re.I)

_BEFORE_BORDERS = (
    "tblStyle", "tblpPr", "tblOverlap", "bidiVisual", "tblStyleRowBandSize",
    "tblStyleColBandSize", "tblW", "jc", "tblCellSpacing", "tblInd",
)
_AFTER_BORDERS = (
    "shd", "tblLayout", "tblCellMar", "tblLook", "tblCaption", "tblDescription",
)


def _clear_theme_attrs(rfonts) -> None:
    for attr in ("asciiTheme", "hAnsiTheme", "eastAsiaTheme", "cstheme"):
        key = qn(f"w:{attr}")
        if key in rfonts.attrib:
            del rfonts.attrib[key]


def set_rfonts(el_rpr, latin: str, east: str) -> None:
    rfonts = el_rpr.find(qn("w:rFonts"))
    if rfonts is None:
        rfonts = OxmlElement("w:rFonts")
        el_rpr.insert(0, rfonts)
    _clear_theme_attrs(rfonts)
    rfonts.set(qn("w:ascii"), latin)
    rfonts.set(qn("w:hAnsi"), latin)
    rfonts.set(qn("w:cs"), latin)
    rfonts.set(qn("w:eastAsia"), east)


def set_run_font(run, latin: str, east: str, size_pt: float | None = None,
                 bold: bool | None = None, italic: bool | None = None,
                 color: tuple[int, int, int] | None = None) -> None:
    run.font.name = latin
    if size_pt is not None:
        run.font.size = Pt(size_pt)
    if bold is not None:
        run.font.bold = bold
    if italic is not None:
        run.font.italic = italic
    if color is not None:
        run.font.color.rgb = RGBColor(*color)
    rpr = run._element.get_or_add_rPr()
    set_rfonts(rpr, latin, east)


def set_style_font(style, latin: str, east: str, size_pt: float | None = None,
                   bold: bool | None = None, italic: bool | None = None,
                   color: tuple[int, int, int] | None = None) -> None:
    style.font.name = latin
    if size_pt is not None:
        style.font.size = Pt(size_pt)
    if bold is not None:
        style.font.bold = bold
    if italic is not None:
        style.font.italic = italic
    if color is not None:
        style.font.color.rgb = RGBColor(*color)
    rpr = style.element.get_or_add_rPr()
    set_rfonts(rpr, latin, east)


def set_indent_chars(el_or_para, chars: int = 0) -> None:
    """显式设置 firstLine 与 firstLineChars；chars=0 时彻底归零，切断 Normal 继承。"""
    p = el_or_para._p if hasattr(el_or_para, "_p") else el_or_para.element
    ppr = p.get_or_add_pPr()
    ind = ppr.find(qn("w:ind"))
    if ind is None:
        ind = OxmlElement("w:ind")
        ppr.append(ind)
    ind.set(qn("w:firstLineChars"), str(chars))
    ind.set(qn("w:firstLine"), str(chars * 2))


def clean_run_themes(container, body_pt: float) -> None:
    """清除已有 Run 上的 *Theme 覆写与异常中文字体（保留等宽 Consolas）。"""
    for run in container.runs:
        rpr = run._element.find(qn("w:rPr"))
        if rpr is None:
            continue
        rf = rpr.find(qn("w:rFonts"))
        if rf is not None:
            _clear_theme_attrs(rf)
            cur = rf.get(qn("w:ascii")) or run.font.name or ""
            if cur.lower() in ("consolas", "courier new"):
                rf.set(qn("w:eastAsia"), "SimSun")
            elif any(bad in cur.lower() for bad in ("aptos", "dengxian", "calibri")):
                set_rfonts(rpr, "Times New Roman", "SimSun")


def add_page_field(paragraph, size_pt: float = 9.5) -> None:
    run = paragraph.add_run()
    for kind, val in (("begin", None), ("instr", " PAGE "), ("separate", None), ("t", "1"), ("end", None)):
        if kind == "instr":
            el = OxmlElement("w:instrText")
            el.set(qn("xml:space"), "preserve")
            el.text = val
        elif kind == "t":
            el = OxmlElement("w:t")
            el.text = val
        else:
            el = OxmlElement("w:fldChar")
            el.set(qn("w:fldCharType"), kind)
        run._r.append(el)
    set_run_font(run, "Times New Roman", "SimSun", size_pt)


def add_bottom_border(paragraph, sz: str = "4", color: str = "444444") -> None:
    ppr = paragraph._p.get_or_add_pPr()
    old = ppr.find(qn("w:pBdr"))
    if old is not None:
        ppr.remove(old)
    pbdr = OxmlElement("w:pBdr")
    bottom = OxmlElement("w:bottom")
    bottom.set(qn("w:val"), "single")
    bottom.set(qn("w:sz"), sz)
    bottom.set(qn("w:space"), "2")
    bottom.set(qn("w:color"), color)
    pbdr.append(bottom)
    ppr.append(pbdr)


def _display_width(text: str) -> float:
    """估算字符串印刷相对宽度（CJK 计 1.85，ASCII 计 1.0）。"""
    w = 0.0
    for ch in text.strip():
        w += 1.85 if ord(ch) > 127 else 1.0
    return w


def _longest_token_width(text: str) -> float:
    """最长不可断英文单词/数字串的宽度，防止窄列把英文单词从中间劈断。"""
    tokens = re.findall(r"[A-Za-z0-9_.\-/+%]+", text)
    return max((len(t) * 1.05 for t in tokens), default=0.0)


def _make_border(tag: str, val: str, sz: str) -> OxmlElement:
    el = OxmlElement(f"w:{tag}")
    el.set(qn("w:val"), val)
    el.set(qn("w:sz"), sz)
    el.set(qn("w:space"), "0")
    el.set(qn("w:color"), "000000" if val != "none" else "auto")
    return el


def _set_tbl_borders(tbl_pr, edges: dict[str, tuple[str, str]]) -> None:
    old = tbl_pr.find(qn("w:tblBorders"))
    if old is not None:
        tbl_pr.remove(old)
    borders = OxmlElement("w:tblBorders")
    for k in ("top", "left", "bottom", "right", "insideH", "insideV"):
        val, sz = edges.get(k, ("none", "0"))
        borders.append(_make_border(k, val, sz))
    anchor = next((c for c in tbl_pr if c.tag.split("}")[-1] in _AFTER_BORDERS), None)
    if anchor is not None:
        anchor.addprevious(borders)
    else:
        tbl_pr.append(borders)


def _set_cell_borders(cell, edges: dict[str, tuple[str, str]]) -> None:
    tc_pr = cell._tc.get_or_add_tcPr()
    old = tc_pr.find(qn("w:tcBorders"))
    if old is not None:
        tc_pr.remove(old)
    borders = OxmlElement("w:tcBorders")
    for k in ("top", "left", "bottom", "right"):
        if k in edges:
            val, sz = edges[k]
            borders.append(_make_border(k, val, sz))
    tc_pr.append(borders)


def _set_tbl_cell_margins(tbl_pr, top=55, bottom=55, left=90, right=90) -> None:
    old = tbl_pr.find(qn("w:tblCellMar"))
    if old is not None:
        tbl_pr.remove(old)
    mar = OxmlElement("w:tblCellMar")
    for side, val in (("top", top), ("left", left), ("bottom", bottom), ("right", right)):
        el = OxmlElement(f"w:{side}")
        el.set(qn("w:w"), str(val))
        el.set(qn("w:type"), "dxa")
        mar.append(el)
    tbl_pr.append(mar)


def _cm_to_dxa(cm: float) -> int:
    return int(round(cm / 2.54 * 1440))


def _ensure_tr_flag(row, tag_name: str) -> None:
    tr = row._tr
    tr_pr = tr.find(qn("w:trPr"))
    if tr_pr is None:
        tr_pr = OxmlElement("w:trPr")
        tr.insert(0, tr_pr)
    if tr_pr.find(qn(tag_name)) is None:
        tr_pr.append(OxmlElement(tag_name))


def polish_table(table, max_width_cm: float, table_pt: float = 9.5) -> None:
    rows = table.rows
    if not rows:
        return
    ncols = len(rows[0].cells)
    if ncols == 0:
        return

    # 1. 内容驱动自适应列宽（兼顾最长不可断英文 token 与中文整格宽）
    col_scores = []
    col_numeric = []
    for ci in range(ncols):
        max_w = 4.0
        min_tok = 3.0
        num_hits, total_body = 0, 0
        for ri, row in enumerate(rows):
            txt = row.cells[ci].text.strip()
            max_w = max(max_w, _display_width(txt))
            min_tok = max(min_tok, _longest_token_width(txt))
            if ri > 0 and txt:
                total_body += 1
                if re.match(r"^[约]?\s*[\d.,/%±~\-–\s]+(?:s|min|h|ms|%|nm|cm|mm|g/L)?$", txt):
                    num_hits += 1
        col_scores.append((max(max_w, min_tok * 1.15), min_tok))
        col_numeric.append(total_body > 0 and num_hits >= total_body * 0.7)

    # 2 列窄表（如波段 vs 数值）适当收拢到 11.5cm 左右，不强行拉成 15.6cm 巨宽空洞表
    natural_cm = sum(s[0] * 0.22 + 0.8 for s in col_scores)
    target_cm = min(max_width_cm, max(natural_cm, 10.5)) if ncols <= 2 else max_width_cm

    raw_weights = [max(s[0], s[1] * 1.3) for s in col_scores]
    tot_w = sum(raw_weights) or 1.0
    widths_cm = [target_cm * w / tot_w for w in raw_weights]
    # 保障任何列不低于其最长英文单词所需最小宽度（~0.20cm/char + 0.5cm padding）
    mins_cm = [min(target_cm * 0.48, max(1.6, tok * 0.19 + 0.45)) for _, tok in col_scores]
    for i in range(ncols):
        if widths_cm[i] < mins_cm[i]:
            widths_cm[i] = mins_cm[i]
    scale = target_cm / sum(widths_cm)
    widths_cm = [w * scale for w in widths_cm]
    widths_dxa = [_cm_to_dxa(w) for w in widths_cm]
    total_dxa = sum(widths_dxa)

    table.alignment = WD_TABLE_ALIGNMENT.CENTER
    table.autofit = False
    tbl_pr = table._tbl.tblPr

    tbl_w = tbl_pr.find(qn("w:tblW"))
    if tbl_w is None:
        tbl_w = OxmlElement("w:tblW")
        tbl_pr.append(tbl_w)
    tbl_w.set(qn("w:w"), str(total_dxa))
    tbl_w.set(qn("w:type"), "dxa")

    tbl_layout = tbl_pr.find(qn("w:tblLayout"))
    if tbl_layout is None:
        tbl_layout = OxmlElement("w:tblLayout")
        tbl_pr.append(tbl_layout)
    tbl_layout.set(qn("w:type"), "fixed")

    tbl_grid = table._tbl.tblGrid
    for old_gc in list(tbl_grid):
        tbl_grid.remove(old_gc)
    for w_dxa in widths_dxa:
        gc = OxmlElement("w:gridCol")
        gc.set(qn("w:w"), str(w_dxa))
        tbl_grid.append(gc)

    _set_tbl_borders(tbl_pr, {
        "top": ("single", "12"),      # 1.5 pt
        "bottom": ("single", "12"),   # 1.5 pt
        "left": ("none", "0"),
        "right": ("none", "0"),
        "insideH": ("none", "0"),
        "insideV": ("none", "0"),
    })
    _set_tbl_cell_margins(tbl_pr, top=55, bottom=55, left=85, right=85)

    keep_whole = len(rows) <= 10
    for ri, row in enumerate(rows):
        _ensure_tr_flag(row, "w:cantSplit")
        if ri == 0 and len(rows) > 1:
            _ensure_tr_flag(row, "w:tblHeader")
        for ci, cell in enumerate(row.cells):
            tc_pr = cell._tc.get_or_add_tcPr()
            tc_w = tc_pr.find(qn("w:tcW"))
            if tc_w is None:
                tc_w = OxmlElement("w:tcW")
                tc_pr.append(tc_w)
            tc_w.set(qn("w:w"), str(widths_dxa[ci]))
            tc_w.set(qn("w:type"), "dxa")
            cell.vertical_alignment = WD_ALIGN_VERTICAL.CENTER
            if ri == 0 and len(rows) > 1:
                _set_cell_borders(cell, {"bottom": ("single", "6")})  # 0.75 pt 栏目线
            for p in cell.paragraphs:
                set_indent_chars(p, 0)
                p.paragraph_format.space_before = Pt(0)
                p.paragraph_format.space_after = Pt(0)
                p.paragraph_format.line_spacing = 1.15
                if ri == 0 or col_numeric[ci] or ncols <= 3:
                    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
                else:
                    p.alignment = WD_ALIGN_PARAGRAPH.LEFT
                if keep_whole and ri < len(rows) - 1:
                    p.paragraph_format.keep_with_next = True
                clean_run_themes(p, table_pt)
                for r in p.runs:
                    set_run_font(r, "Times New Roman", "SimSun", table_pt,
                                 bold=(True if ri == 0 else None), color=(0, 0, 0))


def insert_cover(doc: Document, cover_cfg: dict) -> None:
    """在文档首段前插入制式学术封面，信息栏用底线双列表格严格对齐。"""
    first = doc.paragraphs[0]

    def add_line(text: str, size: float, bold: bool, latin: str, east: str,
                 before: float = 0, after: float = 0, space: float = 1.2) -> None:
        p = first.insert_paragraph_before()
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        set_indent_chars(p, 0)
        pf = p.paragraph_format
        pf.line_spacing = space
        pf.space_before = Pt(before)
        pf.space_after = Pt(after)
        r = p.add_run(text)
        set_run_font(r, latin, east, size, bold=bold, color=(0, 0, 0))

    if cover_cfg.get("institution"):
        add_line(cover_cfg["institution"], 14, False, "Times New Roman", "SimSun", before=24, after=12)
    if cover_cfg.get("doc_type"):
        add_line(cover_cfg["doc_type"], 22, True, "Arial", "SimHei", before=50, after=42)
    for idx, t in enumerate(cover_cfg.get("titles", [])):
        sz = cover_cfg.get("title_size", 18 if len(cover_cfg.get("titles", [])) > 1 else 20)
        add_line(t, sz, True, "Arial", "SimHei", before=0, after=8 if idx < len(cover_cfg["titles"]) - 1 else 10)
    if cover_cfg.get("subtitle"):
        add_line(cover_cfg["subtitle"], 13.5, False, "Times New Roman", "SimSun", before=4, after=24)

    fields = cover_cfg.get("fields", [])
    if fields:
        spacer = first.insert_paragraph_before()
        set_indent_chars(spacer, 0)
        spacer.paragraph_format.space_before = Pt(cover_cfg.get("fields_top_pt", 70))
        spacer.paragraph_format.space_after = Pt(0)

        tbl = doc.add_table(rows=len(fields), cols=2)
        tbl.alignment = WD_TABLE_ALIGNMENT.CENTER
        tbl.autofit = False
        tbl_pr = tbl._tbl.tblPr
        w_l, w_r = _cm_to_dxa(2.8), _cm_to_dxa(7.2)
        tbl_w = tbl_pr.find(qn("w:tblW"))
        if tbl_w is None:
            tbl_w = OxmlElement("w:tblW")
            tbl_pr.append(tbl_w)
        tbl_w.set(qn("w:w"), str(w_l + w_r))
        tbl_w.set(qn("w:type"), "dxa")
        tbl_layout = tbl_pr.find(qn("w:tblLayout"))
        if tbl_layout is None:
            tbl_layout = OxmlElement("w:tblLayout")
            tbl_pr.append(tbl_layout)
        tbl_layout.set(qn("w:type"), "fixed")
        tbl_grid = tbl._tbl.tblGrid
        for old_gc in list(tbl_grid):
            tbl_grid.remove(old_gc)
        for w_dxa in (w_l, w_r):
            gc = OxmlElement("w:gridCol")
            gc.set(qn("w:w"), str(w_dxa))
            tbl_grid.append(gc)
        _set_tbl_borders(tbl_pr, {})
        _set_tbl_cell_margins(tbl_pr, top=70, bottom=55, left=60, right=60)

        for idx, (label, val) in enumerate(fields):
            row = tbl.rows[idx]
            _ensure_tr_flag(row, "w:cantSplit")
            for ci, (txt, w_dxa, align, underline) in enumerate((
                (f"{label}：", w_l, WD_ALIGN_PARAGRAPH.RIGHT, False),
                (val, w_r, WD_ALIGN_PARAGRAPH.CENTER, True),
            )):
                cell = row.cells[ci]
                tc_pr = cell._tc.get_or_add_tcPr()
                tc_w = tc_pr.find(qn("w:tcW"))
                if tc_w is None:
                    tc_w = OxmlElement("w:tcW")
                    tc_pr.append(tc_w)
                tc_w.set(qn("w:w"), str(w_dxa))
                tc_w.set(qn("w:type"), "dxa")
                cell.vertical_alignment = WD_ALIGN_VERTICAL.BOTTOM
                if underline:
                    _set_cell_borders(cell, {"bottom": ("single", "6")})
                p = cell.paragraphs[0]
                set_indent_chars(p, 0)
                p.alignment = align
                p.paragraph_format.space_before = Pt(2)
                p.paragraph_format.space_after = Pt(2)
                p.paragraph_format.line_spacing = 1.15
                r = p.add_run(txt)
                set_run_font(r, "Times New Roman", "SimSun", 12, bold=False, color=(0, 0, 0))

        first._p.addprevious(tbl._tbl)

    brk = first.insert_paragraph_before()
    set_indent_chars(brk, 0)
    brk.paragraph_format.space_before = Pt(0)
    brk.paragraph_format.space_after = Pt(0)
    brk.add_run().add_break(WD_BREAK.PAGE)


def polish_docx(inp: Path, outp: Path, cfg: dict) -> None:
    doc = Document(str(inp))
    body_pt = float(cfg.get("body_pt", 12))
    table_pt = float(cfg.get("table_pt", 9.5))
    cap_pt = float(cfg.get("caption_pt", 10.0))
    margin_cm = float(cfg.get("margin_cm", 2.5))
    content_w_cm = 21.0 - 2 * margin_cm

    sec = doc.sections[0]
    sec.page_width = Cm(21.0)
    sec.page_height = Cm(29.7)
    sec.top_margin = sec.bottom_margin = Cm(margin_cm)
    sec.left_margin = sec.right_margin = Cm(margin_cm)
    sec.header_distance = Cm(1.5)
    sec.footer_distance = Cm(1.5)

    has_cover = bool(cfg.get("cover"))
    sec.different_first_page_header_footer = bool(cfg.get("different_first_page", has_cover))
    if has_cover:
        pg = sec._sectPr.find(qn("w:pgNumType"))
        if pg is None:
            pg = OxmlElement("w:pgNumType")
            sec._sectPr.append(pg)
        pg.set(qn("w:start"), "0")

    # 1. 统一样式字体并清除 Theme 覆写与继承缩进
    style_map = {s.name: s for s in doc.styles}
    for sname in ("Normal", "Body Text", "First Paragraph", "Compact"):
        if sname in style_map:
            st = style_map[sname]
            set_style_font(st, "Times New Roman", "SimSun", body_pt, color=(0, 0, 0))
            pf = st.paragraph_format
            pf.line_spacing = float(cfg.get("line_spacing", 1.5))
            pf.space_before = Pt(0)
            pf.space_after = Pt(0)
            set_indent_chars(st, 200)

    h_sizes = cfg.get("heading_sizes", {1: 15, 2: 13.5, 3: 12, 4: 12})
    h_spaces = {1: (14, 6), 2: (10, 4), 3: (8, 3), 4: (6, 2)}
    for lvl in range(1, 5):
        hname = f"Heading {lvl}"
        if hname in style_map:
            st = style_map[hname]
            sz = h_sizes.get(lvl, h_sizes.get(str(lvl), body_pt))
            sb, sa = h_spaces[lvl]
            set_style_font(st, "Arial", "SimHei", sz, bold=True, color=(0, 0, 0))
            set_indent_chars(st, 0)
            st.paragraph_format.line_spacing = 1.25
            st.paragraph_format.space_before = Pt(sb)
            st.paragraph_format.space_after = Pt(sa)
            st.paragraph_format.keep_with_next = True

    for cname in ("Caption", "Image Caption", "Table Caption"):
        if cname in style_map:
            st = style_map[cname]
            set_style_font(st, "Times New Roman", "SimSun", cap_pt, italic=False, color=(0, 0, 0))
            set_indent_chars(st, 0)
            st.paragraph_format.alignment = WD_ALIGN_PARAGRAPH.CENTER

    # 2. 正文、图片、题注、摘要、参考文献逐段精修
    cap_style = next((style_map[n] for n in ("Caption", "Image Caption") if n in style_map), None)
    break_prefixes = tuple(cfg.get("page_break_headings", []))
    ref_titles = tuple(cfg.get("references_headings", ("参考文献", "参考资料")))
    in_refs = False

    paras = list(doc.paragraphs)
    for idx, p in enumerate(paras):
        sname = p.style.name if p.style else ""
        txt = p.text.strip()
        clean_run_themes(p, body_pt)

        if sname.lower().startswith("heading"):
            set_indent_chars(p, 0)
            p.paragraph_format.keep_with_next = True
            if txt in ref_titles:
                in_refs = True
            else:
                in_refs = False
            if break_prefixes and txt.startswith(break_prefixes):
                p.paragraph_format.page_break_before = True
            lvl = int(sname.split()[-1]) if sname.split()[-1].isdigit() else 1
            sz = h_sizes.get(lvl, h_sizes.get(str(lvl), body_pt))
            for r in p.runs:
                set_run_font(r, "Arial", "SimHei", sz, bold=True, color=(0, 0, 0))
            continue

        # 图片段落：居中、无缩进、强绑定下一段（图题）防止图与图题跨页拆开
        if p._p.findall(".//" + qn("w:drawing")):
            p.style = style_map["Normal"]
            set_indent_chars(p, 0)
            p.alignment = WD_ALIGN_PARAGRAPH.CENTER
            p.paragraph_format.space_before = Pt(6)
            p.paragraph_format.space_after = Pt(2)
            p.paragraph_format.line_spacing = 1.0
            p.paragraph_format.keep_with_next = True
            continue

        # 题注段落（Pandoc Caption 或 "图 1-1 / 表 1-1 ..."）
        if CAPTION_RE.match(txt) or sname in ("Caption", "Image Caption", "Table Caption"):
            if cap_style is not None:
                p.style = cap_style
            set_indent_chars(p, 0)
            p.alignment = WD_ALIGN_PARAGRAPH.CENTER
            p.paragraph_format.space_before = Pt(4 if TABLE_CAP_RE.match(txt) else 2)
            p.paragraph_format.space_after = Pt(2 if TABLE_CAP_RE.match(txt) else 6)
            p.paragraph_format.line_spacing = 1.15
            if TABLE_CAP_RE.match(txt):
                p.paragraph_format.keep_with_next = True
            for r in p.runs:
                set_run_font(r, "Times New Roman", "SimSun", cap_pt, italic=False, color=(0, 0, 0))
            continue

        # 正文统一样式
        p.style = style_map["Normal"]
        if in_refs and txt:
            set_indent_chars(p, 0)
            p.paragraph_format.line_spacing = 1.15
            p.paragraph_format.space_before = Pt(1.5)
            p.paragraph_format.space_after = Pt(1.5)
            for r in p.runs:
                set_run_font(r, "Times New Roman", "SimSun", 10.5, color=(0, 0, 0))
            continue

        if txt.startswith(("摘要：", "摘　要：", "关键词：", "关键字：")):
            set_indent_chars(p, 0)
            p.paragraph_format.space_before = Pt(3)
            p.paragraph_format.space_after = Pt(4)
            p.paragraph_format.line_spacing = 1.35
            for r in p.runs:
                if r.font.size is not None:
                    r.font.size = Pt(body_pt)
            continue

        for r in p.runs:
            cur = (r.font.name or "").lower()
            if cur not in ("consolas", "courier new"):
                set_run_font(r, "Times New Roman", "SimSun",
                             body_pt if r.font.size is not None else None, color=(0, 0, 0))

    # 3. 表格精修
    for table in doc.tables:
        polish_table(table, max_width_cm=content_w_cm, table_pt=table_pt)

    # 4. 页眉页脚
    h_left = cfg.get("header_left", "")
    h_right = cfg.get("header_right", "")
    if h_left or h_right:
        hp = sec.header.paragraphs[0]
        hp.text = ""
        set_indent_chars(hp, 0)
        hp.alignment = WD_ALIGN_PARAGRAPH.LEFT
        hp.paragraph_format.tab_stops.add_tab_stop(Cm(content_w_cm), WD_TAB_ALIGNMENT.RIGHT)
        if h_left:
            r1 = hp.add_run(h_left)
            set_run_font(r1, "Times New Roman", "SimSun", 9.5, color=(60, 60, 60))
        if h_right:
            r2 = hp.add_run(f"\t{h_right}")
            set_run_font(r2, "Times New Roman", "SimSun", 9.5, color=(60, 60, 60))
        add_bottom_border(hp, sz="4", color="666666")

    fp = sec.footer.paragraphs[0]
    fp.text = ""
    set_indent_chars(fp, 0)
    fp.alignment = WD_ALIGN_PARAGRAPH.CENTER
    add_page_field(fp, 9.5)

    if sec.different_first_page_header_footer:
        sec.first_page_header.paragraphs[0].text = ""
        sec.first_page_footer.paragraphs[0].text = ""

    # 5. 封面
    if has_cover:
        insert_cover(doc, cfg["cover"])

    # 6. 元数据
    meta = cfg.get("metadata", {})
    cp = doc.core_properties
    if meta.get("title"):
        cp.title = meta["title"]
    if meta.get("author"):
        cp.author = meta["author"]
    if meta.get("subject"):
        cp.subject = meta["subject"]

    outp.parent.mkdir(parents=True, exist_ok=True)
    doc.save(str(outp))
    print(f"DOCX polished → {outp}")


def main() -> int:
    ap = argparse.ArgumentParser(description="Word 中文学术版式精修")
    ap.add_argument("input", help="输入的 pandoc docx")
    ap.add_argument("output", nargs="?", default=None, help="输出路径（默认 --in-place 覆盖输入）")
    ap.add_argument("--config", default=None, help="YAML 配置文件（读取顶层或 docx_polish 字段）")
    ap.add_argument("--in-place", action="store_true")
    ap.add_argument("--header-left", default="")
    ap.add_argument("--header-right", default="")
    ap.add_argument("--title", default="")
    ap.add_argument("--author", default="")
    args = ap.parse_args()

    inp = Path(args.input)
    outp = inp if (args.in_place or not args.output) else Path(args.output)
    cfg: dict = {}
    if args.config:
        raw = yaml.safe_load(Path(args.config).read_text(encoding="utf-8")) or {}
        dp = raw.get("docx_polish", raw)
        if isinstance(dp, dict):
            cfg = dict(dp)
        elif dp is True:
            cfg = {}
        else:
            cfg = {}
        if "metadata" not in cfg and isinstance(raw.get("metadata"), dict):
            cfg["metadata"] = dict(raw["metadata"])
    if args.header_left:
        cfg["header_left"] = args.header_left
    if args.header_right:
        cfg["header_right"] = args.header_right
    if args.title or args.author:
        cfg.setdefault("metadata", {})
        if args.title:
            cfg["metadata"]["title"] = args.title
        if args.author:
            cfg["metadata"]["author"] = args.author

    polish_docx(inp, outp, cfg)
    return 0


if __name__ == "__main__":
    sys.exit(main())
