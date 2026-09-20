"""论文 DOCX 的样式与排版工具（供 build_docx.py 使用）。"""

import json
from pathlib import Path

from docx import Document
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_LINE_SPACING
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt, RGBColor

import omml as E

ROOT = Path(__file__).resolve().parents[2]
RES = ROOT / "2-解题" / "结果"
SOLVE = ROOT / "2-解题" / "代码" / "求解"
FIG = ROOT / "3-论文写作" / "图表"
OUT = ROOT / "3-论文写作" / "草稿" / "A题论文初稿.docx"

BLACK = RGBColor(0, 0, 0)
HDR_FILL = "1F4E79"
HDR_TEXT = RGBColor(0xFF, 0xFF, 0xFF)
ROW_FILL = "EEF3F9"
BORDER = "D9D9D9"
SONG, HEI, MONO = "宋体", "黑体", "Consolas"

CENTER = WD_ALIGN_PARAGRAPH.CENTER


def L(p):
    return json.loads(Path(p).read_text(encoding="utf-8"))


# ---------------------------------------------------------------- 文档与样式
def new_doc() -> Document:
    doc = Document()
    for s in doc.sections:
        s.page_width, s.page_height = Cm(21.0), Cm(29.7)
        s.left_margin = s.right_margin = Cm(2.5)
        s.top_margin = s.bottom_margin = Cm(2.5)

    st = doc.styles["Normal"]
    st.font.name = SONG
    st.font.size = Pt(10.5)
    st.font.color.rgb = BLACK
    st._element.rPr.rFonts.set(qn("w:eastAsia"), SONG)
    pf = st.paragraph_format
    pf.line_spacing_rule = WD_LINE_SPACING.MULTIPLE
    pf.line_spacing = 1.3
    pf.space_after = Pt(0)

    # 页脚中部页码（自第 1 页起连续编号）
    fp = doc.sections[0].footer.paragraphs[0]
    fp.alignment = CENTER
    run = fp.add_run()
    run.font.name = "Times New Roman"
    run.font.size = Pt(9)
    fld = OxmlElement("w:fldSimple")
    fld.set(qn("w:instr"), "PAGE")
    run._r.addnext(fld)
    return doc


def set_font(run, name=SONG, size=10.5, bold=False, color=BLACK):
    run.font.name = name
    run.font.size = Pt(size)
    run.font.bold = bold
    run.font.color.rgb = color
    run._element.rPr.rFonts.set(qn("w:eastAsia"), name)


def para(doc, text="", size=10.5, name=SONG, bold=False, align=None,
         indent_chars=2.0, space_before=0, space_after=0, line=1.3, color=BLACK):
    p = doc.add_paragraph()
    pf = p.paragraph_format
    pf.line_spacing = line
    pf.space_before = Pt(space_before)
    pf.space_after = Pt(space_after)
    if align is not None:
        p.alignment = align
    if indent_chars:
        pf.first_line_indent = Pt(size * indent_chars)
    if text:
        set_font(p.add_run(text), name, size, bold, color)
    return p


def h1(doc, text):
    # keep_with_next：避免标题被孤零零留在页脚，正文从次页才开始
    p = para(doc, text, size=14, name=HEI, bold=True, indent_chars=0,
             space_before=12, space_after=6, line=1.25)
    p.paragraph_format.keep_with_next = True
    return p


def h2(doc, text):
    p = para(doc, text, size=11.5, name=HEI, bold=True, indent_chars=0,
             space_before=8, space_after=4, line=1.25)
    p.paragraph_format.keep_with_next = True
    return p


def caption(doc, text, before=4, after=8):
    return para(doc, text, size=9.5, align=CENTER, indent_chars=0,
                space_before=before, space_after=after, line=1.1)


def equation(doc, inner, number=None):
    p = doc.add_paragraph()
    p.alignment = CENTER
    p.paragraph_format.space_before = Pt(4)
    p.paragraph_format.space_after = Pt(4)
    p.paragraph_format.line_spacing = 1.2
    E.add_math(p, inner)
    if number:
        set_font(p.add_run("　　(" + number + ")"), SONG, 10.5)
    return p


def numbered(doc, items, size=10.5):
    """带“1. 粗体小标题 + 说明”的条目列表。"""
    for i, it in enumerate(items, 1):
        p = doc.add_paragraph()
        pf = p.paragraph_format
        pf.line_spacing = 1.3
        pf.left_indent = Pt(size * 2)
        set_font(p.add_run(f"{i}. "), SONG, size)
        if isinstance(it, tuple):
            set_font(p.add_run(it[0]), SONG, size, bold=True)
            set_font(p.add_run(it[1]), SONG, size)
        else:
            set_font(p.add_run(it), SONG, size)


def figure(doc, name, cap, width_cm=15.0):
    p = doc.add_paragraph()
    p.alignment = CENTER
    p.paragraph_format.space_before = Pt(6)
    p.paragraph_format.space_after = Pt(2)
    p.add_run().add_picture(str(FIG / name), width=Cm(width_cm))
    caption(doc, cap, before=2, after=8)


# ---------------------------------------------------------------- 表格
def _borders(cell):
    tcPr = cell._tc.get_or_add_tcPr()
    bs = OxmlElement("w:tcBorders")
    for edge in ("top", "left", "bottom", "right"):
        e = OxmlElement("w:" + edge)
        e.set(qn("w:val"), "single")
        e.set(qn("w:sz"), "6")
        e.set(qn("w:color"), BORDER)
        bs.append(e)
    tcPr.append(bs)


def _shade(cell, fill):
    tcPr = cell._tc.get_or_add_tcPr()
    shd = OxmlElement("w:shd")
    shd.set(qn("w:val"), "clear")
    shd.set(qn("w:fill"), fill)
    tcPr.append(shd)


def cell_text(cell, text, size=9, bold=False, align=CENTER, color=BLACK):
    cell.text = ""
    p = cell.paragraphs[0]
    p.alignment = align
    p.paragraph_format.line_spacing = 1.15
    p.paragraph_format.space_before = Pt(1.5)
    p.paragraph_format.space_after = Pt(1.5)
    set_font(p.add_run(str(text)), SONG, size, bold, color)
    cell.vertical_alignment = 1


def _row_flags(tr, header=False):
    """行级属性：cantSplit 防止单行被拆裂。

    注意两点（均经实测）：
      1. `w:keepNext` **不是** `w:trPr` 的合法子元素，写在这里会被 Word 忽略；
         要让整张表不跨页，必须在**行内各段落的 pPr** 上设 keepNext，
         见 `_keep_row_with_next`。
      2. `w:tblHeader`（跨页重复表头）会干扰上述 keepNext 链：实测表 2 仍被
         拆成「第 6 页只有表头、第 7 页重复表头 + 数据」。本论文所有表格都在
         一页内，不需要重复表头，故不再设置该属性。
    """
    trPr = tr._tr.get_or_add_trPr()
    trPr.append(OxmlElement("w:cantSplit"))


def _keep_row_with_next(tr):
    """把该行所有单元格段落设为「与下段同页」，从而整表尽量不被拆开。"""
    for c in tr.cells:
        for p in c.paragraphs:
            p.paragraph_format.keep_with_next = True


def _widths(t, widths):
    if not widths:
        return
    for j, w in enumerate(widths):
        for r in t.rows:
            r.cells[j].width = Cm(w)


def make_table(doc, header, rows, widths=None, size=9, hdr_size=9,
               break_before=False):
    t = doc.add_table(rows=1, cols=len(header))
    t.alignment = WD_TABLE_ALIGNMENT.CENTER
    t.autofit = False
    _row_flags(t.rows[0], header=True)
    for j, htxt in enumerate(header):
        c = t.rows[0].cells[j]
        cell_text(c, htxt, hdr_size, True, color=HDR_TEXT)
        _shade(c, HDR_FILL)
        _borders(c)
    for i, row in enumerate(rows):
        tr = t.add_row()
        _row_flags(tr)
        for j, v in enumerate(row):
            c = tr.cells[j]
            cell_text(c, v, size)
            if i % 2 == 1:
                _shade(c, ROW_FILL)
            _borders(c)
    # 注意：cell_text 会重建段落，必须**在填完所有单元格之后**再设 keepNext，
    # 否则先前设置的段落属性会被清掉（曾导致表头行与数据行被拆到两页）。
    for i, tr in enumerate(t.rows):
        if i < len(t.rows) - 1:
            _keep_row_with_next(tr)
    if break_before:
        # 与 make_table_2hdr 同理：实测 keepNext 链不足以让整表同页，
        # 对会在页底留下孤立表头的表改用强制分页。
        for c in t.rows[0].cells:
            for pp in c.paragraphs:
                pp.paragraph_format.page_break_before = True
    _widths(t, widths)
    return t


def make_table_2hdr(doc, corner, span, subs, rows, widths, size=9,
                     break_before=False):
    """两行表头：左上角竖跨两行，右上角横跨各子列。

    break_before=True 时让整表从新页开始（在首行段落上设 pageBreakBefore）。
    经验：keepNext 链在「两行表头 → 首行数据」处不被 Word 采纳，
    会把表头单独留在上一页；此时只能用分页控制保证整表同页。
    """
    n = 1 + len(subs)
    t = doc.add_table(rows=2, cols=n)
    t.alignment = WD_TABLE_ALIGNMENT.CENTER
    t.autofit = False
    for r in t.rows:
        _row_flags(r, header=True)
    a = t.cell(0, 0).merge(t.cell(1, 0))
    b = t.cell(0, 1).merge(t.cell(0, n - 1))
    cell_text(a, corner, size, True, color=HDR_TEXT)
    cell_text(b, span, size, True, color=HDR_TEXT)
    for j, s in enumerate(subs, start=1):
        cell_text(t.cell(1, j), s, size, True, color=HDR_TEXT)
    for r in t.rows:
        for c in r.cells:
            _shade(c, HDR_FILL)
            _borders(c)
    for i, row in enumerate(rows):
        tr = t.add_row()
        _row_flags(tr)
        for j, v in enumerate(row):
            c = tr.cells[j]
            cell_text(c, v, size)
            if i % 2 == 1:
                _shade(c, ROW_FILL)
            _borders(c)
    for i, tr in enumerate(t.rows):
        if i < len(t.rows) - 1:
            _keep_row_with_next(tr)
    if break_before:
        # 必须在填完单元格之后再设，否则 cell_text 重建段落会清掉该属性
        for c in t.rows[0].cells:
            for pp in c.paragraphs:
                pp.paragraph_format.page_break_before = True
    _widths(t, widths)
    return t


def f4(x):
    return "—" if x is None else f"{x:.4f}"
