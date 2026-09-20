"""任务015 最终交付自检：把「论文最终稿 + 支撑材料包」逐项核对并写出记录。

产出 3-论文写作/排版检查/最终交付自检.json

检查内容
  * 输入侧：state.json 中 a-intake / a-boundary-revision / a-excel-delivery /
    a-paper-draft 的登记哈希是否仍然一致，014 是否已批准。
  * 论文：最终稿 DOCX 的页边距/表格/插图/公式、六张表逐格与已批准 JSON 一致、
    关键数值来自对应摘要、AI 声明、页数与附录分界（自最终渲染 PDF 实测）。
  * 逐页：最终渲染的逐页目视记录覆盖全部页面，且逐页图像哈希与已全页目视检查过的
    014 渲染比对；附录源码按行在最终渲染文本中逐行检出。
  * 支撑材料包：CRC、条目与体积、逐条与工作区原件哈希一致、四个 Excel 与原件字节一致
    且可读、必要输入齐全、包内代码引用的数据文件齐全。
  * 运行入口：解压后逐个 .py 编译、求解库可导入且相对路径输入存在、
    运行说明中的命令目标文件在包内存在。

用法：python check_delivery.py
"""

import hashlib
import io
import json
import re
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

from docx import Document
from openpyxl import load_workbook
from pypdf import PdfReader

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(HERE))

import make_delivery_zip as PACK                                  # noqa: E402
import omml as E                                                  # noqa: E402

QA = ROOT / "3-论文写作" / "排版检查"
FINAL_DIR = ROOT / "3-论文写作" / "最终稿"
PAPER = FINAL_DIR / "A题论文.docx"
ZIP = FINAL_DIR / "支撑材料.zip"
README_PKG = FINAL_DIR / "包内运行说明.md"
DELIVERY_MD = FINAL_DIR / "交付说明.md"
AI_DOCX = ROOT / "3-论文写作" / "支撑材料" / "AI工具使用详情.docx"
AI_PDF = ROOT / "3-论文写作" / "支撑材料" / "AI工具使用详情.pdf"
DRAFT = ROOT / "3-论文写作" / "草稿" / "A题论文初稿.docx"
FINAL_PDF = QA / "最终稿" / "A题论文.pdf"
PAGE_REC = QA / "最终稿" / "逐页目视记录.json"
OLD_PAGES = QA
RES = ROOT / "2-解题" / "结果"
STATE = ROOT / "2-解题" / "自动化" / "state.json"
EXCEL_DIR = RES / "正式Excel"
OUT = QA / "最终交付自检.json"

PY313 = Path(r"C:\Users\vae\AppData\Local\Programs\Python\Python313\python.exe")

APPENDIX_FILES = [
    "common_io.py", "cylinder_fv.py", "problem4_shrinking.py",
    "run_problem1.py", "run_problem2.py", "run_problem3.py", "run_problem4.py",
    "verify_boundary.py", "verify_problem4.py", "verify_piecewise_iface.py",
]

checks = []


def chk(name, ok, detail=""):
    checks.append({"项目": name, "通过": bool(ok), "详情": str(detail)})
    return bool(ok)


def sha(p: Path) -> str:
    h = hashlib.sha256()
    with p.open("rb") as f:
        for c in iter(lambda: f.read(1 << 20), b""):
            h.update(c)
    return h.hexdigest()


def jload(p: Path):
    return json.loads(Path(p).read_text(encoding="utf-8"))


def norm(s: str) -> str:
    return re.sub(r"\s+", "", s)


def main() -> int:                                              # noqa: C901
    state = jload(STATE)
    ap = state.get("approved_results", {})

    # ---------------------------------------------------- 1. 输入侧已批准
    ins = {}
    for key in ("a-intake", "a-boundary-revision", "a-excel-delivery", "a-paper-draft"):
        hs = ap.get(key, {}).get("hashes", {})
        bad = []
        for rel, want in hs.items():
            # state.json 的哈希路径以 2-解题 为基准，".." 表示跳出到工作区根
            p = (ROOT / "2-解题" / rel).resolve()
            got = sha(p) if p.exists() else None
            if got != want:
                bad.append(rel)
        chk(f"{key} 登记哈希一致（{len(hs)} 项）", bool(hs) and not bad, bad[:3])
        ins[f"{key}_登记项"] = len(hs)
    t14 = state["tasks"]["014-a-paper-repair2.json"]
    chk("014 已批准且为现行 a-paper-draft",
        t14["review_status"] == "approved"
        and state["stages"]["a-paper-draft"] == "014-a-paper-repair2.json",
        t14["review_status"])
    chk("state.json 已登记 015 任务",
        state["stages"].get("a-final-delivery") == "015-a-final-delivery.json", "")

    # ---------------------------------------------------- 2. 最终稿论文
    chk("存在最终稿 3-论文写作/最终稿/A题论文.docx", PAPER.exists(), "")
    doc = Document(str(PAPER))
    sec = doc.sections[0]
    chk("A4 21.0×29.7 cm",
        abs(sec.page_width.cm - 21.0) < 0.01 and abs(sec.page_height.cm - 29.7) < 0.01,
        f"{sec.page_width.cm:.2f}×{sec.page_height.cm:.2f}")
    for nm, v in (("左", sec.left_margin.cm), ("右", sec.right_margin.cm),
                  ("上", sec.top_margin.cm), ("下", sec.bottom_margin.cm)):
        chk(f"{nm}边距 ≥ 2.5 cm", v >= 2.499, f"{v:.2f} cm")
    chk("最终稿与已批准初稿字节一致",
        sha(PAPER) == sha(DRAFT), f"{sha(PAPER)[:16]}")

    chk("页脚含页码字段（PAGE）",
        "PAGE" in doc.sections[0].footer.paragraphs[0]._p.xml, "")
    chk("全文无目录字段（TOC）", "TOC" not in doc.element.body.xml
        and "TOC" not in doc.sections[0].footer.paragraphs[0]._p.xml, "")
    chk("表 8 张、插图 6 幅、公式 18 式",
        len(doc.tables) == 8
        and len([r for r in doc.part.rels.values() if "image" in r.reltype]) == 6
        and len(list(E.iter_math(PAPER))) == 18,
        f"表{len(doc.tables)} 图"
        f"{len([r for r in doc.part.rels.values() if 'image' in r.reltype])} "
        f"式{len(list(E.iter_math(PAPER)))}")

    body = "\n".join(p.text for p in doc.paragraphs)
    apx_idx = next((i for i, p in enumerate(doc.paragraphs)
                    if p.text.strip().startswith("附录 A")), len(doc.paragraphs))
    body_core = "\n".join(p.text for p in doc.paragraphs[:apx_idx])

    # 六张表逐格与已批准 JSON 比对
    def cell(i, r, c):
        return doc.tables[i].rows[r].cells[c].text.strip()

    for idx, prob, fn in ((1, "问题1", "表1_温度.json"),
                          (2, "问题1", "表2_水分浓度.json"),
                          (3, "问题2", "表3_温度.json"),
                          (4, "问题2", "表4_水分浓度.json")):
        t = jload(RES / prob / fn)
        ok = all(cell(idx, i + 2, j + 1) == f"{r['值_四位小数'][j]:.4f}"
                 for i, r in enumerate(t["行"]) for j in range(5))
        chk(f"最终稿 {fn} 逐格与源一致", ok, f"{len(t['行'])}×5")
    t5 = jload(RES / "问题3" / "表5_水分浓度.json")
    chk("最终稿 表5 逐格与源一致",
        all(cell(5, i + 2, j + 1) == f"{r['水分浓度'][j]:.4f}"
            for i, r in enumerate(t5["行"]) for j in range(5)), "")
    t6 = jload(RES / "问题4" / "表6_水分浓度.json")
    chk("最终稿 表6 逐格与源一致（含域外破折号与表面列）",
        all(cell(6, i + 1, j + 2) == ("—" if c["水分浓度"] is None
                                      else f"{c['水分浓度']:.4f}")
            for i, r in enumerate(t6["行"])
            for j, c in enumerate(r["各半径单元格"]))
        and all(cell(6, i + 1, 7) == f"{r['表面_水分浓度']:.4f}"
                for i, r in enumerate(t6["行"])), "")

    q3 = jload(RES / "问题3" / "摘要.json")
    q4 = jload(RES / "问题4" / "摘要.json")
    key_nums = {
        "Q3 结束秒": f"{q3['maxC_at_end']:.10f}",
        "Q3 前 1 s": f"{q3['maxC_at_end_minus_1s']:.10f}",
        "Q4 结束秒（真实端点）": f"{q4['maxC_at_end_真实端点']:.10f}",
        "Q4 前 1 s": f"{q4['maxC_at_end_minus_1s_真实端点']:.10f}",
    }
    for k, v in key_nums.items():
        chk(f"最终稿正文含 {k} 未舍入值", v in body_core, v)

    # AI 声明与 AI 说明一致
    ai_doc = Document(str(AI_DOCX))
    ai_text = "\n".join(p.text for p in ai_doc.paragraphs)
    false_claim = "未使用任何需要联网的生成式服务"
    chk("正文与 AI 说明均无「未使用联网生成式服务」不实声明",
        false_claim not in body_core and false_claim not in ai_text, "")
    for who, kw in (("Codex/GPT 规划与审核", "Codex（GPT）"),
                    ("Claude Code 调用 DeepSeek API", "DeepSeek API")):
        chk(f"正文与 AI 说明均写明{who}", kw in body_core and kw in ai_text, "")
    chk("正文与 AI 说明均写明 Python/Word 非生成式工具",
        "不含生成式模型" in body_core and "不含生成式模型" in ai_text, "")
    ai_pages = [p.extract_text() or "" for p in PdfReader(str(AI_PDF)).pages]
    chk("AI 说明 PDF 页数与内容可读（2 页，含关键陈述）",
        len(ai_pages) == 2
        and all(k in "\n".join(ai_pages) for k in ("Codex（GPT）", "DeepSeek API")),
        f"{len(ai_pages)} 页")
    old = jload(QA / "初稿自检.json")
    chk("AI 说明与 014 阶段记录哈希一致（未改动）",
        old["输出"]["AI说明_sha256"] == sha(AI_DOCX)
        and old["输出"]["AI说明_pdf_sha256"] == sha(AI_PDF), "")

    # ---------------------------------------------------- 3. 渲染与逐页
    reader = PdfReader(str(FINAL_PDF))
    pages = [p.extract_text() or "" for p in reader.pages]
    n_pages = len(pages)

    def first_page(kw):
        for i, t in enumerate(pages, 1):
            if kw in t:
                return i
        return None

    first_line = pages[0].splitlines()[0] if pages else ""
    chk("摘要为首页且页面标题正确",
        "摘要" in norm(pages[0]) and "中药材热风烘干过程" in norm(pages[0]),
        first_line[:20])
    body_end = first_page("参考文献")
    apx_start = first_page("附录 A")
    chk("正文 ≤ 30 页且附录另起一页",
        body_end is not None and body_end <= 30 and apx_start == body_end + 1,
        f"正文 1–{body_end}，附录 {apx_start}–{n_pages}，共 {n_pages} 页")
    chk("电子版不含承诺书与编号专用页",
        all("编号专用页" not in t for t in pages[:3])
        and "承诺书" not in pages[0], "")

    rec = jload(PAGE_REC)
    inspected = sorted(set(rec.get("已目视页", [])))
    hashed = sorted(set(rec.get("哈希核对页", [])))
    chk("逐页目视记录写明核对方式与本轮直接目视页",
        bool(rec.get("逐页核对方式")) and bool(inspected), f"直接目视 {len(inspected)} 页")

    # 与已全页目视过的 014 渲染逐页比对图像哈希
    same = diff = missing = 0
    for i in range(1, n_pages + 1):
        a, b = QA / f"page-{i}.png", QA / "最终稿" / f"page-{i}.png"
        if not (a.exists() and b.exists()):
            missing += 1
        elif sha(a) == sha(b):
            same += 1
        else:
            diff += 1
    chk("最终渲染逐页与已全页目视的 014 渲染图像一致",
        diff == 0 and missing == 0,
        f"一致 {same}，不同 {diff}，缺 {missing}")
    covered = sorted(set(inspected) | set(hashed))
    chk("逐页核对覆盖全部最终渲染页（逐张目视 ∪ 逐页哈希比对）",
        covered == list(range(1, n_pages + 1)),
        f"覆盖 {len(covered)}/{n_pages}；直接目视 {inspected}")
    chk("逐页目视记录含确认与处置", bool(rec.get("发现问题与处置")),
        f"{len(rec.get('发现问题与处置', []))} 条；本轮新发现缺陷 "
        f"{len(rec.get('本轮新发现缺陷', []))} 项")

    # 附录源码按行检出（最终渲染）
    apx_text = norm("".join(pages[apx_start - 1:]))
    n_lines = n_miss = 0
    for name in APPENDIX_FILES:
        src = ROOT / "2-解题" / "代码" / "求解" / name
        keys = [ln.strip() for ln in src.read_text(encoding="utf-8").splitlines()
                if len(ln.strip()) >= 25 and not ln.strip().startswith("#")]
        miss = [k for k in keys if norm(k) not in apx_text]
        n_lines += len(keys)
        n_miss += len(miss)
    chk("最终渲染附录源码完整（逐行检出）", n_miss == 0,
        f"{n_lines} 行，缺 {n_miss}")

    # ---------------------------------------------------- 4. 支撑材料包
    chk("存在 3-论文写作/最终稿/支撑材料.zip", ZIP.exists(), "")
    zb = ZIP.stat().st_size
    chk("支撑材料包 ≤ 20 MB", zb <= 20 * 2**20, f"{zb/2**20:.2f} MB")
    chk("论文文件 ≤ 20 MB", PAPER.stat().st_size <= 20 * 2**20,
        f"{PAPER.stat().st_size/2**20:.2f} MB")

    z = zipfile.ZipFile(ZIP)
    chk("ZIP CRC 全部通过", z.testzip() is None, z.testzip() or "")
    names = z.namelist()
    chk("ZIP 条目无目录与缓存垃圾",
        not any(n.endswith("/") or "__pycache__" in n or "node_modules" in n
                or n.lower().endswith(".png") for n in names), len(names))

    entries = dict(PACK.content_list())
    miss_src = [a for a, s in entries.items() if a not in names]
    chk("ZIP 条目与打包清单一致", not miss_src, miss_src[:3])
    bad_src = []
    for arc, src in entries.items():
        if arc in names and z.read(arc) != src.read_bytes():
            bad_src.append(arc)
    chk("ZIP 内每个条目与工作区原件字节一致", not bad_src, bad_src[:3])

    missing_inputs = [str(p.relative_to(ROOT)) for p in PACK.REQUIRED_INPUTS
                      if not any(n.endswith(p.name) for n in names)]
    chk("复现所需输入数据齐全（附件 JSON/xlsx、raw、验证 JSON）",
        not missing_inputs, missing_inputs[:3])

    # 交付自检入口（check_deliverables.py）实际断言存在的文件必须都在包内
    entry_need = ["2-解题/结果/结果摘要.json",
                  "2-解题/模型/模型说明.md", "2-解题/模型/问题4模型说明.md"] + \
                 [f"2-解题/验证/{n}" for n in
                  ("问题4验证.json", "边界修订验证.json", "分段接口回归.json",
                   "网格收敛.json", "数值验证.json", "时间精度.json", "交付自检.json")]
    entry_absent = [n for n in entry_need if n not in names]
    chk("交付自检入口所需文件齐全（结果摘要、验证记录、模型说明）",
        not entry_absent, entry_absent[:3])

    # 包内代码引用的数据文件是否都在包内
    # 例外（不属于复现输入，故不随包提供，均由包内脚本自行生成）：
    #   * "result*.json" 与 _manifest/_preview_report.json：01_prepare_json.py 写入
    #     正式Excel/辅助/ 的中间文件，02_build_result_workbooks.mjs 读取；
    #   * 含 "{" 的 f-string 模板（如 result{i}.xlsx）不是字面文件名。
    OPTIONAL = {"资料清单.json",             # 05_xlsx_inventory.py 写出
                "分段接口修复_重跑前基线哈希.json",  # 修复前基线快照，脚本以 exists() 判定可选
                "_build_report.json"}         # 由 02 脚本写出
    base = {Path(n).name for n in names}
    refs, absent, regenerated = set(), [], set()
    for n in names:
        if not n.endswith((".py", ".mjs")):
            continue
        text = z.read(n).decode("utf-8", "replace")
        for r in re.findall(r'["\']([^"\'\n]{1,80}\.(?:json|npz|xlsx))["\']', text):
            nm = Path(r).name
            if "{" in nm or " " in nm or "辅助" in r or nm.startswith("result") \
                    or nm in ("_manifest.json", "_preview_report.json") \
                    or nm in OPTIONAL:
                regenerated.add(nm)
                continue
            refs.add(nm)
    for r in sorted(refs):
        if r not in base:
            absent.append(r)
    chk("包内代码引用的复现输入文件均在包内", not absent, absent[:5])

    # 四个 Excel：字节一致 + 可读 + 结构正确
    xl = {}
    for i in (1, 2, 3, 4):
        fn = f"result{i}.xlsx"
        arc = f"2-解题/结果/正式Excel/{fn}"
        same_bytes = arc in names and z.read(arc) == (EXCEL_DIR / fn).read_bytes()
        xl[fn] = same_bytes
    chk("包内四个 Excel 与已验收原件字节一致", all(xl.values()),
        [k for k, v in xl.items() if not v])
    # 结构：工作表名、时间列起止与行数（期望值由已批准摘要推出，不写死猜测值）
    expect_rows = {1: (1, 1800, 1), 2: (1, 10800, 1),
                   3: (60, int(q3["烘干结束时间_s"]), 60),
                   4: (60, int(q4["烘干结束时间_s"]), 60)}
    expect_sheets = {1: ["温度", "水分浓度"], 2: ["温度", "水分浓度"],
                     3: ["Sheet1"], 4: ["Sheet1"]}
    dims, struct_bad = {}, []
    for i in (1, 2, 3, 4):
        wb = load_workbook(io.BytesIO(z.read(f"2-解题/结果/正式Excel/result{i}.xlsx")),
                           read_only=True)
        titles = [ws.title for ws in wb.worksheets]
        first = wb.worksheets[0]
        times = [r[0] for r in first.iter_rows(values_only=True)
                 if isinstance(r[0], (int, float))]
        t0, t1, step = expect_rows[i]
        # 网格值（含 t0）＋ 实际终点（若不在网格上另加一行）＋ 表头行
        n_expect = (t1 // step - t0 // step + 1) + (1 if t1 % step else 0) + 1
        dims[f"result{i}.xlsx"] = {"工作表": titles, "行数": len(times) + 1,
                                   "首时间": times[0] if times else None,
                                   "末时间": times[-1] if times else None,
                                   "时间列单调递增": all(b > a for a, b in zip(times, times[1:]))}
        if titles != expect_sheets[i]:
            struct_bad.append(f"result{i}.xlsx 工作表名 {titles}")
        if not times or abs(times[0] - t0) > 1e-9 or abs(times[-1] - t1) > 1e-9:
            struct_bad.append(f"result{i}.xlsx 时间列 {times[:1]}…{times[-1:]}")
        if len(times) + 1 != n_expect:
            struct_bad.append(f"result{i}.xlsx 行数 {len(times)+1}≠{n_expect}")
        if not dims[f"result{i}.xlsx"]["时间列单调递增"]:
            struct_bad.append(f"result{i}.xlsx 时间列非单调")
        wb.close()
    chk("包内 Excel 可打开、工作表名与时间列起止/行数符合已批准结果",
        not struct_bad, struct_bad[:3])

    # Q4：域外固定半径列必须为空（不冒充 0），边界与附件 2 的 R(t) 一致
    att2 = jload(ROOT / "2-解题" / "资料" / "附件2_完整数据.json")["数据"]
    rad_t = [float(r["时间"]) for r in att2]
    rad_r = [float(r["半径"]) for r in att2]

    def radius_cm(t):
        if t <= rad_t[0]:
            return rad_r[0]
        if t >= rad_t[-1]:
            return rad_r[-1]
        for a, b in zip(range(len(rad_t) - 1), range(1, len(rad_t))):
            if rad_t[a] <= t <= rad_t[b]:
                k = (t - rad_t[a]) / (rad_t[b] - rad_t[a])
                return rad_r[a] + k * (rad_r[b] - rad_r[a])
        return rad_r[-1]

    wb4 = load_workbook(io.BytesIO(z.read("2-解题/结果/正式Excel/result4.xlsx")),
                        read_only=True)
    ws4 = wb4.worksheets[0]
    rows4 = list(ws4.iter_rows(values_only=True))
    wb4.close()
    hdr4 = list(rows4[0])
    dist_cols = [(j, float(v)) for j, v in enumerate(hdr4)
                 if isinstance(v, (int, float))]
    mask_bad = []
    for r in rows4[1:]:
        t = float(r[0])
        R = radius_cm(t)
        filled = [rad for j, rad in dist_cols if r[j] is not None]
        if not filled:
            mask_bad.append((t, "无有效数值列"))
            continue
        if filled != sorted(filled):
            mask_bad.append((t, "列序异常"))
        # 域外（半径 > R）必须为空；域内（半径 < R - 容差）必须有值
        for j, rad in dist_cols:
            if r[j] is not None and rad > R + 1e-9:
                mask_bad.append((t, f"R={R:.4f} 时 {rad} cm 处有值 {r[j]}"))
            if r[j] is None and rad < R - 1e-6:
                mask_bad.append((t, f"R={R:.4f} 时 {rad} cm 处为空"))
    chk("result4 域外单元格为空、域内有值，边界与附件 2 的 R(t) 一致",
        not mask_bad, mask_bad[:3])
    chk("result4 真实表面列全部有值且非零冒充",
        all(isinstance(rows4[i][-1], (int, float)) and 0 <= rows4[i][-1] <= 2.5501
            for i in range(1, len(rows4))), len(rows4) - 1)
    xl_chk = jload(ROOT / "2-解题" / "验证" / "Excel交付自检.json")
    chk("包内 Excel 交付自检记录为全部通过",
        bool(xl_chk.get("全部通过")) and xl_chk.get("检查项总数") == xl_chk.get("通过"),
        f"{xl_chk.get('通过')}/{xl_chk.get('检查项总数')}")

    # ---------------------------------------------------- 5. 运行入口检查
    tmp = Path(tempfile.mkdtemp(prefix="cmcm015_"))
    try:
        with zipfile.ZipFile(ZIP) as zz:
            zz.extractall(tmp)
        py_files = sorted(tmp.rglob("*.py"))
        comp = subprocess.run([str(PY313), "-m", "compileall", "-q", str(tmp)],
                              capture_output=True, text=True, encoding="utf-8",
                              errors="replace")
        chk(f"包内 {len(py_files)} 个 .py 全部可编译",
            comp.returncode == 0, (comp.stdout or comp.stderr)[-200:])

        solve_dir = tmp / "2-解题" / "代码" / "求解"
        probe = (
            "import sys,json;"
            f"sys.path.insert(0, r'{solve_dir}');"
            "import common_io, cylinder_fv, problem4_shrinking as p4;"
            "print(json.dumps({'base': str(common_io.BASE),"
            " 'bath': str(cylinder_fv.BATH_JSON),"
            " 'radius': str(p4.RADIUS_JSON),"
            " 'bath_ok': cylinder_fv.BATH_JSON.exists(),"
            " 'radius_ok': p4.RADIUS_JSON.exists()}))"
        )
        pr = subprocess.run([str(PY313), "-c", probe], capture_output=True,
                            text=True, encoding="utf-8", errors="replace",
                            cwd=str(tmp))
        ok_import = pr.returncode == 0
        detail = (pr.stdout or "").strip() or (pr.stderr or "")[-200:]
        chk("求解库可在解压目录中导入且相对路径输入存在",
            ok_import and '"bath_ok": true' in detail
            and '"radius_ok": true' in detail, detail)

        fg = tmp / "3-论文写作" / "代码" / "make_figures.py"
        chk("绘图脚本入口存在且其输入数据在包内",
            fg.exists()
            and (tmp / "2-解题" / "资料" / "附件1_完整数据.json").exists()
            and all((tmp / "2-解题" / "结果" / f"问题{i}"
                     / f"result{i}_raw.npz").exists() for i in (1, 2, 3, 4))
            and (tmp / "2-解题" / "验证" / "问题4验证.json").exists(), "")

        cmds = re.findall(r"^\s*(?:python|node|PY31[23])\s+((?:2-解题|3-论文写作)/\S+)",
                          README_PKG.read_text(encoding="utf-8"), flags=re.M)
        absent_cmd = [c for c in cmds if not (tmp / c).exists()]
        chk("运行说明中的命令目标文件都在包内",
            bool(cmds) and not absent_cmd, f"{len(cmds)} 条；缺 {absent_cmd[:3]}")

        # 实际执行两条廉价入口链路（不重算数值）：交付自检、Excel 逐格核对
        r1 = subprocess.run([str(PY313), str(tmp / "2-解题" / "代码" / "求解"
                                           / "check_deliverables.py")],
                            capture_output=True, text=True, encoding="utf-8",
                            errors="replace", cwd=str(tmp), timeout=900)
        chk("解压副本中运行交付自检（check_deliverables.py）全部通过",
            r1.returncode == 0 and "通过" in (r1.stdout or ""),
            ((r1.stdout or "").strip().splitlines() or [""])[-2:])

        r2 = subprocess.run([sys.executable, str(tmp / "2-解题" / "代码" / "交付"
                                                 / "01_prepare_json.py")],
                            capture_output=True, text=True, encoding="utf-8",
                            errors="replace", cwd=str(tmp), timeout=900)
        r3 = subprocess.run([sys.executable, str(tmp / "2-解题" / "代码" / "交付"
                                                 / "03_verify_excel.py")],
                            capture_output=True, text=True, encoding="utf-8",
                            errors="replace", cwd=str(tmp), timeout=1800)
        chk("解压副本中运行 Excel 逐格核对（01→03）全部通过",
            r2.returncode == 0 and r3.returncode == 0 and "通过" in (r3.stdout or ""),
            f"01 rc={r2.returncode}；03 rc={r3.returncode}；"
            f"{((r3.stdout or '').strip().splitlines() or [''])[0][:60]}")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    chk("存在 3-论文写作/最终稿/交付说明.md 且涵盖四问与环境",
        DELIVERY_MD.exists()
        and all(k in DELIVERY_MD.read_text(encoding="utf-8")
                for k in ("57.4758", "51.0911", "Python 3.13", "复现")), "")

    # ---------------------------------------------------- 6. 汇总
    passed = sum(1 for c in checks if c["通过"])
    rep = {
        "任务": "015-a-final-delivery（首次执行）",
        "输入已批准任务": {
            "a-intake": "003", "a-boundary-revision": "010（现行 Q3/Q4 边界）",
            "a-excel-delivery": "011", "a-paper-draft": "014（已批准）",
            "备注": "旧 005/008 为历史版本，不作为现行 Q3/Q4 依据",
            "登记项数": ins,
        },
        "最终输出": {
            "论文DOCX": {"路径": "3-论文写作/最终稿/A题论文.docx",
                       "sha256": sha(PAPER), "字节": PAPER.stat().st_size},
            "支撑材料ZIP": {"路径": "3-论文写作/最终稿/支撑材料.zip",
                        "sha256": sha(ZIP), "字节": zb},
            "交付说明": {"路径": "3-论文写作/最终稿/交付说明.md",
                      "sha256": sha(DELIVERY_MD)},
            "AI说明DOCX": {"路径": "3-论文写作/支撑材料/AI工具使用详情.docx",
                        "sha256": sha(AI_DOCX)},
            "AI说明PDF": {"路径": "3-论文写作/支撑材料/AI工具使用详情.pdf",
                       "sha256": sha(AI_PDF)},
            "渲染PDF": {"路径": "3-论文写作/排版检查/最终稿/A题论文.pdf",
                     "页数": n_pages},
        },
        "论文核查": {
            "页数": n_pages, "正文页范围": f"1–{body_end}",
            "附录页范围": f"{apx_start}–{n_pages}",
            "表": len(doc.tables), "插图": 6, "公式": 18,
            "与已批准初稿": "字节一致" if sha(PAPER) == sha(DRAFT) else "有差异",
            "关键数值": key_nums,
        },
        "支撑材料包核查": {
            "条目数": len(names), "压缩后字节": zb,
            "解压后字节": sum(i.file_size for i in z.infolist()),
            "CRC": "通过" if z.testzip() is None else "失败",
            "Excel与原件": "字节一致 4/4" if all(xl.values()) else "存在差异",
            "Excel结构": dims,
            "包内引用数据文件": sorted(refs),
            "由包内脚本生成的中间文件（未随包提供）": sorted(regenerated),
        },
        "逐页检查": {
            "方式": "最终稿重新用 Word COM 导出 PDF、bundled pypdfium2 110 dpi 渲染逐页 PNG，"
                    "按页序逐张查看；并把每页图像哈希与 014 阶段已全页目视的渲染逐页比对",
            "已目视页": inspected,
            "与014渲染逐页一致": f"{same}/{n_pages}",
            "附录源码行检出": f"{n_lines - n_miss}/{n_lines}",
            "发现与处置": rec.get("发现问题与处置", []),
            "尚存限制": rec.get("尚存限制", []),
        },
        "运行入口检查": {
            "解释器": str(PY313),
            "方式": "解压到临时目录 → 全 .py 编译 → 导入求解库并核对相对路径输入存在 "
                    "→ 运行说明中的命令目标文件存在",
        },
        "检查项总数": len(checks),
        "通过": passed,
        "全部通过": passed == len(checks),
        "检查明细": checks,
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(rep, ensure_ascii=False, indent=2) + "\n",
                   encoding="utf-8")
    for c in checks:
        if not c["通过"]:
            print("[失败]", c["项目"], "::", c["详情"])
    print(f"通过 {passed}/{len(checks)}")
    print(f"页数={n_pages} 正文=1–{body_end} 附录={apx_start}–{n_pages} "
          f"包={zb/2**20:.2f} MB/{len(names)} 条目")
    print("已写出", OUT)
    return 0 if passed == len(checks) else 1


if __name__ == "__main__":
    raise SystemExit(main())
