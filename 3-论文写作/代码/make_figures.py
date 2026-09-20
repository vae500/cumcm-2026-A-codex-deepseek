"""生成论文图表（数据来自已验收的 raw/附件，不重跑求解）。

用系统 Python 3.13（已装 matplotlib）；输出到 3-论文写作/图表/。
每张图的坐标轴带单位，图注写在正文而不用图内标题，保持版面干净。
"""

import json
import sys
from pathlib import Path

import numpy as np

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

BASE = Path(__file__).resolve().parents[2]      # 项目根
RES = BASE / "2-解题" / "结果"
DATA = BASE / "2-解题" / "资料"
VER = BASE / "2-解题" / "验证"
OUT = BASE / "3-论文写作" / "图表"
OUT.mkdir(parents=True, exist_ok=True)

plt.rcParams.update({
    "font.sans-serif": ["SimHei", "Microsoft YaHei"],
    "axes.unicode_minus": False,
    "font.size": 9.5,
    "axes.titlesize": 9.5,
    "axes.labelsize": 9.5,
    "xtick.labelsize": 8.5,
    "ytick.labelsize": 8.5,
    "legend.fontsize": 8.5,
    "axes.grid": True,
    "grid.alpha": 0.30,
    "grid.linewidth": 0.6,
    "figure.dpi": 300,
    "savefig.dpi": 300,
    "savefig.bbox": "tight",
    "axes.axisbelow": True,
})
C_MAIN = "#1f4e79"      # 深蓝，主色
C_ACC = "#c00000"       # 深红，强调
C_GREY = "#7f7f7f"
CMAP = plt.get_cmap("viridis")


def load_json(p):
    return json.loads(Path(p).read_text(encoding="utf-8"))


def save(fig, name):
    p = OUT / name
    fig.savefig(p)
    plt.close(fig)
    print("  已写出", p.name)


# ---------------------------------------------------------------- 图1 烘房条件
def fig_bath():
    d = load_json(DATA / "附件1_完整数据.json")["数据"]
    t = np.array([r["时间"] for r in d], float) / 3600.0
    Ta = np.array([r["温度"] for r in d], float)
    Ca = np.array([r["水分浓度"] for r in d], float)

    fig, ax = plt.subplots(1, 2, figsize=(7.1, 2.6))
    tmax = 60.0
    for a, y, ylab, cst in ((ax[0], Ta, "烘房温度 $T_a$ / °C", 50.0),
                            (ax[1], Ca, "烘房水分浓度 $C_a$ / (kg/kg)", 0.05)):
        a.axvspan(0, 4, color=C_MAIN, alpha=0.10, lw=0)
        a.plot(t, y, color=C_MAIN, lw=1.5, label="附件1实测（分段线性插值）")
        a.hlines(cst, 4, tmax, color=C_ACC, lw=1.5, ls="--",
                 label="假设值（$t>4$ h）")
        a.plot([4], [y[-1]], "o", color=C_MAIN, ms=4.0, zorder=5)
        a.axvline(4, color=C_GREY, lw=0.9, ls=":")
        a.set_xlim(0, tmax)
        a.set_xlabel("时间 $t$ / h")
        a.set_ylabel(ylab)
        a.legend(loc="lower right", framealpha=0.9)
    for _a in ax:
        _a.annotate("实测段 0~4 h", xy=(4.4, _a.get_ylim()[0] * 0.999),
                    xycoords=("data", "axes fraction"), xytext=(6, 0.60),
                    textcoords=("data", "axes fraction"), ha="left",
                    va="bottom", fontsize=8.5, color=C_MAIN)
    ax[0].annotate("$T_a=50$ °C", xy=(30, 50.0), xytext=(30, 45.5),
                   ha="center", fontsize=8.5, color=C_ACC,
                   arrowprops=dict(arrowstyle="->", color=C_ACC, lw=0.9))
    ax[1].annotate("$C_a=0.05$ kg/kg", xy=(30, 0.05), xytext=(30, 0.031),
                   ha="center", fontsize=8.5, color=C_ACC,
                   arrowprops=dict(arrowstyle="->", color=C_ACC, lw=0.9))
    fig.tight_layout()
    save(fig, "fig1_烘房条件.png")


# ------------------------------------------------------- 图2/3 问题1与问题2
def _profiles(ax, radii, series, times, cmap, ylab, loc="best"):
    n = len(times)
    for i, tv in enumerate(times):
        ax.plot(radii, series[i], color=cmap(i / max(n - 1, 1)), lw=1.4,
                label=f"{tv:g}")
    ax.set_xlabel("到药材中心的距离 $r$ / cm")
    ax.set_ylabel(ylab)
    ax.set_xlim(0, 2)
    ax.legend(title="时间 / s" if times[0] >= 100 and max(times) <= 1800
              else "时间 / h", ncol=2, loc=loc, framealpha=0.9)


def fig_q1():
    z = np.load(RES / "问题1" / "result1_raw.npz")
    t, radii = z["t"], z["radii_cm"]
    T, C = z["T"], z["C"]
    times = [100, 300, 600, 900, 1200, 1500, 1800]
    idx = [np.argmin(np.abs(t - x)) for x in times]
    fig, ax = plt.subplots(1, 2, figsize=(7.1, 2.7))
    cm = plt.get_cmap("plasma")
    _profiles(ax[0], radii, [T[i] for i in idx], times, cm,
              "温度 $T$ / °C", loc="upper left")
    _profiles(ax[1], radii, [C[i] for i in idx], times, cm,
              "水分浓度 $C$ / (kg/kg)", loc="lower left")
    ax[0].set_ylim(27.8, 37.4)
    fig.tight_layout()
    save(fig, "fig2_问题1剖面.png")


def fig_q2():
    z = np.load(RES / "问题2" / "result2_raw.npz")
    t, radii = z["t"], z["radii_cm"]
    T, C = z["T"], z["C"]
    times = [1800, 3600, 5400, 7200, 9000, 10800]
    idx = [np.argmin(np.abs(t - x)) for x in times]
    fig, ax = plt.subplots(1, 2, figsize=(7.1, 2.7))
    cm = plt.get_cmap("plasma")
    _profiles(ax[0], radii, [T[i] for i in idx], [x / 3600 for x in times], cm,
              "温度 $T$ / °C", loc="lower right")
    _profiles(ax[1], radii, [C[i] for i in idx], [x / 3600 for x in times], cm,
              "水分浓度 $C$ / (kg/kg)", loc="lower left")
    ax[0].set_ylim(31.0, 50.8)
    fig.tight_layout()
    save(fig, "fig3_问题2剖面.png")


# ---------------------------------------------------------------- 图4 问题3
def fig_q3():
    z = np.load(RES / "问题3" / "result3_raw.npz")
    t = z["t"] / 3600.0
    Cmax = z["C"].max(axis=1)
    t_star = float(z["t_star"]) / 3600.0
    t_end = float(z["t_end_formal"]) / 3600.0

    fig, ax = plt.subplots(figsize=(5.4, 3.1))
    ax.plot(t, Cmax, color=C_MAIN, lw=1.6, label="全域最大水分浓度 $\\max_r C$")
    ax.axhline(0.15, color=C_ACC, lw=1.2, ls="--", label="烘干判据 $C=0.15$")
    ax.axvline(t_star, color=C_GREY, lw=0.9, ls=":")
    ax.plot([t_star], [0.15], "o", color=C_ACC, ms=4.5, zorder=6)
    ax.annotate(
        f"临界根 $t^*$ = {t_star:.4f} h（$\\max_r C$ 恰为 0.15）\n"
        f"首个严格达标整数秒 {t_end*3600:.0f} s = {t_end:.4f} h\n"
        f"（两者相差 {(t_end - t_star) * 3600:.2f} s，判据取自后者）",
        xy=(t_star, 0.15), xytext=(16.5, 0.80), fontsize=8.5, color=C_ACC,
        arrowprops=dict(arrowstyle="->", color=C_ACC, lw=0.9),
        ha="left", va="center")
    ax.set_xlabel("时间 $t$ / h")
    ax.set_ylabel("$\\max_r C$ / (kg/kg)")
    ax.set_xlim(0, 60)
    ax.set_ylim(0, 2.7)
    ax.legend(loc="upper right", framealpha=0.9)
    fig.tight_layout()
    save(fig, "fig4_问题3判据.png")


# ---------------------------------------------------------------- 图5 问题4
def fig_q4():
    d2 = load_json(DATA / "附件2_完整数据.json")["数据"]
    tr = np.array([r["时间"] for r in d2], float) / 3600.0
    Rm = np.array([r["半径"] for r in d2], float)
    z = np.load(RES / "问题4" / "result4_raw.npz")
    t = z["t"] / 3600.0
    R = z["R_cm"]
    C = z["C"]
    radii = z["radii_cm"]
    valid = z["valid"]
    t_end = float(z["t_end_formal"]) / 3600.0

    fig, ax = plt.subplots(1, 2, figsize=(7.1, 2.8))
    ax[0].plot(tr, Rm, "o", ms=2.6, color=C_MAIN, label="附件2实测点（每 0.5 h）")
    ax[0].plot(t, R, "-", color=C_ACC, lw=1.2, label="求解所用 $R(t)$（分段线性）")
    ax[0].axvline(t_end, color=C_GREY, lw=0.9, ls=":")
    ax[0].annotate(f"烘干终点 {t_end:.2f} h\n$R$ = {R[-1]:.4f} cm",
                   xy=(t_end, R[-1]), xytext=(24, 1.72), fontsize=8.5,
                   color=C_ACC,
                   arrowprops=dict(arrowstyle="->", color=C_ACC, lw=0.9))
    ax[0].set_xlabel("时间 $t$ / h")
    ax[0].set_ylabel("半径 $R$ / cm")
    ax[0].set_xlim(0, 72)
    ax[0].set_ylim(1.1, 2.05)
    ax[0].legend(loc="upper right", framealpha=0.9)

    times = [6, 12, 24, 36, 51.0911]
    cm = plt.get_cmap("plasma")
    for i, tv in enumerate(times):
        k = int(np.argmin(np.abs(t - tv)))
        m = valid[k]
        ax[1].plot(radii[m], C[k][m], "-o", ms=2.2, lw=1.3,
                   color=cm(i / (len(times) - 1)), label=f"{tv:g} h")
        ax[1].plot([R[k]], [float(z["C_surface"][k])], "*", ms=7,
                   color=cm(i / (len(times) - 1)), zorder=6)
    ax[1].axvspan(R[-1], 2.05, color=C_GREY, alpha=0.13, lw=0)
    ax[1].axvline(R[-1], color=C_ACC, lw=1.1, ls="--")
    ax[1].annotate("$r>R(t)$：域外\n无有效药材数值",
                   xy=(1.62, 0.55), ha="center", va="center", fontsize=8.5,
                   color=C_ACC)
    ax[1].set_xlabel("到药材中心的距离 $r$ / cm")
    ax[1].set_ylabel("水分浓度 $C$ / (kg/kg)")
    ax[1].set_xlim(0, 2.05)
    ax[1].set_ylim(-0.05, 1.95)
    ax[1].legend(title="时间", loc="upper right", framealpha=0.95)
    fig.tight_layout()
    save(fig, "fig5_问题4收缩.png")


# ------------------------------------------------------------ 图6 数值稳定性
def fig_stability():
    q4v = load_json(VER / "问题4验证.json")["5_空间网格收敛"]
    b = load_json(VER / "边界修订验证.json")
    q3, q4 = b["4_问题3_新边界"], b["5_问题4_新边界"]

    fig, ax = plt.subplots(1, 2, figsize=(7.1, 2.8))

    # (a) 问题4 终点随空间网格的收敛（五个网格）
    Ns = [160, 320, 640, 1280, 2560]
    endh = np.array([q4v["t_end_整数秒_h"][str(n)] for n in Ns])
    d4 = (endh - endh[-1]) * 3600.0
    ax[0].plot(Ns, d4, "o-", color=C_MAIN, lw=1.5, ms=4.5,
               label="问题4（相对 $N$=2560）")
    # 问题3 在新边界下只做了 1280/2560 两档
    n3 = np.array([1280, 2560])
    e3 = np.array([q3["N1280"]["t_end_h"], q3["N2560"]["t_end_h"]])
    d3 = (e3 - e3[-1]) * 3600.0
    ax[0].plot(n3, d3, "s--", color=C_ACC, lw=1.5, ms=4.5,
               label="问题3（相对 $N$=2560）")
    for n, v in zip(Ns, d4):
        if n in (160, 320):
            ax[0].annotate(f"{v:.0f}", xy=(n, v), xytext=(0, 5),
                           textcoords="offset points", ha="center",
                           fontsize=8.0, color=C_MAIN)
    for n, v in zip(n3, d3):
        if n == 1280:
            ax[0].annotate(f"{v:.0f}", xy=(n, v), xytext=(0, 5),
                           textcoords="offset points", ha="center",
                           fontsize=8.0, color=C_ACC)
    ax[0].set_xscale("log", base=2)
    ax[0].set_xticks(Ns)
    ax[0].set_xticklabels([str(n) for n in Ns])
    ax[0].set_xlabel("径向区间数 $N$")
    ax[0].set_ylabel("终点相对最细网格之差 / s")
    ax[0].legend(loc="upper right", framealpha=0.9)
    ax[0].set_title("(a) 终点随空间网格的收敛", fontsize=9.0)

    # (b) 四位小数差异：空间对照 vs 时间容差对照
    labels = ["空间 $N$=1280 vs 2560", "时间容差 rtol 1e-9 / 1e-10"]
    v5 = [q3["空间对照_1280vs2560"]["不同合计"],
          max(q3["时间对照_1e-9vs1e-8"]["不同合计"],
              q3["时间对照_1e-10vs1e-8"]["不同合计"])]
    v6 = [q4["空间对照_1280vs2560"]["不同合计"],
          max(q4["时间对照_1e-9vs1e-8"]["不同合计"],
              q4["时间对照_1e-10vs1e-8"]["不同合计"])]
    x = np.arange(len(labels))
    w = 0.34
    b5 = ax[1].bar(x - w / 2, v5, w, color=C_MAIN, label="表5（50 格）")
    b6 = ax[1].bar(x + w / 2, v6, w, color=C_ACC, label="表6（36 格）")
    for bars in (b5, b6):
        for r in bars:
            ax[1].annotate(f"{r.get_height():.0f}",
                           xy=(r.get_x() + r.get_width() / 2, r.get_height()),
                           xytext=(0, 3), textcoords="offset points",
                           ha="center", fontsize=8.5)
    ax[1].set_xticks(x)
    ax[1].set_xticklabels(labels)
    ax[1].set_ylabel("四位小数不同的单元格数")
    ax[1].set_ylim(0, max(v5 + v6) * 1.45 + 0.2)
    ax[1].legend(loc="upper right", framealpha=0.9)
    ax[1].set_title("(b) 空间与时间口径的舍入差异", fontsize=9.0)
    fig.tight_layout()
    save(fig, "fig6_数值稳定性.png")


def main() -> int:
    print("生成图表 ->", OUT)
    fig_bath()
    fig_q1()
    fig_q2()
    fig_q3()
    fig_q4()
    fig_stability()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
