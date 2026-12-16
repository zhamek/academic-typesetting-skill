# -*- coding: utf-8 -*-
"""DOCX 交付闸：把 Word 成品当成要交的东西来量。

PDF 那边有 qa_pdf.py，Word 这边一直没人管——`fix_docx_tables.py` 修完三线表，
到底修没修对，只能靠肉眼。这个脚本补上。

用法：
    python qa_docx.py output/report.docx
    python qa_docx.py output/report.docx --lang zh --strict

检查项见 references/non-latex.md §5 与 qa-gate.md。
"""
from __future__ import annotations

import argparse
import re
import sys
from collections import Counter
from pathlib import Path

from docx import Document
from docx.oxml.ns import qn
from docx.shared import Emu

A4 = (210, 297)  # mm
BORDER_KEYS = ("top", "bottom", "left", "right", "insideH", "insideV")


class Report:
    def __init__(self):
        self.items: list[tuple[str, str, str]] = []

    def add(self, level: str, name: str, detail: str = ""):
        self.items.append((level, name, detail))
        print(f"[{level}] {name}" + (f" — {detail}" if detail else ""))

    @property
    def failed(self) -> int:
        return sum(1 for lv, _, _ in self.items if lv == "FAIL")

    @property
    def warned(self) -> int:
        return sum(1 for lv, _, _ in self.items if lv == "WARN")


def table_borders(tbl) -> dict[str, str]:
    """读 tblPr/tblBorders，返回 {边: val}；未显式设置时返回空。"""
    tblPr = tbl._tbl.tblPr
    if tblPr is None:
        return {}
    el = tblPr.find(qn("w:tblBorders"))
    if el is None:
        return {}
    out = {}
    for key in BORDER_KEYS:
        node = el.find(qn(f"w:{key}"))
        if node is not None:
            out[key] = node.get(qn("w:val")) or "single"
    return out


def effective_dpi(shape, doc) -> float | None:
    """内嵌图的像素宽 / 显示宽(inch)。"""
    try:
        blip = shape._inline.graphic.graphicData.pic.blipFill.blip
        rid = blip.get(qn("r:embed"))
        part = doc.part.related_parts[rid]
        px_w = part.image.size[0]
        inch_w = Emu(shape.width).inches if shape.width else 0
        return px_w / inch_w if inch_w else None
    except Exception:
        return None


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("docx")
    ap.add_argument("--lang", default="zh", choices=["zh", "en"])
    ap.add_argument("--strict", action="store_true")
    args = ap.parse_args()

    path = Path(args.docx)
    if not path.exists():
        print(f"FAIL: 文件不存在 {path}")
        return 1
    doc = Document(str(path))
    r = Report()

    paras = doc.paragraphs
    body = [p for p in paras if p.text.strip()]
    r.add("PASS" if body else "FAIL", "文档非空", f"{len(body)} 段正文")
    r.add("PASS" if doc.tables else "PASS", "表格数", str(len(doc.tables)))

    # ---------- 页面 ----------
    # 参考模板常常不写 w:pgSz，此时 python-docx 返回 None，不能直接换算
    sec = doc.sections[0]
    w_mm = round(Emu(sec.page_width).mm) if sec.page_width else None
    h_mm = round(Emu(sec.page_height).mm) if sec.page_height else None
    if w_mm and h_mm:
        r.add("PASS" if abs(w_mm - A4[0]) <= 2 and abs(h_mm - A4[1]) <= 2 else "WARN",
              "纸张 A4", f"{w_mm}×{h_mm} mm")
    else:
        r.add("WARN", "纸张 A4", "文档未显式设置页面尺寸（Word 默认 Letter）——导出 PDF 前手动改 A4")

    margins = [round(Emu(m).cm, 1) for m in
               (sec.top_margin, sec.bottom_margin, sec.left_margin, sec.right_margin) if m]
    if margins:
        r.add("PASS" if min(margins) >= 1.5 else "WARN", "页边距 ≥1.5cm",
              " / ".join(map(str, margins)) + " cm")
    else:
        r.add("WARN", "页边距 ≥1.5cm", "未设置，用 Word 默认")

    # ---------- 页码 ----------
    # Word 的页码是域代码，不是文字：只写数字的话每页都是同一个数
    footer_xml = sec.footer._element.xml if sec.footer is not None else ""
    has_page = "PAGE" in footer_xml and "fldChar" in footer_xml
    r.add("PASS" if has_page else "WARN", "页脚页码",
          "PAGE 域已设置" if has_page else "页脚没有 PAGE 域（导出后每页页码相同）")

    # ---------- 字体与 Theme 残留 ----------
    normal = doc.styles["Normal"]
    latin = normal.font.name or ""
    east = None
    try:
        east = normal.element.rPr.rFonts.get(qn("w:eastAsia"))
    except Exception:
        pass
    r.add("PASS" if latin and east else "WARN", "正文中英文字体分设",
          f"西文 {latin or '未设'} / 中文 {east or '未设'}")

    normal_ppr = normal.element.find(qn("w:pPr"))
    normal_ind = normal_ppr.find(qn("w:ind")) if normal_ppr is not None else None
    normal_flc = int(normal_ind.get(qn("w:firstLineChars")) or 0) if normal_ind is not None else 0

    style_map = {s.name: s for s in doc.styles}
    theme_leaks = []
    heading_indents = []
    for sname in ("Normal", "Body Text", "Heading 1", "Heading 2", "Heading 3",
                  "Caption", "Table Caption", "Image Caption"):
        st = style_map.get(sname)
        if st is None:
            continue
        rpr = st.element.find(qn("w:rPr"))
        rf = rpr.find(qn("w:rFonts")) if rpr is not None else None
        if rf is not None:
            for attr in ("asciiTheme", "hAnsiTheme", "eastAsiaTheme", "cstheme"):
                if rf.get(qn(f"w:{attr}")):
                    theme_leaks.append(f"{sname}.{attr}")
                    break
        if sname.startswith("Heading"):
            ppr = st.element.find(qn("w:pPr"))
            ind = ppr.find(qn("w:ind")) if ppr is not None else None
            if ind is not None:
                fl = int(ind.get(qn("w:firstLine")) or 0)
                flc_raw = ind.get(qn("w:firstLineChars"))
                flc = int(flc_raw) if flc_raw is not None else normal_flc
                if fl > 0 or flc > 0:
                    heading_indents.append(sname)
            elif normal_flc > 0:
                heading_indents.append(sname)
    r.add("PASS" if not theme_leaks else "WARN", "样式无 *Theme 覆写",
          "干净" if not theme_leaks else f"残留 {', '.join(theme_leaks[:4])}（Word 会退回 Aptos/等线）")
    r.add("PASS" if not heading_indents else "WARN", "标题无首行缩进",
          "顶格左对齐" if not heading_indents else f"误继承缩进: {', '.join(heading_indents)}")

    bad_run_fonts = set()
    for p in paras:
        for run in p.runs:
            rpr = run._element.find(qn("w:rPr"))
            rf = rpr.find(qn("w:rFonts")) if rpr is not None else None
            vals = [run.font.name or ""]
            if rf is not None:
                vals += [rf.get(qn(f"w:{a}")) or "" for a in ("ascii", "eastAsia", "hAnsi")]
            for v in vals:
                if any(b in v.lower() for b in ("dengxian", "aptos", "calibri")):
                    bad_run_fonts.add(v)
    r.add("PASS" if not bad_run_fonts else "WARN", "正文无意外回退字体",
          "干净" if not bad_run_fonts else f"混入: {', '.join(sorted(bad_run_fonts)[:4])}")

    # ---------- 三线表与行属性 ----------
    ugly = []
    split_risks = []
    for i, t in enumerate(doc.tables, 1):
        b = table_borders(t)
        if b:
            for key in ("left", "right", "insideV"):
                val = b.get(key, "nil")
                if val not in ("nil", "none", "0"):
                    ugly.append(f"表{i} {key}={val}")
        # 仅检查真正的数据表（跳过无边框封面信息表或 1x1 包装表）
        is_borderless_layout = bool(b) and b.get("top", "none") in ("none", "nil", "0") and len(t.columns) == 2
        if len(t.rows) > 1 and len(t.columns) >= 2 and not is_borderless_layout:
            no_cant = any(
                (row._tr.find(qn("w:trPr")) is None)
                or (row._tr.find(qn("w:trPr")).find(qn("w:cantSplit")) is None)
                for row in t.rows
            )
            r0_pr = t.rows[0]._tr.find(qn("w:trPr"))
            no_hdr = r0_pr is None or r0_pr.find(qn("w:tblHeader")) is None
            if no_cant or (no_hdr and len(t.rows) > 3):
                split_risks.append(f"表{i}")
    r.add("PASS" if not ugly else "WARN", "表格无竖线",
          "无竖线" if not ugly else "仍有: " + ", ".join(ugly[:4]))
    r.add("PASS" if not split_risks else "WARN", "表格防跨页断行",
          "cantSplit/tblHeader 齐全" if not split_risks else f"未设完整: {', '.join(split_risks[:4])}")

    # ---------- 题注与图文防分离 ----------
    caption_paras = [p for p in paras if "caption" in p.style.name.lower() or "题注" in p.style.name
                     or re.match(r"^(?:图|表)\s*\d+(?:[.\-]\d+)?(?:\s|　)", p.text.strip())]
    n_float = len(doc.inline_shapes)
    if n_float and not caption_paras:
        r.add("WARN", "题注样式", f"{n_float} 张图但没有题注段落")
    else:
        r.add("PASS", "题注样式", f"{len(caption_paras)} 条题注")

    loose_figs = 0
    for idx, p in enumerate(paras[:-1]):
        if p._p.findall(".//" + qn("w:drawing")):
            nxt = paras[idx + 1].text.strip()
            if re.match(r"^(?:图|Figure)\s*\d+", nxt, re.I) or "caption" in paras[idx + 1].style.name.lower():
                if not p.paragraph_format.keep_with_next:
                    loose_figs += 1
    r.add("PASS" if loose_figs == 0 else "WARN", "图与图题防跨页分离",
          "已设 keep_with_next" if loose_figs == 0 else f"{loose_figs} 张图未与图题绑定（图题可能掉到下一页）")

    # ---------- 图片 ----------
    low = []
    for i, s in enumerate(doc.inline_shapes, 1):
        dpi = effective_dpi(s, doc)
        if dpi and dpi < 300:
            low.append(f"图{i} {dpi:.0f}dpi")
    r.add("PASS" if not low else "WARN", "插图 ≥300dpi",
          f"{len(doc.inline_shapes)} 张图" if not low else ", ".join(low[:4]))

    # ---------- 字号一致性 ----------
    sizes = Counter(round(p.style.font.size.pt) for p in body if p.style.font.size)
    if sizes:
        common = sizes.most_common(1)[0][0]
        r.add("PASS", "正文字号", f"{common} pt（{sizes.most_common(1)[0][1]} 段）")

    # ---------- 残留 ----------
    text = "\n".join(p.text for p in paras) + "\n".join(
        c.text for t in doc.tables for row in t.rows for c in row.cells)
    for token in ("??", "TODO", "{{", "[@", "undefined"):
        r.add("PASS" if token not in text else "FAIL", f"无残留 {token!r}")

    # ---------- 元数据 ----------
    core = doc.core_properties
    ok = bool((core.title or "").strip()) and bool((core.author or "").strip())
    r.add("PASS" if ok else "WARN", "文档属性",
          f"{core.title or '—'} / {core.author or '—'}" if ok else "title 或 author 为空")

    print(f"\nFAIL {r.failed} · WARN {r.warned} · 共 {len(r.items)} 项")
    return 1 if (r.failed or (args.strict and r.warned)) else 0


if __name__ == "__main__":
    sys.exit(main())
