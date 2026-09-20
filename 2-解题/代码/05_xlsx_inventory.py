"""生成 A 题附件与结果模板的资料清单。

产出（全部 UTF-8）：
  2-解题/资料/资料清单.json        —— 每个工作表的名称、行列、表头、首尾有效数据、
                                     数值范围、缺失值、空白单元格表示方式
  2-解题/资料/附件1_完整数据.json   —— 附件1 全部数据，供独立核验
  2-解题/资料/附件2_完整数据.json   —— 附件2 全部数据，供独立核验

只读取源文件，不写入、不修改任何 xlsx。
"""

import json
import platform
import sys
from datetime import datetime, timezone
from pathlib import Path

import openpyxl
from openpyxl.utils import get_column_letter

ROOT = Path(__file__).resolve().parents[2]
A_DIR = ROOT / "1-赛题" / "CUMCM2026Problems" / "A题"
ATTACH = A_DIR / "附件"
TPL = ATTACH / "附件3"
OUT_DIR = ROOT / "2-解题" / "资料"

TARGETS = [
    {"文件名": "附件1.xlsx", "路径": ATTACH / "附件1.xlsx", "角色": "题目数据：烘干初期烘房温度与水分浓度"},
    {"文件名": "附件2.xlsx", "路径": ATTACH / "附件2.xlsx", "角色": "题目数据：烘干过程中药材半径"},
    {"文件名": "result1.xlsx", "路径": TPL / "result1.xlsx", "角色": "问题1结果模板"},
    {"文件名": "result2.xlsx", "路径": TPL / "result2.xlsx", "角色": "问题2结果模板"},
    {"文件名": "result3.xlsx", "路径": TPL / "result3.xlsx", "角色": "问题3结果模板"},
    {"文件名": "result4.xlsx", "路径": TPL / "result4.xlsx", "角色": "问题4结果模板"},
]

ELLIPSIS = "…"  # 模板中用于表示“以下省略”的字符


def cell_style_note(cell) -> dict:
    """记录空白/占位单元格的呈现方式，用于说明模板的输出格式。"""
    border = cell.border
    has_border = any(
        getattr(border, side) is not None and getattr(border, side).style
        for side in ("left", "right", "top", "bottom")
    )
    fill = cell.fill
    fill_rgb = None
    if fill is not None and fill.fill_type not in (None, "none"):
        fill_rgb = getattr(fill.start_color, "rgb", None)
    return {
        "number_format": cell.number_format,
        "has_border": bool(has_border),
        "fill_type": getattr(fill, "fill_type", None),
        "fill_rgb": fill_rgb,
    }


def analyse_sheet(ws_values, ws_formulas, sheet_name: str) -> dict:
    """汇总单个工作表的结构信息。"""
    max_row = ws_values.max_row or 0
    max_col = ws_values.max_column or 0

    # 表头：第一行非空内容
    header_cells = []
    if max_row >= 1:
        for col in range(1, max_col + 1):
            v = ws_values.cell(row=1, column=col).value
            header_cells.append(v)

    # 逐列统计
    columns = []
    missing_total = 0
    for col in range(1, max_col + 1):
        letter = get_column_letter(col)
        values = []          # (row, value) 非空；第 1 行是表头，不计入数据
        blanks = []          # 数据区内的空单元格行号
        types = set()
        for row in range(2, max_row + 1):
            v = ws_values.cell(row=row, column=col).value
            if v is None or (isinstance(v, str) and v.strip() == ""):
                blanks.append(row)
                continue
            values.append((row, v))
            types.add(type(v).__name__)

        numeric = [v for _, v in values if isinstance(v, (int, float)) and not isinstance(v, bool)]
        ellipsis_rows = [r for r, v in values if v == ELLIPSIS]

        col_info = {
            "列": letter,
            "表头": header_cells[col - 1] if col - 1 < len(header_cells) else None,
            "非空单元格数": len(values),
            "数值单元格数": len(numeric),
            "数据类型": sorted(types),
            "首个有效值": (
                {"单元格": f"{letter}{values[0][0]}", "行号": values[0][0], "值": values[0][1]}
                if values else None
            ),
            "末个有效值": (
                {"单元格": f"{letter}{values[-1][0]}", "行号": values[-1][0], "值": values[-1][1]}
                if values else None
            ),
            "有效数据行区间": [values[0][0], values[-1][0]] if values else None,
            "数值范围": (
                {"最小": min(numeric), "最大": max(numeric)} if numeric else None
            ),
            "使用范围内空白单元格数": len(blanks),
            "省略号占位行号": ellipsis_rows,
        }
        columns.append(col_info)
        missing_total += len(blanks)

    # 首尾有效数据行
    first_data_row = None
    last_data_row = None
    for row in range(2, max_row + 1):
        vals = [ws_values.cell(row=row, column=c).value for c in range(1, max_col + 1)]
        if any(v is not None and v != "" for v in vals):
            if first_data_row is None:
                first_data_row = row
            last_data_row = row

    def row_values(row):
        if row is None:
            return None
        return {
            "行号": row,
            "单元格": [ws_values.cell(row=row, column=c).value for c in range(1, max_col + 1)],
        }

    # 省略号占位单元格及空白单元格样式（模板输出格式的关键）
    ellipsis_cells = []
    blank_cells = []
    for row in range(1, max_row + 1):
        for col in range(1, max_col + 1):
            cell = ws_formulas.cell(row=row, column=col)
            if cell.value == ELLIPSIS:
                ellipsis_cells.append(
                    {"单元格": cell.coordinate, "值": ELLIPSIS, **cell_style_note(cell)}
                )
            elif cell.value is None:
                blank_cells.append({"单元格": cell.coordinate, **cell_style_note(cell)})

    formulas = [
        {"单元格": c.coordinate, "公式": c.value}
        for row in ws_formulas.iter_rows(min_row=1, max_row=max_row)
        for c in row
        if isinstance(c.value, str) and c.value.startswith("=")
    ]

    return {
        "名称": sheet_name,
        "维度": ws_values.dimensions,
        "行数": max_row,
        "列数": max_col,
        "合并单元格": [str(r) for r in ws_values.merged_cells.ranges],
        "含公式": bool(formulas),
        "公式": formulas,
        "表头": {"行号": 1, "内容": header_cells},
        "列": columns,
        "首行有效数据": row_values(first_data_row),
        "末行有效数据": row_values(last_data_row),
        "有效数据行数": (
            last_data_row - first_data_row + 1 if first_data_row is not None else 0
        ),
        "缺失值合计": missing_total,
        "省略号占位单元格": ellipsis_cells,
        "空白单元格": blank_cells[:50],
        "空白单元格总数": len(blank_cells),
    }


def analyse_file(target: dict) -> dict:
    path = target["路径"]
    wb_val = openpyxl.load_workbook(path, data_only=True)
    wb_frm = openpyxl.load_workbook(path, data_only=False)
    sheets = []
    for name in wb_val.sheetnames:
        sheets.append(analyse_sheet(wb_val[name], wb_frm[name], name))
    wb_val.close()
    wb_frm.close()
    return {
        "文件名": target["文件名"],
        "内容": target["角色"],
        "相对路径": str(path.relative_to(ROOT)).replace("\\", "/"),
        "绝对路径": str(path),
        "文件大小字节": path.stat().st_size,
        "工作表数量": len(sheets),
        "工作表": sheets,
    }


def export_full_array(target: dict, out_path: Path) -> dict:
    """把工作表导出为「表头 + 对象数组」，便于独立核验。"""
    wb = openpyxl.load_workbook(target["路径"], data_only=True)
    ws = wb[wb.sheetnames[0]]
    header = [ws.cell(row=1, column=c).value for c in range(1, (ws.max_column or 0) + 1)]
    rows = []
    for row in range(2, (ws.max_row or 0) + 1):
        vals = [ws.cell(row=row, column=c).value for c in range(1, len(header) + 1)]
        if all(v is None for v in vals):
            continue
        rows.append({str(h): v for h, v in zip(header, vals)})
    wb.close()
    payload = {
        "来源文件": target["文件名"],
        "工作表": wb.sheetnames[0],
        "表头": header,
        "数据行数": len(rows),
        "数据": rows,
    }
    out_path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    return {"输出": out_path.name, "行数": len(rows), "表头": header}


def analyse_pdf_charset() -> dict:
    """题目全文.txt 里的非 ASCII 字符（PDF 公式用的是数学斜体，不是 ASCII）。

    这一步很关键：GPT 若按 ASCII 字符串匹配公式（如 "C + 1"）会全部落空。
    """
    import unicodedata

    text = (OUT_DIR / "题目全文.txt").read_text(encoding="utf-8")
    counts = {}
    for ch in text:
        if ord(ch) < 128:
            continue
        if "一" <= ch <= "鿿":      # CJK 汉字
            continue
        counts[ch] = counts.get(ch, 0) + 1

    items = []
    for ch, n in sorted(counts.items(), key=lambda kv: -kv[1]):
        try:
            name = unicodedata.name(ch)
        except ValueError:
            name = "UNNAMED"
        items.append(
            {
                "字符": ch,
                "码位": f"U+{ord(ch):04X}",
                "次数": n,
                "Unicode名称": name,
                "类别": "数学斜体" if "MATHEMATICAL ITALIC" in name else "标点/符号",
            }
        )

    return {
        "说明": (
            "题目全文.txt 由 PDF 直接提取，公式中的变量使用 Unicode 数学斜体字母，"
            "减号是 U+2212 而非 ASCII 连字符。按 ASCII 字符串检索公式会失败，"
            "解析时需先做字符规范化（见 需求清单.md 第 3 节的 ASCII 转写）。"
        ),
        "非ASCII非汉字字符": items,
        "ASCII转写对照": {
            "ρ": "rho", "c_p": "cp", "k": "k", "D": "D", "C": "C", "T": "T",
            "U+2212 −": "ASCII '-'",
            "U+2219 ∙ / U+00B7 ·": "ASCII '*'",
            "U+00D7 ×": "ASCII '*'",
            "U+1D436 𝐶": "C", "U+1D437 𝐷": "D", "U+1D447 𝑇": "T",
            "U+1D70C 𝜌": "rho", "U+1D450 𝑐": "c", "U+1D45D 𝑝": "p", "U+1D458 𝑘": "k",
        },
    }


def main() -> int:
    OUT_DIR.mkdir(parents=True, exist_ok=True)

    files = [analyse_file(t) for t in TARGETS]

    # --- 附件1 时域分析 ---
    a1 = next(f for f in files if f["文件名"] == "附件1.xlsx")
    a1s = a1["工作表"][0]
    t_col = a1s["列"][0]
    t_min = t_col["数值范围"]["最小"]
    t_max = t_col["数值范围"]["最大"]
    # 直接按全部相邻点重算步长，而不是只靠首尾两个值
    wb = openpyxl.load_workbook(ATTACH / "附件1.xlsx", data_only=True)
    ws = wb["Sheet1"]
    times = [ws.cell(row=r, column=1).value for r in range(2, ws.max_row + 1)]
    diffs = sorted({times[i + 1] - times[i] for i in range(len(times) - 1)})
    wb.close()

    a1_time = {
        "起始时刻_s": t_min,
        "结束时刻_s": t_max,
        "覆盖时长_h": round((t_max - t_min) / 3600.0, 4),
        "时间点数": len(times),
        "步长_s": diffs if len(diffs) > 1 else diffs[0],
        "步长唯一": len(diffs) == 1,
        "说明": (
            "附件1 只覆盖烘干最初 0~{0} s（0~{1} h），步长 {2} s。".format(
                t_max, round((t_max - t_min) / 3600.0, 4), diffs[0] if len(diffs) == 1 else "不唯一"
            )
        ),
    }

    # --- 附件2 末端半径 ---
    a2 = next(f for f in files if f["文件名"] == "附件2.xlsx")
    a2s = a2["工作表"][0]
    wb = openpyxl.load_workbook(ATTACH / "附件2.xlsx", data_only=True)
    ws = wb["Sheet1"]
    rad_rows = [
        (ws.cell(row=r, column=1).value, ws.cell(row=r, column=2).value)
        for r in range(2, ws.max_row + 1)
    ]
    wb.close()
    r_diffs = sorted({rad_rows[i + 1][0] - rad_rows[i][0] for i in range(len(rad_rows) - 1)})
    a2_radius = {
        "起始半径_cm": rad_rows[0][1],
        "末端半径_cm": rad_rows[-1][1],
        "末端时刻_s": rad_rows[-1][0],
        "末端时刻_h": round(rad_rows[-1][0] / 3600.0, 4),
        "半径最小值_cm": a2s["列"][1]["数值范围"]["最小"],
        "半径最大值_cm": a2s["列"][1]["数值范围"]["最大"],
        "时间点数": len(rad_rows),
        "步长_s": r_diffs if len(r_diffs) > 1 else r_diffs[0],
        "说明": (
            "附件2 给出 {0} 个时间点的半径，从 {1} cm 收缩到 {2} cm；"
            "末个时间点 {3} s（{4} h）对应半径 {2} cm，"
            "其后如需继续计算必须给出半径外推假设。".format(
                len(rad_rows),
                rad_rows[0][1],
                rad_rows[-1][1],
                rad_rows[-1][0],
                round(rad_rows[-1][0] / 3600.0, 4),
            )
        ),
    }

    # --- 模板空白表达方式 ---
    templates = [f for f in files if f["文件名"].startswith("result")]
    tpl_notes = []
    for f in templates:
        for s in f["工作表"]:
            tpl_notes.append(
                {
                    "文件": f["文件名"],
                    "工作表": s["名称"],
                    "维度": s["维度"],
                    "表头": s["表头"]["内容"],
                    "省略号占位单元格": [c["单元格"] for c in s["省略号占位单元格"]],
                    "空白单元格总数": s["空白单元格总数"],
                    "含公式": s["含公式"],
                }
            )

    # --- 附件1/2 全量导出 ---
    exports = [
        export_full_array(TARGETS[0], OUT_DIR / "附件1_完整数据.json"),
        export_full_array(TARGETS[1], OUT_DIR / "附件2_完整数据.json"),
    ]

    manifest = {
        "生成时间": datetime.now(timezone.utc).astimezone().isoformat(),
        "工作目录": str(Path.cwd()),
        "解释器": sys.executable,
        "Python版本": sys.version.split()[0],
        "平台": platform.platform(),
        "数据来源目录": str(A_DIR),
        "文件": files,
        "附件1_时域": a1_time,
        "附件2_末端半径": a2_radius,
        "题目全文_文本规范": analyse_pdf_charset(),
        "模板空白表达方式": {
            "摘要": (
                "模板只给出表头、3 行示例时间和 1 行省略号占位行，"
                "真正的结果单元格全部为空（无公式、无填充），"
                "需要用真实数值覆盖并向下/向右扩展到题目要求的完整网格。"
            ),
            "逐表": tpl_notes,
            "省略号字符": ELLIPSIS,
            "省略号含义": "表示“按规律继续”，不是数值，正式提交前必须被真实数据行替换。",
        },
        "完整数据导出": exports,
        "未写入任何源文件": True,
    }

    out = OUT_DIR / "资料清单.json"
    out.write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    print(f"已写出 {out}")
    for e in exports:
        print(f"已写出 {e['输出']} 行数={e['行数']} 表头={e['表头']}")
    print(f"附件1 时域: {a1_time['起始时刻_s']}~{a1_time['结束时刻_s']} s "
          f"步长={a1_time['步长_s']} 点数={a1_time['时间点数']}")
    print(f"附件2 末端半径: {a2_radius['末端半径_cm']} cm @ {a2_radius['末端时刻_s']} s")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
