# -*- coding: utf-8 -*-
"""配置驱动的构建：一条命令把源文件变成 PDF/DOCX，并串联三关 QA。

用法：
    python build.py                      # 读当前目录 typeset.yaml
    python build.py --config proj/typeset.yaml --preflight --qa

typeset.yaml 示例见 templates/typeset.example.yaml；分支预设见 profiles/*.yaml。
"""
from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

import yaml

SKILL_DIR = Path(__file__).resolve().parent.parent
PROFILES_DIR = SKILL_DIR / "profiles"
sys.path.insert(0, str(Path(__file__).parent))
from qa_pdf import body_zone, content_bottom  # noqa: E402

PROFILE_ALIASES = {
    "a": "branch-a-course",
    "course": "branch-a-course",
    "b": "branch-b-journal",
    "journal": "branch-b-journal",
    "c": "branch-c-cn-journal",
    "cn-journal": "branch-c-cn-journal",
    "d": "branch-d-policy",
    "policy": "branch-d-policy",
    "e": "branch-e-techdoc",
    "techdoc": "branch-e-techdoc",
    "f": "branch-f-grant",
    "grant": "branch-f-grant",
    "g": "branch-g-official",
    "official": "branch-g-official",
}

DEFAULTS = {
    "engine": "pandoc",
    "citations": "csl",   # csl（citeproc + nature.csl）| gbt（GB/T 7714）| none
    "class": "article",
    "fontsize": "11pt",
    "papersize": "a4",
    "geometry": "top=2.2cm,bottom=2.2cm,left=2.5cm,right=2.5cm",
    "number_sections": True,
    "resource_path": ["."],
    "filters": [],
    "extra_args": [],
}


def resolve_skill_vars(value: str) -> str:
    """将配置里的 <SKILL> 占位符展开为本 skill 根目录（POSIX 斜杠，兼容 pandoc/xelatex）。"""
    return value.replace("<SKILL>", SKILL_DIR.as_posix())


def _load_profile(name: str) -> dict:
    key = PROFILE_ALIASES.get(name.strip().lower(), name.strip())
    cand = Path(key)
    if not cand.is_absolute():
        cand = PROFILES_DIR / (key if key.endswith((".yaml", ".yml")) else f"{key}.yaml")
    if not cand.exists():
        raise SystemExit(f"找不到 profile: {name}（期望 {cand}）")
    return yaml.safe_load(cand.read_text(encoding="utf-8")) or {}


def load_config(path: Path) -> dict:
    user_cfg = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    cfg = dict(DEFAULTS)
    if user_cfg.get("profile"):
        cfg.update(_load_profile(str(user_cfg["profile"])))
    cfg.update(user_cfg)

    for key in ("source", "output"):
        if not cfg.get(key):
            raise SystemExit(f"typeset.yaml 缺少 {key}")

    for key in ("header", "csl", "bibliography", "source", "output"):
        if isinstance(cfg.get(key), str):
            cfg[key] = resolve_skill_vars(cfg[key])
    for key in ("filters", "extra_args", "resource_path"):
        val = cfg.get(key)
        if isinstance(val, list):
            cfg[key] = [resolve_skill_vars(str(x)) for x in val]
        elif isinstance(val, str):
            cfg[key] = resolve_skill_vars(val)

    out_suffix = Path(cfg["output"]).suffix.lower()
    if out_suffix == ".pdf" and "header" not in cfg:
        is_twocol = "twocolumn" in str(cfg.get("classoption", ""))
        is_ctex = str(cfg.get("class", "")).startswith("ctex")
        tpl_name = str(cfg.get("template", "")).lower()
        if tpl_name == "course":
            tpl = "header-course.tex"
        elif is_twocol:
            tpl = "header-paper.tex"
        elif is_ctex:
            tpl = "header-ctex.tex"
        else:
            tpl = "header-cn.tex"
        cfg["header"] = (SKILL_DIR / "templates" / tpl).as_posix()
    elif str(cfg.get("header", "")).lower() in ("none", "false", ""):
        cfg["header"] = None

    if cfg.get("citations") == "csl" and cfg.get("bibliography") and "csl" not in cfg:
        cfg["csl"] = (SKILL_DIR / "templates" / "nature.csl").as_posix()
    return cfg


def _resolve_rel(p: str, base: Path | None) -> str:
    if base is None:
        return p
    pp = Path(p)
    return pp.as_posix() if pp.is_absolute() else (base / pp).resolve().as_posix()


def common_pandoc_args(cfg: dict, out_suffix: str, base: Path | None = None) -> list[str]:
    """统一构建 CSL/DOCX 与 GB/T 两条路线的共享 pandoc 参数。"""
    args: list[str] = []
    if cfg.get("number_sections"):
        args.append("--number-sections")

    rp = cfg["resource_path"]
    rp_list = rp if isinstance(rp, list) else [rp]
    if base is not None:
        rp_list = [_resolve_rel(str(x), base) for x in rp_list]
    args.append("--resource-path=" + os.pathsep.join(rp_list))

    img_ext = cfg.get("image_ext")
    if img_ext is True or str(img_ext).lower() == "auto":
        img_ext = "pdf" if out_suffix == ".pdf" else "png"
    if img_ext:
        args.append(f"--default-image-extension={img_ext}")

    for f in cfg.get("filters") or []:
        fs = str(f)
        flag = "--lua-filter" if fs.lower().endswith(".lua") else "--filter"
        args.append(f"{flag}={fs}")

    for arg in cfg.get("extra_args") or []:
        s = str(arg)
        if s.startswith("--filter=") and s.lower().endswith(".lua"):
            s = "--lua-filter=" + s[len("--filter="):]
        args.append(s)
    return args


def pandoc_cmd(cfg: dict) -> list[str]:
    out = Path(cfg["output"])
    out_suffix = out.suffix.lower()
    cmd = ["pandoc", str(Path(cfg["source"])), "-o", str(out)]
    if out_suffix == ".pdf":
        cmd += ["--pdf-engine=xelatex"]
        if cfg.get("header"):
            cmd.append(f"--include-in-header={cfg['header']}")
        cmd += ["-V", f"documentclass={cfg['class']}"]
        if cfg.get("classoption"):
            cmd += ["-V", f"classoption={cfg['classoption']}"]
        cmd += ["-V", f"fontsize={cfg['fontsize']}",
                "-V", f"papersize={cfg['papersize']}"]
        if cfg.get("geometry"):
            cmd += ["-V", f"geometry:{cfg['geometry']}"]
    if cfg.get("bibliography") and cfg.get("citations") != "none":
        cmd += ["--citeproc", f"--bibliography={cfg['bibliography']}"]
        if cfg.get("csl"):
            cmd.append(f"--csl={cfg['csl']}")
    cmd += common_pandoc_args(cfg, out_suffix)
    return cmd


def build_gbt(cfg: dict, base: Path) -> tuple[Path, Path, Path]:
    """GB/T 7714 路线：在 .build_tmp/ 内完成 pandoc → .tex，再 xelatex → bibtex → xelatex ×2。

    返回 (out_pdf, xelatex_log, tmp_dir)，便于先让 qa_pdf.py --log 验收再清理 .build_tmp/。
    """
    out_pdf = (base / cfg["output"]).resolve()
    tmp_dir = (base / ".build_tmp").resolve()
    shutil.rmtree(tmp_dir, ignore_errors=True)
    tmp_dir.mkdir(parents=True, exist_ok=True)

    tex = tmp_dir / "build_report.tex"
    src_abs = _resolve_rel(cfg["source"], base)

    cmd = [
        "pandoc", src_abs, "-o", str(tex), "-s", "--natbib",
        "-V", "biblio-style=gbt7714-numeric",
        "-V", f"documentclass={cfg['class']}",
        "-V", f"fontsize={cfg['fontsize']}",
        "-V", f"papersize={cfg['papersize']}",
        f"--include-in-header={(SKILL_DIR / 'templates' / 'gbt-on.tex').as_posix()}",
    ]
    if cfg.get("header"):
        cmd.append(f"--include-in-header={_resolve_rel(cfg['header'], base)}")
    if cfg.get("classoption"):
        cmd += ["-V", f"classoption={cfg['classoption']}"]
    if cfg.get("geometry"):
        cmd += ["-V", f"geometry:{cfg['geometry']}"]
    if cfg.get("bibliography"):
        bib_src = Path(_resolve_rel(cfg["bibliography"], base))
        if not bib_src.exists():
            raise SystemExit(f"找不到参考文献文件: {bib_src}")
        bib_local = tmp_dir / "references.bib"
        shutil.copy2(bib_src, bib_local)
        cmd.append(f"--metadata=bibliography={bib_local.name}")
    cmd += common_pandoc_args(cfg, ".pdf", base=base)

    print("$ " + " ".join(cmd))
    res = subprocess.run(cmd, cwd=str(tmp_dir), capture_output=True, text=True,
                         encoding="utf-8", errors="replace")
    if res.returncode != 0:
        print("pandoc 失败：\n" + (res.stderr or "")[-1500:])
        raise SystemExit(res.returncode)

    # 让 xelatex / bibtex 也能找到 .build_tmp/ 与项目根目录下的插图、.bib、.bst 资源
    tex_env = dict(os.environ)
    search_prefix = f"{tmp_dir}{os.pathsep}{base.resolve()}{os.pathsep}"
    tex_env["TEXINPUTS"] = search_prefix + tex_env.get("TEXINPUTS", "")
    tex_env["BIBINPUTS"] = search_prefix + tex_env.get("BIBINPUTS", "")
    tex_env["BSTINPUTS"] = search_prefix + tex_env.get("BSTINPUTS", "")

    for step in (["xelatex", "-interaction=nonstopmode", tex.name],
                 ["bibtex", tex.stem],
                 ["xelatex", "-interaction=nonstopmode", tex.name],
                 ["xelatex", "-interaction=nonstopmode", tex.name]):
        print("$ " + " ".join(step))
        r = subprocess.run(step, cwd=str(tmp_dir), env=tex_env, capture_output=True,
                           text=True, encoding="utf-8", errors="replace")
        if step[0] == "xelatex" and r.returncode != 0:
            print((r.stdout or "")[-1500:])
            raise SystemExit(r.returncode)
        if step[0] == "bibtex":
            bbl = tmp_dir / (tex.stem + ".bbl")
            last = r
            for _ in range(30):
                if bbl.exists() and bbl.stat().st_size > 0:
                    break
                time.sleep(0.4)
                last = subprocess.run(step, cwd=str(tmp_dir), env=tex_env, capture_output=True,
                                      text=True, encoding="utf-8", errors="replace")
            if last.returncode >= 2 or not bbl.exists() or bbl.stat().st_size == 0:
                print(f"bibtex 失败 (rc={last.returncode})：")
                print((last.stdout or "") + (last.stderr or ""))
                raise SystemExit(last.returncode or 1)

    produced = tmp_dir / (tex.stem + ".pdf")
    out_pdf.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(produced, out_pdf)
    return out_pdf, tmp_dir / (tex.stem + ".log"), tmp_dir


def report_pages(pdf: Path) -> None:
    import fitz

    doc = fitz.open(pdf)
    top = body_zone(doc[0].rect.height)[0]
    bottoms = {p: content_bottom(doc, p) for p in range(1, doc.page_count + 1)}
    ref = [b for p, b in bottoms.items() if p != doc.page_count] or list(bottoms.values())
    full = max(ref, default=top)
    if full - top < 50:
        print("\n单页或极短文档：不评估页填充率")
        return
    print(f"\n{doc.page_count} 页 · 版心底线 {full:.0f}pt")
    gaps = []
    for p, b in bottoms.items():
        ratio = (b - top) / max(full - top, 1)
        flag = "" if p == doc.page_count or ratio >= 0.85 else "  ← 偏空"
        print(f"  p{p:>2}  {ratio:5.0%}{flag}")
        if flag:
            gaps.append(p)
    if gaps:
        print(f"提示：{gaps} 页有留白，看 contact_sheet.py 判断是浮动体掉页还是末页正常结束")


def run_qa_gates(cfg: dict, cfg_path: Path, out: Path, xelatex_log: Path | None) -> int:
    """三关质检：内容闸 → 版面闸 → 交付闸。"""
    base = cfg_path.parent
    lang = cfg.get("lang", "zh")
    scripts_dir = Path(__file__).parent

    print("\n--- [Gate 1/3] 内容闸 (qa_content.py) ---")
    c_cmd = [sys.executable, str(scripts_dir / "qa_content.py"),
             _resolve_rel(cfg["source"], base), "--lang", lang]
    if cfg.get("bibliography"):
        c_cmd += ["--bib", _resolve_rel(cfg["bibliography"], base)]
    rc_content = subprocess.run(c_cmd).returncode

    print("\n--- [Gate 2&3/3] 版面闸 & 交付闸 ---")
    if out.suffix.lower() == ".pdf":
        cmd = [sys.executable, str(scripts_dir / "qa_pdf.py"), str(out), "--lang", lang]
        if cfg.get("fonts"):
            cmd += ["--fonts", str(cfg["fonts"])]
        if xelatex_log and xelatex_log.exists():
            cmd += ["--log", str(xelatex_log)]
        if cfg.get("qa_margin_cm") is not None:
            cmd += ["--margin-cm", str(cfg["qa_margin_cm"])]
        exempt = cfg.get("qa_exempt_pages")
        if exempt:
            exempt_str = ",".join(str(x) for x in exempt) if isinstance(exempt, list) else str(exempt)
            cmd += ["--exempt-pages", exempt_str]
        rc_layout = subprocess.run(cmd).returncode
    else:
        cmd = [sys.executable, str(scripts_dir / "qa_docx.py"), str(out), "--lang", lang]
        rc_layout = subprocess.run(cmd).returncode

    return 0 if (rc_content == 0 and rc_layout == 0) else 1


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--config", default="typeset.yaml")
    ap.add_argument("--qa", action="store_true", help="构建后串联内容闸 + 版面/交付闸")
    ap.add_argument("--preflight", action="store_true", help="构建前查字体缺字与工具")
    args = ap.parse_args()

    cfg_path = Path(args.config).resolve()
    if not cfg_path.exists():
        print(f"找不到配置 {cfg_path}（示例：templates/typeset.example.yaml）")
        return 1
    cfg = load_config(cfg_path)
    base = cfg_path.parent

    if args.preflight:
        pre = Path(__file__).parent / "preflight.py"
        r = subprocess.run([sys.executable, str(pre), cfg["source"],
                            "--fonts", cfg.get("fonts", "SimSun,SimHei,Times New Roman")],
                           cwd=str(base))
        if r.returncode != 0:
            print("预检失败，先修字体再编译")
            return r.returncode

    tmp_dir: Path | None = None
    xelatex_log: Path | None = None
    try:
        if cfg.get("citations") == "gbt":
            out, xelatex_log, tmp_dir = build_gbt(cfg, base)
        else:
            out_target = base / cfg["output"]
            out_target.parent.mkdir(parents=True, exist_ok=True)
            cmd = ["quarto", "render", str(cfg["source"]), "--to",
                   "pdf" if str(cfg["output"]).lower().endswith(".pdf") else "docx"] \
                if cfg["engine"] == "quarto" else pandoc_cmd(cfg)

            print("$ " + " ".join(cmd))
            res = subprocess.run(cmd, cwd=str(base), capture_output=True,
                                 text=True, encoding="utf-8", errors="replace")
            if res.returncode != 0:
                tail = (res.stderr or res.stdout or "")[-2000:]
                print("构建失败：\n" + tail)
                return res.returncode
            out = out_target

        if out.suffix.lower() == ".pdf":
            report_pages(out)
        elif out.suffix.lower() == ".docx":
            if cfg.get("docx_polish"):
                polisher = Path(__file__).parent / "polish_docx.py"
                if polisher.exists():
                    subprocess.run([sys.executable, str(polisher), str(out),
                                    "--in-place", "--config", str(cfg_path)], check=True)
            else:
                fixer = SKILL_DIR / "templates" / "fix_docx_tables.py"
                if fixer.exists():
                    subprocess.run([sys.executable, str(fixer), str(out)], check=False)

        print(f"\n输出 → {out}")

        if args.qa:
            return run_qa_gates(cfg, cfg_path, out, xelatex_log)
        return 0
    finally:
        if tmp_dir and tmp_dir.exists():
            shutil.rmtree(tmp_dir, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main())
