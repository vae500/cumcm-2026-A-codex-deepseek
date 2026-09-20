"""问题 4：变半径（收缩）圆柱烘干求解与交付。

交付
    2-解题/结果/问题4/result4_raw.npz  每 60 s（不含 t0）+ 终点，物理半径每 0.1 cm，
                                       含有效掩码、R(t)、表面值
    2-解题/结果/问题4/表6_水分浓度.json 每 6 h + 终点；物理半径 0/0.5/.../当前域内 + 真实表面
    2-解题/结果/问题4/摘要.json

终点判据
    与问题 3 相同：max_r C < 0.15 kg/kg。但**严格性用实际积分到整数秒端点验证**：
      * 主解积分到 tf = 正式终点，取真实端点值（非稠密外推）检查 maxC < 0.15
      * 另一次积分到 tf = 正式终点 - 1 s，取真实端点值检查 maxC >= 0.15
    只有两者同时成立才认定该整数秒为【首个】严格达标秒。

网格
    主解 N=2560。收敛序列（小时）：
      N=160 -> 50.9613, 320 -> 50.8559, 640 -> 50.8319, 1280 -> 50.8261, 2560 -> 50.8247
    最细两档时长差 5.16 s（目标 < 60 s）。详见 2-解题/验证/问题4验证.json。
"""

import sys
import time
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

from common_io import RESULT_DIR, npz_save, summarise_solver, write_json  # noqa: E402
from cylinder_fv import solve_piecewise  # noqa: E402
from problem4_shrinking import (  # noqa: E402
    C_TARGET,
    T_CAP,
    Radius,
    ShrinkingModel,
    find_end_time,
)

OUT = RESULT_DIR / "问题4"
N_MAIN = 2560
RTOL = 1e-8
ATOL_T = 1e-8
ATOL_C = 1e-10
MAX_STEP = 60.0

TABLE_RADII_CM = [0.0, 0.5, 1.0, 1.5, 2.0]
FULL_RADII_CM = [round(0.1 * i, 1) for i in range(21)]


def sample_physical(model, y, R, radii_cm):
    """把 x 网格上的解插值到「物理半径」。

    域外（r > R）一律返回 None 并标 invalid —— 绝不外插成有效药材数值。
    r = 0 与 r = R 恰好落在节点 0 与节点 N 上，直接取节点值，无插值误差。
    """
    T, C = model.unpack(y)
    xnodes = model.gx.r
    Ts, Cs, valid = [], [], []
    for rc in radii_cm:
        xi = (rc * 1e-2) / R
        if xi > 1.0 + 1e-12:
            Ts.append(None)
            Cs.append(None)
            valid.append(False)
        elif abs(xi - 1.0) <= 1e-12:
            Ts.append(float(T[-1]))
            Cs.append(float(C[-1]))
            valid.append(True)
        elif xi <= 0.0:
            Ts.append(float(T[0]))
            Cs.append(float(C[0]))
            valid.append(True)
        else:
            Ts.append(float(np.interp(xi, xnodes, T)))
            Cs.append(float(np.interp(xi, xnodes, C)))
            valid.append(True)
    return Ts, Cs, valid


def main() -> int:
    t_start = time.perf_counter()
    rad = Radius()
    model = ShrinkingModel("appendix4", N_MAIN, radius=rad)

    # ---------- 1) 事件探测：定位临界时刻与候选整数秒 ----------
    t_star, t_end, maxC_at_t_star, probe = find_end_time(
        model, rtol=RTOL, atol_T=ATOL_T, atol_C=ATOL_C, max_step=MAX_STEP,
    )
    if t_star is None:
        msg = (f"积分到 {T_CAP:.0f} s 仍未出现 max_r C = {C_TARGET}；"
               f"末态 maxC = {maxC_at_t_star}")
        write_json(OUT / "摘要.json", {"达到阈值": False, "说明": msg})
        print("问题4 未达标:", msg)
        return 1

    # ---------- 2) 主解：积分到正式终点，末点即真实端点 ----------
    grid60 = np.arange(60.0, t_end + 1e-9, 60.0)
    t_eval = np.unique(np.concatenate([grid60, [t_end]]))
    t_eval = t_eval[(t_eval > 0.0) & (t_eval <= t_end)]

    # 在 14400 s 处拆段积分，精确处理烘房条件跳变
    sol = solve_piecewise(
        model, t_end, t_eval=t_eval, rtol=RTOL, atol_T=ATOL_T, atol_C=ATOL_C,
        max_step=MAX_STEP,
    )
    if not sol.success:
        print("主解失败:", sol.message)
        return 1
    t_out = sol.t
    maxC_out = sol.y[model.n :, :].max(axis=0)
    maxC_end = float(maxC_out[-1])          # 真实端点值

    # ---------- 3) 严格性验证：实际积分到 终点-1 s ----------
    sol_prev = solve_piecewise(
        model, t_end - 1.0, t_eval=np.array([t_end - 1.0]), rtol=RTOL,
        atol_T=ATOL_T, atol_C=ATOL_C, max_step=MAX_STEP,
    )
    if not sol_prev.success:
        print("前一秒验证求解失败:", sol_prev.message)
        return 1
    maxC_prev = float(np.max(sol_prev.y[model.n :, -1]))   # 真实端点值

    verify_ok = bool(maxC_end < C_TARGET and maxC_prev >= C_TARGET)
    r_ends = [rad(float(t)) for t in t_out]

    # ---------- 4) 原始结果：每 60 s + 终点，物理半径每 0.1 cm ----------
    T_raw = np.full((t_out.size, len(FULL_RADII_CM)), np.nan)
    C_raw = np.full((t_out.size, len(FULL_RADII_CM)), np.nan)
    valid = np.zeros((t_out.size, len(FULL_RADII_CM)), dtype=bool)
    T_surf = np.empty(t_out.size)
    C_surf = np.empty(t_out.size)
    for i in range(t_out.size):
        Ts, Cs, vs = sample_physical(model, sol.y[:, i], r_ends[i], FULL_RADII_CM)
        for j, (a, b, v) in enumerate(zip(Ts, Cs, vs)):
            valid[i, j] = v
            if v:
                T_raw[i, j] = a
                C_raw[i, j] = b
        T_surf[i], C_surf[i] = model.surface_values(sol.y[:, i])

    npz_save(
        OUT / "result4_raw.npz",
        t=t_out,
        radii_cm=np.array(FULL_RADII_CM),
        T=T_raw,
        C=C_raw,
        valid=valid,
        R_cm=np.array(r_ends) * 100.0,
        T_surface=T_surf,
        C_surface=C_surf,
        N=np.array(N_MAIN),
        t_star=np.array(t_star),
        t_end_formal=np.array(t_end),
    )

    # ---------- 5) 论文表 6 ----------
    six_h = np.arange(21600.0, t_end + 1e-9, 21600.0)
    t6 = np.unique(np.concatenate([six_h, [t_end]]))
    t6 = t6[t6 <= t_end + 1e-9]

    lookup = {round(float(tt), 6): i for i, tt in enumerate(t_out)}
    rows = []
    for tt in t6:
        i = lookup.get(round(float(tt), 6))
        if i is None:
            i = int(np.argmin(np.abs(t_out - tt)))
        R_i = r_ends[i]
        Ts, Cs, vs = sample_physical(model, sol.y[:, i], R_i, TABLE_RADII_CM)
        cells = []
        # 注意：sample_physical 返回 (温度, 浓度, 有效)；此处变量名与被赋对象一一对应
        for rc, c_val, t_val, vv in zip(TABLE_RADII_CM, Cs, Ts, vs):
            cells.append({
                "到中心距离_cm": rc,
                "在域内": bool(vv),
                "水分浓度": round(c_val, 4) if vv else None,
                "水分浓度_未四舍五入": c_val if vv else None,
                "温度_degC": round(t_val, 4) if vv else None,
                "说明": None if vv else f"超出当前半径 {R_i*100:.4f} cm，非有效药材数值",
            })
        rows.append({
            "时间_h": round(float(tt) / 3600.0, 6),
            "时间_s": float(tt),
            "是烘干结束时间": bool(abs(float(tt) - t_end) < 1e-9),
            "当前半径R_cm": round(R_i * 100.0, 6),
            "各半径单元格": cells,
            "表面_水分浓度": round(float(C_surf[i]), 4),
            "表面_水分浓度_未四舍五入": float(C_surf[i]),
            "表面_温度_degC": round(float(T_surf[i]), 4),
        })

    end_row = rows[-1]
    end_cells = [c["水分浓度_未四舍五入"] for c in end_row["各半径单元格"]
                 if c["在域内"]]
    write_json(
        OUT / "表6_水分浓度.json",
        {
            "说明": ("问题 4 水分浓度：每 6 h 与烘干结束时间；物理半径 0/0.5/1/1.5/2 cm 中"
                     "位于当前域内者，另加真实表面 R(t)"),
            "单位": "kg/kg",
            "烘干结束时间_s": t_end,
            "烘干结束时间_h": t_end / 3600.0,
            "判定方式": "首个 max_r C 严格小于 0.15 的整数秒（实际积分端点验证）",
            "域外处理": "r > R(t) 的单元格标为不在域内、数值为 null，不做任何外插",
            "末行说明": (
                "末行（烘干结束时间）各半径的未四舍五入最大值为 "
                f"{max(end_cells):.10e}，严格小于 0.15；"
                "按题目要求保留四位小数后中心列显示为 0.1500，这是四舍五入的结果，"
                "不代表等于阈值。判定依据始终是未四舍五入的原始解。"
            ),
            "第四位小数说明": (
                "四位小数稳定性按**实际舍入单元格**比较，且覆盖表 6 全部有效数值"
                "（8 个 6 h 行的固定半径与真实表面共 32 个，加各自终点 4 个，合计 36 个）；"
                "逐项结果见 2-解题/验证/问题4验证.json 第 7 项，"
                "完整 raw 网格的稳定性同样记录在该文件。此处不预设结论。"
            ),
            "行": rows,
        },
    )

    # ---------- 6) 摘要 ----------
    elapsed = time.perf_counter() - t_start
    summary = {
        "问题": 4,
        "参数来源": "附录 4",
        "运行命令": "python 2-解题/代码/求解/run_problem4.py",
        "工作目录": str(Path.cwd()),
        "坐标与对流项": "x=r/R(t) 归一化坐标；均匀收缩下对流项严格相消，x 形式不含对流项",
        "径向区间数N": N_MAIN,
        "dx": model.dx,
        "容差": {"rtol": RTOL, "atol_T": ATOL_T, "atol_C": ATOL_C},
        "max_step_s": MAX_STEP,
        "积分上限_s": T_CAP,
        "阈值_kgkg": C_TARGET,
        "临界时刻_t_star_s": t_star,
        "临界时刻_t_star_h": t_star / 3600.0,
        "烘干结束时间_s": t_end,
        "烘干结束时间_h": t_end / 3600.0,
        "烘干结束时间_天": t_end / 86400.0,
        "maxC_at_t_star": maxC_at_t_star,
        "maxC_at_end_真实端点": maxC_end,
        "maxC_at_end_minus_1s_真实端点": maxC_prev,
        "严格达标自检通过": verify_ok,
        "自检方式": "两次实际积分分别到 t_end-1 s 与 t_end，取真实端点值判定（非稠密外推）",
        "是否用到附件2时域之外": rad.used_extrapolation(t_end),
        "附件2时域_s": [float(rad.t[0]), float(rad.t_max)],
        "最大值是否在中心": bool(int(np.argmax(sol.y[model.n :, -1])) == 0),
        "输出行数": int(t_out.size),
        "输出时间范围_s": [float(t_out[0]), float(t_out[-1])],
        "输出不含t0": bool(t_out[0] > 0.0),
        "输出不超正式终点": bool(t_out[-1] <= t_end + 1e-9),
        "末端半径_cm": float(r_ends[-1]) * 100.0,
        "半径数据": rad.describe(),
        "求解器_探测": summarise_solver(probe),
        "求解器_主解": summarise_solver(sol),
        "求解器_前一秒": summarise_solver(sol_prev),
        "第四位小数说明": (
            "四位小数稳定性按**实际舍入单元格**比较，表 6 覆盖全部 36 个有效数值"
            "（8 个 6 h 行的固定半径与真实表面共 32 个 + 各自终点 4 个），"
            "另有完整 raw 网格的比较。逐项结果见 2-解题/验证/问题4验证.json 第 7 项；"
            "此处不预设结论，以该文件的实际比较为准。"
        ),
        "壁钟耗时_s": elapsed,
    }
    write_json(OUT / "摘要.json", summary)

    print(f"问题4 完成 N={N_MAIN} 耗时={elapsed:.1f}s")
    print(f"  t_star = {t_star:.6f} s ({t_star/3600:.4f} h), maxC={maxC_at_t_star!r}")
    print(f"  正式终点 = {t_end:.1f} s ({t_end/3600:.4f} h = {t_end/86400:.4f} 天)")
    print(f"  maxC 终点(真实端点) = {maxC_end!r}  (<0.15: {maxC_end < C_TARGET})")
    print(f"  maxC 前一秒(真实端点) = {maxC_prev!r}  (>=0.15: {maxC_prev >= C_TARGET})")
    print(f"  严格达标自检: {verify_ok}")
    print(f"  用到附件2时域之外: {rad.used_extrapolation(t_end)}  末端半径={r_ends[-1]*100:.4f} cm")
    print(f"  输出行数={t_out.size}, 首行t={t_out[0]:.0f}s, 末行t={t_out[-1]:.0f}s")
    print("  表6 (水分浓度 kg/kg; -- 表示超出当前半径):")
    for r in rows:
        cells = "  ".join(
            (f"{c['水分浓度']:.4f}" if c["在域内"] else "  --  ") for c in r["各半径单元格"]
        )
        print(f"    {r['时间_h']:>8.3f}h R={r['当前半径R_cm']:.4f}cm | {cells} | 表面 {r['表面_水分浓度']:.4f}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
