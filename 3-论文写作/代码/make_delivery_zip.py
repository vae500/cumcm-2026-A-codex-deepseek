"""任务015：制作最终支撑材料压缩包 3-论文写作/最终稿/支撑材料.zip。

原则
  * 只打包**已验收**的产物：result1~4.xlsx（011 已验收）、求解/验证/导出/绘图代码、
    复现所需原始输入（官方附件 xlsx 与提取后的 JSON）、当前验证记录、AI 工具使用详情.pdf。
  * 保持与工作区一致的相对目录结构：解压后 2-解题/代码/求解/*.py 仍能按
    parents[2]/资料、parents[2]/结果 找到输入，3-论文写作/代码/make_figures.py 同理。
  * 不打包：__pycache__、node_modules、自动化/审核/进度、会话、缓存、预览 PNG、
    一次性中间脚本与历史快照。
  * 写入确定性 ZIP（固定时间戳、条目排序），便于逐字节复现与 CRC 校验。

用法：python make_delivery_zip.py
产出：3-论文写作/最终稿/支撑材料.zip
"""

import hashlib
import json
import sys
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
OUT_DIR = ROOT / "3-论文写作" / "最终稿"
ZIP_PATH = OUT_DIR / "支撑材料.zip"
README = OUT_DIR / "包内运行说明.md"
STATE = ROOT / "2-解题" / "自动化" / "state.json"

SOLVE = ROOT / "2-解题" / "代码" / "求解"
EXPORT = ROOT / "2-解题" / "代码" / "交付"
DATA = ROOT / "2-解题" / "资料"
RES = ROOT / "2-解题" / "结果"
VER = ROOT / "2-解题" / "验证"
ATT = ROOT / "1-赛题" / "CUMCM2026Problems" / "A题" / "附件"

SOLVE_FILES = ["common_io.py", "cylinder_fv.py", "problem4_shrinking.py",
               "run_problem1.py", "run_problem2.py", "run_problem3.py",
               "run_problem4.py", "grid_study.py", "summarise_results.py",
               "time_accuracy.py", "validate.py", "verify_boundary.py",
               "verify_problem4.py", "verify_piecewise_iface.py",
               "check_deliverables.py", "record_hashes.py"]
EXPORT_FILES = ["01_prepare_json.py", "02_build_result_workbooks.mjs",
                "03_verify_excel.py", "04_render_previews.mjs"]
VER_FILES = ["交付自检.json", "边界修订验证.json", "问题4验证.json",
             "分段接口回归.json", "哈希登记.json", "Excel交付自检.json",
             "时间精度.json", "数值验证.json", "网格收敛.json"]
MODEL_FILES = ["模型说明.md", "问题4模型说明.md"]

# 复现输入：脚本按相对路径实际读取的文件（打包时必须齐全）
REQUIRED_INPUTS = [
    DATA / "附件1_完整数据.json", DATA / "附件2_完整数据.json",
    ATT / "附件1.xlsx", ATT / "附件2.xlsx",
    VER / "问题4验证.json", VER / "边界修订验证.json",
] + [RES / f"问题{i}" / f"result{i}_raw.npz" for i in (1, 2, 3, 4)]


def sha256(p: Path) -> str:
    h = hashlib.sha256()
    with p.open("rb") as f:
        for c in iter(lambda: f.read(1 << 20), b""):
            h.update(c)
    return h.hexdigest()


def read_json(p: Path):
    return json.loads(Path(p).read_text(encoding="utf-8"))


def content_list():
    """返回 [(压缩包内路径, 源文件路径)]，按压缩包内路径排序。"""
    items = [("运行说明.md", README),
             ("AI工具使用详情.pdf", ROOT / "3-论文写作" / "支撑材料" / "AI工具使用详情.pdf")]
    for n in SOLVE_FILES:
        items.append((f"2-解题/代码/求解/{n}", SOLVE / n))
    for n in EXPORT_FILES:
        items.append((f"2-解题/代码/交付/{n}", EXPORT / n))
    items.append(("2-解题/代码/05_xlsx_inventory.py", ROOT / "2-解题" / "代码"
                  / "05_xlsx_inventory.py"))
    for n in ("附件1_完整数据.json", "附件2_完整数据.json"):
        items.append((f"2-解题/资料/{n}", DATA / n))
    items.append(("2-解题/结果/结果摘要.json", RES / "结果摘要.json"))
    for i in (1, 2, 3, 4):
        d = RES / f"问题{i}"
        for f in sorted(d.iterdir()):
            if f.suffix == ".json" or f.name.endswith("_raw.npz"):
                items.append((f"2-解题/结果/问题{i}/{f.name}", f))
        items.append((f"2-解题/结果/正式Excel/result{i}.xlsx",
                      RES / "正式Excel" / f"result{i}.xlsx"))
    for n in VER_FILES:
        items.append((f"2-解题/验证/{n}", VER / n))
    for n in MODEL_FILES:
        items.append((f"2-解题/模型/{n}", ROOT / "2-解题" / "模型" / n))
    items.append(("3-论文写作/代码/make_figures.py", HERE / "make_figures.py"))
    for n in ("附件1.xlsx", "附件2.xlsx"):
        items.append((f"1-赛题/CUMCM2026Problems/A题/附件/{n}", ATT / n))
    # 附件3 是官方结果模板，03_verify_excel.py 需要它做表头/工作表名对照
    for i in (1, 2, 3, 4):
        items.append((f"1-赛题/CUMCM2026Problems/A题/附件/附件3/result{i}.xlsx",
                      ATT / "附件3" / f"result{i}.xlsx"))
    return sorted(items)


def main() -> int:
    problems = []
    if not README.exists():
        problems.append(f"缺少 {README.name}")
    items = content_list()
    for arc, src in items:
        if not src.exists():
            problems.append(f"缺文件: {src}")
    for p in REQUIRED_INPUTS:
        if not (p.exists() and p.stat().st_size > 0):
            problems.append(f"复现输入缺失或为空: {p}")

    # 四个 Excel 必须与 state.json 登记的已验收哈希一致
    reg = read_json(STATE)["approved_results"]["a-excel-delivery"]["hashes"]
    excel_ok = {}
    for rel, want in reg.items():
        if not rel.endswith(".xlsx"):
            continue
        p = ROOT / "2-解题" / rel
        got = sha256(p) if p.exists() else None
        excel_ok[rel] = (got == want)
        if got != want:
            problems.append(f"Excel 与登记哈希不符: {rel}")

    # 论文大小限额（≤20 MB）
    paper = OUT_DIR / "A题论文.docx"
    paper_mb = paper.stat().st_size / 2**20 if paper.exists() else 0
    if paper_mb > 20:
        problems.append(f"论文超过 20 MB: {paper_mb:.2f} MB")

    if problems:
        for p in problems:
            print("[失败]", p)
        return 1

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    fixed_time = (2026, 9, 19, 0, 0, 0)
    with zipfile.ZipFile(ZIP_PATH, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as z:
        for arc, src in items:
            zi = zipfile.ZipInfo(arc, date_time=fixed_time)
            zi.compress_type = zipfile.ZIP_DEFLATED
            zi.external_attr = 0o644 << 16
            z.writestr(zi, src.read_bytes())

    with zipfile.ZipFile(ZIP_PATH) as z:
        bad_crc = z.testzip()
        n = len(z.namelist())
        raw = sum(i.file_size for i in z.infolist())
        comp = sum(i.compress_size for i in z.infolist())

    zip_mb = ZIP_PATH.stat().st_size / 2**20
    print(f"已生成: {ZIP_PATH}")
    print(f"  条目 {n} 个；解压后 {raw/2**20:.2f} MB，压缩后 {zip_mb:.2f} MB")
    print(f"  论文 {paper_mb:.2f} MB；CRC 校验 ", "通过" if bad_crc is None else f"失败 {bad_crc}")
    print(f"  Excel 与登记哈希一致: {all(excel_ok.values())} ({len(excel_ok)} 项)")
    return 0 if bad_crc is None and zip_mb <= 20 else 1


if __name__ == "__main__":
    raise SystemExit(main())
