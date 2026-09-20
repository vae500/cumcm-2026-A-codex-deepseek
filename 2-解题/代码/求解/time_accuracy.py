"""独立的时间离散验证：同一空间网格下只改变时间容差与最大步长。

这是与「网格收敛」互补的一项检验，**不能用质量收支的求积残差替代**：
    求积残差衡量的是「表面通量时间积分的离散误差」，
    而本项衡量的是「ODE 时间推进本身的误差」对最终交付数值的影响。

比较方式
    问题 1、2：取论文表 1-4 的全部单元格（时间点 × 半径），
              比较不同时间设置下的最大绝对差。
    问题 3  ：比较正式结束时间（首个严格达标整数秒）的差（秒），
              以及该秒与前一秒的 max_r C。

产出 2-解题/验证/时间精度.json
"""

import sys
import time
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

from common_io import PAPER_RADII_CM, VERIFY_DIR, write_json  # noqa: E402
from cylinder_fv import Model, load_bath, radii_cm_to_nodes  # noqa: E402
from run_problem3 import C_TARGET, N_MAIN as N_Q3, _first_strict_integer_second  # noqa: E402

N_Q12 = 320
Q1_TIMES = [100, 300, 600, 900, 1200, 1500, 1800]
Q2_TIMES = [1800, 3600, 5400, 7200, 9000, 10800]

# (rtol, max_step) —— 参考设置排在最前
Q1_SETTINGS = [(1e-8, 1.0), (1e-9, 0.5), (1e-10, 0.5)]
Q2_SETTINGS = [(1e-8, 1.0), (1e-9, 0.5), (1e-10, 0.5)]
Q3_SETTINGS = [(1e-8, 60.0), (1e-9, 30.0), (1e-10, 30.0)]


def solve_paper_tables(mode, N, times, rtol, max_step):
    """在论文表时间点上取解，返回 (T, C)，形状 时间点 × 论文半径。"""
    bath = load_bath()
    model = Model(mode, N, bath)
    sol = model.solve(
        float(max(times)), t_eval=np.array(times, dtype=float), rtol=rtol,
        atol_T=1e-8 if rtol >= 1e-9 else 1e-10,
        atol_C=1e-10 if rtol >= 1e-9 else 1e-12,
        max_step=max_step,
    )
    if not sol.success:
        raise RuntimeError(f"{mode} N={N} rtol={rtol} 求解失败: {sol.message}")
    idx = radii_cm_to_nodes(model.grid, PAPER_RADII_CM)
    T = sol.y[: model.n, :][idx].T
    C = sol.y[model.n :, :][idx].T
    return T, C, sol


def compare_tables(label, mode, times, settings):
    results = {}
    base = None
    for rtol, mstep in settings:
        key = f"rtol={rtol:g},max_step={mstep:g}"
        t0 = time.perf_counter()
        T, C, sol = solve_paper_tables(mode, N_Q12, times, rtol, mstep)
        wall = time.perf_counter() - t0
        results[key] = {"T": T, "C": C, "wall_s": wall, "nfev": int(sol.nfev)}
        if base is None:
            base = key

    base_T, base_C = results[base]["T"], results[base]["C"]
    diffs = []
    for key, val in results.items():
        if key == base:
            continue
        dT = np.abs(val["T"] - base_T)
        dC = np.abs(val["C"] - base_C)
        iT = np.unravel_index(np.argmax(dT), dT.shape)
        iC = np.unravel_index(np.argmax(dC), dC.shape)
        diffs.append({
            "对比": f"{key} vs {base}",
            "最大温度差_degC": float(dT.max()),
            "最大温度差位置": {
                "时间": times[iT[0]], "半径_cm": PAPER_RADII_CM[iT[1]],
                "参考值": float(base_T[iT]), "对照值": float(val["T"][iT]),
            },
            "最大浓度差": float(dC.max()),
            "最大浓度差位置": {
                "时间": times[iC[0]], "半径_cm": PAPER_RADII_CM[iC[1]],
                "参考值": float(base_C[iC]), "对照值": float(val["C"][iC]),
            },
        })

    worst_T = max(d["最大温度差_degC"] for d in diffs)
    worst_C = max(d["最大浓度差"] for d in diffs)
    return {
        "问题": label,
        "空间网格N": N_Q12,
        "论文表时间点": times,
        "论文表半径_cm": PAPER_RADII_CM,
        "设置": [
            {"设置": k, "壁钟耗时_s": v["wall_s"], "nfev": v["nfev"]}
            for k, v in results.items()
        ],
        "参考设置": base,
        "逐项对比": diffs,
        "最大温度差_degC": float(worst_T),
        "最大浓度差": float(worst_C),
        "四位小数是否受影响": bool(worst_T >= 5e-5 or worst_C >= 5e-5),
    }


def q3_duration(N, rtol, max_step, t_cap=60 * 86400.0):
    bath = load_bath()
    model = Model("appendix3", N, bath)

    def ev(t, y):
        return float(np.max(y[model.n :])) - C_TARGET

    ev.terminal = True
    ev.direction = -1
    t0 = time.perf_counter()
    probe = model.solve(
        t_cap, rtol=rtol,
        atol_T=1e-8 if rtol >= 1e-9 else 1e-10,
        atol_C=1e-10 if rtol >= 1e-9 else 1e-12,
        max_step=max_step, events=ev, dense_output=True,
    )
    wall = time.perf_counter() - t0
    if not len(probe.t_events[0]):
        raise RuntimeError(f"N={N} rtol={rtol} 未达到阈值")
    t_star = float(probe.t_events[0][0])
    t_end, maxC_end_pred = _first_strict_integer_second(probe.sol, t_star, model.n)
    if t_end is None:
        raise RuntimeError("未找到严格达标的整数秒")
    maxC_end = float(np.max(probe.sol(t_end)[model.n :]))
    maxC_prev = float(np.max(probe.sol(t_end - 1.0)[model.n :]))
    return {
        "rtol": rtol,
        "max_step": max_step,
        "临界时刻_t_star_s": t_star,
        "正式结束时间_s": t_end,
        "正式结束时间_h": t_end / 3600.0,
        "maxC_at_end": maxC_end,
        "maxC_at_end_minus_1s": maxC_prev,
        "严格达标": bool(maxC_end < C_TARGET and maxC_prev >= C_TARGET),
        "壁钟耗时_s": wall,
        "nfev": int(probe.nfev),
    }


def main() -> int:
    report = {
        "说明": (
            "同一空间网格下只改变时间容差 rtol/atol 与最大步长，检验时间离散对交付数值的影响。"
            "与质量收支的求积残差是两回事，不可互相替代。"
        ),
        "参考设置": "每组的第一项（与主解使用的设置一致）",
    }

    report["问题1"] = compare_tables("问题1（表1温度、表2水分浓度）", "appendix2",
                                     Q1_TIMES, Q1_SETTINGS)
    report["问题2"] = compare_tables("问题2（表3温度、表4水分浓度）", "appendix3",
                                     Q2_TIMES, Q2_SETTINGS)

    q3 = [q3_duration(N_Q3, rtol, ms) for rtol, ms in Q3_SETTINGS]
    base = q3[0]
    q3_cmp = []
    for r in q3[1:]:
        q3_cmp.append({
            "对比": f"rtol={r['rtol']:g},max_step={r['max_step']:g} vs 参考",
            "结束时间差_s": r["正式结束时间_s"] - base["正式结束时间_s"],
            "结束时间差_h": (r["正式结束时间_s"] - base["正式结束时间_s"]) / 3600.0,
            "临界时刻差_s": r["临界时刻_t_star_s"] - base["临界时刻_t_star_s"],
            "maxC_at_end": r["maxC_at_end"],
            "前一秒maxC": r["maxC_at_end_minus_1s"],
            "严格达标": r["严格达标"],
        })
    report["问题3"] = {
        "问题": "问题3（烘干结束时间）",
        "空间网格N": N_Q3,
        "各设置": q3,
        "逐项对比": q3_cmp,
        "最大结束时间差_s": float(max(abs(c["结束时间差_s"]) for c in q3_cmp)),
        "参考设置结束时间_s": base["正式结束时间_s"],
        "各设置结束时间是否一致": bool(
            len({r["正式结束时间_s"] for r in q3}) == 1
        ),
        "各设置严格达标": bool(all(r["严格达标"] for r in q3)),
    }

    report["结论"] = {
        "问题1最大差_温度": report["问题1"]["最大温度差_degC"],
        "问题1最大差_浓度": report["问题1"]["最大浓度差"],
        "问题2最大差_温度": report["问题2"]["最大温度差_degC"],
        "问题2最大差_浓度": report["问题2"]["最大浓度差"],
        "问题3结束时间最大差_s": report["问题3"]["最大结束时间差_s"],
    }

    write_json(VERIFY_DIR / "时间精度.json", report)

    for key in ("问题1", "问题2"):
        s = report[key]
        print(f"{key} (N={s['空间网格N']}) 参考 {s['参考设置']}")
        for d in s["逐项对比"]:
            print(f"  {d['对比']}")
            print(f"    最大温度差 {d['最大温度差_degC']:.3e} degC @ "
                  f"t={d['最大温度差位置']['时间']}s r={d['最大温度差位置']['半径_cm']}cm")
            print(f"    最大浓度差 {d['最大浓度差']:.3e} @ "
                  f"t={d['最大浓度差位置']['时间']}s r={d['最大浓度差位置']['半径_cm']}cm")
    print("问题3 结束时间")
    for r in q3:
        print(f"  rtol={r['rtol']:g} max_step={r['max_step']:g}: "
              f"结束={r['正式结束时间_s']:.0f}s ({r['正式结束时间_h']:.4f}h) "
              f"maxC_end={r['maxC_at_end']:.3e} 严格达标={r['严格达标']}")
    print(f"  最大结束时间差 = {report['问题3']['最大结束时间差_s']:.2f} s")
    print(f"已写出 {VERIFY_DIR / '时间精度.json'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
