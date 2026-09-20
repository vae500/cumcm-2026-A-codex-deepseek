"""生成支撑材料《AI 工具使用详情》DOCX 并导出 PDF。

依据：全国大学生数学建模竞赛人工智能工具使用规定（2026 年试行），
要求支撑材料中的 PDF 写明：工具名称与版本、使用目的与环节、
主要提示方式与使用过程、对 AI 输出的采纳与人工修改核验情况。
只记录本项目**实际发生过**的工具与流程，不编造型号、对话或记录。

用法：python make_ai_statement.py
产出：3-论文写作/支撑材料/AI工具使用详情.docx 与 .pdf
"""

import sys
from pathlib import Path

from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_LINE_SPACING
from docx.oxml.ns import qn
from docx.shared import Cm, Pt, RGBColor

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

ROOT = HERE.parents[1]
OUT_DIR = ROOT / "3-论文写作" / "支撑材料"
DOCX = OUT_DIR / "AI工具使用详情.docx"
PDF = OUT_DIR / "AI工具使用详情.pdf"

BLACK = RGBColor(0, 0, 0)
SONG, HEI = "宋体", "黑体"


def set_font(run, name=SONG, size=10.5, bold=False):
    run.font.name = name
    run.font.size = Pt(size)
    run.font.bold = bold
    run.font.color.rgb = BLACK
    run._element.rPr.rFonts.set(qn("w:eastAsia"), name)


def para(doc, text="", size=10.5, name=SONG, bold=False, align=None,
         indent=2.0, before=0, after=0, line=1.35):
    p = doc.add_paragraph()
    pf = p.paragraph_format
    pf.line_spacing = line
    pf.space_before = Pt(before)
    pf.space_after = Pt(after)
    if align is not None:
        p.alignment = align
    if indent:
        pf.first_line_indent = Pt(size * indent)
    if text:
        set_font(p.add_run(text), name, size, bold)
    return p


def h1(doc, text):
    return para(doc, text, size=13, name=HEI, bold=True, indent=0,
                before=10, after=4)


def bullet(doc, text, size=10.5):
    p = doc.add_paragraph()
    pf = p.paragraph_format
    pf.line_spacing = 1.35
    pf.left_indent = Pt(size * 2)
    set_font(p.add_run("· " + text), SONG, size)
    return p


def build() -> None:
    doc = Document()
    for s in doc.sections:
        s.page_width, s.page_height = Cm(21.0), Cm(29.7)
        s.left_margin = s.right_margin = Cm(2.5)
        s.top_margin = s.bottom_margin = Cm(2.5)
    st = doc.styles["Normal"]
    st.font.name = SONG
    st.font.size = Pt(10.5)
    st._element.rPr.rFonts.set(qn("w:eastAsia"), SONG)
    st.paragraph_format.line_spacing_rule = WD_LINE_SPACING.MULTIPLE
    st.paragraph_format.space_after = Pt(0)

    para(doc, "AI 工具使用详情", size=16, name=HEI, bold=True,
         align=WD_ALIGN_PARAGRAPH.CENTER, indent=0, after=4)
    para(doc, "（2026 年高教社杯全国大学生数学建模竞赛 A 题支撑材料）",
         size=10.5, align=WD_ALIGN_PARAGRAPH.CENTER, indent=0, after=10)

    para(doc, "一、生成式模型的使用方式与可核查标识")
    bullet(doc, "Codex（GPT）：承担本项目的任务规划、任务派发、返工判断与独立验收"
                "（审核），不直接产出论文文字、代码或图表。其派发、返工与验收记录见 "
                "2-解题/自动化/state.json 与 2-解题/审核/。本项目未记录其所用模型的"
                "具体版本，故不在此声称。")
    bullet(doc, "Claude Code：作为执行侧，调用 DeepSeek API 完成资料提取、"
                "求解代码编写与调试、数值自检、图表绘制与论文初稿撰写。"
                "该会话在启动日志中记录的模型标识为 deepseek-flash[1m]，"
                "会话 ID 记录于 2-解题/自动化/state.json。")
    bullet(doc, "上述两项均为需要联网调用的生成式服务。本论文的正文文字、求解代码与"
                "图表由 Claude Code 调用 DeepSeek API 产出，Codex（GPT）负责规划与"
                "审核；全部输出经本项目分阶段复核后采纳，复核方式见第五节。")

    para(doc, "二、非生成式软件工具")
    bullet(doc, "Microsoft Word（COM 自动化）：只读方式提取赛题包内 format2026.doc "
                "全文；将生成的 DOCX 导出为 PDF 以便逐页渲染检查。"
                "Word 在本项目中只作文件格式转换与渲染，不含生成式模型，"
                "也未使用其任何联网或生成式插件。")
    bullet(doc, "内置 Python 3.12.14 与其已装库：pypdf、pdfplumber、openpyxl、"
                "python-docx、lxml、Pillow、pypdfium2；系统 Python 3.13.0 与其已装库："
                "numpy、scipy、matplotlib。这些库用于数值计算、文件读写与绘图，"
                "本身不含生成式模型。")
    bullet(doc, "未安装任何新依赖。")

    para(doc, "三、具体使用目的与环节")
    bullet(doc, "资料整理：提取题目与附录公式、附件 1/2 数据、result1~4 模板结构与"
                "format2026.doc 格式要求（对应任务 003，已独立验收）。")
    bullet(doc, "建模与求解：编写径向一维有限体积模型与时间推进程序，"
                "按附录 2/3/4 的参数分问求解（任务 004/005/006/007/008/009）。")
    bullet(doc, "数值验证：网格与时间收敛、守恒与范围检验、分段积分接口回归。")
    bullet(doc, "Excel 导出：按赛题模板导出 result1~4.xlsx 并逐单元格核对（任务 011）。")
    bullet(doc, "图表绘制：用 matplotlib 绘制论文所需的六幅图。")
    bullet(doc, "论文撰写与排版检查：起草正文、生成可编辑公式与表格，"
                "并渲染为逐页图像检查版式（任务 012/013/014）。")

    para(doc, "四、主要提示方式与使用过程")
    para(doc, "本项目采用分阶段任务描述的方式给出要求，每条任务明确输入文件、"
              "输出位置、验收要点与禁止事项；数值一律从已验收结果文件读取。"
              "以下为实际使用过的任务描述节选（原文片段）：")
    para(doc, "示例 1（资料整理阶段，节选）：“创建可重复的资料提取脚本，提取PDF全文"
              "（注意附录指数-0.89/C、-0.45/C、-3850/T及分式cp和k，必要时渲染核对）；"
              "用只读方式提取旧版DOC全文，优先已有Word COM，只关闭自己新建的Word实例，"
              "禁止关闭用户已有文档。”", indent=2.6)
    para(doc, "示例 2（问题 4 阶段，节选）：“只做问题4，不开始Word和Excel导出，"
              "不改自动化/审核/进度目录或Q1-Q3已验收结果。”", indent=2.6)
    para(doc, "示例 3（论文写作阶段，节选）：“所有详细数值从文件读取，不手工凑数……"
              "解释严格整数秒与临界根不同，显示0.1500不代表不达标……"
              "不扩展潜热争议，不编造实验验证。”", indent=2.6)

    para(doc, "五、对 AI 输出的采纳、人工修改与核验情况")
    para(doc, "本项目对 AI 输出实行分阶段复核：每个阶段完成后由 Codex（GPT）进行"
              "独立验收审核，审核步骤自行复算关键数值并核对文件哈希，记录保存在 "
              "2-解题/审核/。具体到本论文：")
    bullet(doc, "数值结果：全部取自独立验收通过的文件，本阶段未重算、未手工录入；"
                "论文中的六张表格与 result1~4.xlsx 及原始结果文件逐格一致。")
    bullet(doc, "求解与验证代码：经过多轮返工与独立复验后才用于出数。")
    bullet(doc, "论文文字与版式：由 AI 起草；在排版检查阶段发现并修正了"
                "公式符号错误（微分算子与负号）、问题 3 与问题 4 数值串用、"
                "图表编号错位、表格跨页断行，以及本说明原先把工具使用情况写错"
                "（曾误称未使用联网生成式服务）等问题，修正记录见 "
                "3-论文写作/排版检查/初稿自检.json。")
    para(doc, "需要如实说明的边界：")
    bullet(doc, "上文所说的“复核/验收”指本项目由 Codex（GPT）执行的独立审核步骤，"
                "不等于也不替代参赛队成员的人工审查；论文文字与版式仍待参赛队最终审定。")
    bullet(doc, "本工作未做任何实验验证；附件 1/2 也不是药材内部温度或含水率的实测数据，"
                "模型精度只能以数值自洽性与网格收敛性说明。")
    bullet(doc, "论文中 4 h 之后的烘房条件（50 ℃ 与 0.05 kg/kg）是假设值，"
                "不是附件观测事实。")

    para(doc, "六、与竞赛规定的对应")
    para(doc, "本说明依据《全国大学生数学建模竞赛人工智能工具使用规定（2026 年试行）》"
              "编写，逐项对应其要求的四类内容：所用 AI 工具名称与版本（第一节）、"
              "使用目的与环节（第三节）、主要提示方式与使用过程（第四节）、"
              "对 AI 输出的采纳与人工修改核验情况（第五节）；"
              "第二节另行区分非生成式软件工具。论文正文的 AI 工具使用声明"
              "置于参考文献之前。")

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    doc.save(str(DOCX))
    print("已生成:", DOCX)


def main() -> int:
    build()
    import render_docx_win as R
    ps1 = HERE / "render_docx_win.ps1"
    ok, log = R.docx_to_pdf(DOCX, PDF, ps1)
    print("[Word→PDF]", "成功" if ok else "失败")
    if not ok:
        print(log[:800])
        return 1
    print("已生成:", PDF, PDF.stat().st_size, "字节")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
