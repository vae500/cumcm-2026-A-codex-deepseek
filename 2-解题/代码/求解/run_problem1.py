"""问题 1：预热平衡阶段（附录 2 参数）固定半径径向一维求解。

输出
    2-解题/结果/问题1/result1_raw.npz      完整网格（1..1800 s 每 1 s，r 每 0.1 cm）
    2-解题/结果/问题1/表1_温度.json        论文表 1
    2-解题/结果/问题1/表2_水分浓度.json    论文表 2
    2-解题/结果/问题1/摘要.json            运行设置与代价

网格约定：节点 r_j = j*dr，主解 N=320 时 dr = 0.00625 cm，0.1 cm 恰好落在每 16 个节点上。
t=0 只是初值，写入 npz 供验证使用，不作为正式数据行（正式行从 1 s 起）。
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
    paper_table,
    summarise_solver,
    write_json,
)
from cylinder_fv import Model, load_bath, radii_cm_to_nodes, sample  # noqa: E402

OUT = RESULT_DIR / "问题1"
# 网格：任务建议先用 N=80，但收敛研究显示 N=80 在 t=1800 s 的表面含水率仍有
# 约 8e-5 的误差，恰好落在第四位小数上（1.5103 vs 收敛 1.5102）；N=320 降到约
# 5e-6，能稳定住第四位。代价可忽略，故主网格取 320。详见 2-解题/验证/网格收敛.json。
N = 320
T_END = 1800.0
RTOL = 1e-8
ATOL_T = 1e-8
ATOL_C = 1e-10
MAX_STEP = 1.0

PAPER_TIMES = [100, 300, 600, 900, 1200, 1500, 1800]


def main() -> int:
    t0 = time.perf_counter()
    bath = load_bath()
    model = Model("appendix2", N, bath)

    times = np.arange(0.0, T_END + 1.0, 1.0)          # 含 t=0
    sol = model.solve(
        T_END, t_eval=times, rtol=RTOL, atol_T=ATOL_T, atol_C=ATOL_C,
        max_step=MAX_STEP, method="BDF",
    )
    elapsed = time.perf_counter() - t0
    if not sol.success:
        print(f"求解失败: {sol.message}")
        return 1

    idx_full = radii_cm_to_nodes(model.grid, FULL_RADII_CM)
    T_full = sol.y[: model.n, :].T[:, idx_full]     # (nt, 21)
    C_full = sol.y[model.n :, :].T[:, idx_full]

    idx_paper = radii_cm_to_nodes(model.grid, PAPER_RADII_CM)
    T_paper = sol.y[: model.n, :].T[:, idx_paper]
    C_paper = sol.y[model.n :, :].T[:, idx_paper]

    npz_save(
        OUT / "result1_raw.npz",
        t=times,
        radii_cm=np.array(FULL_RADII_CM),
        T=T_full,
        C=C_full,
        N=np.array(N),
    )

    # 论文表 1/表 2 只含题目指定的 7 个时刻；完整网格在 result1_raw.npz 中
    paper_sel = {t: int(np.argmin(np.abs(times - t))) for t in PAPER_TIMES}
    paper_idx = [paper_sel[t] for t in PAPER_TIMES]
    write_json(
        OUT / "表1_温度.json",
        {
            "说明": f"问题 1 预热平衡阶段药材温度，附录 2 参数，N={N} 径向有限体积",
            "单位": "degC",
            **paper_table(times[paper_idx], T_paper[paper_idx]),
        },
    )
    write_json(
        OUT / "表2_水分浓度.json",
        {
            "说明": f"问题 1 预热平衡阶段药材水分浓度，附录 2 参数，N={N} 径向有限体积",
            "单位": "kg/kg",
            **paper_table(times[paper_idx], C_paper[paper_idx]),
        },
    )
    summary = {
        "问题": 1,
        "参数来源": "附录 2（常数 rho/cp/k，D = 7e-9*exp(-0.89/C)）",
        "运行命令": "python 2-解题/代码/求解/run_problem1.py",
        "工作目录": str(Path.cwd()),
        "径向区间数N": N,
        "节点数": model.n,
        "dr_m": model.grid.dr,
        "dr_cm": model.grid.dr * 100,
        "时间范围_s": [1, int(T_END)],
        "时间步长_s": 1,
        "径向输出_cm": FULL_RADII_CM,
        "t0说明": (
            "raw npz 保留 t=0（初值）仅供验证；正式 Excel result1.xlsx 导出时将删除 t=0 行，"
            "数据行从 t=1 s 起、共 1800 行。"
        ),
        "时间离散检验": "见 2-解题/验证/时间精度.json（rtol 1e-8/1e-9/1e-10、max_step 1/0.5 s）",
        "论文表时间点_s": PAPER_TIMES,
        "容差": {"rtol": RTOL, "atol_T": ATOL_T, "atol_C": ATOL_C},
        "max_step_s": MAX_STEP,
        "方法": "BDF + 稀疏Jacobian结构",
        "壁钟耗时_s": elapsed,
        "求解器": summarise_solver(sol),
        "末态": {
            "t_s": float(times[-1]),
            "T_中心_degC": float(T_full[-1, 0]),
            "T_表面_degC": float(T_full[-1, -1]),
            "C_中心_kgkg": float(C_full[-1, 0]),
            "C_表面_kgkg": float(C_full[-1, -1]),
        },
        "论文表取值": {
            "温度": {
                str(t): [round(float(v), 4) for v in T_paper[paper_sel[t]]]
                for t in PAPER_TIMES
            },
            "水分浓度": {
                str(t): [round(float(v), 4) for v in C_paper[paper_sel[t]]]
                for t in PAPER_TIMES
            },
        },
    }
    write_json(OUT / "摘要.json", summary)

    print(f"问题1 完成 N={N} 耗时={elapsed:.2f}s nfev={sol.nfev} njev={sol.njev}")
    print("表1 温度 (t=100..1800, r=0/0.5/1/1.5/2 cm)")
    for t in PAPER_TIMES:
        print(f"  {t:>5}s  " + "  ".join(f"{v:.4f}" for v in T_paper[paper_sel[t]]))
    print("表2 水分浓度")
    for t in PAPER_TIMES:
        print(f"  {t:>5}s  " + "  ".join(f"{v:.4f}" for v in C_paper[paper_sel[t]]))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
