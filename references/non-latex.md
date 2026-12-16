# DOCX 路径

要出 Word 时才读。这条路径没有 LaTeX 引擎，三件事会静默失效，全靠随包的资产兜住。

## 1 失灵的两种宏

| 源写法 | PDF | DOCX 不加过滤器 |
| --- | --- | --- |
| `$\ce{Mg^2+}$` | Mg²⁺ | 原样印出 `$\ce{Mg^2+}$` |
| `\qty{1.5}{\milli\mole\per\litre}` | 1.5 mmol L⁻¹ | **整段消失，无任何警告** |

`filters/latex-macros-to-unicode.lua` 把两者改写成 Unicode。**只用在 docx**，PDF 必须保留真宏。

覆盖范围：电荷、上下标、常用单位宏（`\milli\mole\per\litre` → `mmol L⁻¹`、`\degreeCelsius` → `°C`、`\micro\gram` → `µg`）。
不覆盖：带条件的反应式、状态符号、复杂同位素。这类内容在 Word 稿里请直接手写 Unicode。

Quarto 配置：

```yaml
format:
  docx:
    reference-doc: ../templates/nature_style.docx
    filters: [../filters/latex-macros-to-unicode.lua]
```

## 2 三线表在 Word 里为什么会变成五条线

Quarto 给每个带题注的表套一层 1×1 的布局表，这层包装继承了同一个 `Table` 样式，于是顶线/底线各画两次，页面上出现五条横线。这是结构问题，不是样式没配对。

修法：渲染后跑一次

```bash
python templates/fix_docx_tables.py output/report.docx
```

脚本把"内部还嵌着表"的包装表强制无边框，只留真正的数据表走三线样式。

**顺序不能反：** `quarto render --to docx` → `fix_docx_tables.py`。先修后渲染等于没修。

## 3 参考模板

- `templates/nature_style.docx`：从 `pandoc --print-default-data-file reference.docx` 派生，再叠加 Typography。
  必须从 Pandoc 默认模板派生——**从空白 `Document()` 生成会丢掉 `Table`/`Table Caption`/`Compact`/`Bibliography` 等样式**，Pandoc 写出来时就找不到对应样式，包装表问题随之出现。
- 改 §3 的任何参数后重跑 `python templates/setup_templates.py`，脚本是唯一真源，不要手改二进制。

## 4 Word 里的中文排版（避坑清单）

- 正文字体设两套：西文 Times New Roman、中文宋体，通过 `w:rFonts` 的 `ascii`/`eastAsia` 分开设，**并且必须删除 `asciiTheme`/`hAnsiTheme`/`eastAsiaTheme`/`cstheme`**，否则 Microsoft Word 会无视 `ascii`/`eastAsia`，把标题渲染成 `Aptos Display` + `等线 Light（DengXian-Light）`。
- 段落首行缩进用**字符**单位（`w:firstLineChars="200"`），不要用磅值——换字号后磅值会错位；同时**必须显式给 `Heading 1..9` 与题注设 `w:firstLine="0" w:firstLineChars="0"`**，仅设 `first_line_indent = Cm(0)` 不会清掉继承自 `Normal` 的 `firstLineChars="200"`，会导致所有标题向右缩进 2 字符。
- **图片防与图题跨页分离**：图在上、图题在下，必须给**包含图片的段落设 `keep_with_next = True`**（表题在上，给表题设 `keep_with_next = True`），否则极易出现“图留上一页、图题孤悬下一页顶”。
- **表格固定列宽**：`python-docx` 仅设 `col.width` 往往无效，必须同时写 `<w:tblLayout w:type="fixed"/>`、`w:tblW`、`w:tblGrid/gridCol` 与每格 `w:tcW`，并按内容宽度与最长不可断英文 token 加权分配（不要硬编码首列宽度导致英文单词被劈断）。
- 封面信息栏用居中双列无框表（标签右对齐 + 内容居中下划线），不要用全角空格在居中段落拼冒号对齐。
- 以上五项已全部集成进 `scripts/polish_docx.py`（在 `typeset.yaml` 配 `docx_polish: ...` 由 `build.py` 自动调用）。
- 导出 PDF 时勾选"嵌入字体"，否则评审机上中文变方框（课程交付建议直接用 `build.py` 走 XeLaTeX 另出矢量 PDF，不要只依赖 Word 导出）。

## 5 交付闸

```bash
python scripts/qa_docx.py output/report.docx
```

它查的是 Word 稿特有、肉眼最容易漏的几件事：

| 检查 | 为什么值得查 |
| --- | --- |
| 纸张 A4 | Pandoc 的默认参考文档**不写 page size**，Word 会退回 Letter。导出 PDF 后整份变美式纸张 |
| 页边距 | 同上，默认 1 英寸，不是中文报告的 2.2–2.5cm |
| 中英文字体分设 | 只设 `ascii` 不设 `eastAsia`，中文会掉回宋体的系统替代字 |
| 表格无竖线 | `fix_docx_tables.py` 之后仍有 `insideV/left/right` 就是没修干净 |
| 题注有样式 | 有表无题注，或题注被写成正文 |
| 插图 ≥300dpi | 截图贴进来的图往往只有 96dpi |

实测提醒：`templates/nature_style.docx` 早期版本确实没写纸张和边距，闸门一跑就露了；
现已由 `setup_templates.py` 显式写入 A4 + 2.2/2.5cm。

肉眼仍需过一遍：表是不是三线、题注有没有跟着表走。
