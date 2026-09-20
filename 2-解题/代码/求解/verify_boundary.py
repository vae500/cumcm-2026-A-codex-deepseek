"""边界修订（a-boundary-revision）验证：t > 14400 s 改为 Ta = 50 degC、Ca = 0.05 kg/kg。

覆盖：
  1. 边界分支核对（14399 / 14400 / 14400+极小量）与附件 1 数组未被修改
  2. 状态在 14400 s 处连续（拆段积分，跳变只发生在边界条件上）
  3. 药材温度没有被直接设成 50（只受表面 Robin 驱动）
  4. 问题 3：N=1280/2560 空间对照 + N=2560 更严格时间容差/步长对照，
             覆盖表 5 **全部 50 格**（10 行 × 5 半径，含 54 h 行）
  5. 问题 4：N=1280/2560 空间对照 + N=2560 更严格时间容差/步长对照，
             覆盖表 6 **全部 36 格**真实浓度

产出 2-解题/验证/边界修订验证.json
"""

import json
import sys
import time
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

from common_io import PAPER_RADII_CM, RESULT_DIR, VERIFY_DIR, write_json  # noqa: E402
from cylinder_fv import (  # noqa: E402
    CA_CONST,
    T_BOUNDARY_S,
    TA_CONST,
    Model,
    bath_at,
    load_bath,
    radii_cm_to_nodes,
    solve_piecewise,
)
from problem4_shrinking import Radius, ShrinkingModel, find_end_time  # noqa: E402
from run_problem3 import _first_strict_integer_second  # noqa: E402
from run_problem4 import TABLE_RADII_CM, sample_physical  # noqa: E402

UNIT = 1e-4
C_TARGET = 0.15


# ------------------------------------------------------------------ 通用比较
def compare_cells(pairs, label):
    """pairs: [(时间, 半径|None, A, B)]，比较四位小数舍入后的单元格。"""
    diff = same = 0
    dist, samples = {}, []
    worst, worst_at = 0.0, None
    for t, rc, va, vb in pairs:
        d = abs(float(va) - float(vb))
        if d > worst:
            worst, worst_at = d, {"时间_s": t, "半径_cm": rc,
                                  "A": float(va), "B": float(vb)}
        ra, rb = round(float(va), 4), round(float(vb), 4)
        if abs(ra - rb) > 1e-12:
            diff += 1
            k = str(round(abs(ra - rb) / UNIT))
            dist[k] = dist.get(k, 0) + 1
            if len(samples) < 10:
                samples.append({"时间_s": t, "半径_cm": rc, "A": ra, "B": rb})
        else:
            same += 1
    return {"比较": label, "比较单元格数": diff + same, "不同单元格数": diff,
            "相同单元格数": same, "差异幅度分布_单位1e-4": dist,
            "未舍入最大绝对差": worst, "未舍入最大差位置": worst_at,
            "差异样例": samples}


def split_common_and_end(a_rows, b_rows):
    """把两侧行拆成「共同物理时刻」与「各自终点」两组待比较对。"""
    ca = [r for r in a_rows if not r["是终点"]]
    cb = {round(r["时间_s"], 6): r for r in b_rows if not r["是终点"]}
    common, end = [], []
    for ra in ca:
        rb = cb.get(round(ra["时间_s"], 6))
        if rb is None:
            continue
        for xa, xb in zip(ra["值"], rb["值"]):
            if xa is None or xb is None:
                continue
            common.append((ra["时间_s"], xa[0], xa[1], xb[1]))
    ea = next(r for r in a_rows if r["是终点"])
    eb = next(r for r in b_rows if r["是终点"])
    for xa, xb in zip(ea["值"], eb["值"]):
        if xa is None or xb is None:
            continue
        end.append((ea["时间_s"], xa[0], xa[1], xb[1]))
    return common, end, ea["时间_s"], eb["时间_s"]


def full_compare(a_rows, b_rows, label):
    common, end, ta_end, tb_end = split_common_and_end(a_rows, b_rows)
    cc = compare_cells(common, "共同物理时刻")
    ce = compare_cells(end, "各自终点")
    return {
        "比较": label,
        "共同物理时刻": cc,
        "各自终点": ce,
        "共同物理时刻小计_不同": cc["不同单元格数"],
        "各自终点小计_不同": ce["不同单元格数"],
        "有效数值总数": cc["比较单元格数"] + ce["比较单元格数"],
        "不同合计": cc["不同单元格数"] + ce["不同单元格数"],
        "场误差_共同时刻最大差": cc["未舍入最大绝对差"],
        "事件误差_终点时刻差_s": tb_end - ta_end,
    }


# ------------------------------------------------------------------ 问题 3
def q3_case(N, rtol=1e-8, max_step=60.0, t_cap=60 * 86400.0):
    bath = load_bath()
    model = Model("appendix3", N, bath)

    def ev(t, y):
        return float(np.max(y[model.n :])) - C_TARGET

    ev.terminal = True
    ev.direction = -1
    probe = solve_piecewise(model, t_cap, rtol=rtol, atol_T=1e-8, atol_C=1e-10,
                            max_step=max_step, events=ev, dense_output=True)
    if not probe.success or not len(probe.t_events[0]):
        raise RuntimeError(f"Q3 N={N} 未达到阈值")
    t_star = float(probe.t_events[0][0])
    t_end, _ = _first_strict_integer_second(probe.sol, t_star, model.n)

    t6 = np.unique(np.concatenate([
        np.arange(21600.0, t_end + 1e-9, 21600.0), [t_end]]))
    t6 = t6[t6 <= t_end + 1e-9]
    sol = solve_piecewise(model, t_end, t_eval=t6, rtol=rtol, atol_T=1e-8,
                          atol_C=1e-10, max_step=max_step)
    idx = radii_cm_to_nodes(model.grid, PAPER_RADII_CM)
    C = sol.y[model.n :, :][idx].T                      # (nt, 5)
    rows = []
    for i, tt in enumerate(sol.t):
        rows.append({
            "时间_s": float(tt),
            "时间_h": float(tt) / 3600.0,
            "是终点": bool(abs(float(tt) - t_end) < 1e-9),
            "值": [(rc, float(C[i, j])) for j, rc in enumerate(PAPER_RADII_CM)],
        })
    # 末行严格性（真实端点）
    sp = solve_piecewise(model, t_end - 1.0, t_eval=np.array([t_end - 1.0]),
                         rtol=rtol, atol_T=1e-8, atol_C=1e-10, max_step=max_step)
    return {
        "N": N, "rtol": rtol, "max_step": max_step,
        "t_star_s": t_star, "t_star_h": t_star / 3600.0,
        "t_end_s": t_end, "t_end_h": t_end / 3600.0,
        "maxC_at_t_star": float(np.max(probe.y_events[0][0][model.n :])),
        "maxC_at_end": float(C[-1].max()),
        "maxC_at_end_minus_1s": float(np.max(sp.y[model.n :, -1])),
        "末行严格": bool(float(C[-1].max()) < C_TARGET
                         and float(np.max(sp.y[model.n :, -1])) >= C_TARGET),
        "行数": len(rows), "半径数": len(PAPER_RADII_CM), "行": rows,
        "nfev": int(probe.nfev) + int(sol.nfev),
    }


# ------------------------------------------------------------------ 问题 4
def q4_case(N, rtol=1e-8, max_step=60.0, rad=None):
    rad = rad if rad is not None else Radius()
    model = ShrinkingModel("appendix4", N, radius=rad)
    t_star, t_end, maxC_star, probe = find_end_time(
        model, rtol=rtol, atol_T=1e-8, atol_C=1e-10, max_step=max_step)
    t6 = np.unique(np.concatenate([
        np.arange(21600.0, t_end + 1e-9, 21600.0), [t_end]]))
    t6 = t6[t6 <= t_end + 1e-9]
    sol = solve_piecewise(model, t_end, t_eval=t6, rtol=rtol, atol_T=1e-8,
                          atol_C=1e-10, max_step=max_step)
    rows = []
    for i, tt in enumerate(sol.t):
        R_i = rad(float(tt))
        Ts, Cs, vs = sample_physical(model, sol.y[:, i], R_i, TABLE_RADII_CM)
        _, C_sol = model.unpack(sol.y[:, i])
        vals = [(rc, float(c)) for rc, c, v in zip(TABLE_RADII_CM, Cs, vs) if v]
        vals.append((None, float(C_sol[-1])))            # 真实表面
        rows.append({
            "时间_s": float(tt), "时间_h": float(tt) / 3600.0,
            "是终点": bool(abs(float(tt) - t_end) < 1e-9),
            "R_cm": float(R_i) * 100.0, "值": vals,
        })
    sp = solve_piecewise(model, t_end - 1.0, t_eval=np.array([t_end - 1.0]),
                         rtol=rtol, atol_T=1e-8, atol_C=1e-10, max_step=max_step)
    maxC_end = max(v for _, v in rows[-1]["值"])
    maxC_prev = float(np.max(sp.y[model.n :, -1]))
    return {
        "N": N, "rtol": rtol, "max_step": max_step,
        "t_star_s": t_star, "t_star_h": t_star / 3600.0,
        "t_end_s": t_end, "t_end_h": t_end / 3600.0,
        "maxC_at_t_star": maxC_star,
        "maxC_at_end": maxC_end, "maxC_at_end_minus_1s": maxC_prev,
        "末行严格": bool(maxC_end < C_TARGET and maxC_prev >= C_TARGET),
        "行数": len(rows), "表面范围": [min(v for _, v in r["值"] if _ is None)
                                        for r in rows],
        "行": rows,
    }


# ------------------------------------------------------------------ 主流程
def main() -> int:
    t0 = time.perf_counter()
    tb, Ta, Cb = load_bath()
    rep = {"说明": (
        "边界修订阶段验证：t <= 14400 s 用附件 1 实测插值（14400 s 本身也取实测值），"
        "严格 t > 14400 s 起 Ta = 50 degC、Ca = 0.05 kg/kg。"
        "只做精确条件分支，不修改附件 1 数组；积分在 14400 s 处拆段。"
    )}

    # ---------- 1. 边界分支核对 ----------
    probes = [14339.0, 14399.0, 14400.0, 14400.0 + 1e-6, 14400.001, 14401.0, 1e6]
    branch = []
    for t in probes:
        a, c = bath_at(t, tb, Ta, Cb)
        branch.append({"t_s": t, "Ta": a, "Ca": c,
                       "来源": "附件1插值" if t <= T_BOUNDARY_S else "恒定边界"})
    interp_14400 = (float(np.interp(T_BOUNDARY_S, tb, Ta)),
                    float(np.interp(T_BOUNDARY_S, tb, Cb)))
    rep["1_边界分支核对"] = {
        "各时刻": branch,
        "14400s_实测插值": interp_14400,
        "14400s_取实测值": bool(abs(branch[2]["Ta"] - interp_14400[0]) < 1e-12
                                and abs(branch[2]["Ca"] - interp_14400[1]) < 1e-12),
        "14400+eps_取恒定值": bool(branch[3]["Ta"] == TA_CONST
                                   and branch[3]["Ca"] == CA_CONST),
        "14399s_仍为插值": bool(abs(branch[1]["Ta"] - np.interp(14399.0, tb, Ta)) < 1e-12),
        "附件1数组未被修改": {
            "末点Ta": float(Ta[-1]), "末点Ca": float(Cb[-1]),
            "末点仍是实测50.165/0.04986": bool(float(Ta[-1]) == 50.165
                                                and float(Cb[-1]) == 0.04986),
            "14340点未变": bool(float(Ta[-2]) == 49.805 and float(Cb[-2]) == 0.04995),
        },
        "14400s处跳变量": {"dTa": TA_CONST - interp_14400[0],
                           "dCa": CA_CONST - interp_14400[1]},
        "通过": None,
    }
    b1 = rep["1_边界分支核对"]
    b1["通过"] = bool(b1["14400s_取实测值"] and b1["14400+eps_取恒定值"]
                      and b1["14399s_仍为插值"]
                      and b1["附件1数组未被修改"]["末点仍是实测50.165/0.04986"]
                      and b1["附件1数组未被修改"]["14340点未变"])
    print(f"1 边界分支: {'PASS' if b1['通过'] else 'FAIL'} "
          f"(跳变 dTa={b1['14400s处跳变量']['dTa']:.4f} dCa={b1['14400s处跳变量']['dCa']:.2e})")

    # ---------- 2/3. 状态连续性与「药材温度不直接设为50」 ----------
    bath = load_bath()
    m = Model("appendix3", 320, bath)
    eps = 1e-6
    te = np.array([14400.0 - 1.0, 14400.0, 14400.0 + eps, 14400.0 + 1.0, 14460.0])
    sol = solve_piecewise(m, 14460.0, t_eval=te, rtol=1e-10, atol_T=1e-12,
                          atol_C=1e-14, max_step=10.0)
    T_all = sol.y[: m.n, :]
    C_all = sol.y[m.n :, :]
    i_b = 2   # index of 14400+eps
    jT = np.max(np.abs(T_all[:, i_b] - T_all[:, 1]))
    jC = np.max(np.abs(C_all[:, i_b] - C_all[:, 1]))
    surf_T = T_all[-1, :]
    mat_dev = float(np.max(np.abs(T_all - TA_CONST)))
    rep["2_状态连续性"] = {
        "时刻_s": [float(x) for x in sol.t],
        "14400至14400+eps最大状态跳变_T": jT,
        "14400至14400+eps最大状态跳变_C": jC,
        "状态连续(跳变<1e-6)": bool(jT < 1e-6 and jC < 1e-6),
        "通过": bool(jT < 1e-6 and jC < 1e-6),
        "_说明": "跳变只发生在烘房边界条件上，状态 y 在 14400 s 处应连续",
    }
    rep["3_药材温度未被直接设为50"] = {
        "表面温度_14400前/后": [float(surf_T[1]), float(surf_T[i_b])],
        "表面温度不等于50": bool(abs(surf_T[i_b] - TA_CONST) > 1e-6),
        "全场与50的最大偏差_degC": mat_dev,
        "中心温度_14400+eps": float(T_all[0, i_b]),
        "中心温度不等于50": bool(abs(T_all[0, i_b] - TA_CONST) > 1e-6),
        "_说明": "药材温度只由表面 Robin 与内部导热驱动，未被赋值为50",
        "通过": None,
    }
    r3 = rep["3_药材温度未被直接设为50"]
    r3["通过"] = bool(r3["表面温度不等于50"] and r3["中心温度不等于50"]
                      and mat_dev > 1e-6)
    print(f"2 状态连续: {'PASS' if rep['2_状态连续性']['通过'] else 'FAIL'} "
          f"(dT={jT:.2e}, dC={jC:.2e})")
    print(f"3 温度未设为50: {'PASS' if r3['通过'] else 'FAIL'} "
          f"(表面={surf_T[i_b]:.6f}, 中心={T_all[0, i_b]:.6f})")

    # ---------- 4. 问题 3 ----------
    print("  [Q3] N=2560 ...")
    q3_2560 = q3_case(2560)
    print(f"       t_star={q3_2560['t_star_h']:.6f} h, t_end={q3_2560['t_end_h']:.6f} h")
    print("  [Q3] N=1280 ...")
    q3_1280 = q3_case(1280)
    print("  [Q3] 时间容差 rtol=1e-9,max_step=30 ...")
    q3_t1 = q3_case(2560, rtol=1e-9, max_step=30.0)
    print("  [Q3] 时间容差 rtol=1e-10,max_step=30 ...")
    q3_t2 = q3_case(2560, rtol=1e-10, max_step=30.0)
    cells5 = q3_2560["行数"] * q3_2560["半径数"]
    rep["4_问题3_新边界"] = {
        "表5有效数值总数": cells5,
        "行数": q3_2560["行数"], "半径数": q3_2560["半径数"],
        "预期50格": bool(cells5 == 50),
        "N2560": {k: q3_2560[k] for k in
                  ("t_star_s", "t_star_h", "t_end_s", "t_end_h",
                   "maxC_at_t_star", "maxC_at_end", "maxC_at_end_minus_1s", "末行严格")},
        "N1280": {k: q3_1280[k] for k in
                  ("t_star_s", "t_star_h", "t_end_s", "t_end_h",
                   "maxC_at_end", "maxC_at_end_minus_1s", "末行严格")},
        "空间对照_1280vs2560": full_compare(q3_1280["行"], q3_2560["行"], "Q3 N=1280 vs 2560"),
        "时间对照_1e-9vs1e-8": full_compare(q3_2560["行"], q3_t1["行"], "Q3 rtol1e-9,max_step30 vs 基准"),
        "时间对照_1e-10vs1e-8": full_compare(q3_2560["行"], q3_t2["行"], "Q3 rtol1e-10,max_step30 vs 基准"),
        "t_star差_s_时间对照": [q3_t1["t_star_s"] - q3_2560["t_star_s"],
                                q3_t2["t_star_s"] - q3_2560["t_star_s"]],
        "t_end差_s_时间对照": [q3_t1["t_end_s"] - q3_2560["t_end_s"],
                               q3_t2["t_end_s"] - q3_2560["t_end_s"]],
        "末行严格_三档均成立": bool(q3_2560["末行严格"] and q3_t1["末行严格"]
                                    and q3_t2["末行严格"]),
        "表5行时间_h": [r["时间_h"] for r in q3_2560["行"]],
    }

    # ---------- 5. 问题 4 ----------
    rad = Radius()
    print("  [Q4] N=2560 ...")
    q4_2560 = q4_case(2560, rad=rad)
    print(f"       t_star={q4_2560['t_star_h']:.6f} h, t_end={q4_2560['t_end_h']:.6f} h")
    print("  [Q4] N=1280 ...")
    q4_1280 = q4_case(1280, rad=rad)
    print("  [Q4] 时间容差 rtol=1e-9,max_step=30 ...")
    q4_t1 = q4_case(2560, rtol=1e-9, max_step=30.0, rad=rad)
    print("  [Q4] 时间容差 rtol=1e-10,max_step=30 ...")
    q4_t2 = q4_case(2560, rtol=1e-10, max_step=30.0, rad=rad)
    cells6 = q4_2560["行数"] * 4
    rep["5_问题4_新边界"] = {
        "表6有效数值总数": cells6,
        "行数": q4_2560["行数"], "每行有效值": 4,
        "预期36格": bool(cells6 == 36),
        "N2560": {k: q4_2560[k] for k in
                  ("t_star_s", "t_star_h", "t_end_s", "t_end_h",
                   "maxC_at_t_star", "maxC_at_end", "maxC_at_end_minus_1s", "末行严格")},
        "N1280": {k: q4_1280[k] for k in
                  ("t_star_s", "t_star_h", "t_end_s", "t_end_h",
                   "maxC_at_end", "maxC_at_end_minus_1s", "末行严格")},
        "空间对照_1280vs2560": full_compare(q4_1280["行"], q4_2560["行"], "Q4 N=1280 vs 2560"),
        "时间对照_1e-9vs1e-8": full_compare(q4_2560["行"], q4_t1["行"], "Q4 rtol1e-9,max_step30 vs 基准"),
        "时间对照_1e-10vs1e-8": full_compare(q4_2560["行"], q4_t2["行"], "Q4 rtol1e-10,max_step30 vs 基准"),
        "t_star差_s_时间对照": [q4_t1["t_star_s"] - q4_2560["t_star_s"],
                                q4_t2["t_star_s"] - q4_2560["t_star_s"]],
        "t_end差_s_时间对照": [q4_t1["t_end_s"] - q4_2560["t_end_s"],
                               q4_t2["t_end_s"] - q4_2560["t_end_s"]],
        "末行严格_三档均成立": bool(q4_2560["末行严格"] and q4_t1["末行严格"]
                                    and q4_t2["末行严格"]),
        "表6行时间_h": [r["时间_h"] for r in q4_2560["行"]],
        "表面范围": [min(r["值"][-1][1] for r in q4_2560["行"]),
                     max(r["值"][-1][1] for r in q4_2560["行"])],
    }

    # ---------- 6. 与只读试算参考值交叉核对 ----------
    rep["6_与只读试算交叉核对"] = {
        "说明": ("用户给出的只读试算参考（1 ms 斜坡近似跳变）仅作交叉核对，"
                 "不是拟合目标；本实现用精确条件分支 + 拆段积分，"
                 "不追凑网传值。"),
        "参考_Q3_t_star_h": 57.475600,
        "本实现_Q3_t_star_h": q3_2560["t_star_h"],
        "Q3_差_s": (q3_2560["t_star_h"] - 57.475600) * 3600.0,
        "参考_Q4_t_star_h": 51.091049,
        "本实现_Q4_t_star_h": q4_2560["t_star_h"],
        "Q4_差_s": (q4_2560["t_star_h"] - 51.091049) * 3600.0,
        "网传值_仅记录不追凑": {"Q3": 57.4668, "Q4": 51.0823},
    }

    rep["壁钟耗时_s"] = time.perf_counter() - t0
    write_json(VERIFY_DIR / "边界修订验证.json", rep)

    print()
    print(f"Q3 表5有效格子 {cells5} (预期50), Q4 表6有效格子 {cells6} (预期36)")
    print(f"Q3 t_star={q3_2560['t_star_h']:.6f} h, 参考 57.4756 h, "
          f"差 {rep['6_与只读试算交叉核对']['Q3_差_s']:.2f} s")
    print(f"Q4 t_star={q4_2560['t_star_h']:.6f} h, 参考 51.0910 h, "
          f"差 {rep['6_与只读试算交叉核对']['Q4_差_s']:.2f} s")
    print(f"已写出 {VERIFY_DIR / '边界修订验证.json'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
