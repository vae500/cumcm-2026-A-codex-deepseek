"""最小的 OMML（Office Math Markup Language）构造器。

用途：在 python-docx 生成的 .docx 中写入**可编辑的 Word 公式对象**
（`m:oMath`），而不是把公式做成图片或纯文本，满足"公式优先可编辑"的要求。

约定：所有返回都是 XML 片段字符串；用 `add_math` 挂到段落上。
"""

from xml.sax.saxutils import escape

M_NS = 'xmlns:m="http://schemas.openxmlformats.org/officeDocument/2006/math"'


def r(text: str, italic: bool = True) -> str:
    """数学运行块。默认按数学斜体排（Word 会用数学字体处理拉丁字母）。"""
    t = escape(str(text))
    sty = "" if italic else '<m:rPr><m:sty m:val="p"/></m:rPr>'
    return f'<m:r>{sty}<m:t xml:space="preserve">{t}</m:t></m:r>'


def frac(num: str, den: str) -> str:
    return f"<m:f><m:num>{num}</m:num><m:den>{den}</m:den></m:f>"


def sup(base_xml: str, exp_xml: str) -> str:
    """上标；两个参数都是 XML 片段（纯文本请先用 r() 包装）。"""
    return f"<m:sSup><m:e>{base_xml}</m:e><m:sup>{exp_xml}</m:sup></m:sSup>"


def sub(base_xml: str, sub_xml: str) -> str:
    """下标；两个参数都是 XML 片段。"""
    return f"<m:sSub><m:e>{base_xml}</m:e><m:sub>{sub_xml}</m:sub></m:sSub>"


def subsup(base_xml: str, sub_xml: str, exp_xml: str) -> str:
    return (f"<m:sSubSup><m:e>{base_xml}</m:e><m:sub>{sub_xml}</m:sub>"
            f"<m:sup>{exp_xml}</m:sup></m:sSubSup>")


def delim(inner: str, left: str = "(", right: str = ")") -> str:
    return (f'<m:d><m:dPr><m:begChr m:val="{left}"/>'
            f'<m:endChr m:val="{right}"/></m:dPr><m:e>{inner}</m:e></m:d>')


def omath(inner: str) -> str:
    """把内容包成一个 `m:oMath` 元素（可直接 append 到 w:p）。"""
    return f"<m:oMath {M_NS}>{inner}</m:oMath>"


def add_math(paragraph, inner: str):
    """把公式挂到 python-docx 段落上，返回该段落。"""
    from docx.oxml import parse_xml
    paragraph._p.append(parse_xml(omath(inner)))
    return paragraph


M_NS_URI = "http://schemas.openxmlformats.org/officeDocument/2006/math"


def bare_text_in_math(omath_el) -> list:
    """列出 oMath 中出现在 `m:t` 之外的文本。

    Word 对数学容器（oMath / e / num / den / sub / sup / d …）里的裸文本
    会直接忽略，符号因此不显示。校验时必须按节点判断，
    不能因为 itertext() 能读出符号就认为 Word 会显示。
    """
    m_t = "{" + M_NS_URI + "}t"
    bad = []
    for node in omath_el.iter():
        if not isinstance(node.tag, str):
            continue
        if node.text and node.text.strip() and node.tag != m_t:
            bad.append(node.text.strip())
        if node.tail and node.tail.strip():
            bad.append("(tail)" + node.tail.strip())
    return bad


def iter_math(docx_path):
    """遍历 DOCX 中的全部 oMath 元素及其所属段落文本。"""
    from docx import Document
    m_omath = "{" + M_NS_URI + "}oMath"
    doc = Document(str(docx_path))
    for i, p in enumerate(doc.paragraphs):
        for el in p._p.iter(m_omath):
            yield i, p, el


# ---------------------------------------------------------------- 常用记号
# 注意：dpart / dd 的参数是**已经构造好的 XML 片段**，不能再经过 r() 转义，
# 否则嵌套的 <m:d> 之类会被二次转义成字面文本（曾因此导致公式渲染成 XML 源码）。
def dpart(expr_xml: str, var_xml: str) -> str:
    """∂expr/∂var；参数为 XML 片段，纯文本请先用 r() 包装。"""
    return frac(r("∂") + expr_xml, r("∂") + var_xml)


def dd(num_xml: str, den_text: str) -> str:
    """d(num)/d(den)：分子为 XML 片段，分母为纯文本。

    注意这里是「对 den 求 num 的导数」，不是微分算子 d/d(den) 乘在别处。
    """
    return frac(r("d") + num_xml, r("d") + r(den_text))


def _D(expr_xml: str, var: str) -> str:
    """∂expr/∂var 的简写：expr 传 XML，var 传纯文本。"""
    return dpart(expr_xml, r(var))


# ---------------------------------------------------------------- 本文用到的公式
EQ_CONT_T = (r("ρ") + r("(") + r("C") + r(")") + r("·") + sub(r("c"), r("p"))
             + r("(") + r("C") + r(")") + _D(r("T"), "t") + r(" = ")
             + frac(r("1"), r("r")) + r("·") + dpart(delim(r("r") + r("·")
             + r("k") + r("(") + r("C") + r(")") + r("·") + _D(r("T"), "r")),
                                                   r("r")))

EQ_CONT_C = (_D(r("C"), "t") + r(" = ") + frac(r("1"), r("r")) + r("·")
             + dpart(delim(r("r") + r("·") + r("D") + r("(") + r("C") + r(",")
                           + r("T") + r(")") + r("·") + _D(r("C"), "r")), r("r")))

EQ_BC = (r("r") + r(" = ") + r("R") + r(" : ") + r(" − ") + r("k") + _D(r("T"), "r")
         + r(" = ") + r("h") + delim(r("T") + r(" − ") + sub(r("T"), r("a")) + r("(")
                                     + r("t") + r(")"))
         + r(" ,   − ") + r("D") + _D(r("C"), "r") + r(" = ") + sub(r("h"), r("m"))
         + delim(r("C") + r(" − ") + sub(r("C"), r("a")) + r("(") + r("t") + r(")")))

EQ_RHO = r("ρ") + r(" = ") + r("650 + 128") + r("C")

EQ_CP = (sub(r("c"), r("p")) + r(" = ") + r("1450 + 2736") + r("·")
         + frac(r("C"), r("C") + r(" + 1")))

EQ_K = (r("k") + r(" = ") + r("0.21 + 0.38") + r("·")
        + frac(r("C"), r("C") + r(" + 1")))

EQ_D3 = (r("D") + r(" = ") + r("2.4 × ") + sup(r("10"), r("−3")) + r("·")
         + sup(r("e"), r("−0.45/") + r("C")) + r("·")
         + sup(r("e"), r("−3850/") + sub(r("T"), r("K"))))

EQ_D2 = (r("D") + r(" = ") + r("7 × ") + sup(r("10"), r("−9")) + r("·")
         + sup(r("e"), r("−0.89/") + r("C")))

EQ_D4 = (r("D") + r(" = ") + r("4.2 × ") + sup(r("10"), r("−4")) + r("·")
         + sup(r("e"), r("−0.30/") + r("C")) + r("·")
         + sup(r("e"), r("−3850/") + sub(r("T"), r("K"))))

EQ_X = r("x") + r(" = ") + frac(r("r"), r("R") + r("(") + r("t") + r(")"))

# R(t) 写法与式 9、13、14 及邻接文字统一：§3.7 内半径一律写成 R(t)。
EQ_UX = (r("D") + r("f") + r("/") + r("D") + r("t") + r(" = ")
         + _D(r("f"), "t") + r(" + ") + r("u") + _D(r("f"), "r")
         + r(" ,   ") + r("u") + r(" = ")
         + frac(r("r"), r("R") + r("(") + r("t") + r(")")) + r("·")
         + dd(r("R"), "t"))

EQ_XT = (_D(r("T"), "t") + r(" = ") + frac(r("1"), r("ρ") + r("·") + sub(r("c"), r("p"))
         + r("·") + r("x") + r("·") + sup(r("R") + r("(") + r("t") + r(")"), r("2")))
         + r("·") + dpart(delim(r("x") + r("·") + r("k") + r("·") + _D(r("T"), "x")),
                          r("x")))

EQ_XC = (_D(r("C"), "t") + r(" = ")
         + frac(r("1"), r("x") + r("·") + sup(r("R") + r("(") + r("t") + r(")"), r("2")))
         + r("·") + dpart(delim(r("x") + r("·") + r("D") + r("·") + _D(r("C"), "x")),
                          r("x")))

EQ_RHO4 = r("ρ") + r(" = ") + r("760 + 90") + r("C")
EQ_CP4 = (sub(r("c"), r("p")) + r(" = ") + r("1850 + 2150") + r("·")
          + frac(r("C"), r("C") + r(" + 1")))
EQ_K4 = (r("k") + r(" = ") + r("0.12 + 0.20") + r("·")
         + frac(r("C"), r("C") + r(" + 1")))
