"""网格收敛研究：问题 1/2 用 40/80/160/320，问题 3 用 40~2560。

产出 2-解题/验证/网格收敛.json

背景
    问题 1/2：1800 s / 10800 s 内湿分只渗透到约 0.3~0.9 cm，收敛很快，
              但 N=80 的表面含水率仍差约 8e-5（第四位小数边界），
              故主解取 N=320（误差约 5e-6）。
    问题 3  ：会形成 D 极小（随 C 变化约 5 个数量级）的表面干皮层，
              烘干结束时间对径向分辨率高度敏感，必须细化到 N=2560 才能
              让最细两档时长差小于 60 s。

本文件同时包含 Richardson 外推实现的自检（见 self_test_richardson）。
"""

import json
import sys
import time
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

from common_io import VERIFY_DIR, write_json  # noqa: E402
from cylinder_fv import Model, load_bath, radii_cm_to_nodes  # noqa: E402

RTOL = 1e-8
ATOL_T = 1e-8
ATOL_C = 1e-10


def probe_fixed_radius(mode, N, t_end, radii_cm, max_step=1.0):
    model = Model(mode, N, load_bath())
    sol = model.solve(
        t_end, t_eval=[t_end], rtol=RTOL, atol_T=ATOL_T, atol_C=ATOL_C,
        max_step=max_step,
    )
    if not sol.success:
        raise RuntimeError(f"N={N} 求解失败: {sol.message}")
    idx = radii_cm_to_nodes(model.grid, radii_cm)
    T = sol.y[: model.n, -1][idx]
    C = sol.y[model.n :, -1][idx]
    return {"N": N, "dr_cm": model.grid.dr * 100,
            "T": [float(v) for v in T], "C": [float(v) for v in C]}


def probe_q3_time(N, max_step=60.0, t_cap=60 * 86400.0):
    model = Model("appendix3", N, load_bath())

    def ev(t, y):
        return float(np.max(y[model.n :])) - 0.15

    ev.terminal = True
    ev.direction = -1
    t0 = time.perf_counter()
    sol = model.solve(
        t_cap, rtol=RTOL, atol_T=ATOL_T, atol_C=ATOL_C, max_step=max_step, events=ev
    )
    dt = time.perf_counter() - t0
    te = sol.t_events[0]
    return {
        "N": N,
        "dr_cm": model.grid.dr * 100,
        "烘干结束时间_s": float(te[0]) if len(te) else None,
        "烘干结束时间_h": float(te[0]) / 3600.0 if len(te) else None,
        "nfev": int(sol.nfev),
        "壁钟耗时_s": dt,
    }


def richardson(values_by_N, order_guess=2.0):
    """Richardson 外推：由最后两档网格估计 N -> inf 的收敛值。

    设 v(h) = a + b*h^p，h 与 1/N 成正比。记
        N_coarse < N_fine,  r = N_fine / N_coarse = h_coarse / h_fine
        diff = v(N_coarse) - v(N_fine)
    则
        a = v(N_fine) - diff / (r^p - 1)

    **注意是「减去」**：v(N_fine) 落在真值哪一侧由 diff 的符号决定，
    符号写反会把外推值推向远离真值的方向（上一轮 F1 即此错误）。

    观测阶 p 由连续三档估计：p = log(d_coarse / d_fine) / log(r)，
    其中 d_coarse = v(N_{-3}) - v(N_{-2})，d_fine = v(N_{-2}) - v(N_{-1})。
    """
    Ns = sorted(values_by_N)
    if len(Ns) < 2:
        return None
    n_coarse, n_fine = Ns[-2], Ns[-1]
    v_coarse, v_fine = values_by_N[n_coarse], values_by_N[n_fine]
    if v_coarse is None or v_fine is None:
        return None

    r = n_fine / n_coarse           # = h_coarse / h_fine
    diff = v_coarse - v_fine        # 网格加密后值的变化量

    order = None
    if len(Ns) >= 3:
        v_prev = values_by_N[Ns[-3]]
        if v_prev is not None:
            d_coarse = v_prev - v_coarse
            if abs(diff) > 1e-15 and d_coarse / diff > 0.0:
                order = float(np.log(abs(d_coarse / diff)) / np.log(r))

    p = order if order else order_guess
    factor = r ** p - 1.0
    converged = float(v_fine - diff / factor)
    return {
        "收敛值": converged,
        "观测阶": order,
        "所用阶": float(p),
        "加密比": float(r),
        "最后两网格原始值": [float(v_coarse), float(v_fine)],
        "最后两网格差": float(diff),
        "最细网格误差估计": float(abs(v_fine - converged)),
        "次细网格误差估计": float(abs(v_coarse - converged)),
    }


def self_test_richardson():
    """用已知序列检验外推实现，避免符号/方向再次写反。

    构造 v(N) = a + b/N^2（即 v(h) = a + b*h^2，h = 1/N），
    外推应精确还原 a；同时用一阶序列检查观测阶识别。

    收敛值容差取 1e-9；观测阶容差取 1e-6，因为 p 是由两个 ~a 量级的差值之比取对数得到的，
    在 a~57、最后两档差 ~4.6e-6 时会带上 ~8e-9 的消去误差，1e-9 的容差本就不可能达到。
    """
    results = []
    TOL_VALUE = 1e-9
    TOL_ORDER = 1e-6

    # --- 二阶序列：应精确还原 a ---
    a_true, b_true = 57.0, 10.0
    seq = {N: a_true + b_true / N ** 2 for N in (640, 1280, 2560)}
    res = richardson(seq)
    results.append({
        "序列": "v(N) = 57 + 10/N^2",
        "真值": a_true,
        "外推值": res["收敛值"],
        "绝对误差": abs(res["收敛值"] - a_true),
        "观测阶": res["观测阶"],
        "阶误差": abs(res["观测阶"] - 2.0),
        "通过": abs(res["收敛值"] - a_true) < TOL_VALUE
        and abs(res["观测阶"] - 2.0) < TOL_ORDER,
    })

    # --- 一阶序列：应识别出 p=1 并还原 a ---
    a1, b1 = 3.0, 7.0
    seq1 = {N: a1 + b1 / N for N in (100, 200, 400)}
    res1 = richardson(seq1)
    results.append({
        "序列": "v(N) = 3 + 7/N",
        "真值": a1,
        "外推值": res1["收敛值"],
        "绝对误差": abs(res1["收敛值"] - a1),
        "观测阶": res1["观测阶"],
        "阶误差": abs(res1["观测阶"] - 1.0),
        "通过": abs(res1["收敛值"] - a1) < TOL_VALUE
        and abs(res1["观测阶"] - 1.0) < TOL_ORDER,
    })

    # --- 方向检查：递减序列的外推必须低于最细网格值 ---
    decreasing = {64: 5.0, 128: 4.0, 256: 3.5}
    res2 = richardson(decreasing)
    results.append({
        "序列": "递减序列 {64:5.0, 128:4.0, 256:3.5}",
        "外推值": res2["收敛值"],
        "最细网格值": 3.5,
        "通过": res2["收敛值"] < 3.5,
        "说明": "序列随网格加密下降时，外推值必须继续下降；写反会得到 >3.5 的错误结果。",
    })

    return {
        "全部通过": all(r["通过"] for r in results),
        "用例": results,
    }


def main() -> int:
    report = {
        "说明": (
            "固定半径径向一维有限体积的网格收敛研究。时间容差固定 rtol=1e-8、"
            "atol_T=1e-8、atol_C=1e-10，只改变径向区间数 N。"
            "本文件只回答「空间网格」的收敛性；时间容差/步长的独立检验见 时间精度.json。"
        ),
        "时间积分": {"method": "BDF", "rtol": RTOL, "atol_T": ATOL_T, "atol_C": ATOL_C},
        "Richardson实现自检": self_test_richardson(),
    }

    # ---- 问题 1：t=1800 s ----
    q1_Ns = [40, 80, 160, 320]
    q1 = [probe_fixed_radius("appendix2", N, 1800.0, [0.0, 2.0], 1.0) for N in q1_Ns]
    report["问题1_t=1800s"] = {
        "各网格": q1,
        "T_中心_外推": richardson({r["N"]: r["T"][0] for r in q1}),
        "T_表面_外推": richardson({r["N"]: r["T"][1] for r in q1}),
        "C_中心_外推": richardson({r["N"]: r["C"][0] for r in q1}),
        "C_表面_外推": richardson({r["N"]: r["C"][1] for r in q1}),
    }

    # ---- 问题 2：t=10800 s ----
    q2_Ns = [40, 80, 160, 320]
    q2 = [probe_fixed_radius("appendix3", N, 10800.0, [0.0, 2.0], 1.0) for N in q2_Ns]
    report["问题2_t=10800s"] = {
        "各网格": q2,
        "T_中心_外推": richardson({r["N"]: r["T"][0] for r in q2}),
        "T_表面_外推": richardson({r["N"]: r["T"][1] for r in q2}),
        "C_中心_外推": richardson({r["N"]: r["C"][0] for r in q2}),
        "C_表面_外推": richardson({r["N"]: r["C"][1] for r in q2}),
    }

    # ---- 问题 3：烘干结束时间 ----
    q3_Ns = [40, 80, 160, 320, 640, 1280, 2560]
    q3 = [probe_q3_time(N) for N in q3_Ns]
    ex = richardson({r["N"]: r["烘干结束时间_h"] for r in q3})
    # 相邻细网格时长差（秒），用于判断最细两档是否已足够接近
    adjacent = []
    for i in range(1, len(q3)):
        d = q3[i - 1]["烘干结束时间_s"] - q3[i]["烘干结束时间_s"]
        adjacent.append({
            "网格对": [q3[i - 1]["N"], q3[i]["N"]],
            "时长差_s": d,
            "小于60s": bool(d < 60.0),
        })
    report["问题3_烘干结束时间"] = {
        "各网格": q3,
        "外推": ex,
        "相邻细网格时长差": adjacent,
        "最细两档时长差_s": adjacent[-1]["时长差_s"] if adjacent else None,
        "外推误差估计": {
            "最细网格": q3[-1]["N"],
            "最细网格误差估计_h": ex["最细网格误差估计"] if ex else None,
            "最细网格误差估计_s": ex["最细网格误差估计"] * 3600.0 if ex else None,
            "次细网格误差估计_h": ex["次细网格误差估计"] if ex else None,
            "次细网格误差估计_s": ex["次细网格误差估计"] * 3600.0 if ex else None,
            "说明": "误差估计来自外推，仅用于估计量级；外推时刻不得与未外推的浓度值配对使用。",
        },
    }

    write_json(VERIFY_DIR / "网格收敛.json", report)

    # ---- 控制台摘要 ----
    print("问题1 t=1800s  T(中心)/T(表面)  C(中心)/C(表面)")
    for r in q1:
        print(f"  N={r['N']:<4} dr={r['dr_cm']:.5f}cm  "
              f"T=({r['T'][0]:.6f}, {r['T'][1]:.6f})  C=({r['C'][0]:.6f}, {r['C'][1]:.6f})")
    print("问题2 t=10800s")
    for r in q2:
        print(f"  N={r['N']:<4} dr={r['dr_cm']:.5f}cm  "
              f"T=({r['T'][0]:.6f}, {r['T'][1]:.6f})  C=({r['C'][0]:.6f}, {r['C'][1]:.6f})")
    print("问题3 烘干结束时间")
    for r in q3:
        h = r["烘干结束时间_h"]
        print(f"  N={r['N']:<5} dr={r['dr_cm']:.5f}cm  t*={h:.4f} h ({h/24:.4f} 天) "
              f"nfev={r['nfev']} {r['壁钟耗时_s']:.1f}s")
    ex = report["问题3_烘干结束时间"]["外推"]
    err = report["问题3_烘干结束时间"]["外推误差估计"]
    print(f"  Richardson 外推 t* = {ex['收敛值']:.6f} h (观测阶 {ex['观测阶']:.4f})")
    print(f"  最细网格 N={err['最细网格']} 误差估计 = {err['最细网格误差估计_s']:.2f} s")
    print(f"  最细两档时长差 = {report['问题3_烘干结束时间']['最细两档时长差_s']:.2f} s "
          f"(<60 s: {adjacent[-1]['小于60s']})")
    st = report["Richardson实现自检"]
    print(f"  Richardson 自检: {'全部通过' if st['全部通过'] else '存在失败用例'}")
    for c in st["用例"]:
        print(f"    {'PASS' if c['通过'] else 'FAIL'}  {c['序列']}")
    print(f"已写出 {VERIFY_DIR / '网格收敛.json'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
