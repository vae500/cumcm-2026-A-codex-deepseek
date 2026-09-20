"""交付自检：确认资料整理阶段的全部产出存在、可解析、且关键数值可独立复算。

同时记录源文件（PDF / DOC / 各 xlsx）的 SHA256，便于后续核对未被改动。
本脚本只读取，不写入任何产出文件（结果打印到 stdout 并写入 环境检查/交付自检.json）。
"""

import hashlib
import json
import sys
from pathlib import Path

import openpyxl

ROOT = Path(__file__).resolve().parents[2]
RES = ROOT / "2-解题" / "资料"
ENV = ROOT / "2-解题" / "环境检查"
A_DIR = ROOT / "1-赛题" / "CUMCM2026Problems" / "A题"

checks = []


def check(name: str, ok: bool, detail: str = "") -> bool:
    checks.append({"项目": name, "通过": bool(ok), "详情": detail})
    return bool(ok)


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


# ---------- 1. 交付文件存在且非空 ----------
deliverables = [
    RES / "题目全文.txt",
    RES / "题目全文_布局版.txt",
    RES / "题目全文_提取元信息.json",
    RES / "论文格式原文.txt",
    RES / "论文格式_提取元信息.json",
    RES / "资料清单.json",
    RES / "附件1_完整数据.json",
    RES / "附件2_完整数据.json",
    RES / "需求清单.md",
]
for path in deliverables:
    check(
        f"存在且非空: {path.name}",
        path.exists() and path.stat().st_size > 0,
        f"{path.stat().st_size} 字节" if path.exists() else "缺失",
    )

# ---------- 2. JSON 可解析 ----------
parsed = {}
for name in (
    "题目全文_提取元信息.json",
    "论文格式_提取元信息.json",
    "资料清单.json",
    "附件1_完整数据.json",
    "附件2_完整数据.json",
):
    try:
        parsed[name] = json.loads((RES / name).read_text(encoding="utf-8-sig"))
        check(f"JSON 可解析: {name}", True)
    except Exception as exc:  # noqa: BLE001
        check(f"JSON 可解析: {name}", False, f"{type(exc).__name__}: {exc}")

# ---------- 3. 附件1 时域独立复算 ----------
wb = openpyxl.load_workbook(A_DIR / "附件" / "附件1.xlsx", data_only=True)
ws = wb["Sheet1"]
t1 = [ws.cell(row=r, column=1).value for r in range(2, ws.max_row + 1)]
steps1 = sorted({t1[i + 1] - t1[i] for i in range(len(t1) - 1)})
wb.close()
check("附件1 起始 t=0 s", t1[0] == 0, str(t1[0]))
check("附件1 结束 t=14400 s", t1[-1] == 14400, str(t1[-1]))
check("附件1 步长唯一=60 s", steps1 == [60], str(steps1))
check("附件1 时间点数=241", len(t1) == 241, str(len(t1)))
check(
    "附件1 覆盖 4 h",
    abs((t1[-1] - t1[0]) / 3600 - 4.0) < 1e-9,
    f"{(t1[-1] - t1[0]) / 3600} h",
)

# ---------- 4. 附件2 末端半径独立复算 ----------
wb = openpyxl.load_workbook(A_DIR / "附件" / "附件2.xlsx", data_only=True)
ws = wb["Sheet1"]
rad = [(ws.cell(row=r, column=1).value, ws.cell(row=r, column=2).value)
       for r in range(2, ws.max_row + 1)]
wb.close()
check("附件2 末端半径=1.198 cm", rad[-1][1] == 1.198, str(rad[-1][1]))
check("附件2 末端时刻=259200 s", rad[-1][0] == 259200, str(rad[-1][0]))
check("附件2 起始半径=2 cm", rad[0][1] == 2, str(rad[0][1]))

# ---------- 5. 清单与全量导出的一致性 ----------
if "资料清单.json" in parsed and "附件1_完整数据.json" in parsed:
    man = parsed["资料清单.json"]
    a1 = parsed["附件1_完整数据.json"]
    check("全量导出 附件1 行数=241", a1["数据行数"] == 241, str(a1["数据行数"]))
    check(
        "全量导出 附件1 表头",
        a1["表头"] == ["时间", "温度", "水分浓度"],
        str(a1["表头"]),
    )
    check(
        "清单与导出 附件1 末值一致",
        a1["数据"][-1]["时间"] == man["附件1_时域"]["结束时刻_s"],
        f'{a1["数据"][-1]["时间"]} vs {man["附件1_时域"]["结束时刻_s"]}',
    )
    a2 = parsed["附件2_完整数据.json"]
    check("全量导出 附件2 行数=145", a2["数据行数"] == 145, str(a2["数据行数"]))
    check(
        "清单与导出 附件2 末端半径一致",
        a2["数据"][-1]["半径"] == man["附件2_末端半径"]["末端半径_cm"],
        f'{a2["数据"][-1]["半径"]} vs {man["附件2_末端半径"]["末端半径_cm"]}',
    )
    check("清单 文件数=6", len(man["文件"]) == 6, str(len(man["文件"])))
    sheets = {f["文件名"]: [s["名称"] for s in f["工作表"]] for f in man["文件"]}
    check("result1 工作表=温度/水分浓度",
          sheets.get("result1.xlsx") == ["温度", "水分浓度"], str(sheets.get("result1.xlsx")))
    check("result3 工作表=Sheet1",
          sheets.get("result3.xlsx") == ["Sheet1"], str(sheets.get("result3.xlsx")))
    check("四个模板均无公式",
          all(not s["含公式"] for f in man["文件"] if f["文件名"].startswith("result")
              for s in f["工作表"]), "")

# ---------- 6. PDF 提取结果包含关键公式片段 ----------
pdf_text = (RES / "题目全文.txt").read_text(encoding="utf-8")
# 注意：PDF 提取出的公式用 Unicode 数学斜体（𝐶 / 𝑇 / 𝜌）和 U+2212 减号，
# 因此这里必须按实际码位匹配，不能用 ASCII。
MATH_C = "\U0001d436"   # 𝐶 数学斜体大写 C
for frag in (
    "−0.89",        # −0.89
    "−0.45",        # −0.45
    "−3850",        # −3850
    f"{MATH_C} + 1",
    "2.4 × 10−3",
    "7 × 10−9",
    "4.2 × 10−4",
):
    check(f"题目全文含公式片段 {frag!r}", frag in pdf_text)

# PDF 文本用数学斜体而非 ASCII，这一点必须被记录下来
check("题目全文使用数学斜体 𝐶 (U+1D436)", "\U0001d436" in pdf_text)
check("题目全文使用 U+2212 减号", "−" in pdf_text)
if "资料清单.json" in parsed:
    cs = parsed["资料清单.json"].get("题目全文_文本规范")
    check("清单含题目全文_文本规范", bool(cs))
    if cs:
        check(
            "文本规范记录了数学斜体 𝐶",
            any(i["码位"] == "U+1D436" for i in cs["非ASCII非汉字字符"]),
        )

# ---------- 7. DOC 提取结果关键内容 ----------
doc_text = (RES / "论文格式原文.txt").read_text(encoding="utf-8")
for frag in ("承  诺  书", "编 号 专 用 页", "摘要专用页", "不超过30页"):
    check(f"论文格式原文含 {frag!r}", frag in doc_text)

# ---------- 8. 源文件哈希（未被改动，供后续核对）----------
sources = [
    A_DIR / "A题.pdf",
    A_DIR / "附件" / "附件1.xlsx",
    A_DIR / "附件" / "附件2.xlsx",
    A_DIR / "附件" / "附件3" / "result1.xlsx",
    A_DIR / "附件" / "附件3" / "result2.xlsx",
    A_DIR / "附件" / "附件3" / "result3.xlsx",
    A_DIR / "附件" / "附件3" / "result4.xlsx",
    ROOT / "1-赛题" / "CUMCM2026Problems" / "format2026.doc",
]
hashes = {}
for path in sources:
    h = sha256(path)
    hashes[str(path.relative_to(ROOT)).replace("\\", "/")] = h
    check(f"源文件存在: {path.name}", path.exists(), h[:16])

passed = sum(1 for c in checks if c["通过"])
total = len(checks)
report = {
    "检查项总数": total,
    "通过": passed,
    "失败": total - passed,
    "全部通过": passed == total,
    "检查明细": checks,
    "源文件SHA256": hashes,
}
ENV.mkdir(parents=True, exist_ok=True)
(ENV / "交付自检.json").write_text(
    json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
)

for c in checks:
    if not c["通过"]:
        print(f"[失败] {c['项目']} :: {c['详情']}")
print(f"通过 {passed}/{total}")
print(f"自检报告: {ENV / '交付自检.json'}")
sys.exit(0 if passed == total else 1)
