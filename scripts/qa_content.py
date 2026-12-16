# -*- coding: utf-8 -*-
"""内容闸（第一关）：在编译或交付前检查 Markdown 源文件的语义与引用完整性。

检查项：
1. 占位词（TODO / TBD / FIXME / 待补 / 待填 / 占位 / XXX / ??）
2. 残缺/未解析引用（如未闭合 '[@'、'undefined'、以及对照 .bib 的缺失 citekey）
3. 图表引用闭环（{#fig:...}/{#tbl:...} 或 \\label{...} 是否在正文被引用，且无悬空引用）
4. 参考文献数量核对（正文引用数 vs .bib 条目数）

用法：
    python qa_content.py src/report.md [--bib references.bib] [--lang zh] [--strict]
"""
from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

PLACEHOLDERS = ("TODO", "TBD", "FIXME", "待补", "待填", "占位", "XXX", "??")
CROSSREF_PREFIXES = ("fig", "tbl", "sec", "eq", "lst")


class Report:
    def __init__(self) -> None:
        self.items: list[tuple[str, str, str]] = []

    def add(self, level: str, name: str, detail: str = "") -> None:
        self.items.append((level, name, detail))
        print(f"[{level}] {name}" + (f" — {detail}" if detail else ""))

    @property
    def failed(self) -> int:
        return sum(1 for lv, _, _ in self.items if lv == "FAIL")

    @property
    def warned(self) -> int:
        return sum(1 for lv, _, _ in self.items if lv == "WARN")


def strip_non_prose(text: str) -> str:
    """移除 YAML frontmatter、围栏代码块与行内代码，避免误报。"""
    if text.startswith("---"):
        m = re.match(r"^---\s*\n.*?\n---\s*\n", text, flags=re.S)
        if m:
            text = text[m.end():]
    text = re.sub(r"```.*?```", "", text, flags=re.S)
    text = re.sub(r"`[^`\n]+`", "", text)
    return text


def parse_bib_keys(bib_path: Path) -> set[str]:
    raw = bib_path.read_text(encoding="utf-8", errors="replace")
    return set(re.findall(r"@\w+\s*\{\s*([^,\s]+)\s*,", raw))


def extract_citekeys(prose: str) -> set[str]:
    """提取 Markdown 中的文献 citekey（排除 @fig:/@tbl:/@sec:/@eq: 与邮箱）。"""
    keys: set[str] = set()
    # 1. 方括号引用 [@a; @b, p. 3]
    for grp in re.findall(r"\[([^\[\]]*@[A-Za-z0-9_:\-\.]+[^\[\]]*)\]", prose):
        for k in re.findall(r"@([A-Za-z0-9_:\-\.]+)", grp):
            prefix = k.split(":", 1)[0].split("-", 1)[0].lower()
            if prefix not in CROSSREF_PREFIXES:
                keys.add(k)
    # 2. 句中叙事引用 @key（前面为空白或行首/中文标点，排除邮箱）
    for k in re.findall(r"(?<![A-Za-z0-9_.])@([A-Za-z0-9_:\-\.]+)", prose):
        prefix = k.split(":", 1)[0].split("-", 1)[0].lower()
        if prefix not in CROSSREF_PREFIXES:
            keys.add(k)
    return keys


def extract_crossref_closure(prose: str) -> tuple[set[str], set[str]]:
    """返回 (已定义的图表 label 集合, 正文引用的图表 label 集合)。"""
    defined: set[str] = set()
    # Pandoc / Quarto {#fig:id} / {#tbl:id} / {#fig-id} / {#tbl-id}
    for m in re.findall(r"\{#((?:fig|tbl)[:\-][A-Za-z0-9_:\-\.]+)", prose):
        defined.add(m.replace("-", ":", 1) if m.startswith(("fig-", "tbl-")) else m)
    # LaTeX \label{fig:id} / \label{tbl:id}
    for m in re.findall(r"\\label\{((?:fig|tbl)[:\-][A-Za-z0-9_:\-\.]+)\}", prose):
        defined.add(m.replace("-", ":", 1) if m.startswith(("fig-", "tbl-")) else m)

    referenced: set[str] = set()
    for m in re.findall(r"@((?:fig|tbl)[:\-][A-Za-z0-9_:\-\.]+)", prose):
        referenced.add(m.replace("-", ":", 1) if m.startswith(("fig-", "tbl-")) else m)
    for m in re.findall(r"\\(?:ref|figref|tabref|autoref|cref)\{((?:fig|tbl)[:\-][A-Za-z0-9_:\-\.]+)\}", prose):
        referenced.add(m.replace("-", ":", 1) if m.startswith(("fig-", "tbl-")) else m)

    return defined, referenced


def main() -> int:
    ap = argparse.ArgumentParser(description="内容闸（第一关）：占位词、引用与图表闭环")
    ap.add_argument("source", help="Markdown/QMD 源文件")
    ap.add_argument("--bib", default=None, help="可选 .bib 文献库路径")
    ap.add_argument("--lang", default="zh", choices=["zh", "en"])
    ap.add_argument("--strict", action="store_true")
    args = ap.parse_args()

    src = Path(args.source)
    if not src.exists():
        print(f"[FAIL] 源文件不存在 — {src}")
        return 1

    raw = src.read_text(encoding="utf-8", errors="replace")
    r = Report()
    r.add("PASS" if raw.strip() else "FAIL", "源文件非空", f"{len(raw)} 字符")

    prose = strip_non_prose(raw)

    # 1. 占位词检查（去掉 URL 避免查询串里的 ?? 误报）
    prose_no_url = re.sub(r"https?://\S+", "", prose)
    found_ph = [tok for tok in PLACEHOLDERS if tok in prose_no_url]
    r.add("PASS" if not found_ph else "FAIL", "无占位词",
          "干净" if not found_ph else f"发现残留: {', '.join(found_ph)}")

    # 2. 残缺引用标记
    broken_open = len(re.findall(r"\[@[^\]\n]*$", prose, flags=re.M))
    has_undef = "undefined" in prose.lower()
    r.add("PASS" if (broken_open == 0 and not has_undef) else "FAIL",
          "无残缺引用标记",
          "干净" if (broken_open == 0 and not has_undef) else f"未闭合 [@={broken_open}, undefined={has_undef}")

    # 3. 图表引用闭环
    defined, referenced = extract_crossref_closure(prose)
    if not defined and not referenced:
        r.add("PASS", "图表引用闭环", "无显式图表标签（跳过）")
    else:
        unreferenced = sorted(defined - referenced)
        dangling = sorted(referenced - defined)
        if dangling:
            r.add("FAIL", "图表引用闭环", f"悬空引用（无对应标签）: {', '.join(dangling[:6])}")
        elif unreferenced:
            r.add("WARN", "图表引用闭环", f"以下图表标签未在正文引用: {', '.join(unreferenced[:6])}")
        else:
            r.add("PASS", "图表引用闭环", f"{len(defined)} 个图表标签全部闭环")

    # 4. 参考文献与 citekey 核对
    cited = extract_citekeys(prose)
    if args.bib:
        bib_path = Path(args.bib)
        if not bib_path.exists():
            r.add("FAIL", "参考文献库存在", f"找不到 {bib_path}")
        else:
            bib_keys = parse_bib_keys(bib_path)
            missing = sorted(cited - bib_keys)
            r.add("PASS" if not missing else "FAIL", "未解析文献引用",
                  f"全部 {len(cited)} 个 citekey 均在 .bib 中" if not missing
                  else f".bib 缺失: {', '.join(missing[:6])}")
            if not cited and bib_keys:
                r.add("WARN", "参考文献数核对", f"正文引用 0 篇（.bib 共 {len(bib_keys)} 篇）")
            else:
                r.add("PASS", "参考文献数核对", f"正文引用 {len(cited)}/{len(bib_keys)} 篇（.bib 共 {len(bib_keys)} 篇）")
    else:
        r.add("PASS", "参考文献数核对", f"正文检测到 {len(cited)} 个 citekey（未指定 --bib）")

    print(f"\nFAIL {r.failed} · WARN {r.warned} · 共 {len(r.items)} 项")
    if r.failed or (args.strict and r.warned):
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
