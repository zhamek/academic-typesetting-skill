# -*- coding: utf-8 -*-
"""闸门回归：拿已知结论的文档验证 qa_pdf.py 没有退化。

不内置 PDF（成品里常带姓名学号，不进仓库）。把当时那几份文件指给我：

    python tests/regression.py --good  path/to/交付件.pdf \
                              --v1     path/to/旧版8页.pdf \
                              --ref    path/to/双栏参考件.pdf

每个 case 声明了"应该报什么"，跑完逐条断言。缺哪个就跳过哪个。

为什么值得留这三个 case：
  good —— 闸门全绿，防止改检查时把正常文档判成错的
  v1   —— 正文里写了 $CO_2$，应报数学字体回退（LatinModernMath）
  ref  —— 双栏综述，表 1/表 2 只在题注出现、正文没引用，应报出来
"""
from __future__ import annotations

import argparse
import re
import subprocess
import sys
import tempfile
from pathlib import Path

SKILL_DIR = Path(__file__).resolve().parent.parent
QA = SKILL_DIR / "scripts" / "qa_pdf.py"
QA_DOCX = SKILL_DIR / "scripts" / "qa_docx.py"
BUILD = SKILL_DIR / "scripts" / "build.py"

E2E_MD = """---
title: "学术排版端到端回归测试"
author: "测试脚本"
---

# 引言

本研究测试中文正文与西文数字混排，浓度为 135 g/L，反应气体为 $\\ce{CO2}$，参数关系为 $\\alpha + \\beta = 1.5$ [@test2024]。

# 实验参数

| 参数 | 数值 | 单位 |
| --- | --- | --- |
| 温度 | 37.0 | °C |
| 转速 | 200 | rpm |

# 参考文献
"""

E2E_BIB = """@article{test2024,
  author  = {Zhang, Wei and Li, Ming},
  title   = {Regression test reference for academic typesetting},
  journal = {Journal of Testing},
  year    = {2024},
  volume  = {1},
  pages   = {1--10}
}
"""

CASES = {
    "good": dict(expect_fail=0, expect_warn=0,
                 note="已交付件：应全绿"),
    "v1": dict(expect_fail=0, expect_warn_min=1, expect_warn_has="数学回退",
               note="旧版 8 页：正文 $CO_2$ 会引入 LatinModernMath"),
    "ref": dict(expect_fail=0, expect_warn_min=1, expect_warn_has="只出现在题注",
                note="双栏参考件：表 1/表 2 未在正文引用"),
}


def run(pdf: Path, fonts: str | None) -> tuple[int, str]:
    cmd = [sys.executable, str(QA), str(pdf), "--lang", "zh"]
    if fonts:
        cmd += ["--fonts", fonts]
    res = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")
    return res.returncode, res.stdout


def check(name: str, pdf: Path, fonts: str | None) -> bool:
    spec = CASES[name]
    code, out = run(pdf, fonts)
    fails = len(re.findall(r"^\[FAIL\]", out, flags=re.M))
    warns = len(re.findall(r"^\[WARN\]", out, flags=re.M))

    ok = code == 0 if spec["expect_fail"] == 0 else code != 0
    ok &= fails == spec["expect_fail"]
    if "expect_warn" in spec:
        ok &= warns == spec["expect_warn"]
    if "expect_warn_min" in spec:
        ok &= warns >= spec["expect_warn_min"]
    if "expect_warn_has" in spec:
        ok &= spec["expect_warn_has"] in out

    print(f"[{'PASS' if ok else 'FAIL'}] {name:<5} FAIL={fails} WARN={warns}  ({spec['note']})")
    if not ok:
        print(out.rstrip())
    return ok


def run_e2e() -> bool:
    """内置最小端到端测试：CSL PDF + GB/T PDF + DOCX polish 三链路（含 --qa 三关）。"""
    ok = True
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        src = root / "sample.md"
        src.write_text(E2E_MD, encoding="utf-8")
        bib = root / "refs.bib"
        bib.write_text(E2E_BIB, encoding="utf-8")

        cases = [
            ("e2e-csl-pdf", "out_csl.pdf",
             "profile: branch-a-course\nsource: sample.md\noutput: out_csl.pdf\ncitations: csl\nbibliography: refs.bib\nqa_exempt_pages: []\n"),
            ("e2e-gbt-pdf", "out_gbt.pdf",
             ("profile: branch-a-course\nsource: sample.md\noutput: out_gbt.pdf\n"
              "citations: gbt\nbibliography: refs.bib\nimage_ext: auto\nqa_exempt_pages: []\n"
              "filters: [\"<SKILL>/filters/latex-macros-to-unicode.lua\"]\n")),
            ("e2e-docx-polish", "out.docx",
             ("source: sample.md\noutput: out.docx\nbibliography: refs.bib\nimage_ext: auto\n"
              "docx_polish: true\n"
              "extra_args: [\"--reference-doc=<SKILL>/templates/nature_style.docx\", "
              "\"--lua-filter=<SKILL>/filters/latex-macros-to-unicode.lua\"]\n")),
        ]
        for name, out_name, yaml_text in cases:
            cfg = root / f"{name}.yaml"
            cfg.write_text(yaml_text, encoding="utf-8")
            b = subprocess.run([sys.executable, str(BUILD), "--config", str(cfg), "--qa"],
                               capture_output=True, text=True, encoding="utf-8", errors="replace")
            tmp_left = (root / ".build_tmp").exists()
            if b.returncode != 0 or not (root / out_name).exists() or tmp_left:
                print(f"[FAIL] {name} 失败 (rc={b.returncode}, tmp_left={tmp_left}):\n{b.stdout}\n{b.stderr}")
                ok = False
                continue
            fails = len(re.findall(r"^\[FAIL\]", b.stdout, flags=re.M))
            warns = len(re.findall(r"^\[WARN\]", b.stdout, flags=re.M))
            passed = fails == 0
            if passed and name == "e2e-gbt-pdf":
                import fitz
                with fitz.open(root / out_name) as doc:
                    raw_text = "\n".join(p.get_text() for p in doc)
                norm_text = re.sub(r"\s+", " ", raw_text)
                has_qmark = "[?" in raw_text
                has_author = "ZHANG" in norm_text.upper()
                has_title = "Regression test reference for academic typesetting" in norm_text
                if has_qmark or not has_author or not has_title:
                    print(f"[FAIL] {name:<15} 参考文献断言失败 "
                          f"(has_qmark={has_qmark}, has_author={has_author}, has_title={has_title})")
                    passed = False
            print(f"[{'PASS' if passed else 'FAIL'}] {name:<15} FAIL={fails} WARN={warns}")
            if not passed:
                print(b.stdout.rstrip())
            ok &= passed
    return ok


def main() -> int:
    ap = argparse.ArgumentParser()
    for name in CASES:
        ap.add_argument(f"--{name}", default=None)
    ap.add_argument("--fonts-good", default=None, help="good 件的字体族，默认用脚本默认值")
    ap.add_argument("--e2e", action="store_true", help="运行内置最小 PDF + DOCX 端到端测试")
    args = ap.parse_args()

    ran = 0
    ok = True
    for name in CASES:
        p = getattr(args, name)
        if not p:
            print(f"[SKIP] {name}: 未提供文件")
            continue
        ran += 1
        ok &= check(name, Path(p), args.fonts_good if name == "good" else None)

    if args.e2e:
        ran += 1
        ok &= run_e2e()

    print(f"\n{ran} 个/组 case 已跑")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
