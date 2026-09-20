"""任务011 独立验证：重读生成的 XLSX，与源 raw、模板和论文表 1~6 逐项对比。

产出 2-解题/验证/Excel交付自检.json。

检查内容
  * 源文件（模板 xlsx、raw npz）读取前后的 SHA256 与修改时间
  * 每个工作表：工作表名与顺序、表头、行列数、时间列、数值列
  * 逐单元格全量对比（完整精度浮点相等）
  * 数值格式：结果列 0.0000、时间列 0
  * 单元格类型必须是数值（不是文本），且无 "nan"/"NaN" 文本
  * Q4：固定半径列按 valid 掩码留空（None），末列药材表面 = C_surface
  * 抽样与论文表 1~6 核对
"""

import hashlib
import json
from pathlib import Path

import numpy as np
import openpyxl

BASE = Path(__file__).resolve().parents[3]
RES = BASE / "2-解题" / "结果"
OUT = RES / "正式Excel"
TPL = BASE / "1-赛题" / "CUMCM2026Problems" / "A题" / "附件" / "附件3"
AUX = OUT / "辅助"

HDR_TIME = "时间\\到药材中心的距离"
RADII = [round(0.1 * i, 1) for i in range(21)]
FMT_VALUE = "0.0000"
FMT_TIME = "0"

result = {"说明": "任务011 正式 Excel 交付自检（独立重读 XLSX 与源数据全量对比）"}


def sha256(p: Path) -> str:
    h = hashlib.sha256()
    with p.open("rb") as fh:
        for c in iter(lambda: fh.read(1 << 20), b""):
            h.update(c)
    return h.hexdigest()


def num(v):
    """单元格值必须是数值类型（int/float），不是文本。"""
    return isinstance(v, (int, float)) and not isinstance(v, bool)


# ---------------- 1) 源文件哈希与时间戳 ----------------
srcs = [TPL / f"result{i}.xlsx" for i in range(1, 5)] + \
       [RES / f"问题{i}" / f"result{i}_raw.npz" for i in range(1, 5)]
src_info = {}
for p in srcs:
    src_info[str(p.relative_to(BASE)).replace("\\", "/")] = {
        "sha256": sha256(p),
        "字节": p.stat().st_size,
        "mtime": p.stat().st_mtime,
    }
manifest = json.loads((AUX / "_manifest.json").read_text(encoding="utf-8"))
pre = manifest["源文件SHA256_读取前"]
result["源文件"] = {
    "本项目只读": True,
    "读取前哈希_由准备脚本记录": pre,
    "验证时哈希": {k: v["sha256"] for k, v in src_info.items()
                   if k.endswith(".npz")},
    "raw未被修改": all(
        pre[k] == src_info[k]["sha256"]
        for k in pre if k in src_info),
    "模板文件": {k: v for k, v in src_info.items() if k.endswith("result1.xlsx")
                 or k.endswith("result2.xlsx") or k.endswith("result3.xlsx")
                 or k.endswith("result4.xlsx")},
}

# ---------------- 2) 逐工作表全量对比 ----------------
JOBS = [
    ("result1.xlsx", "问题1", "result1", [("温度", "T"), ("水分浓度", "C")]),
    ("result2.xlsx", "问题2", "result2", [("温度", "T"), ("水分浓度", "C")]),
    ("result3.xlsx", "问题3", "result3", [("Sheet1", "C")]),
    ("result4.xlsx", "问题4", "result4", [("Sheet1", "C")]),
]

checks = []


def chk(name, ok, detail=""):
    checks.append({"项目": name, "通过": bool(ok), "详情": str(detail)})
    return bool(ok)


files_report = []
for fname, prob, rawstem, sheets in JOBS:
    wb_out = openpyxl.load_workbook(OUT / fname)
    wb_tpl = openpyxl.load_workbook(TPL / fname)
    d = np.load(RES / prob / f"{rawstem}_raw.npz")
    t_all, mat = d["t"], d["C"] if "C" in sheets[0][1] else d["T"]
    info = {"文件": fname, "问题": prob,
            "工作表_模板": wb_tpl.sheetnames, "工作表_交付": wb_out.sheetnames,
            "工作表名一致": wb_tpl.sheetnames == wb_out.sheetnames}
    chk(f"{fname} 工作表名与顺序沿用模板",
        info["工作表名一致"], wb_out.sheetnames)

    is_q4 = rawstem == "result4"
    n_cols = len(RADII) + 1 + (1 if is_q4 else 0)   # 时间 + 半径 + (表面)
    expected_header = [HDR_TIME] + RADII + (["药材表面"] if is_q4 else [])

    # 时间行：Q1/Q2 去掉 t=0
    keep = [i for i, tt in enumerate(t_all) if not (prob in ("问题1", "问题2")
                                                    and float(tt) == 0.0)]
    t_exp = t_all[keep]
    n_rows = len(keep)

    for sheet_name, key in sheets:
        ws = wb_out[sheet_name]
        src_mat = d[key]
        sub = {"工作表": sheet_name, "键": key}
        sub["行数"] = ws.max_row - 1
        sub["列数"] = ws.max_column
        chk(f"{fname}[{sheet_name}] 行数={n_rows}",
            sub["行数"] == n_rows, sub["行数"])
        chk(f"{fname}[{sheet_name}] 列数={n_cols}",
            sub["列数"] == n_cols, sub["列数"])

        # 表头
        hdr = [ws.cell(row=1, column=c).value for c in range(1, n_cols + 1)]
        sub["表头"] = hdr
        chk(f"{fname}[{sheet_name}] 表头首列沿用模板",
            hdr[0] == HDR_TIME, repr(hdr[0]))
        chk(f"{fname}[{sheet_name}] 表头径向列展开为 0~2.0",
            all(abs(float(hdr[1 + j]) - RADII[j]) < 1e-12 for j in range(21)),
            str(hdr[1:4]) + "..." + str(hdr[-1:]))
        if is_q4:
            chk(f"{fname}[{sheet_name}] 末列表头为药材表面",
                hdr[-1] == "药材表面", repr(hdr[-1]))

        # 时间列
        t_got = np.array([ws.cell(row=r, column=1).value
                          for r in range(2, n_rows + 2)], dtype=float)
        sub["时间_首末"] = [float(t_got[0]), float(t_got[-1])]
        chk(f"{fname}[{sheet_name}] 时间列数值且与 raw 一致",
            bool(np.array_equal(t_got, t_exp)), f"{t_got[:3]} .. {t_got[-3:]}")
        chk(f"{fname}[{sheet_name}] 时间列格式为 0",
            all(ws.cell(row=r, column=1).number_format == FMT_TIME
                for r in (2, n_rows // 2 + 2, n_rows + 1)), "")

        # 数值主体：逐单元格
        bad_val, bad_type, bad_fmt, blanks = [], [], [], 0
        valid = d["valid"] if is_q4 else None
        for ri, si in enumerate(keep):
            for j in range(21):
                cell = ws.cell(row=ri + 2, column=2 + j)
                v = cell.value
                if is_q4 and not bool(valid[si, j]):
                    if v is not None:
                        bad_val.append((ri + 2, 2 + j, v, "应为空"))
                    blanks += 1
                    continue
                exp = float(src_mat[si, j])
                if not num(v):
                    bad_type.append((ri + 2, 2 + j, v))
                elif float(v) != exp:
                    bad_val.append((ri + 2, 2 + j, v, exp))
                if cell.number_format != FMT_VALUE:
                    bad_fmt.append((ri + 2, 2 + j, cell.number_format))
        sub["域外空白单元格数"] = blanks
        sub["数值不符数"] = len(bad_val)
        sub["类型非数值数"] = len(bad_type)
        sub["格式不符数"] = len(bad_fmt)
        sub["数值不符样例"] = bad_val[:5]
        chk(f"{fname}[{sheet_name}] 数值全量一致（完整精度）",
            len(bad_val) == 0, bad_val[:3])
        chk(f"{fname}[{sheet_name}] 单元格均为数值类型",
            len(bad_type) == 0, bad_type[:3])
        chk(f"{fname}[{sheet_name}] 结果列格式均为 {FMT_VALUE}",
            len(bad_fmt) == 0, bad_fmt[:3])

        if is_q4:
            chk(f"{fname}[{sheet_name}] 域外共 {blanks} 格留空",
                blanks == int((~d["valid"]).sum()), blanks)
            # 表面列
            surf_bad = []
            for ri, si in enumerate(keep):
                v = ws.cell(row=ri + 2, column=23).value
                if not num(v) or float(v) != float(d["C_surface"][si]):
                    surf_bad.append((ri + 2, v))
            sub["表面列不符数"] = len(surf_bad)
            chk(f"{fname}[{sheet_name}] 药材表面列与 C_surface 一致",
                len(surf_bad) == 0, surf_bad[:3])

        # 无 NaN 文本
        nan_txt = []
        for ri in range(1, n_rows + 2):
            for c in range(1, n_cols + 1):
                v = ws.cell(row=ri, column=c).value
                if isinstance(v, str) and v.strip().lower() in ("nan", "none", "#n/a"):
                    nan_txt.append((ri, c, v))
        chk(f"{fname}[{sheet_name}] 无 NaN/None 文本单元格",
            len(nan_txt) == 0, nan_txt[:3])

        info.setdefault("工作表", []).append(sub)

    files_report.append(info)
    wb_out.close()
    wb_tpl.close()

result["文件"] = files_report

# ---------------- 3) 抽样与论文表 1~6 核对 ----------------
tbl_report = []


# 用重读工作簿逐表核对（表1/2→result1，表3/4→result2，表5→result3，表6→result4）
def build_lookup(file, sheet, t_list):
    wb = openpyxl.load_workbook(OUT / file)
    ws = wb[sheet]
    idx = {}
    for r in range(2, ws.max_row + 1):
        idx[round(float(ws.cell(row=r, column=1).value), 6)] = r
    return wb, ws, idx


TABLE_JOBS = [
    ("表1", "问题1", "表1_温度.json", "result1.xlsx", "温度", True),
    ("表2", "问题1", "表2_水分浓度.json", "result1.xlsx", "水分浓度", True),
    ("表3", "问题2", "表3_温度.json", "result2.xlsx", "温度", True),
    ("表4", "问题2", "表4_水分浓度.json", "result2.xlsx", "水分浓度", True),
    ("表5", "问题3", "表5_水分浓度.json", "result3.xlsx", "Sheet1", False),
    ("表6", "问题4", "表6_水分浓度.json", "result4.xlsx", "Sheet1", False),
]

for tag, prob, jf, xf, sheet, _ in TABLE_JOBS:
    j = json.loads((RES / prob / jf).read_text(encoding="utf-8"))
    wb, ws, idx = build_lookup(xf, sheet, None)
    bad, n = [], 0
    for row in j["行"]:
        ts = float(row.get("时间_s", row.get("时间")))
        r = idx.get(round(ts, 6))
        if r is None:
            bad.append({"原因": "时间点不在 Excel 中", "时间_s": ts})
            continue
        if "各半径单元格" in row:                       # 表6
            pairs = [(c["到中心距离_cm"], c["水分浓度_未四舍五入"])
                     for c in row["各半径单元格"] if c["在域内"]]
            pairs.append(("表面", row["表面_水分浓度_未四舍五入"]))
        elif "水分浓度_未四舍五入" in row:               # 表5
            pairs = list(zip(row["到中心距离_cm"], row["水分浓度_未四舍五入"]))
        else:                                           # 表1~表4
            pairs = list(zip(j["列_到药材中心的距离_cm"], row["值"]))
        for rc, raw in pairs:
            col = 23 if rc == "表面" else 2 + RADII.index(round(float(rc), 1))
            v = ws.cell(row=r, column=col).value
            n += 1
            if v is None or abs(float(v) - float(raw)) > 1e-12:
                bad.append({"时间_s": ts, "半径": rc, "表": raw, "excel": v})
    wb.close()
    tbl_report.append({"表": tag, "问题": prob, "核对单元格数": n,
                       "不一致": bad[:5], "一致": len(bad) == 0})
    chk(f"{tag} 与 Excel 全量核对一致", len(bad) == 0, bad[:3])

result["表格抽样核对"] = tbl_report

# ---------------- 4) 终点与关键值 ----------------
q3 = json.loads((RES / "问题3" / "摘要.json").read_text(encoding="utf-8"))
q4 = json.loads((RES / "问题4" / "摘要.json").read_text(encoding="utf-8"))
result["终点"] = {
    "问题3_正式终点_s": q3["烘干结束时间_s"],
    "问题4_正式终点_s": q4["烘干结束时间_s"],
    "问题3_raw末行时间_s": float(np.load(RES / "问题3" / "result3_raw.npz")["t"][-1]),
    "问题4_raw末行时间_s": float(np.load(RES / "问题4" / "result4_raw.npz")["t"][-1]),
}
chk("问题3 Excel 末行时间=正式终点 206913",
    bool(abs(result["终点"]["问题3_raw末行时间_s"] - 206913.0) < 1e-9), "")
chk("问题4 Excel 末行时间=正式终点 183928",
    bool(abs(result["终点"]["问题4_raw末行时间_s"] - 183928.0) < 1e-9), "")

# ---------------- 5) 汇总 ----------------
result["检查项总数"] = len(checks)
result["通过"] = sum(1 for c in checks if c["通过"])
result["全部通过"] = result["通过"] == len(checks)
result["检查明细"] = checks
result["显示与精度说明"] = (
    "结果列显示格式为 0.0000，但单元格保存的是完整精度浮点值；"
    "因此四位小数显示不等于四位精度。Q4 结束行中心列显示 0.1500，"
    "其未舍入值仍严格小于 0.15（严格判据用原值）。"
)
result["实际限制"] = [
    "本自检用 openpyxl 读取导出后的 xlsx 做数值/格式/类型比对；"
    "未在 Microsoft Excel 中打开验证，因此不覆盖 Excel 原生渲染与重算行为。",
    "模板原表头为压缩表示（0,0.1,0.2,…,2），本交付按要求展开为 21 个径向列；"
    "result4 末列按模板语义保留文本「药材表面」。",
    "时间列显示格式取 0（整数秒），结果列取 0.0000；两者均为数值类型。",
    "Q4 固定半径列在 valid 掩码为假时留空（空单元格），未写 NaN 文本、未用 0 代替。",
]

# ---------------- 6) 预览与源模板时间戳 ----------------
prev_report = AUX / "_preview_report.json"
if prev_report.exists():
    result["预览"] = json.loads(prev_report.read_text(encoding="utf-8"))["预览"]
    result["预览说明"] = ("每表头部 A1:<末列>6 与末尾 6 行，scale=2；"
                          "用于核查裁切与科学计数显示。")
else:
    result["预览"] = []
    result["预览说明"] = "未生成预览。"

import datetime
result["源模板时间戳"] = {
    f"result{i}.xlsx": datetime.datetime.fromtimestamp(
        (TPL / f"result{i}.xlsx").stat().st_mtime).strftime("%Y-%m-%d %H:%M:%S")
    for i in range(1, 5)
}

out_path = BASE / "2-解题" / "验证" / "Excel交付自检.json"
out_path.parent.mkdir(parents=True, exist_ok=True)
out_path.write_text(json.dumps(result, ensure_ascii=False, indent=1) + "\n",
                    encoding="utf-8")

for c in checks:
    if not c["通过"]:
        print(f"[失败] {c['项目']} :: {c['详情']}")
print(f"通过 {result['通过']}/{result['检查项总数']}")
print(f"已写出 {out_path}")
raise SystemExit(0 if result["全部通过"] else 1)
