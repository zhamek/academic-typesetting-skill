# Academic Typesetting — Antigravity Skill

单一 Markdown 源 → PDF / DOCX。管**生产**，不管**内容**。

写论文正文找 `nature-writing`，润色找 `nature-polishing`，数据图找 `nature-figure`，
黑白示意图找 `figkit-bw-figure`；本 skill 只负责把已有内容排成能交付的文件，并且**量给你看**。

## 它和 v1 有什么不同

v1 是一份 286 行的规范，靠模型自觉执行；它自己就写错了三处配置，而且没有任何验证手段。

v2 的判断很简单：**排版的问题只有编译、渲染、测量才能发现**。所以把规范拆成按需加载的五篇，
把"检查表"换成两个脚本，把这次实际踩到的坑（`%` 未转义、`extarticle` 不吃 10.5pt、
matplotlib 数学字体回退、浮动体掉页）固化成可执行的检查。

## 结构

```
academic-typesetting/
├── SKILL.md                     # 路由：什么时候用、六条硬规则、故障速查
├── references/                  # 按需加载，不要全读
│   ├── cjk-typography.md        # 字号、缩进、标点、题注、三线表、参考文献体系
│   ├── nomenclature.md          # 基因/蛋白正斜体、物种名、序列、HGVS、单位
│   ├── latex-pdf.md             # 文档类、几何、浮动体、列宽、原始 LaTeX 块的坑
│   ├── non-latex.md             # DOCX：lua 过滤器、参考模板、五条线修正
│   ├── figures.md               # 矢量、按印刷宽度作图、图内字体、matplotlib 陷阱
│   ├── report-style-branches.md # 课程/期刊/政策/技术/基金/公文分支选择
│   └── qa-gate.md               # 量什么、阈值、失败怎么修
├── scripts/
│   ├── build.py                 # 配置驱动构建：typeset.yaml → 文件 + 每页填充率
│   ├── qa_pdf.py                # PDF 闸：字体/页填充/越界/位图/编号/孤儿标题
│   ├── qa_docx.py               # Word 闸：纸张/边距/中英文字体/竖线/题注/图片 dpi
│   ├── preflight.py             # 编译前：字体缺字、工具是否可得
│   ├── polish_docx.py           # Word 精修：清 *Theme、标题归零缩进、防图题分离、自适应三线表
│   ├── md_tables_to_latex.py    # 管道表 → 定宽三线表（保文字，只换版式）
│   └── contact_sheet.py         # 全部页面拼一张联系表，一眼找留白
├── templates/
│   ├── header-cn.tex            # 单栏中文前导（含 \tabref/\figref）
│   ├── header-course.tex        # 课程论文/实习报告前导（小四 12pt、15/13.5/12pt 标题梯度）
│   ├── header-ctex.tex          # ctexart 纯中文前导（五号 10.5pt 基线）
│   ├── header-paper.tex         # 双栏论文版式（10pt、Noto Serif、跨栏图表）
│   ├── gbt-on.tex              # 开关：让前导加载 gbt7714（GB/T 7714 参考文献）
│   ├── typeset.example.yaml     # build.py 的配置模板
│   ├── academic-header.tex      # 西文/英文布局变体
│   ├── nature.csl               # Nature 风；带 zh-CN locale 覆盖块
│   ├── nature_style.docx        # DOCX 参考模板
│   ├── setup_templates.py       # 重建 DOCX 参考模板
│   └── fix_docx_tables.py       # 去掉 Word 里的"五条线"
└── filters/
    └── latex-macros-to-unicode.lua   # \ce{} / \qty{} → Unicode（仅 docx）
```

## 快速开始

```bash
# 0. 一次性的模板生成（改过 setup_templates.py 里的参数后重跑）
python templates/setup_templates.py

# 1. 配置一次，之后一条命令（等价于下面那条 pandoc）
cp templates/typeset.example.yaml <项目>/typeset.yaml   # 改 source/output/header
python scripts/build.py --config <项目>/typeset.yaml --qa

# 或者直接调 pandoc：
pandoc src/report.qmd -o output/report.pdf --pdf-engine=xelatex \
  --include-in-header=templates/header-cn.tex \
  --citeproc --bibliography=references.bib --csl=templates/nature.csl \
  --number-sections --resource-path=".;src;assets" \
  -V documentclass=article -V fontsize=11pt -V papersize=a4 \
  -V "geometry:top=2.2cm,bottom=2.2cm,left=2.5cm,right=2.5cm"

# 2. 看一眼全局
python scripts/contact_sheet.py output/report.pdf

# 3. 过闸
python scripts/qa_pdf.py output/report.pdf --lang zh
```

## 引擎选择

| 场景 | 用什么 |
| --- | --- |
| 需要交叉引用 + 多格式，环境允许 spawn | Quarto（`@fig-`/`@tbl-` 原生编号） |
| 沙箱禁止 spawn `cmd.exe`，或只要 PDF | pandoc + xelatex（编号用 `\label`/`\ref`） |
| 纯中文报告/学位论文 | `ctexart`（自带 `\zihao`、断行、中文图表名） |
| 中英混排、期刊风 | `article` + `templates/header-cn.tex` |

## 测量闸抓什么

`qa_pdf.py` 的 18 项里，最能抓到真问题的是这四个：

- **页填充率**：非末页低于 85% 就是浮动体掉页留下的洞。
- **字体回退**：出现 DejaVu / LatinModernMath，说明图里用了 mathtext 或正文里写了 `$>$`。
- **位图**：`page.get_images()` 非空，说明本该矢量的图被导成了 PNG。
- **编号连续**：表 1,2,2,4 这种跳号/重号，几乎都来自手写编号。

## 已知边界

- `qa_pdf.py` 的编号检查用"字号小于正文 / 居中短句"判断题注，极端模板（题注与正文同号同宽）可能漏检。
- 只覆盖 XeLaTeX 链；LuaLaTeX/pdflatex 的中文路径未验证。

## License

MIT。Nature 是 Springer Nature 的注册商标；本项目独立开发，与其无关联。
