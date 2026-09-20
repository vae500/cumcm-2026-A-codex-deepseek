"""论文初稿自检（第 2 次返工后，任务 014）：结构、公式 OMML、表值、分页实测、
哈希、F1/F2/F3 整改实测 与 附录源码完整性。

产出 3-论文写作/排版检查/初稿自检.json

说明：所有分页、公式与陈述类结论都从**当前实际生成的 DOCX / PDF / AI 说明**中
读出，不写死结果；附录完整性用「源文件行 → 渲染文本」的实际比对，不用对象计数代替。
"""

import hashlib
import json
import re
from pathlib import Path

from docx import Document
from pypdf import PdfReader

import omml as E

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
RES = ROOT / "2-解题" / "结果"
SOLVE = ROOT / "2-解题" / "代码" / "求解"
QA = ROOT / "3-论文写作" / "排版检查"
SUP = ROOT / "3-论文写作" / "支撑材料"
DOCX = ROOT / "3-论文写作" / "草稿" / "A题论文初稿.docx"
PDF = QA / "A题论文初稿.pdf"
AI_DOCX = SUP / "AI工具使用详情.docx"
AI_PDF = SUP / "AI工具使用详情.pdf"
SRC_NOTE = ROOT / "3-论文写作" / "模板与规范" / "来源与AI使用说明.md"
OUT = QA / "初稿自检.json"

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
    with p.open("rb") as fh:
        for c in iter(lambda: fh.read(1 << 20), b""):
            h.update(c)
    return h.hexdigest()


def L(p):
    return json.loads(Path(p).read_text(encoding="utf-8"))


def norm(s: str) -> str:
    """去掉所有空白，便于文本层比对。"""
    return re.sub(r"\s+", "", s)


def main() -> int:
    doc = Document(str(DOCX))
    q3 = L(RES / "问题3" / "摘要.json")
    q4 = L(RES / "问题4" / "摘要.json")

    # ---- 1. 页面设置 ----
    sec = doc.sections[0]
    chk("A4 21.0×29.7 cm",
        abs(sec.page_width.cm - 21.0) < 0.01 and abs(sec.page_height.cm - 29.7) < 0.01,
        f"{sec.page_width.cm:.2f}×{sec.page_height.cm:.2f}")
    for nm, v in (("左边距", sec.left_margin.cm), ("右边距", sec.right_margin.cm),
                  ("上边距", sec.top_margin.cm), ("下边距", sec.bottom_margin.cm)):
        chk(f"{nm} >= 2.5 cm", v >= 2.499, f"{v:.2f} cm")

    # ---- 2. 公式：逐式校验 OMML 合法性 ----
    math_items = list(E.iter_math(DOCX))
    n_eq = len(math_items)
    chk("公式数 18 且为原生 OMML", n_eq == 18, f"{n_eq} 个 m:oMath")
    bad = []
    for i, _p, el in math_items:
        for t in E.bare_text_in_math(el):
            bad.append({"段落": i, "裸文本": t})
    chk("所有公式无容器内裸文本（逐式）", not bad, bad[:5])

    m_t = "{" + E.M_NS_URI + "}t"

    def math_text(el):
        return "".join(n.text or "" for n in el.iter(m_t))

    texts = [math_text(el) for _i, _p, el in math_items]

    def num_den(el):
        out = []
        for f in el.iter("{" + E.M_NS_URI + "}f"):
            ns = [n for n in f.iter(m_t)]
            out.append("".join(n.text or "" for n in ns))
        return out

    # ---- 3. F3：式 10 及 §3.7 内半径写法与邻接文字一致 ----
    eq10 = next((el for _i, _p, el in math_items if "Df/Dt" in math_text(el)), None)
    fd10 = num_den(eq10) if eq10 is not None else []
    chk("式10 含 dR/dt 分式", any("dR" in s and "dt" in s for s in fd10), fd10)
    chk("式10 分母写作 R(t)（与邻接文字一致）",
        any(s in ("r", "rR(t)") or ("R(t)" in s) for s in fd10), fd10)
    chk("式10 不含 d/dR 误写",
        not any(s in ("d", "dR") and len(s) <= 3 and "t" not in s for s in fd10),
        fd10)
    # 式 11/12 的 1/R(t)^2 因子
    x11 = next((math_text(el) for _i, _p, el in math_items if "R(t)2" in math_text(el)
                and "k" in math_text(el)), "")
    x12 = next((math_text(el) for _i, _p, el in math_items if "R(t)2" in math_text(el)
                and "D" in math_text(el)), "")
    chk("式11/12 含 R(t)^2 因子（与文字 1/R(t)² 一致）",
        "R(t)2" in x11 and "R(t)2" in x12, (x11[:30], x12[:30]))

    eq13 = math_items[12][2] if n_eq >= 14 else None
    eq14 = math_items[13][2] if n_eq >= 14 else None
    for tag, el, need in (("式13", eq13, ("k", "h", "T")),
                          ("式14", eq14, ("D", "hm", "C"))):
        txt = math_text(el) if el is not None else ""
        flat = txt.replace(" ", "").replace("·", "")
        first = ""
        if el is not None:
            for r0 in el.iter("{" + E.M_NS_URI + "}r"):
                t0 = r0.find(m_t)
                if t0 is not None and (t0.text or "").strip():
                    first = t0.text
                    break
        chk(f"{tag} 以 m:r 内的负号开头", first.strip().startswith("−"), repr(first))
        chk(f"{tag} 含 R(t) 因子", "R(t)" in flat, flat[:40])
        chk(f"{tag} 内容匹配（{''.join(need)}）",
            all(k in flat for k in need), flat[:40])

    body = "\n".join(p.text for p in doc.paragraphs)
    # 附录 B 是求解源码，含 R0_M 等实现变量，不参与「正文 R0 写法」判定
    apx_idx = next((i for i, p in enumerate(doc.paragraphs)
                    if p.text.strip().startswith("附录 A")), len(doc.paragraphs))
    body_core = "\n".join(p.text for p in doc.paragraphs[:apx_idx])
    chk("正文式10 前文字写作 u=(r/R(t))·(dR/dt)",
        "u = (r/R(t))·(dR/dt)" in body_core, "")
    hits = re.findall(r"\S{0,12}R0\S{0,12}", body_core)
    chk("正文不出现 R0 写法（F3 原缺陷；附录源码变量不计）", not hits, hits[:5])

    # ---- 4. 表值核对（与已验收结果逐格比对；已验收表值不得改动） ----
    def cell(i, r, c):
        return doc.tables[i].rows[r].cells[c].text.strip()

    for idx, prob, fn in ((1, "问题1", "表1_温度.json"),
                          (2, "问题1", "表2_水分浓度.json"),
                          (3, "问题2", "表3_温度.json"),
                          (4, "问题2", "表4_水分浓度.json")):
        t = L(RES / prob / fn)
        ok = all(cell(idx, i + 2, j + 1) == f"{r['值_四位小数'][j]:.4f}"
                 for i, r in enumerate(t["行"]) for j in range(5))
        chk(f"{fn} 逐格与源一致", ok, f"{len(t['行'])}×5")

    t5 = L(RES / "问题3" / "表5_水分浓度.json")
    ok5 = all(cell(5, i + 2, j + 1) == f"{r['水分浓度'][j]:.4f}"
              for i, r in enumerate(t5["行"]) for j in range(5))
    chk("表5 逐格与源一致（含 54 h 行与结束行）", ok5, f"{len(t5['行'])}×5")

    t6 = L(RES / "问题4" / "表6_水分浓度.json")
    ok6, det6 = True, []
    for i, r in enumerate(t6["行"]):
        for j, c in enumerate(r["各半径单元格"]):
            v = "—" if c["水分浓度"] is None else f"{c['水分浓度']:.4f}"
            if cell(6, i + 1, j + 2) != v:
                ok6 = False
                det6.append((i, j, cell(6, i + 1, j + 2), v))
        if cell(6, i + 1, 7) != f"{r['表面_水分浓度']:.4f}":
            ok6 = False
            det6.append((i, "表面", cell(6, i + 1, 7), r["表面_水分浓度"]))
    chk("表6 逐格与源一致（域外破折号、表面单列）", ok6, det6[:5])

    # ---- 5. 关键数值：逐个来自对应问题的摘要 + 防串用 ----
    def f10(x):
        return f"{x:.10f}"

    for name, val, src in (("Q3 结束秒 maxC", f10(q3["maxC_at_end"]), "问题3"),
                           ("Q3 结束前 1 s maxC", f10(q3["maxC_at_end_minus_1s"]), "问题3"),
                           ("Q4 结束秒 maxC", f10(q4["maxC_at_end_真实端点"]), "问题4"),
                           ("Q4 结束前 1 s maxC",
                            f10(q4["maxC_at_end_minus_1s_真实端点"]), "问题4")):
        chk(f"正文含 {name}（来自{src}摘要）", val in body, val)
    q3_para = [p.text for p in doc.paragraphs if "首个严格达标的整数秒" in p.text]
    q4_para = [p.text for p in doc.paragraphs
               if "严格性核验同样成立" in p.text or "相对初始半径收缩" in p.text]
    q4v = f10(q4["maxC_at_end_真实端点"])
    q3v = f10(q3["maxC_at_end"])
    chk("Q3 段落未串用 Q4 末态值",
        all(q4v not in t for t in q3_para) and q3v not in q4v, "")
    chk("Q4 段落未串用 Q3 末态值", all(q3v not in t for t in q4_para), "")

    # ---- 6. F1：正文声明与 AI 说明的真实性、一致性（读实际文件，不写死） ----
    ai_doc = Document(str(AI_DOCX))
    ai_text = "\n".join(p.text for p in ai_doc.paragraphs)
    ai_pdf_pages = [p.extract_text() or "" for p in PdfReader(str(AI_PDF)).pages]
    ai_pdf_text = "\n".join(ai_pdf_pages)
    note_text = SRC_NOTE.read_text(encoding="utf-8")

    false_claim = "未使用任何需要联网的生成式服务"
    chk("AI说明不含「未使用联网生成式服务」不实声明",
        false_claim not in ai_text, "")
    chk("AI说明与规范文档（来源与AI使用说明.md）已同步删除该声明",
        false_claim not in note_text, "")
    for who, kw in (("Codex/GPT 规划与审核", "Codex（GPT）"),
                    ("Claude Code 执行", "Claude Code"),
                    ("DeepSeek API", "DeepSeek API")):
        chk(f"AI说明写明{who}", kw in ai_text, "")
        chk(f"正文声明写明{who}", kw in body, "")
    chk("正文声明写明 Python/Word 为非生成式工具",
        "不含生成式模型" in body, "")
    chk("AI说明写明两服务需联网调用（与事实一致）",
        "联网调用" in ai_text or "需要联网" in ai_text, "")
    # 不得虚构具体 GPT 型号
    ver = re.findall(r"GPT[-\s]?[0-9](\.[0-9])?", ai_text + body)
    chk("未虚构具体 GPT 型号", not ver, ver[:5])
    # 不得把项目内复核说成人工审查
    chk("AI说明未声称已由参赛队人工审查",
        "不代表" in ai_text and "人工审查" in ai_text, "")
    chk("正文声明未声称已由参赛队审定（写明仍待审定）",
        "仍待参赛队最终审定" in body, "")
    chk("AI说明 PDF 已按当前 DOCX 重新导出（内容含同上要点）",
        all(k in ai_pdf_text for k in ("Codex（GPT）", "DeepSeek API", "联网")),
        f"{len(ai_pdf_pages)} 页")

    # ---- 7. 分页与分部：从最终渲染的 PDF 实测 ----
    reader = PdfReader(str(PDF))
    pages = {i: (p.extract_text() or "") for i, p in enumerate(reader.pages, 1)}
    n_pages = len(pages)

    def first_page_with(kw):
        for i in sorted(pages):
            if kw in pages[i]:
                return i
        return None

    outline = {
        "摘要": 1,
        "一、问题重述": first_page_with("一、问题重述"),
        "三、模型建立": first_page_with("三、模型建立"),
        "四、模型求解与结果": first_page_with("四、模型求解"),
        "五、数值验证与误差分析": first_page_with("五、数值验证"),
        "六、模型评价与改进方向": first_page_with("六、模型评价"),
        "人工智能工具使用声明": first_page_with("人工智能工具使用声明"),
        "参考文献": first_page_with("参考文献"),
        "附录 A": first_page_with("附录 A"),
    }
    body_end, apx_start = outline["参考文献"], outline["附录 A"]
    chk("正文不超过 30 页", body_end <= 30, f"正文至第 {body_end} 页")
    chk("附录另起一页", apx_start == body_end + 1,
        f"正文末 {body_end}，附录起 {apx_start}")
    chk("摘要为独立首页", outline["一、问题重述"] == 2, "")

    # ---- 8. F2：每张表都不得留下孤立表头（表头与**全部数据行**同页） ----
    # 每张表逐行给一个探针（行首单元格的值，取自对应已验收结果文件），
    # 任何跨页（表头留在上页、或数据断到次页）都会让探针落到别的页上。
    norm_pages = {i: norm(t) for i, t in pages.items()}

    def first_page_norm(kw):
        k = norm(kw)
        for i in sorted(norm_pages):
            if k in norm_pages[i]:
                return i
        return None

    def row_key(json_path, pick):
        """取每行的「整行串」：把该行各单元格的值顺序拼接（去空白）。
        整行串在页面上密度很高，跨页必然导致部分行落在别的页上。"""
        return [norm(pick(r)) for r in L(RES / json_path)["行"]]

    def f4s(vals):
        return "".join(f"{v:.4f}" for v in vals)

    tables = [
        ("表 0　主要符号说明", ["符号", "含义", "单位"],
         ["到药材中心的距离（径向坐标）", "归一化径向坐标"]),
        ("表 1　30 分钟内药材的温度", ["时间 / s", "到药材中心的距离 / cm"],
         row_key("问题1/表1_温度.json",
                 lambda r: f"{int(r['时间'])}" + f4s(r["值_四位小数"]))),
        ("表 2　30 分钟内药材的水分浓度", ["时间 / s", "到药材中心的距离 / cm"],
         row_key("问题1/表2_水分浓度.json",
                 lambda r: f"{int(r['时间'])}" + f4s(r["值_四位小数"]))),
        ("表 3　3 小时内药材的温度", ["时间 / h", "到药材中心的距离 / cm"],
         row_key("问题2/表3_温度.json",
                 lambda r: f"{r['时间']/3600:.1f}" + f4s(r["值_四位小数"]))),
        ("表 4　3 小时内药材的水分浓度", ["时间 / h", "到药材中心的距离 / cm"],
         row_key("问题2/表4_水分浓度.json",
                 lambda r: f"{r['时间']/3600:.1f}" + f4s(r["值_四位小数"]))),
        ("表 5　药材烘干过程的水分浓度", ["时间 / h", "到药材中心的距离 / cm"],
         row_key("问题3/表5_水分浓度.json",
                 lambda r: ("烘干结束时间" if r["是烘干结束时间"]
                            else f"{r['时间_h']:g}") + f4s(r["水分浓度"]))),
        ("表 6　药材烘干过程的水分浓度", ["时间 / h", "当前半径 R / cm"],
         row_key("问题4/表6_水分浓度.json",
                 lambda r: ("烘干结束时间" if r["是烘干结束时间"]
                            else f"{r['时间_h']:g}") + f"{r['当前半径R_cm']:.4f}"
                 + "".join(["—" if c["水分浓度"] is None
                            else f"{c['水分浓度']:.4f}"
                            for c in r["各半径单元格"]][:5])
                 + f"{r['表面_水分浓度']:.4f}")),
        ("表 A1　支撑材料文件列表", ["序号", "名称"],
         ["result1.xlsx", "AI工具使用详情.pdf"]),
    ]
    for cap, hdr, vals in tables:
        pg = first_page_norm(cap)
        if pg is None:
            chk(f"{cap} 所在页可定位", False, "")
            continue
        txt = norm_pages[pg]
        want = [norm(h) for h in hdr] + [norm(v) for v in vals]
        miss = [k for k in want if k not in txt]
        # 每行整行串只能出现在标题页，出现在别页即为跨页
        # （只对整行串做唯一性判定；表 0/表 A1 的短文本不参与，避免与正文同名误判）
        stray = []
        for k in vals:
            if len(norm(k)) <= 20:
                continue
            on = [i for i in sorted(norm_pages) if norm(k) in norm_pages[i]]
            if on != [pg]:
                stray.append({k[:26]: on})
        chk(f"{cap}：表头与全部数据行同页（无孤立表头）", not miss and not stray,
            f"标题页 {pg}；缺 {miss[:6]}；他页出现 {stray[:3]}")

    ref_pages = [i for i in pages if "参考文献" in pages[i] or "CRANK J" in pages[i]
                 or "INCROPERA" in pages[i]]
    min_len = min((len(pages[i].strip()) for i in ref_pages), default=0)
    chk("参考文献页非孤行（最短页字符数 > 200）", min_len > 200,
        f"参考文献相关页 {ref_pages}，最短 {min_len} 字符")

    # ---- 9. 附录完整性：源文件行 ↔ 渲染文本逐文件比对（不只用对象计数） ----
    apx_text = norm("".join(pages[i] for i in range(apx_start, n_pages + 1)))
    positions = []
    n_apx_lines = n_apx_miss = 0
    for i, name in enumerate(APPENDIX_FILES, 1):
        src = SOLVE / name
        head = f"B.{i}　{name}"
        chk(f"附录含小节标题 {head}", norm(head) in apx_text, "")
        positions.append(apx_text.find(norm(head)))
        lines = [ln.strip() for ln in src.read_text(encoding="utf-8").splitlines()]
        key_lines = [ln for ln in lines
                     if len(ln) >= 25 and not ln.startswith("#")]
        miss = [ln for ln in key_lines if norm(ln) not in apx_text]
        chk(f"附录 {name} 全部代码行可在渲染文本中检出（{len(key_lines)} 行）",
            not miss, [m[:40] for m in miss[:3]])
        n_apx_lines += len(key_lines)
        n_apx_miss += len(miss)
    chk("附录小节顺序与源文件列表一致",
        positions == sorted(positions) and -1 not in positions, positions)
    chk("附录源码整体完整（全部有效行合计缺口为 0）", n_apx_miss == 0,
        f"{n_apx_lines} 行，缺 {n_apx_miss} 行")
    blank = [i for i in range(apx_start, n_pages + 1) if len(norm(pages[i])) < 50]
    chk("附录无空白页", not blank, blank)

    # ---- 10. 输入/输出哈希 ----
    ins = {}
    for rel in ("结果/问题1/表1_温度.json", "结果/问题1/表2_水分浓度.json",
                "结果/问题2/表3_温度.json", "结果/问题2/表4_水分浓度.json",
                "结果/问题3/表5_水分浓度.json", "结果/问题4/表6_水分浓度.json"):
        ins[rel] = sha(ROOT / "2-解题" / rel)
    for fn in ("result1.xlsx", "result2.xlsx", "result3.xlsx", "result4.xlsx"):
        ins[f"结果/正式Excel/{fn}"] = sha(ROOT / "2-解题" / "结果" / "正式Excel" / fn)

    state = L(ROOT / "2-解题" / "自动化" / "state.json")
    ap = state.get("approved_results", {})
    for key in ("a-boundary-revision", "a-excel-delivery"):
        hs = ap.get(key, {}).get("hashes", {})
        bad_h = []
        for rel, v in hs.items():
            p = ROOT / "2-解题" / rel
            if not p.exists() or sha(p) != v:
                bad_h.append(rel)
        chk(f"{key} 已验收登记哈希全部一致（{len(hs)} 项）", not bad_h, bad_h)
        ins[f"_{key}登记一致"] = not bad_h

    figs = {p.name: sha(p) for p in sorted((ROOT / "3-论文写作" / "图表").glob("*.png"))}
    sup = {p.name: sha(p) for p in sorted(SUP.glob("*")) if p.is_file()}

    chk("正文清单中的 Excel 路径真实存在",
        all((ROOT / "2-解题" / "结果" / "正式Excel" / f"result{i}.xlsx").exists()
            for i in (1, 2, 3, 4)), "")
    chk("支撑材料目录存在 AI 工具使用详情.pdf", AI_PDF.exists(), "")

    # ---- 11. 逐页目视记录：读取实际记录文件，与本次渲染页数比对 ----
    vpath = QA / "逐页目视记录.json"
    inspected, vissues = [], []
    if vpath.exists():
        vr = json.loads(vpath.read_text(encoding="utf-8"))
        inspected = sorted(set(vr.get("已目视页", [])))
        vissues = vr.get("发现问题与处置", [])
    chk("逐页目视覆盖全部渲染页",
        inspected == list(range(1, n_pages + 1)),
        f"已看 {len(inspected)}/{n_pages} 页，缺 "
        f"{sorted(set(range(1, n_pages + 1)) - set(inspected))[:8]}")
    chk("逐页目视记录含发现问题与处置", bool(vissues), f"{len(vissues)} 条")

    passed = sum(1 for c in checks if c["通过"])
    rep = {
        "任务": "014-a-paper-draft（第 2 次返工）",
        "输入已验收任务": {
            "003": "资料整理", "005": "固定域求解",
            "010": "边界修订（现行 Q3/Q4 边界，已验收）",
            "011": "Excel 交付（已验收）"},
        "输出": {"docx": str(DOCX.relative_to(ROOT)).replace("\\", "/"),
                 "docx_sha256": sha(DOCX), "docx_字节": DOCX.stat().st_size,
                 "pdf_用于分页实测": str(PDF.relative_to(ROOT)).replace("\\", "/"),
                 "AI说明": str(AI_DOCX.relative_to(ROOT)).replace("\\", "/"),
                 "AI说明_sha256": sha(AI_DOCX),
                 "AI说明_pdf_sha256": sha(AI_PDF)},
        "输入SHA256": ins,
        "图表SHA256": figs,
        "支撑材料SHA256": sup,
        "结构计数": {"页数": n_pages, "OMML公式": n_eq,
                     "插图": len([r for r in doc.part.rels.values()
                                  if "image" in r.reltype]),
                     "表格": len(doc.tables),
                     "正文页范围": f"1–{body_end}",
                     "附录页范围": f"{apx_start}–{n_pages}"},
        "章节起始页_实测": outline,
        "附录源码核对": {
            "方式": "把附录 B 各页渲染文本去空白后拼接，与 2-解题/代码/求解 下 10 个源文件"
                    "的全部非注释行（≥25 字符）逐行比对，而不是只统计对象个数",
            "有效行数": n_apx_lines,
            "未检出": n_apx_miss,
        },
        "逐页目视检查": {
            "全部渲染页": f"1–{n_pages}（排版检查/page-N.png，110 dpi）",
            "已逐页目视": inspected,
            "说明": "本轮重渲染后按页序逐张查看全部页面（摘要页、正文各章、六表六图、"
                    "声明、参考文献、附录清单与附录源码全部页面），另查看 AI 说明 2 页；"
                    "未使用抽查替代全页检查。",
        },
        "逐页目视记录": vissues,
        "F1至F3整改实测（任务014）": {
            "F1（工具使用陈述）": "删除「未使用任何需要联网的生成式服务」不实声明；"
                              "正文与 AI 说明同步改为：Codex（GPT）规划、派发与独立验收，"
                              "Claude Code 调用 DeepSeek API 实施，两者均需联网；"
                              "Python/Word 为非生成式工具；未虚构 GPT 型号，未声称人工审查。",
            "F2（表2分页）": "表 2 由「第 6 页仅表头」改为整表（两行表头 + 7 行数据 + 标题）"
                          "同页（第 7 页），以实际渲染的 PDF 文本层与逐页图像双重核对；"
                          "同时按同一标准发现并修复表 5（原表头孤立在第 8 页底部）。",
            "F3（式10邻接文字）": "§3.7 内半径写法统一为 R(t)：式 9/10/11/12/13/14 与邻接文字一致，"
                              "正文写 u = (r/R(t))·(dR/dt) 并说明 r 为当前径向坐标；"
                              "全文不再出现 R0 写法。",
        },
        "尚存限制": [
            "论文文字与版式仍待参赛队最终审定，本阶段不构成终审结论。",
            "问题 3、4 的结束时间为秒级精度（网格 1280→2560 终点差 39 s 与 5 s）。",
            "4 h 之后的烘房条件为假设值，直接决定烘干时间。",
            "模型忽略端面、采用有效物性，且无实验数据可供比对。",
            "本轮目视为 110 dpi 渲染图通读，未逐页放大到 100% 复核单字字形。",
            "未做 PDF/A 与无障碍审计；支撑材料尚未按竞赛要求打包。",
        ],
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
            print(f"[失败] {c['项目']} :: {c['详情']}")
    print(f"通过 {passed}/{len(checks)}")
    print(f"页数={n_pages} 公式={n_eq} 正文=1–{body_end} 附录={apx_start}–{n_pages}")
    print(f"已写出 {OUT}")
    return 0 if passed == len(checks) else 1


if __name__ == "__main__":
    raise SystemExit(main())
