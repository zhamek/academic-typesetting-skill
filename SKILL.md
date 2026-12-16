---
name: academic-typesetting
description: 学术文档的排版与交付引擎——单一 Markdown 源出 PDF/DOCX，管字体字号、三线表、图表题注、浮动体位置、CJK 断行与参考文献样式，并用三关 QA 脚本量测交付质量。不管 PPTX（交由 nature-paper2ppt）。触发：排版/论文/报告/三线表/PDF/DOCX/学位论文/课程报告/中文排版。
---

# 学术排版引擎

管"把内容生产成能交付的文件"，不管"内容从哪来"。

## 0 分工——先确认该不该我出场

| 请求 | 归属 |
| --- | --- |
| 写/改正文、摘要、引言、投稿信、开题 | nature-writing |
| 英文润色、句式、投稿前自审 | nature-polishing |
| 数据图怎么画（柱状/热图/森林图/面板） | nature-figure |
| 黑白矢量示意图、位点图 | figkit-bw-figure |
| 论文转汇报幻灯片（PPTX） | nature-paper2ppt |
| **已有内容排成可交付的 PDF/DOCX** | **本 skill** |

同时被触发时不重复劳动：让 nature-* 出文字，本 skill 只负责落地成文件。

## 1 六条硬规则

1. **先量，后改。** 任何版面判断都要经过 `编译 → 渲染成图 → 量 → 动手`。只看 `.tex` 猜版面必错。
2. **字体字号显式声明。** 正文 Times New Roman + 宋体，标题黑体，等宽 Consolas。不依赖任何默认。
3. **编号交给环境。** LaTeX 里用 `\label`/`\ref`，Quarto 里用 `@fig-`/`@tbl-`；手写"表1"在插入新表后必错。
4. **中文正文：首行缩进 2 字符、段间距 0、行距 1.4–1.5×字高。** 西文网页式 `parskip` 不要套到中文报告上。
5. **浮动体位置是试出来的，不是设出来的。** 每页版心要接近占满（≥ 85%），大片留白算缺陷。
6. **交付前必须过闸：** 跑 `qa_pdf.py`（路径与参数见 §3），有 FAIL 不许交。

## 2 引擎与文档类选择

| 场景 | 用什么 | 理由 |
| --- | --- | --- |
| 沙箱允许 spawn、需要交叉引用 + 多格式 | **Quarto** | `@fig-`/`@tbl-` 原生编号；一份源出 pdf/docx |
| 沙箱禁止 spawn `cmd.exe`、只要 PDF | **pandoc + xelatex** | 已实测可用；编号改 `\label`/`\ref`，其余能力等价 |
| 纯中文课程报告 / 学位论文 | **ctexart / ctexbook** | 自带 `\zihao` 字号、CJK 断行、中文图表名；配 `templates/header-ctex.tex` |
| 中文高校课程论文 / 实习报告（12pt 小四） | `article` + `templates/header-course.tex` | 15/13.5/12pt 标题梯度、锁定 `\setsansfont{Arial}`、1.35 行距对齐 Word 1.5 倍 |
| 中英混排、期刊风格 | `article` + 自带 `templates/header-cn.tex` | 控制力最强 |

**字号陷阱（实测）：** `extarticle` 只认 8/9/10/11/12/14/17/20pt。写 `fontsize: 10.5pt` 会被静默忽略并退回 10pt——日志里只有一行 `Unused global option(s)`。要精确五号（10.5pt）用 ctex 的 `\zihao{5}`；否则用 article 11pt（≈ 小四偏小）并接受它不是五号。

## 3 工作循环

下文用 `$S` 指代本 skill 目录（`C:\Users\35606\.gemini\config\plugins\claude-migrated\skills\academic-typesetting`），因为脚本不在项目里。
在 PowerShell 中可先设 `$S = "C:\Users\35606\.gemini\config\plugins\claude-migrated\skills\academic-typesetting"`；`typeset.yaml` 里的 `<SKILL>` 占位符会由 `build.py` 自动展开，无需手动替换。

```powershell
# ⓪ 编译前预检：字体缺字、工具是否可得（能把"标点被吞"挡在编译前）
python "$S/scripts/preflight.py" src/report.md --fonts "SimSun,SimHei,Times New Roman"

# ① 一次配置，之后一条命令（typeset.yaml 见 templates/typeset.example.yaml）
python "$S/scripts/build.py" --config typeset.yaml --preflight   # 出文件 + 每页填充率（DOCX 自动清五条线）

#    源文件还是管道表时，先换列宽（pandoc 默认四列等宽，中文会被拉散）
python "$S/scripts/md_tables_to_latex.py" src/report.md `
    --widths 2.2,4.45,4.45,3.95 --floats H,t,H,t --write

# ② 联系表：全部页面拼一张，一眼看留白、掉页、浮动体漂移
python "$S/scripts/contact_sheet.py" output/report.pdf

# ③ 量测：PDF 与 DOCX 各有一个闸
python "$S/scripts/qa_pdf.py"  output/report.pdf  --lang zh
python "$S/scripts/qa_docx.py" output/report.docx

# ④ 对着 FAIL/WARN 改，回到 ①
```

`build.py --qa` 可以把 ① 和 ③ 连起来跑；`--preflight` 把 ⓪ 接在 ① 前面。

参考文献要 GB/T 7714（中文报告/学位论文）时，`typeset.yaml` 写 `citations: gbt`，
构建会改走 pandoc --natbib + bibtex 四遍编译；细节见 `references/cjk-typography.md` §7。

量什么、阈值多少、每种失败怎么修，见 `references/qa-gate.md`。

## 4 参考文件——按需加载，不要全读

| 文件 | 什么时候读 |
| --- | --- |
| `references/cjk-typography.md` | 定字号、缩进、标点、图表题注、三线表线宽、参考文献体系 |
| `references/nomenclature.md` | 基因/蛋白正斜体、物种名、序列分组、HGVS、化学式与单位 |
| `references/latex-pdf.md` | PDF 路径：文档类、几何、浮动体、表格列宽、原始 LaTeX 块的坑 |
| `references/non-latex.md` | 出 DOCX：lua 过滤器、参考模板、三线表修正 |
| `references/figures.md` | 插图：矢量、按印刷宽度作图、图内字体、matplotlib 陷阱 |
| `references/report-style-branches.md` | 课程/期刊/政策/技术/基金/公文分支；默认 A；先选分支再排版 |
| `references/qa-gate.md` | 每次交付前；以及版面出问题时的诊断顺序 |

同时在 `templates/`：`header-cn.tex`（单栏中文前导）、`header-course.tex`（课程论文/实习报告小四 12pt 前导）、`header-ctex.tex`（`ctexart` 五号正文前导）、`header-paper.tex`（双栏论文版式）、
`typeset.example.yaml`（构建配置模板）、`nature.csl`、DOCX 参考模板、`setup_templates.py`、
`fix_docx_tables.py`；在 `scripts/` 新增 `polish_docx.py`（Word 封面、*Theme 清除、图片防跨页与自适应三线表）；在 `filters/`：`latex-macros-to-unicode.lua`。

## 5 常见故障速查

| 症状 | 真正的原因 | 修法 |
| --- | --- | --- |
| 编译报 `Extra alignment tab` / `Misplaced \noalign` | 表格某行里有没转义的 `%`，把后半行注释掉了 | 表格内写 `\%`；`>` 直接写，别包 `$>$`（会引进数学字体） |
| 原始 LaTeX 块里出现字面星号 | markdown 斜体在 raw block 里不生效 | 用 `\textit{}` |
| 某页下方空一大块 | 一个 `[H]` 表格/图放不下，被推到下一页 | 表格改 `[!t]` 让正文填满本页；或把它前面那段导语挪到表后，让表提前几行落位 |
| 浮动体落在离引用两页远的地方 | 队列里有更大的浮动体堵着 | 先放小表后放大表；或给大表 `[!t]` 单独占页顶 |
| 图比版心宽 2–3pt，日志报 Overfull | `bbox_inches='tight'` 默认带 pad，图比画布宽一点 | `\includegraphics[width=\linewidth]` 强制贴合 |
| 图里出现无衬线数字/符号 | matplotlib 的 mathtext 回退到 DejaVu | 图内别写 `$...$`（写"二氧化碳"、`g / L`）；或设 `mathtext.fontset=custom` |
| 参考文献页码变成 `123～130 (2024 年)` | citeproc 走了中文 locale | 用 `templates/nature.csl`，它带 `<locale zh-CN>` 覆盖块，别拿官方文件覆盖 |
| 题注里"表1"与题名之间的空隙不统一 | 该空隙是 `\labelsep`，不是手打空格 | `\captionsetup{labelsep=quad}` |
| PDF 标题编号出现圆润窄数字（`LMSans10-Bold`） | 手写前导漏了 `\setsansfont{Arial}`，`\sffamily` 退回 Latin Modern Sans | 显式加 `\setsansfont{Arial}` 并用 `templates/header-course.tex` / `header-cn.tex` |
| Word 标题变成等线 Light / Aptos、或向右缩进 2 字符 | Pandoc `reference.docx` 残留 `w:*Theme` 属性；`Normal` 设了 `firstLineChars="200"` 被 Heading 继承 | 跑 `polish_docx.py`（或 `build.py` 开 `docx_polish: true`）清 `*Theme` 并显式设 `firstLineChars="0"` |
| Word 里图留在上一页、图题掉到下一页顶 | 只给表题设了 `keep_with_next`，图片段落未设 `keep_with_next` | 图片段落必须 `keep_with_next = True`（`polish_docx.py` 自动处理） |
| 同一份源既要 PDF 矢量图又要 Word 300+ dpi 位图 | Word 不支持直接嵌 `.pdf` 矢量图 | Markdown 里图片省掉扩展名，`typeset.yaml` 设 `image_ext: auto`（PDF 用 `.pdf`，DOCX 用 `.png`） |

## 6 交付版面基线（中文课程报告，唯一真源：`templates/header-course.tex`）

- A4，页边距 2.5 cm，正文小四 12pt 宋体 / Times New Roman，行距 1.35（≈ Word 1.5 倍视觉行距），首行缩进 2 字符，段间距 0
- 标题黑体 + 显式 `\setsansfont{Arial}`：一级 15pt、二级 13.5pt、三级 12pt，段前 16/12/9pt、段后 7/5/3pt
- 表：`\small` + `\arraystretch` 1.15 + 定宽 `p{}`；三线 1.5/0.75/1.5pt 无竖线；DOCX 必须 `tblLayout=fixed`、`w:cantSplit`、`w:tblHeader`、清 `*Theme`
- 图：矢量 PDF（DOCX 走 `image_ext: auto` 取 `.png`），宽度 = 版心宽，图题在下；图内字号 = 印刷字号
- 参考文献：GB/T 7714（`citations: gbt`）或 Nature 上标数字（`templates/nature.csl` 保留 `zh-CN` 覆盖）；禁止 Source Han Serif SC
- 页眉左标题右作者学号，首页不显示页眉；页脚居中页码
- 分支预设见 `profiles/*.yaml`（对齐 Branch A–G），三关质检顺序：`qa_content.py`（内容闸）→ `qa_pdf.py` / `qa_docx.py`（版面闸 → 交付闸）

数字与单位之间留 1/4 空（`135 g/L`、`531 kb`），不要写成 `135g/L`。
