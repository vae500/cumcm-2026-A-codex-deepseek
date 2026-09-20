"""问题 2：整个烘干过程（预热+恒温）固定半径径向一维求解。

关键取舍：问题 2 从 t=0 起**全程统一使用附录 3 的经验公式**，
不把问题 1 的附录 2 常参数结果拼接进来（题目要求"经验公式统一采用附录 3"）。

输出
    2-解题/结果/问题2/result2_raw.npz      完整网格（0..10800 s 每 1 s，r 每 0.1 cm）
    2-解题/结果/问题2/表3_温度.json        论文表 3（0.5~3.0 h 每 0.5 h）
    2-解题/结果/问题2/表4_水分浓度.json    论文表 4
    2-解题/结果/问题2/摘要.json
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
from cylinder_fv import Model, load_bath, radii_cm_to_nodes  # noqa: E402

OUT = RESULT_DIR / "问题2"
# 网格：与问题 1 同理取 N=320。收敛研究显示 N=80 的表面含水率误差约 8e-5（第四位
# 小数边界），N=160 约 2e-5，N=320 约 5e-6。详见 2-解题/验证/网格收敛.json。
N = 320
T_END = 10800.0                    # 3 h
RTOL = 1e-8
ATOL_T = 1e-8
ATOL_C = 1e-10
MAX_STEP = 1.0

PAPER_TIMES_H = [0.5, 1.0, 1.5, 2.0, 2.5, 3.0]
PAPER_TIMES_S = [int(round(h * 3600)) for h in PAPER_TIMES_H]


def main() -> int:
    t0 = time.perf_counter()
    bath = load_bath()
    model = Model("appendix3", N, bath)

    times = np.arange(0.0, T_END + 1.0, 1.0)
    sol = model.solve(
        T_END, t_eval=times, rtol=RTOL, atol_T=ATOL_T, atol_C=ATOL_C,
        max_step=MAX_STEP, method="BDF",
    )
    elapsed = time.perf_counter() - t0
    if not sol.success:
        print(f"求解失败: {sol.message}")
        return 1

    idx_full = radii_cm_to_nodes(model.grid, FULL_RADII_CM)
    T_full = sol.y[: model.n, :].T[:, idx_full]
    C_full = sol.y[model.n :, :].T[:, idx_full]

    idx_paper = radii_cm_to_nodes(model.grid, PAPER_RADII_CM)
    T_paper = sol.y[: model.n, :].T[:, idx_paper]
    C_paper = sol.y[model.n :, :].T[:, idx_paper]

    npz_save(
        OUT / "result2_raw.npz",
        t=times,
        radii_cm=np.array(FULL_RADII_CM),
        T=T_full,
        C=C_full,
        N=np.array(N),
    )

    # 论文表 3/表 4 只含题目指定的 6 个时刻；完整网格在 result2_raw.npz 中
    sel = {t: int(np.argmin(np.abs(times - t))) for t in PAPER_TIMES_S}
    paper_idx = [sel[t] for t in PAPER_TIMES_S]
    write_json(
        OUT / "表3_温度.json",
        {
            "说明": f"问题 2 全过程药材温度，附录 3 公式，N={N} 径向有限体积",
            "单位": "degC",
            **paper_table(times[paper_idx], T_paper[paper_idx]),
        },
    )
    write_json(
        OUT / "表4_水分浓度.json",
        {
            "说明": f"问题 2 全过程药材水分浓度，附录 3 公式，N={N} 径向有限体积",
            "单位": "kg/kg",
            **paper_table(times[paper_idx], C_paper[paper_idx]),
        },
    )
    summary = {
        "问题": 2,
        "参数来源": "附录 3（rho=650+128C, cp/k 为 C 的分式, D 含 C 与 T）",
        "关键取舍": "从 t=0 起全程统一附录 3，不与问题 1 的附录 2 常参数拼接",
        "运行命令": "python 2-解题/代码/求解/run_problem2.py",
        "工作目录": str(Path.cwd()),
        "径向区间数N": N,
        "dr_cm": model.grid.dr * 100,
        "时间范围_s": [1, int(T_END)],
        "时间步长_s": 1,
        "t0说明": (
            "raw npz 保留 t=0（初值）仅供验证；正式 Excel result2.xlsx 导出时将删除 t=0 行，"
            "数据行从 t=1 s 起、共 10800 行。"
        ),
        "时间离散检验": "见 2-解题/验证/时间精度.json（rtol 1e-8/1e-9/1e-10、max_step 1/0.5 s）",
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
            "表3_温度": {
                f"{h}h": [round(float(v), 4) for v in T_paper[sel[int(round(h * 3600))]]]
                for h in PAPER_TIMES_H
            },
            "表4_水分浓度": {
                f"{h}h": [round(float(v), 4) for v in C_paper[sel[int(round(h * 3600))]]]
                for h in PAPER_TIMES_H
            },
        },
    }
    write_json(OUT / "摘要.json", summary)

    print(f"问题2 完成 N={N} 耗时={elapsed:.2f}s nfev={sol.nfev} njev={sol.njev}")
    print("表3 温度 (0.5~3.0 h, r=0/0.5/1/1.5/2 cm)")
    for h in PAPER_TIMES_H:
        print(f"  {h:>4}h  " + "  ".join(f"{v:.4f}" for v in T_paper[sel[int(round(h*3600))]]))
    print("表4 水分浓度")
    for h in PAPER_TIMES_H:
        print(f"  {h:>4}h  " + "  ".join(f"{v:.4f}" for v in C_paper[sel[int(round(h*3600))]]))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
