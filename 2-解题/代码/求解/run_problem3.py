"""问题 3：求烘干结束时间（各处水分浓度 < 0.15 kg/kg）。

两个时间概念必须分开
    t_star        临界时刻：max_r C(r,t) 恰好等于 0.15 的时刻（事件根）。
                  该点处 max_r C = 0.15，浮点上可能算成 0.14999999999999902，
                  这只是舍入噪声，**不能**用来声称"已经严格低于阈值"。
    正式结束时间   首个整数秒，其 max_r C **严格小于** 0.15（用未四舍五入的原始解判定）。
                  **所有交付（raw 末行、表 5 末行、摘要）统一使用该值。**

输出网格
    每 60 s，**不含 t=0**，且不超过正式结束时间；末尾追加正式结束时间并去重。
    `result3_raw.npz` 的末行、`表5_水分浓度.json` 的末行都落在正式结束时间上。

网格
    主解 N=2560。问题 3 的结束时间对径向网格高度敏感（表面形成 D 极小的干皮层，
    D 随 C 变化约 5 个数量级）：
        N=40 -> 226.5453 h, N=80 -> 88.1319 h, N=160 -> 60.2157 h,
        N=320 -> 57.5648 h, N=640 -> 57.2375 h, N=1280 -> 57.1836 h,
        N=2560 -> 57.1727 h
    最细两档(N=1280/2560)时长差 39.34 s (< 60 s)，Richardson 外推 57.1699 h。
    Richardson 外推**只用于估计误差量级**，不得把外推时刻与未外推的浓度值配对使用。
    详见 2-解题/验证/网格收敛.json。
"""

import sys
import time
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

from common_io import (  # noqa: E402
    FULL_RADII_CM,
    PAPER_RADII_CM,
    RESULT_DIR,
    npz_save,
    summarise_solver,
    write_json,
)
from cylinder_fv import (  # noqa: E402
    Model,
    load_bath,
    radii_cm_to_nodes,
    solve_piecewise,
)

OUT = RESULT_DIR / "问题3"
C_TARGET = 0.15
N_MAIN = 2560
RTOL = 1e-8
ATOL_T = 1e-8
ATOL_C = 1e-10
MAX_STEP = 60.0
T_CAP = 60 * 86400.0        # 60 天，远超预期，超限即如实报告未达到


def _first_strict_integer_second(sol_fn, t_star, n):
    """在 t_star 附近的整数秒上扫描，返回首个 max_r C 严格 < 阈值的整数秒。

    用求解器稠密输出取值，判定完全基于未四舍五入的原始解。
    """
    k0 = int(np.floor(t_star))
    for k in range(k0 - 2, k0 + 21):
        if k < 0:
            continue
        val = float(np.max(sol_fn(float(k))[n:]))
        if val < C_TARGET:
            return float(k), val
    return None, None


def solve_q3(N, rtol=RTOL, max_step=MAX_STEP, t_cap=T_CAP):
    """返回结果字典。正式结束时间由未舍入解判定并写入 raw/表 5/摘要。"""
    bath = load_bath()
    model = Model("appendix3", N, bath)

    def event_maxC(t, y):
        return float(np.max(y[model.n :])) - C_TARGET

    event_maxC.terminal = True
    event_maxC.direction = -1

    t0 = time.perf_counter()
    # 在 14400 s 处拆段积分，精确处理烘房条件跳变
    probe = solve_piecewise(
        model, t_cap, rtol=rtol, atol_T=ATOL_T, atol_C=ATOL_C,
        max_step=max_step, events=event_maxC, dense_output=True,
    )
    if not probe.success:
        raise RuntimeError(f"事件探测求解失败: {probe.message}")
    if len(probe.t_events[0]) == 0:
        return {
            "达到阈值": False,
            "说明": f"积分到 {t_cap:.0f} s 仍未出现 max_r C = {C_TARGET}",
            "积分上限_s": t_cap,
            "末态最大含水率": float(np.max(probe.y[model.n :, -1])),
            "求解器_探测事件": summarise_solver(probe),
        }, model, probe

    t_star = float(probe.t_events[0][0])
    maxC_at_t_star = float(np.max(probe.y_events[0][0][model.n :]))
    t_end, maxC_at_end_pred = _first_strict_integer_second(probe.sol, t_star, model.n)
    if t_end is None:
        raise RuntimeError("在 t_star 附近 20 秒内未找到严格达标的整数秒")

    # 正式输出：每 60 s（不含 t=0）、不超过 t_end，末尾追加 t_end 并去重
    grid60 = np.arange(60.0, t_end + 1e-9, 60.0)
    t_eval = np.unique(np.concatenate([grid60, [t_end - 1.0, t_end, t_star]]))
    t_eval = t_eval[(t_eval > 0.0) & (t_eval <= t_end)]
    # 去重（t_end 与 60 s 网格重合时只保留一个）
    t_eval = np.unique(t_eval)

    sol = solve_piecewise(
        model, t_end + 1.0, t_eval=t_eval, rtol=rtol, atol_T=ATOL_T,
        atol_C=ATOL_C, max_step=max_step,
    )
    elapsed = time.perf_counter() - t0
    if not sol.success:
        raise RuntimeError(f"输出求解失败: {sol.message}")

    t_out = sol.t
    C_all = sol.y[model.n :, :]
    T_all = sol.y[: model.n, :]
    maxC_t = C_all.max(axis=0)
    argmax_t = C_all.argmax(axis=0)

    def idx_of(t):
        return int(np.argmin(np.abs(t_out - t)))

    i_end = idx_of(t_end)
    i_prev = idx_of(t_end - 1.0)
    i_star = idx_of(t_star)

    maxC_end = float(maxC_t[i_end])
    maxC_prev = float(maxC_t[i_prev])
    maxC_star = float(maxC_t[i_star])

    # 自检：正式终点必须严格达标，其前一秒必须不达标
    verify_ok = bool(maxC_end < C_TARGET and maxC_prev >= C_TARGET)
    # 与稠密输出预测一致
    consistent = bool(abs(maxC_end - maxC_at_end_pred) < 1e-9)

    idx_full = radii_cm_to_nodes(model.grid, FULL_RADII_CM)
    idx_paper = radii_cm_to_nodes(model.grid, PAPER_RADII_CM)

    return {
        "达到阈值": True,
        "N": N,
        "阈值_kgkg": C_TARGET,
        "临界时刻_t_star_s": t_star,
        "临界时刻_t_star_h": t_star / 3600.0,
        "正式结束时间_s": float(t_end),
        "正式结束时间_h": t_end / 3600.0,
        "正式结束时间_天": t_end / 86400.0,
        "maxC_at_t_star": maxC_star,
        "maxC_at_end_minus_1s": maxC_prev,
        "maxC_at_end": maxC_end,
        "结束前1秒时间_s": float(t_end - 1.0),
        "严格达标自检通过": verify_ok,
        "与稠密输出一致": consistent,
        "自检说明": (
            "maxC_at_end < 0.15 且 maxC_at_end_minus_1s >= 0.15，"
            "说明该整数秒确实是【首个】严格低于阈值的整数秒；"
            "maxC_at_t_star 数值上等于阈值（浮点舍入），不能用来声称严格达标。"
        ),
        "最大值是否在中心": bool(argmax_t[i_end] == 0),
        "结束时刻最大含水率所在半径_cm": float(model.grid.r[argmax_t[i_end]] * 100),
        "求解器_探测事件": summarise_solver(probe),
        "求解器_输出": summarise_solver(sol),
        "壁钟耗时_s": elapsed,
        "t_out": t_out,
        "maxC_t": maxC_t,
        "T_out": T_all[idx_full, :],
        "C_out": C_all[idx_full, :],
        "T_paper": T_all[idx_paper, :],
        "C_paper": C_all[idx_paper, :],
        "index": {"end": i_end, "prev": i_prev, "star": i_star},
    }, model, sol


def main() -> int:
    res, model, sol = solve_q3(N_MAIN)
    if not res["达到阈值"]:
        write_json(OUT / "摘要.json", res)
        print("问题3 未在积分上限内达到阈值：", res["说明"])
        return 1

    t_end = res["正式结束时间_s"]
    t_all = res["t_out"]
    # 交付网格 = 每 60 s 的整数倍 + 正式结束时间。
    # 求解时额外放入 t_end-1 s 只为做严格性自检，该点不进入交付文件。
    keep = (np.abs(np.mod(t_all, 60.0)) < 1e-9) | (np.abs(t_all - t_end) < 1e-9)
    t_out = t_all[keep]
    T_raw = res["T_out"][:, keep].T
    C_raw = res["C_out"][:, keep].T
    C_paper_deliv = res["C_paper"][:, keep]

    npz_save(
        OUT / "result3_raw.npz",
        t=t_out,
        radii_cm=np.array(FULL_RADII_CM),
        T=T_raw,
        C=C_raw,
        N=np.array(N_MAIN),
        t_star=np.array(res["临界时刻_t_star_s"]),
        t_end_formal=np.array(t_end),
    )

    # 论文表 5：从 6 h 起，加正式结束时间，去重
    six_h = np.arange(21600.0, t_end + 1e-9, 21600.0)
    t5 = np.unique(np.concatenate([six_h, [t_end]]))
    t5 = t5[t5 <= t_end + 1e-9]

    lookup = {round(float(tt), 6): i for i, tt in enumerate(t_out)}
    rows = []
    for tt in t5:
        key = round(float(tt), 6)
        i = lookup.get(key)
        if i is None:
            i = int(np.argmin(np.abs(t_out - tt)))
        rows.append(
            {
                "时间_h": round(float(tt) / 3600.0, 6),
                "时间_s": float(tt),
                "是烘干结束时间": bool(abs(float(tt) - t_end) < 1e-9),
                "到中心距离_cm": PAPER_RADII_CM,
                "水分浓度": [round(float(v), 4) for v in C_paper_deliv[:, i]],
                "水分浓度_未四舍五入": [
                    float(v) for v in C_paper_deliv[:, i]
                ],
            }
        )

    end_row = rows[-1]
    end_max_unrounded = max(end_row["水分浓度_未四舍五入"])
    write_json(
        OUT / "表5_水分浓度.json",
        {
            "说明": "问题 3 水分浓度，从 6 h 起每 6 h 加烘干结束时间，半径每 0.5 cm",
            "单位": "kg/kg",
            "烘干结束时间_s": t_end,
            "烘干结束时间_h": res["正式结束时间_h"],
            "判定方式": "首个 max_r C 严格小于 0.15 的整数秒（未四舍五入判定）",
            "末行说明": (
                "末行（烘干结束时间）处最大水分浓度的未四舍五入值为 "
                f"{end_max_unrounded:.10e}，严格小于 0.15；"
                "按题目要求保留四位小数后显示为 0.1500，这是四舍五入的结果，"
                "不代表等于阈值。判定依据始终是未四舍五入的原始解。"
            ),
            "行": rows,
        },
    )

    summary = {
        "问题": 3,
        "参数来源": "附录 3",
        "运行命令": "python 2-解题/代码/求解/run_problem3.py",
        "工作目录": str(Path.cwd()),
        "径向区间数N": N_MAIN,
        "dr_cm": model.grid.dr * 100,
        "容差": {"rtol": RTOL, "atol_T": ATOL_T, "atol_C": ATOL_C},
        "max_step_s": MAX_STEP,
        "积分上限_s": T_CAP,
        "阈值_kgkg": C_TARGET,
        "临界时刻_t_star_s": res["临界时刻_t_star_s"],
        "临界时刻_t_star_h": res["临界时刻_t_star_h"],
        "烘干结束时间_s": t_end,
        "烘干结束时间_h": res["正式结束时间_h"],
        "烘干结束时间_天": res["正式结束时间_天"],
        "maxC_at_t_star": res["maxC_at_t_star"],
        "maxC_at_end_minus_1s": res["maxC_at_end_minus_1s"],
        "maxC_at_end": res["maxC_at_end"],
        "严格达标自检通过": res["严格达标自检通过"],
        "最大值是否在中心": res["最大值是否在中心"],
        "是否早于72h": bool(t_end < 259200.0),
        "输出行数": int(t_out.size),
        "输出时间范围_s": [float(t_out[0]), float(t_out[-1])],
        "输出不含t0": bool(t_out[0] > 0.0),
        "输出不超正式终点": bool(t_out[-1] <= t_end + 1e-9),
        "求解器_探测事件": res["求解器_探测事件"],
        "求解器_输出": res["求解器_输出"],
        "壁钟耗时_s": res["壁钟耗时_s"],
    }
    write_json(OUT / "摘要.json", summary)

    print(f"问题3 完成 N={N_MAIN} 耗时={res['壁钟耗时_s']:.1f}s")
    print(f"  临界时刻 t_star = {res['临界时刻_t_star_s']:.6f} s "
          f"({res['临界时刻_t_star_h']:.4f} h), maxC={res['maxC_at_t_star']!r}")
    print(f"  正式结束时间   = {t_end:.1f} s ({res['正式结束时间_h']:.4f} h "
          f"= {res['正式结束时间_天']:.4f} 天)")
    print(f"  结束前1秒 maxC = {res['maxC_at_end_minus_1s']!r} (应 >= 0.15)")
    print(f"  结束秒   maxC = {res['maxC_at_end']!r} (应 < 0.15)")
    print(f"  严格达标自检: {res['严格达标自检通过']}, 与稠密输出一致: {res['与稠密输出一致']}")
    print(f"  最大值在中心: {res['最大值是否在中心']}, 输出行数={t_out.size}, "
          f"首行 t={t_out[0]:.0f}s")
    print("  表5（从 6 h 起 + 结束）:")
    for r in rows:
        print(f"    {r['时间_h']:>9.4f} h  " + "  ".join(f"{v:.4f}" for v in r["水分浓度"]))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
