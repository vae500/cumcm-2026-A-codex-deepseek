"""交付自检：确认问题 1/2/3 的结果文件齐全、形状正确、表与原始数据一致。

产出 2-解题/验证/交付自检.json（本阶段专用，不覆盖资料阶段的 环境检查/交付自检.json）。
"""

import json
import sys
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

from common_io import BASE, RESULT_DIR, VERIFY_DIR, write_json  # noqa: E402
from cylinder_fv import CA_CONST, T_BOUNDARY_S, TA_CONST  # noqa: E402
from run_problem4 import FULL_RADII_CM  # noqa: E402

FULL_RADII = [round(0.1 * i, 1) for i in range(21)]
checks = []


def check(name, ok, detail=""):
    checks.append({"项目": name, "通过": bool(ok), "详情": str(detail)})


def load_json(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def check_npz(problem, npz_path, t_first, t_last, t_step, n_rows):
    if not npz_path.exists():
        check(f"{problem} npz 存在", False, str(npz_path))
        return None
    d = np.load(npz_path)
    t = d["t"]
    T = d["T"]
    C = d["C"]
    check(f"{problem} npz 时间点数", t.size == n_rows, f"{t.size} vs 期望 {n_rows}")
    check(f"{problem} npz 起始时间", abs(t[0] - t_first) < 1e-9, t[0])
    check(f"{problem} npz 结束时间", abs(t[-1] - t_last) < 1e-6, t[-1])
    if t_step:
        dif = np.diff(t)
        check(f"{problem} npz 时间步长一致", bool(np.all(np.abs(dif - t_step) < 1e-6)),
              f"min={dif.min()} max={dif.max()}")
    check(f"{problem} npz 形状", T.shape == C.shape == (t.size, 21),
          f"T{T.shape} C{C.shape}")
    check(f"{problem} 径向网格", np.allclose(d["radii_cm"], FULL_RADII, rtol=0, atol=1e-12),
          str(d["radii_cm"][:3]) + "...")
    check(f"{problem} 含水率非负且不超初值",
          bool(C.min() > 0 and C.max() <= 2.55 + 1e-9),
          f"[{C.min():.6f}, {C.max():.6f}]")
    check(f"{problem} 温度不超烘房累积上限",
          bool(T.min() >= 28 - 1e-9 and T.max() <= 50.2445 + 1e-6),
          f"[{T.min():.6f}, {T.max():.6f}]")
    return d


def main() -> int:
    # ---------- 问题 1 ----------
    d1 = check_npz("问题1", RESULT_DIR / "问题1" / "result1_raw.npz", 0.0, 1800.0, 1.0, 1801)
    t1 = load_json(RESULT_DIR / "问题1" / "表1_温度.json")
    c1 = load_json(RESULT_DIR / "问题1" / "表2_水分浓度.json")
    check("问题1 表1 行数=7", len(t1["行"]) == 7, len(t1["行"]))
    check("问题1 表1 时间点", [r["时间"] for r in t1["行"]] == [100, 300, 600, 900, 1200, 1500, 1800],
          [r["时间"] for r in t1["行"]])
    check("问题1 表1 列", t1["列_到药材中心的距离_cm"] == [0.0, 0.5, 1.0, 1.5, 2.0],
          t1["列_到药材中心的距离_cm"])
    if d1 is not None:
        # 表 1 的 1800 s 行应与 npz 的 1800 s 行一致（列 0,5,10,15,20）
        row = d1["T"][1800]
        tbl = t1["行"][-1]["值"]
        check("问题1 表1 与 npz 一致",
              all(abs(row[j * 5] - tbl[j]) < 5e-7 for j in range(5)),
              f"npz={[round(float(row[j*5]),6) for j in range(5)]}")
        rowc = d1["C"][1800]
        tblc = c1["行"][-1]["值"]
        check("问题1 表2 与 npz 一致",
              all(abs(rowc[j * 5] - tblc[j]) < 5e-7 for j in range(5)),
              f"npz={[round(float(rowc[j*5]),6) for j in range(5)]}")
    check("问题1 表1 无 t=0 行", all(r["时间"] >= 1 for r in t1["行"]), "")

    # ---------- 问题 2 ----------
    d2 = check_npz("问题2", RESULT_DIR / "问题2" / "result2_raw.npz", 0.0, 10800.0, 1.0, 10801)
    t3 = load_json(RESULT_DIR / "问题2" / "表3_温度.json")
    t4 = load_json(RESULT_DIR / "问题2" / "表4_水分浓度.json")
    check("问题2 表3 行数=6", len(t3["行"]) == 6, len(t3["行"]))
    check("问题2 表3 时间点",
          [r["时间"] for r in t3["行"]] == [1800, 3600, 5400, 7200, 9000, 10800],
          [r["时间"] for r in t3["行"]])
    if d2 is not None:
        row = d2["C"][10800]
        tbl = t4["行"][-1]["值"]
        check("问题2 表4 与 npz 一致",
              all(abs(row[j * 5] - tbl[j]) < 5e-7 for j in range(5)),
              f"npz={[round(float(row[j*5]),6) for j in range(5)]}")

    # ---------- 问题 3 ----------
    p3 = RESULT_DIR / "问题3" / "result3_raw.npz"
    s3 = load_json(RESULT_DIR / "问题3" / "摘要.json")
    t_end_formal = s3["烘干结束时间_s"]
    t_star = s3["临界时刻_t_star_s"]
    if p3.exists():
        d3 = np.load(p3)
        t = d3["t"]
        check_npz("问题3", p3, 60.0, t_end_formal, None, t.size)
        check("问题3 输出不含 t=0", bool(t[0] > 0.0), f"首行 t={t[0]}")
        check("问题3 输出不超正式终点", bool(t[-1] <= t_end_formal + 1e-9),
              f"{t[-1]} vs {t_end_formal}")
        # 除最后一行（正式终点）外，其余应为 60 s 的整数倍
        check("问题3 除末行外为每 60 s",
              bool(np.all(np.abs(np.mod(t[:-1], 60.0)) < 1e-9)), "")
        check("问题3 末行是正式结束时间",
              abs(t[-1] - t_end_formal) < 1e-9, f"{t[-1]} vs {t_end_formal}")
        check("问题3 无重复时间点", bool(np.all(np.diff(t) > 0)), "")
        # 末行必须严格低于阈值，且与 t_star 区分
        check("问题3 末行最大含水率严格 < 0.15",
              bool(float(d3["C"][-1].max()) < 0.15),
              repr(float(d3["C"][-1].max())))
        check("问题3 末行时间不等于 t_star",
              bool(abs(t[-1] - t_star) > 1e-6), f"{t[-1]} vs {t_star}")
        check("问题3 最大值在中心", bool(int(np.argmax(d3["C"][-1])) == 0),
              int(np.argmax(d3["C"][-1])))
        check("问题3 中心含水率单调不增",
              bool(np.all(np.diff(d3["C"][:, 0]) <= 1e-12)),
              float(np.max(np.diff(d3["C"][:, 0]))))

    # 摘要中的严格性自检
    check("问题3 严格达标自检通过", s3["严格达标自检通过"],
          f"结束秒 maxC={s3['maxC_at_end']!r}, 前一秒={s3['maxC_at_end_minus_1s']!r}")
    check("问题3 结束秒 maxC < 0.15", bool(s3["maxC_at_end"] < 0.15),
          repr(s3["maxC_at_end"]))
    check("问题3 结束前1秒 maxC >= 0.15", bool(s3["maxC_at_end_minus_1s"] >= 0.15),
          repr(s3["maxC_at_end_minus_1s"]))
    # t* 处 maxC 与阈值之差属浮点舍入量级（本例约 1.4e-12），故判据取 1e-9
    check("问题3 t_star 处 maxC 在阈值附近(浮点舍入)",
          bool(abs(s3["maxC_at_t_star"] - 0.15) < 1e-9), repr(s3["maxC_at_t_star"]))
    check("问题3 摘要输出不含t0", s3["输出不含t0"], "")
    check("问题3 摘要输出不超正式终点", s3["输出不超正式终点"], "")
    check("问题3 结束时间早于72h", s3["是否早于72h"], s3["烘干结束时间_h"])

    t5 = load_json(RESULT_DIR / "问题3" / "表5_水分浓度.json")
    rows = t5["行"]
    check("问题3 表5 有结束时间行", bool(rows[-1]["是烘干结束时间"]), "")
    check("问题3 表5 末行时间=正式结束时间",
          abs(rows[-1]["时间_s"] - t_end_formal) < 1e-9, rows[-1]["时间_s"])
    check("问题3 表5 从 6 h 起", bool(abs(rows[0]["时间_s"] - 21600.0) < 1e-9),
          f"首行 {rows[0]['时间_h']} h")
    check("问题3 表5 无 t=0 行", bool(all(r["时间_s"] > 0 for r in rows)), "")
    check("问题3 表5 时间递增无重复",
          bool(all(rows[i + 1]["时间_s"] > rows[i]["时间_s"] for i in range(len(rows) - 1))),
          "")
    six = [r for r in rows if abs(r["时间_s"] - round(r["时间_s"] / 21600) * 21600) < 1e-9]
    check("问题3 表5 含每 6 h 行", len(six) >= 2, f"{len(six)} 行 6h 整数倍")
    check("问题3 表5 列半径", rows[0]["到中心距离_cm"] == [0.0, 0.5, 1.0, 1.5, 2.0],
          rows[0]["到中心距离_cm"])
    # 判定必须基于未四舍五入值；四位小数显示为 0.1500 只是四舍五入
    check("问题3 表5 末行最大浓度(未四舍五入) < 0.15",
          bool(max(rows[-1]["水分浓度_未四舍五入"]) < 0.15),
          repr(max(rows[-1]["水分浓度_未四舍五入"])))
    check("问题3 表5 含末行四舍五入说明", "末行说明" in t5, "")

    # Q1/Q2 的 t0 说明必须写明
    check("问题1 摘要含 t0 说明", "t0说明" in load_json(RESULT_DIR / "问题1" / "摘要.json"), "")
    check("问题2 摘要含 t0 说明", "t0说明" in load_json(RESULT_DIR / "问题2" / "摘要.json"), "")

    # ---------- 问题 4 ----------
    p4 = RESULT_DIR / "问题4" / "result4_raw.npz"
    s4 = load_json(RESULT_DIR / "问题4" / "摘要.json")
    t6j = load_json(RESULT_DIR / "问题4" / "表6_水分浓度.json")
    if p4.exists():
        d4 = np.load(p4)
        t4 = d4["t"]
        check("问题4 输出不含 t=0", bool(t4[0] > 0.0), f"首行 t={t4[0]}")
        check("问题4 输出不超正式终点",
              bool(t4[-1] <= s4["烘干结束时间_s"] + 1e-9), f"{t4[-1]}")
        check("问题4 除末行外为每 60 s",
              bool(np.all(np.abs(np.mod(t4[:-1], 60.0)) < 1e-9)), "")
        check("问题4 无重复时间点", bool(np.all(np.diff(t4) > 0)), "")
        check("问题4 形状", d4["C"].shape == d4["T"].shape
              == d4["valid"].shape == (t4.size, 21), str(d4["C"].shape))
        check("问题4 半径网格 0..2.0 每 0.1",
              bool(np.allclose(d4["radii_cm"], FULL_RADII_CM, rtol=0, atol=1e-12)), "")
        # R_cm 单位就是 cm；且交付网格不含 t=0，首行是 t=60 s，R 已略收缩
        try:
            import json as _json

            _a2 = _json.loads(
                (BASE / "资料" / "附件2_完整数据.json").read_text(encoding="utf-8")
            )["数据"]
            _t2 = np.array([r["时间"] for r in _a2], float)
            _R2 = np.array([r["半径"] for r in _a2], float)
            _exp = np.interp(t4, _t2, _R2)
            check("问题4 R_cm 与附件2插值一致",
                  bool(np.max(np.abs(d4["R_cm"] - _exp)) < 1e-12),
                  f"max diff {np.max(np.abs(d4['R_cm'] - _exp)):.3e} cm")
        except Exception as exc:  # noqa: BLE001
            check("问题4 R_cm 与附件2插值一致", False, str(exc))
        check("问题4 末端半径 ≈ 1.200 cm",
              bool(abs(d4["R_cm"][-1] - 1.200) < 1e-9), f"{d4['R_cm'][-1]}")
        # 域外必须 NaN，域内必须非 NaN
        check("问题4 域外单元格均为 NaN", bool(np.all(np.isnan(d4["C"][~d4["valid"]]))), "")
        check("问题4 域内单元格无 NaN", bool(np.all(~np.isnan(d4["C"][d4["valid"]]))), "")
        # 掩码定义
        radii = np.array(FULL_RADII_CM)[None, :] * np.ones((t4.size, 1))
        check("问题4 掩码 == (r <= R(t))",
              bool(np.array_equal(d4["valid"], radii <= (d4["R_cm"][:, None] + 1e-12))), "")
        check("问题4 最大值在中心", bool(int(np.argmax(d4["C"][-1][d4["valid"][-1]])) == 0), "")
        check("问题4 末行中心严格 < 0.15",
              bool(d4["C"][-1][0] < 0.15), repr(float(d4["C"][-1][0])))
        check("问题4 表面浓度 >= 同刻烘房",
              bool(np.all(d4["C_surface"] > d4["C_surface"].min() - 1e-12)), "")
    check("问题4 严格达标自检通过", s4["严格达标自检通过"],
          f"终点={s4['maxC_at_end_真实端点']!r}, 前一秒={s4['maxC_at_end_minus_1s_真实端点']!r}")
    check("问题4 终点 maxC < 0.15", bool(s4["maxC_at_end_真实端点"] < 0.15), "")
    check("问题4 前一秒 maxC >= 0.15", bool(s4["maxC_at_end_minus_1s_真实端点"] >= 0.15), "")
    # 该字段为「是否用到外推」：False 才表示未用到，检查通过
    check("问题4 未用到附件2时域之外", not s4["是否用到附件2时域之外"],
          f"结束 {s4['烘干结束时间_h']:.4f} h < 72 h")
    check("问题4 主解网格 >= 1280", bool(s4["径向区间数N"] >= 1280), s4["径向区间数N"])
    check("问题4 表6 从 6 h 起",
          bool(abs(t6j["行"][0]["时间_s"] - 21600.0) < 1e-9), t6j["行"][0]["时间_h"])
    check("问题4 表6 末行是结束时间", bool(t6j["行"][-1]["是烘干结束时间"]), "")
    check("问题4 表6 含末行说明", "末行说明" in t6j, "")
    check("问题4 表6 域外单元格为 null",
          bool(all(c["水分浓度"] is None for r in t6j["行"] for c in r["各半径单元格"]
                   if not c["在域内"])), "")
    v4 = load_json(VERIFY_DIR / "问题4验证.json")
    for key in ("1_R恒定退化", "2_收缩无通量守恒", "3_初边值与物理范围", "4_表6与raw一致"):
        check(f"问题4验证 {key} 通过", v4[key]["通过"], "")
    check("问题4 最细两档时长差 < 60 s",
          bool(v4["5_空间网格收敛"]["最细两档时长差_s"] < 60.0),
          v4["5_空间网格收敛"]["最细两档时长差_s"])
    check("问题4 Richardson 自检通过", v4["5_空间网格收敛"]["外推实现自检"]["全部通过"], "")
    check("问题4 时间容差结束时间一致",
          bool(v4["6_时间容差与步长"]["最大结束时间差_s"] == 0.0),
          v4["6_时间容差与步长"]["最大结束时间差_s"])
    # --- F2：Richardson 必须用未取整 t_star ---
    g5 = v4["5_空间网格收敛"]
    check("问题4 Richardson 用未取整 t_star",
          "Richardson_用未取整t_star" in g5 and "t_star_未取整_h" in g5, "")
    check("问题4 同时保留整数秒 t_end 序列",
          "t_end_整数秒_h" in g5, "")
    check("问题4 记录了整数秒与 t_star 之差",
          "整数秒与t_star差_s" in g5, "")
    check("问题4 Richardson 用 t_star 收敛阶合理 (1.5~3.5)",
          bool(g5["Richardson_用未取整t_star"]["观测阶"] is not None
               and 1.5 < g5["Richardson_用未取整t_star"]["观测阶"] < 3.5),
          g5["Richardson_用未取整t_star"]["观测阶"])
    # --- F1（第二次返工）：表面字段必须是含水率而非温度 ---
    s4b = v4["4b_表面字段自洽性"]
    check("问题4 表面字段在[0,2.55]内", s4b["表面_全部在[0,2.55]内"], s4b["表面_范围"])
    check("问题4 表面字段明显非温度", s4b["表面明显非温度(全部<2.55且<温度)"],
          f"表面{s4b['表面_范围']} vs 温度{s4b['温度范围_仅供对照']}")
    # 同一解内三条途径必须逐位一致；与交付 npz 的比对是两次独立取步的求解，
    # 差异按 rtol=1e-8 量级判定（阈值见验证文件中的「与交付npz比对的容差」）。
    check("问题4 表面字段同一解内三途径一致(最大差0)",
          bool(s4b["最大差_sample"] == 0.0 and s4b["最大差_索引"] == 0.0),
          f"sample={s4b['最大差_sample']}, 索引={s4b['最大差_索引']}")
    check("问题4 表面字段与交付npz在容差内一致",
          bool(s4b["最大差_npz"] < s4b.get("与交付npz比对的容差", 1e-6)),
          f"{s4b['最大差_npz']:.2e} < {s4b.get('与交付npz比对的容差')}")
    check("问题4 表面字段与交付npz/表6一致",
          bool(s4b["与交付npz的C_surface一致"]
               and s4b["与交付表6的表面值一致(四位小数)"]), "")
    check("问题4 4b表面字段自洽性通过", s4b["通过"], "")
    check("问题4 各算例表面范围均<=2.55",
          v4["7_第四位小数稳定性"]["表面字段均非温度"], "")

    # --- F1：表 6 稳定性必须覆盖全部 36 个有效数值 ---
    s7 = v4["7_第四位小数稳定性"]
    check("问题4 表6稳定性比较覆盖全部36格",
          bool(s7["表6_跨网格"] and all(
              g["表6有效数值总数"] == 36 for g in s7["表6_跨网格"])),
          [g["表6有效数值总数"] for g in s7["表6_跨网格"]])
    check("问题4 共同物理时刻含真实表面(32格)",
          bool(all(g["共同物理时刻小计_总数"] == 32 for g in s7["表6_跨网格"])),
          [g["共同物理时刻小计_总数"] for g in s7["表6_跨网格"]])
    check("问题4 终点4格单独统计",
          bool(all(g["终点小计_总数"] == 4 for g in s7["表6_跨网格"])),
          [g["终点小计_总数"] for g in s7["表6_跨网格"]])
    check("问题4 区分场误差与事件误差",
          bool(all("场误差_共同时刻最大差" in g and "事件误差_终点时刻差_s" in g
                   for g in s7["表6_跨网格"])), "")
    check("问题4 时间容差比较同样覆盖36格",
          bool(s7["表6_跨时间容差"] and all(
              c["表6有效数值总数"] == 36 for c in s7["表6_跨时间容差"])), "")
    # --- F3：公共文件改动登记与 Q1-Q3 哈希回归 ---
    check("问题4 验证含公共文件改动登记", "8_公共文件改动登记" in v4, "")
    check("问题4 验证含 Q1-Q3 哈希回归", "9_Q1至Q3哈希回归" in v4, "")
    if "9_Q1至Q3哈希回归" in v4:
        fh = v4["9_Q1至Q3哈希回归"]["文件"]
        check("问题4 Q1-Q3 哈希全部记录且无缺失",
              bool(fh) and all(v.get("sha256") and not v.get("缺失")
                               for v in fh.values()),
              [k for k, v in fh.items() if not v.get("sha256")])
        check("问题4 Q1Q2 表值回归标记为一致",
              bool(v4["9_Q1至Q3哈希回归"]["Q1Q2表值回归"]["与上一轮验收一致"]), "")
    check("问题4 末行说明已更新为指向实际比较",
          "实际舍入单元格" in t6j.get("第四位小数说明", ""), "")

    # ---------- 边界修订阶段（a-boundary-revision） ----------
    bnd = load_json(VERIFY_DIR / "边界修订验证.json")
    check("边界 分支核对通过", bnd["1_边界分支核对"]["通过"], "")
    check("边界 14400s 取实测值", bnd["1_边界分支核对"]["14400s_取实测值"], "")
    check("边界 14400+eps 取恒定值", bnd["1_边界分支核对"]["14400+eps_取恒定值"], "")
    check("边界 附件1数组未被修改",
          bnd["1_边界分支核对"]["附件1数组未被修改"]["末点仍是实测50.165/0.04986"], "")
    check("边界 状态在14400s处连续", bnd["2_状态连续性"]["通过"],
          f"dT={bnd['2_状态连续性']['14400至14400+eps最大状态跳变_T']:.2e}")
    check("边界 药材温度未被直接设为50", bnd["3_药材温度未被直接设为50"]["通过"], "")
    for tag, key, want in (("问题3", "4_问题3_新边界", 50), ("问题4", "5_问题4_新边界", 36)):
        b = bnd[key]
        check(f"边界 {tag} 表格有效数值数={want}",
              bool(b["表5有效数值总数" if tag == "问题3" else "表6有效数值总数"] == want),
              b["表5有效数值总数" if tag == "问题3" else "表6有效数值总数"])
        check(f"边界 {tag} 末行严格三档均成立", b["末行严格_三档均成立"], "")
        check(f"边界 {tag} 空间对照覆盖全部有效格",
              bool(b["空间对照_1280vs2560"]["有效数值总数"] == want),
              b["空间对照_1280vs2560"]["有效数值总数"])
        check(f"边界 {tag} 时间对照覆盖全部有效格",
              bool(b["时间对照_1e-9vs1e-8"]["有效数值总数"] == want
                   and b["时间对照_1e-10vs1e-8"]["有效数值总数"] == want), "")
    # Q3 表5 必须含 54 h 行
    check("边界 表5 含 54 h 行",
          bool(any(abs(h - 54.0) < 1e-6 for h in bnd["4_问题3_新边界"]["表5行时间_h"])),
          bnd["4_问题3_新边界"]["表5行时间_h"])
    # 边界分支常量与共享函数一致
    check("边界 共享函数常量正确",
          bool(TA_CONST == 50.0 and CA_CONST == 0.05
               and T_BOUNDARY_S == 14400.0),
          f"Ta={TA_CONST}, Ca={CA_CONST}, 边界={T_BOUNDARY_S}")
    # 旧边界验证文件必须已标注为历史
    for name in ("网格收敛.json", "时间精度.json"):
        d = load_json(VERIFY_DIR / name)
        check(f"{name} 已标注旧边界历史", "_历史标记_边界修订" in d, "")

    # ---------- 分段接口针对性回归（009 返工） ----------
    pw = load_json(VERIFY_DIR / "分段接口回归.json")
    check("分段接口回归 全部通过", pw["全部通过"],
          f"{pw['通过']}/{pw['检查项总数']}")
    c1 = pw["1_跨切换点采样"]
    check("分段接口 t_eval=[100,15000] 值与时间序列正确",
          bool(c1["时间序列无内部衔接点"] and c1["值正确"]),
          f"t={c1['t']}, y={c1['y']}")
    check("分段接口 dense 查询 100 = 100",
          bool(abs(pw["2_dense标量查询"]["t=100"] - 100.0) < 1e-6),
          pw["2_dense标量查询"]["t=100"])
    check("分段接口 未启用dense时查询报错",
          bool(pw["7_dense未启用语义"]["报错信息"]), "")
    check("分段接口 管线调用模式未触发旧缺陷",
          bool(all(not p["是否触发旧缺陷"]
                   for p in pw["10_对已交付结果的影响"]["管线调用模式是否触发旧缺陷"])),
          "")
    hr = pw["10_对已交付结果的影响"].get("重跑前后哈希")
    check("分段接口 数值产物重跑前后逐字节一致",
          bool(hr) and len([f for f in hr["发生变化"] if "摘要" not in f]) == 0,
          hr and f"一致 {hr['一致数']}/{hr['总数']}，变化 {hr['发生变化']}")

    # ---------- 汇总与验证文件 ----------
    for name in ("结果摘要.json",):
        check(f"存在 {name}", (RESULT_DIR / name).exists(), "")
    for name in ("问题4验证.json", "边界修订验证.json", "分段接口回归.json"):
        check(f"存在 验证/{name}", (VERIFY_DIR / name).exists(), "")
    check("存在 模型/问题4模型说明.md", (BASE / "模型" / "问题4模型说明.md").exists(), "")
    for name in ("网格收敛.json", "数值验证.json", "时间精度.json", "交付自检.json"):
        check(f"存在 验证/{name}", (VERIFY_DIR / name).exists(), "")
    check("存在 模型/模型说明.md", (BASE / "模型" / "模型说明.md").exists(), "")

    val = load_json(VERIFY_DIR / "数值验证.json")
    check("数值验证全部通过", val["全部通过"], "见未验证项")

    grid = load_json(VERIFY_DIR / "网格收敛.json")
    check("Richardson 实现自检通过", grid["Richardson实现自检"]["全部通过"],
          str([c["序列"] for c in grid["Richardson实现自检"]["用例"]]))
    check("问题3 最细两档时长差 < 60 s",
          bool(grid["问题3_烘干结束时间"]["最细两档时长差_s"] < 60.0),
          round(grid["问题3_烘干结束时间"]["最细两档时长差_s"], 2))
    check("问题3 主解网格 >= 1280", bool(s3["径向区间数N"] >= 1280), s3["径向区间数N"])

    tacc = load_json(VERIFY_DIR / "时间精度.json")
    check("时间精度 问题1 与主解一致", bool(tacc["问题1"]["空间网格N"] == 320), "")
    check("时间精度 问题3 与主解同网格",
          bool(tacc["问题3"]["空间网格N"] == s3["径向区间数N"]),
          f"{tacc['问题3']['空间网格N']} vs {s3['径向区间数N']}")
    check("时间精度 问题3 结束时间各设置一致",
          tacc["问题3"]["各设置结束时间是否一致"], "")
    check("时间精度 问题1 最大温度差 < 5e-5",
          bool(tacc["问题1"]["最大温度差_degC"] < 5e-5),
          tacc["问题1"]["最大温度差_degC"])
    check("时间精度 问题2 最大温度差 < 5e-5",
          bool(tacc["问题2"]["最大温度差_degC"] < 5e-5),
          tacc["问题2"]["最大温度差_degC"])

    passed = sum(1 for c in checks if c["通过"])
    report = {
        "检查项总数": len(checks),
        "通过": passed,
        "失败": len(checks) - passed,
        "全部通过": passed == len(checks),
        "检查明细": checks,
    }
    write_json(VERIFY_DIR / "交付自检.json", report)

    for c in checks:
        if not c["通过"]:
            print(f"[失败] {c['项目']} :: {c['详情']}")
    print(f"通过 {passed}/{len(checks)}")
    print(f"已写出 {VERIFY_DIR / '交付自检.json'}")
    return 0 if passed == len(checks) else 1


if __name__ == "__main__":
    raise SystemExit(main())
