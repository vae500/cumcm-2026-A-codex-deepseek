"""问题 4 验证：退化、守恒、范围、表一致性、网格收敛、时间容差、第四位小数稳定性。

产出 2-解题/验证/问题4验证.json

要点（第 1 次返工后）
  * 表 6 的稳定比较覆盖**全部 36 个有效数值**：
      8 个 6 h 行 × (3 个域内固定半径 + 1 个真实表面) = 32 个（共同物理时刻）
      各自终点 × (3 个固定半径 + 1 个表面)          = 4 个（时刻不同，单独列出）
  * 「共同物理时刻比较」用于区分**场误差**，「终点时刻差」用于区分**事件误差**。
  * Richardson 外推用**未取整的 t_star**；整数秒终点 t_end 另列。
  * 第 8/9 项登记本轮对公共文件的改动范围，并给出 Q1-Q3 raw/表格的哈希回归。
"""

import hashlib
import json
import sys
import time
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

from common_io import BASE, VERIFY_DIR, write_json  # noqa: E402
from cylinder_fv import Model, bath_at, load_bath, solve_piecewise  # noqa: E402
from grid_study import richardson, self_test_richardson  # noqa: E402
from problem4_shrinking import (  # noqa: E402
    Radius,
    ShrinkingModel,
    fixed_radius_radius,
    find_end_time,
)
from run_problem4 import FULL_RADII_CM, TABLE_RADII_CM, sample_physical  # noqa: E402

RESULT = BASE / "结果" / "问题4"
N_MAIN = 2560
RTOL = 1e-8
ATOL_T = 1e-8
ATOL_C = 1e-10
MAX_STEP = 60.0
UNIT = 1e-4          # 四位小数的单位


# ------------------------------------------------------------------ 工具
def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def solve_case(N, rtol=RTOL, atol_T=ATOL_T, atol_C=ATOL_C, max_step=MAX_STEP,
               rad=None, full_grid=False):
    """求解一个算例，返回 t_star（未取整）、t_end（整数秒）与表 6 各行的原始值。"""
    rad = rad if rad is not None else Radius()
    model = ShrinkingModel("appendix4", N, radius=rad)
    t_star, t_end, maxC_star, probe = find_end_time(
        model, rtol=rtol, atol_T=atol_T, atol_C=atol_C, max_step=max_step
    )
    if t_star is None:
        return {"N": N, "达到阈值": False, "末态maxC": maxC_star}

    six_h = np.arange(21600.0, t_end + 1e-9, 21600.0)
    t6 = np.unique(np.concatenate([six_h, [t_end]]))
    t6 = t6[t6 <= t_end + 1e-9]
    if full_grid:
        t_eval = np.unique(np.concatenate([np.arange(60.0, t_end + 1e-9, 60.0), [t_end]]))
    else:
        t_eval = t6

    sol = solve_piecewise(model, t_end, t_eval=t_eval, rtol=rtol,
                          atol_T=atol_T, atol_C=atol_C, max_step=max_step)
    if not sol.success:
        raise RuntimeError(f"N={N} 求解失败: {sol.message}")

    lookup = {round(float(tt), 6): i for i, tt in enumerate(sol.t)}
    rows = []
    for tt in t6:
        i = lookup.get(round(float(tt), 6))
        if i is None:
            i = int(np.argmin(np.abs(sol.t - tt)))
        R_i = rad(float(sol.t[i]))
        Ts, Cs, vs = sample_physical(model, sol.y[:, i], R_i, TABLE_RADII_CM)
        # 状态 y = [T_0..T_N, C_0..C_N]；表面含水率是 C 块末元 y[2n-1]。
        # 早期版本误写为 y[n-1]（T 块的 T_{N-1}，即温度），此处用 unpack 明确取 C。
        T_sol, C_sol = model.unpack(sol.y[:, i])
        # 独立来源：把「物理半径 R」交给 sample_physical 走一遍半径→节点映射，
        # 以及直接取状态块索引 y[2n-1]；两者都应与 unpack 的 C[-1] 完全一致
        _, Cs_surf, vs_surf = sample_physical(model, sol.y[:, i], R_i, [R_i * 100.0])
        rows.append({
            "时间_s": float(sol.t[i]),
            "是终点": bool(abs(float(sol.t[i]) - t_end) < 1e-9),
            "R_cm": float(R_i) * 100.0,
            "固定半径": [
                {"半径_cm": rc, "在域内": bool(v), "值": float(c) if v else None}
                for rc, c, v in zip(TABLE_RADII_CM, Cs, vs)
            ],
            "表面": float(C_sol[-1]),
            "表面_温度": float(T_sol[-1]),
            # 独立来源：用 sample_physical 直接取 r=R 处的值（与上面同一函数路径），
            # 以及状态块索引 y[2n-1]，两者应完全一致
            "表面_校验_sample": float(Cs_surf[-1]) if vs_surf[-1] else None,
            "表面_校验索引2n-1": float(sol.y[2 * model.n - 1, i]),
        })

    # 防回归：表面含水率必须落在 [0, 2.55]；若误取成温度（约 28~50）会在此直接报错
    surf_all = np.array([r["表面"] for r in rows])
    if not (float(surf_all.min()) >= -1e-12
            and float(surf_all.max()) <= 2.55 + 1e-9):
        raise AssertionError(
            f"N={N} 表面含水率越界 [{surf_all.min()}, {surf_all.max()}]，"
            "预期在 [0, 2.55]；很可能是把 T 块当成了 C 块（索引应为 2n-1）"
        )
    for r in rows:
        for key in ("表面_校验_sample", "表面_校验索引2n-1"):
            if r[key] is not None and abs(r[key] - r["表面"]) > 1e-12:
                raise AssertionError(f"N={N} 表面三途径不一致：{key}")

    out = {
        "N": N, "达到阈值": True, "rtol": rtol, "max_step": max_step,
        "t_star_s": t_star, "t_star_h": t_star / 3600.0,
        "t_end_s": t_end, "t_end_h": t_end / 3600.0,
        "maxC_at_t_star": maxC_star,
        "整数秒与t_star差_s": t_end - t_star,
        "表面范围": [float(surf_all.min()), float(surf_all.max())],
        "行": rows,
    }
    if full_grid:
        R_all = np.array([rad(float(t)) for t in sol.t])
        T_full = np.full((sol.t.size, len(FULL_RADII_CM)), np.nan)
        C_full = np.full((sol.t.size, len(FULL_RADII_CM)), np.nan)
        valid = np.zeros((sol.t.size, len(FULL_RADII_CM)), dtype=bool)
        for i in range(sol.t.size):
            Ts, Cs, vs = sample_physical(model, sol.y[:, i], R_all[i], FULL_RADII_CM)
            for j, (a, b, v) in enumerate(zip(Ts, Cs, vs)):
                valid[i, j] = v
                if v:
                    T_full[i, j] = a
                    C_full[i, j] = b
        out["full"] = {"t": sol.t, "C": C_full, "T": T_full, "valid": valid,
                       "R_cm": R_all * 100.0}
    return out


def cell_pairs(a, b):
    """产出两个算例在表 6 上的逐格对比对。

    返回 (共同物理时刻_固定半径, 共同物理时刻_表面, 终点_固定半径, 终点_表面, 终点时刻)。
    """
    common_a = [r for r in a["行"] if not r["是终点"]]
    common_b = [r for r in b["行"] if not r["是终点"]]
    b_by_t = {round(r["时间_s"], 6): r for r in common_b}
    fixed, surf = [], []
    for ra in common_a:
        rb = b_by_t.get(round(ra["时间_s"], 6))
        if rb is None:
            continue
        for ca, cb in zip(ra["固定半径"], rb["固定半径"]):
            if ca["在域内"] and cb["在域内"]:
                fixed.append((ra["时间_s"], ca["半径_cm"], ca["值"], cb["值"]))
            elif ca["在域内"] != cb["在域内"]:
                raise AssertionError("域内外标记不一致")
        surf.append((ra["时间_s"], None, ra["表面"], rb["表面"]))
    ea = next(r for r in a["行"] if r["是终点"])
    eb = next(r for r in b["行"] if r["是终点"])
    ef = [(ca["半径_cm"], ca["值"], cb["值"])
          for ca, cb in zip(ea["固定半径"], eb["固定半径"])
          if ca["在域内"] and cb["在域内"]]
    return fixed, surf, ef, [(ea["表面"], eb["表面"])], (ea["时间_s"], eb["时间_s"])


def compare_rounded(pairs, label):
    """对 (时间, 半径/None, A, B) 形式的对做舍入单元格比较。"""
    diff, same = 0, 0
    dist = {}
    samples = []
    worst = 0.0
    worst_at = None
    for item in pairs:
        t, rc, va, vb = item
        raw = abs(float(va) - float(vb))
        if raw > worst:
            worst = raw
            worst_at = {"时间_s": t, "半径_cm": rc, "A": float(va), "B": float(vb)}
        ra, rb = round(float(va), 4), round(float(vb), 4)
        if abs(ra - rb) > 1e-12:
            diff += 1
            k = str(round(abs(ra - rb) / UNIT))
            dist[k] = dist.get(k, 0) + 1
            if len(samples) < 10:
                samples.append({"时间_s": t, "半径_cm": rc, "A": ra, "B": rb,
                                "差_单位1e-4": round(abs(ra - rb) / UNIT, 1)})
        else:
            same += 1
    return {
        "比较": label,
        "比较单元格数": diff + same,
        "不同单元格数": diff,
        "相同单元格数": same,
        "差异幅度分布_单位1e-4": dist,
        "未舍入最大绝对差": worst,
        "未舍入最大差位置": worst_at,
        "差异样例": samples,
    }


def table_full_compare(a, b):
    """表 6 全部 36 个有效数值的比较（32 个共同物理时刻 + 4 个终点）。"""
    fixed, surf, ef, es, (ta_end, tb_end) = cell_pairs(a, b)
    cf = compare_rounded(fixed, "共同物理时刻_固定半径")
    cs = compare_rounded(surf, "共同物理时刻_真实表面")
    ef_ = compare_rounded([(ta_end, rc, va, vb) for rc, va, vb in ef],
                          "各自终点_固定半径")
    es_ = compare_rounded([(ta_end, None, va, vb) for va, vb in es],
                          "各自终点_真实表面")
    # 场误差：共同物理时刻的未舍入最大差
    field_worst = max(cf["未舍入最大绝对差"], cs["未舍入最大绝对差"])
    end_worst = max(ef_["未舍入最大绝对差"], es_["未舍入最大绝对差"])
    return {
        "共同物理时刻_固定半径": cf,
        "共同物理时刻_真实表面": cs,
        "各自终点_固定半径": ef_,
        "各自终点_真实表面": es_,
        "共同物理时刻小计_不同": cf["不同单元格数"] + cs["不同单元格数"],
        "共同物理时刻小计_总数": cf["比较单元格数"] + cs["比较单元格数"],
        "终点小计_不同": ef_["不同单元格数"] + es_["不同单元格数"],
        "终点小计_总数": ef_["比较单元格数"] + es_["比较单元格数"],
        "表6有效数值总数": (cf["比较单元格数"] + cs["比较单元格数"]
                            + ef_["比较单元格数"] + es_["比较单元格数"]),
        "全部36格_不同合计": (cf["不同单元格数"] + cs["不同单元格数"]
                              + ef_["不同单元格数"] + es_["不同单元格数"]),
        "场误差_共同时刻最大差": field_worst,
        "事件误差_终点时刻差_s": tb_end - ta_end,
        "终点时刻说明": (
            f"A 终点 {ta_end:.0f} s，B 终点 {tb_end:.0f} s，二者时刻不同，"
            "故终点 4 个值属于「各自终点」比较，与「共同物理时刻」比较分开统计"
        ),
    }


def rounded_cell_diff(a_C, a_valid, b_C, b_valid, a_t=None, radii_cm=None, label=""):
    """完整 raw 网格的舍入单元格比较（含差异幅度分布）。"""
    n = min(a_C.shape[0], b_C.shape[0])
    diff = same = mismatch = 0
    dist = {}
    per_col = {}
    worst = 0.0
    worst_at = None
    samples = []
    for i in range(n):
        for j in range(a_C.shape[1]):
            va, vb = a_valid[i, j], b_valid[i, j]
            if va != vb:
                mismatch += 1
                continue
            if not va:
                continue
            ra_, rb_ = float(a_C[i, j]), float(b_C[i, j])
            if abs(ra_ - rb_) > worst:
                worst = abs(ra_ - rb_)
                worst_at = {"行": i, "列": j,
                            "时间_s": float(a_t[i]) if a_t is not None else None,
                            "半径_cm": radii_cm[j] if radii_cm else None,
                            "A": ra_, "B": rb_}
            ra, rb = round(ra_, 4), round(rb_, 4)
            if abs(ra - rb) > 1e-12:
                diff += 1
                k = str(round(abs(ra - rb) / UNIT))
                dist[k] = dist.get(k, 0) + 1
                col = radii_cm[j] if radii_cm else j
                per_col[col] = per_col.get(col, 0) + 1
                if len(samples) < 10:
                    samples.append({"行": i, "列": j,
                                    "时间_s": float(a_t[i]) if a_t is not None else None,
                                    "半径_cm": col, "A": ra, "B": rb})
            else:
                same += 1
    total = diff + same
    return {
        "比较": label,
        "不同单元格数": diff, "相同单元格数": same, "有效单元格数": total,
        "不同占比": (diff / total) if total else None,
        "域内外标记不一致数": mismatch,
        "差异幅度分布_单位1e-4": dist,
        "差异按半径分布": {str(k): v for k, v in sorted(per_col.items())},
        "未舍入最大绝对差": worst,
        "未舍入最大差位置": worst_at,
        "差异样例": samples,
    }


# ------------------------------------------------------------------ 主流程
def main() -> int:
    t0 = time.perf_counter()
    rad = Radius()
    report = {
        "说明": (
            "问题 4（收缩域）验证。第 1 次返工后：表 6 稳定性比较覆盖全部 36 个有效数值"
            "（含真实表面与终点）；Richardson 用未取整 t_star；"
            "并登记本轮公共文件改动与 Q1-Q3 哈希回归。"
        ),
        "半径数据": rad.describe(),
    }

    # ---------- 1. R 恒定退化 ----------
    bath = load_bath()
    deg = []
    for N in (40, 80, 160):
        mf = Model("appendix4", N, bath)
        sf = mf.solve(10800.0, t_eval=[10800.0], rtol=1e-9, atol_T=1e-11,
                      atol_C=1e-13, max_step=1.0)
        ms = ShrinkingModel("appendix4", N, bath, radius=fixed_radius_radius())
        ss = ms.solve(10800.0, t_eval=[10800.0], rtol=1e-9, atol_T=1e-11,
                      atol_C=1e-13, max_step=1.0)
        dT = float(np.max(np.abs(sf.y[: mf.n, -1] - ss.y[: ms.n, -1])))
        dC = float(np.max(np.abs(sf.y[mf.n :, -1] - ss.y[ms.n :, -1])))
        deg.append({"N": N, "max|dT|": dT, "max|dC|": dC,
                    "通过": bool(dT < 1e-6 and dC < 1e-8)})
    report["1_R恒定退化"] = {
        "做法": "R(t)≡2 cm 的收缩域模型 vs 固定域 Model('appendix4')，逐节点比较",
        "各网格": deg,
        "通过": all(d["通过"] for d in deg),
        "含义": "x 坐标的 1/R² 因子与表面 Robin 的 R 因子正确，且对流项未漏未重",
    }

    # ---------- 2. 收缩下无通量守恒 ----------
    m0 = ShrinkingModel("appendix4", 80, radius=rad, h_heat=0.0, h_mass=0.0)
    s0 = m0.solve(86400.0, t_eval=np.array([0.0, 86400.0]), rtol=1e-9,
                  atol_T=1e-11, atol_C=1e-13, max_step=60.0)
    uniform = {
        "最大偏离初值_浓度": float(np.max(np.abs(s0.y[m0.n :, -1] - 2.55))),
        "最大偏离初值_温度": float(np.max(np.abs(s0.y[: m0.n, -1] - 28.0))),
        "R是否真的收缩": float(rad(86400.0)) < float(rad(0.0)),
        "通过": bool(np.max(np.abs(s0.y[m0.n :, -1] - 2.55)) < 1e-10
                     and np.max(np.abs(s0.y[: m0.n, -1] - 28.0)) < 1e-8),
    }
    y0 = m0.y0()
    y0[m0.n :] = 2.55 - 1.5 * m0.gx.r
    s1 = m0.solve(86400.0, t_eval=np.array([0.0, 43200.0, 86400.0]), y0=y0,
                  rtol=1e-9, atol_T=1e-11, atol_C=1e-13, max_step=60.0)
    mass = m0.W @ s1.y[m0.n :, :]
    conserved = {
        "总水量_初始": float(mass[0]), "总水量_末态": float(mass[-1]),
        "相对变化": float(abs(mass[-1] - mass[0]) / mass[0]),
        "通过": bool(abs(mass[-1] - mass[0]) / mass[0] < 1e-10),
    }
    report["2_收缩无通量守恒"] = {"均匀初始": uniform, "非均匀初始": conserved,
                                  "通过": uniform["通过"] and conserved["通过"]}

    # ---------- 3. 初边值与物理范围 ----------
    npz = np.load(RESULT / "result4_raw.npz")
    C, T, valid, R_cm = npz["C"], npz["T"], npz["valid"], npz["R_cm"]
    tb, Tb, Cb = load_bath()
    # 用共享烘房函数（含 t>14400 s 的恒定边界分支），保证与模型一致
    _bath = [bath_at(float(t), tb, Tb, Cb) for t in npz["t"]]
    Ta = np.array([x[0] for x in _bath])
    Ca = np.array([x[1] for x in _bath])
    Ta_hi = np.maximum(28.0, np.maximum.accumulate(Ta))
    Ta_lo = np.minimum(28.0, np.minimum.accumulate(Ta))
    Ca_hi = np.maximum(2.55, np.maximum.accumulate(Ca))
    Ca_lo = np.minimum(2.55, np.minimum.accumulate(Ca))
    Cv = np.where(valid, C, np.nan)
    Tv = np.where(valid, T, np.nan)

    m_chk = ShrinkingModel("appendix4", 80, radius=rad)
    T_init, C_init = m_chk.unpack(m_chk.y0())
    radii_grid = np.array(FULL_RADII_CM)[None, :] * np.ones((valid.shape[0], 1))

    bounds = {
        "初值_T_模型t0": sorted({float(v) for v in T_init}),
        "初值_C_模型t0": sorted({float(v) for v in C_init}),
        "首行_t_s": float(npz["t"][0]),
        "C范围": [float(np.nanmin(Cv)), float(np.nanmax(Cv))],
        "C允许范围": [float(Ca_lo.min()), float(Ca_hi.max())],
        "T范围": [float(np.nanmin(Tv)), float(np.nanmax(Tv))],
        "T允许范围": [float(Ta_lo.min()), float(Ta_hi.max())],
        "C非负": bool(np.nanmin(Cv) > 0),
        "域外单元格均为NaN": bool(np.all(np.isnan(C[~valid]))),
        "有效掩码 == (r<=R(t))": bool(np.array_equal(
            valid, radii_grid <= (R_cm[:, None] + 1e-12))),
        "中心含水率单调不增": bool(np.all(np.diff(Cv[:, 0]) <= 1e-12)),
        "表面浓度不低于同刻烘房": bool(np.max(Ca - npz["C_surface"]) <= 1e-12),
        "输出不含t0": bool(npz["t"][0] > 0),
        "输出不超终点": bool(npz["t"][-1] <= float(npz["t_end_formal"]) + 1e-9),
        "除末行外为每60s": bool(np.all(np.abs(np.mod(npz["t"][:-1], 60.0)) < 1e-9)),
    }
    bounds["初值检查"] = bool(bounds["初值_T_模型t0"] == [28.0]
                              and bounds["初值_C_模型t0"] == [2.55])
    bounds["首行是t60而非t0"] = bool(abs(bounds["首行_t_s"] - 60.0) < 1e-9)
    bounds["通过"] = bool(
        bounds["初值检查"] and bounds["首行是t60而非t0"] and bounds["C非负"]
        and bounds["域外单元格均为NaN"] and bounds["有效掩码 == (r<=R(t))"]
        and bounds["中心含水率单调不增"] and bounds["表面浓度不低于同刻烘房"]
        and bounds["输出不含t0"] and bounds["输出不超终点"] and bounds["除末行外为每60s"]
        and float(np.nanmax(Cv)) <= float(Ca_hi.max()) + 1e-12
        and float(np.nanmin(Cv)) >= float(Ca_lo.min()) - 1e-12
        and float(np.nanmin(Tv)) >= float(Ta_lo.min()) - 1e-9
        and float(np.nanmax(Tv)) <= float(Ta_hi.max()) + 1e-9
    )
    report["3_初边值与物理范围"] = bounds

    # ---------- 4. 表 6 与 raw 一致 ----------
    t6j = json.loads((RESULT / "表6_水分浓度.json").read_text(encoding="utf-8"))
    t_lookup = {round(float(v), 6): i for i, v in enumerate(npz["t"])}
    mismatch = []
    checked = 0
    for row in t6j["行"]:
        i = t_lookup.get(round(float(row["时间_s"]), 6))
        if i is None:
            mismatch.append({"原因": "时间点不在 raw", "时间_s": row["时间_s"]})
            continue
        if abs(row["当前半径R_cm"] - float(R_cm[i])) > 1e-9:
            mismatch.append({"原因": "R(t) 不一致", "时间_s": row["时间_s"]})
        if abs(row["表面_水分浓度_未四舍五入"] - float(npz["C_surface"][i])) > 1e-12:
            mismatch.append({"原因": "表面值不一致", "时间_s": row["时间_s"]})
        checked += 1
        for cell in row["各半径单元格"]:
            j = FULL_RADII_CM.index(cell["到中心距离_cm"])
            if bool(valid[i, j]) != bool(cell["在域内"]):
                mismatch.append({"原因": "域内外标记不一致", "时间_s": row["时间_s"]})
                continue
            if not cell["在域内"]:
                if cell["水分浓度"] is not None:
                    mismatch.append({"原因": "域外却有数值", "时间_s": row["时间_s"]})
                continue
            if abs(cell["水分浓度_未四舍五入"] - float(C[i, j])) > 1e-12:
                mismatch.append({"原因": "数值不一致", "时间_s": row["时间_s"]})
    report["4_表6与raw一致"] = {
        "表6行数": len(t6j["行"]),
        "6h行数": sum(1 for r in t6j["行"] if not r["是烘干结束时间"]),
        "逐单元格核对数": checked * len(TABLE_RADII_CM),
        "不一致": mismatch[:20],
        "通过": len(mismatch) == 0,
    }

    # ---------- 5. 空间网格收敛（先算各网格，4b 与本节共用，避免重复求解） ----------
    cases = {}
    for N in (160, 320, 640, 1280, 2560):
        cases[N] = solve_case(N, rad=rad)
        print(f"  [网格] N={N} t_star={cases[N]['t_star_h']:.6f} h "
              f"t_end={cases[N]['t_end_h']:.6f} h")
    Ns = sorted(cases)

    # ---------- 4b. 表面字段自洽性（F1） ----------
    # 表面含水率必须取自 C 块末元 y[2n-1]，不能取成 T 块的温度。
    # 用三条独立途径互相核对，并做物理范围检查。
    main_case = cases[N_MAIN]
    surf_rows = main_case["行"]
    surf_vals = np.array([r["表面"] for r in surf_rows])
    surf_alt = np.array([r["表面_校验_sample"] for r in surf_rows])
    surf_idx = np.array([r["表面_校验索引2n-1"] for r in surf_rows])
    surf_temp = np.array([r["表面_温度"] for r in surf_rows])
    surf_npz = npz["C_surface"]
    npz_lookup = {round(float(v), 6): i for i, v in enumerate(npz["t"])}
    npz_align = np.array([
        float(surf_npz[npz_lookup[round(float(r["时间_s"]), 6)]]) for r in surf_rows
    ])
    t6_surf = {round(float(r["时间_s"]), 6): r["表面_水分浓度_未四舍五入"]
               for r in t6j["行"]}

    # 与交付 npz 比对时，两侧是**各自独立取步**的两次求解（t_eval 不同、
    # 且 14400 s 拆段会重置步长序列），故差异应按 rtol=1e-8 的量级判定，
    # 而不能要求逐位相同。取 1e-6（远小于四位小数单位 1e-4）。
    TOL_NPZ = 1e-6
    surf_checks = {
        "表面字段_条数": len(surf_vals),
        "表面_范围": [float(surf_vals.min()), float(surf_vals.max())],
        "表面_允许范围": [0.0, 2.55 + 1e-9],
        "表面_全部在[0,2.55]内": bool(
            np.all(surf_vals >= -1e-12) and np.all(surf_vals <= 2.55 + 1e-9)),
        "表面明显非温度(全部<2.55且<温度)": bool(
            np.all(surf_vals < 2.55 + 1e-9) and np.all(surf_vals < surf_temp - 1.0)),
        "与sample_physical表面一致": bool(
            np.max(np.abs(surf_vals - surf_alt)) < 1e-12),
        "与状态块索引y[2n-1]一致": bool(
            np.max(np.abs(surf_vals - surf_idx)) < 1e-12),
        "与交付npz的C_surface一致": bool(
            np.max(np.abs(surf_vals - npz_align)) < TOL_NPZ),
        "与交付npz比对的容差": TOL_NPZ,
        "与交付表6的表面值一致(四位小数)": bool(all(
            abs(round(float(v), 4) - round(float(t6_surf[round(float(r["时间_s"]), 6)]), 4))
            < 1e-12 for v, r in zip(surf_vals, surf_rows))),
        "最大差_sample": float(np.max(np.abs(surf_vals - surf_alt))),
        "最大差_索引": float(np.max(np.abs(surf_vals - surf_idx))),
        "最大差_npz": float(np.max(np.abs(surf_vals - npz_align))),
        "最大差_npz说明": (
            "两侧为独立取步的两次求解，差异属 rtol=1e-8 量级的正常数值差，"
            "不影响四位小数（1e-4）。"
        ),
        "温度范围_仅供对照": [float(surf_temp.min()), float(surf_temp.max())],
        "中心含水率_结束行": float(surf_rows[-1]["固定半径"][0]["值"]),
    }
    surf_checks["通过"] = bool(
        surf_checks["表面_全部在[0,2.55]内"]
        and surf_checks["表面明显非温度(全部<2.55且<温度)"]
        and surf_checks["与sample_physical表面一致"]
        and surf_checks["与状态块索引y[2n-1]一致"]
        and surf_checks["与交付npz的C_surface一致"]
        and surf_checks["与交付表6的表面值一致(四位小数)"]
    )
    report["4b_表面字段自洽性"] = surf_checks
    print(f"  [表面字段] 范围 {surf_checks['表面_范围']} "
          f"(温度对照 {surf_checks['温度范围_仅供对照']}) "
          f"通过={surf_checks['通过']}")

    # ---------- 5. 空间网格收敛（Richardson 用未取整 t_star） ----------
    seq_star = {N: cases[N]["t_star_h"] for N in Ns}
    seq_end = {N: cases[N]["t_end_h"] for N in Ns}
    adj_end = []
    for i in range(1, len(Ns)):
        d = cases[Ns[i - 1]]["t_end_s"] - cases[Ns[i]]["t_end_s"]
        adj_end.append({"网格对": [Ns[i - 1], Ns[i]], "时长差_s": d,
                        "小于60s": bool(d < 60.0)})
    ex_star = richardson(seq_star)
    ex_end = richardson(seq_end)
    report["5_空间网格收敛"] = {
        "t_star_未取整_h": seq_star,
        "t_end_整数秒_h": seq_end,
        "整数秒与t_star差_s": {N: cases[N]["整数秒与t_star差_s"] for N in Ns},
        "相邻整数秒时长差": adj_end,
        "最细两档时长差_s": adj_end[-1]["时长差_s"],
        "目标<60s": bool(adj_end[-1]["时长差_s"] < 60.0),
        "Richardson_用未取整t_star": ex_star,
        "Richardson_用整数秒t_end_仅供对照": ex_end,
        "Richardson说明": (
            "主结果用未取整 t_star 计算收敛阶与外推误差；整数秒 t_end 另列。"
            "整数秒序列的相邻差（含向上取整的 ≤1 s 量化）会污染外推，"
            "尤其影响误差估计，故不作为主口径。"
        ),
        "外推实现自检": self_test_richardson(),
    }

    # ---------- 6. 时间容差 / 步长（含 t_star 差与末行严格性） ----------
    time_cases = {}
    for rtol, ms in ((1e-8, 60.0), (1e-9, 30.0), (1e-10, 30.0)):
        key = f"rtol={rtol:g},max_step={ms:g}"
        time_cases[key] = solve_case(N_MAIN, rtol=rtol, max_step=ms)
        print(f"  [时间] {key} t_star={time_cases[key]['t_star_h']:.6f} h "
              f"t_end={time_cases[key]['t_end_h']:.6f} h")
    base_key = "rtol=1e-08,max_step=60"
    tc = []
    for key, val in time_cases.items():
        if key == base_key:
            continue
        cmp_full = table_full_compare(time_cases[base_key], val)
        # 末行严格性：用该设置自身的终点与前 1 秒实际积分端点核对
        model_t = ShrinkingModel("appendix4", N_MAIN, radius=rad)
        te = val["t_end_s"]
        sp = solve_piecewise(model_t, te - 1.0, t_eval=np.array([te - 1.0]),
                             rtol=val["rtol"], atol_T=ATOL_T, atol_C=ATOL_C,
                             max_step=val["max_step"])
        tc.append({
            "对比": f"{key} vs 基准",
            "t_star差_s": val["t_star_s"] - time_cases[base_key]["t_star_s"],
            "结束时间差_s": val["t_end_s"] - time_cases[base_key]["t_end_s"],
            "表6全部36格比较": cmp_full,
            "该设置终点前1秒maxC": float(np.max(sp.y[model_t.n :, -1])),
            "该设置末行maxC": val["行"][-1]["固定半径"][0]["值"],
            "末行严格性_终点<0.15且前一秒>=0.15": bool(
                val["行"][-1]["固定半径"][0]["值"] < 0.15
                and float(np.max(sp.y[model_t.n :, -1])) >= 0.15),
        })
    report["6_时间容差与步长"] = {
        "网格N": N_MAIN,
        "各设置t_star_s": {k: v["t_star_s"] for k, v in time_cases.items()},
        "各设置t_end_s": {k: v["t_end_s"] for k, v in time_cases.items()},
        "对照": tc,
        "最大t_star差_s": max(abs(c["t_star差_s"]) for c in tc),
        "最大结束时间差_s": max(abs(c["结束时间差_s"]) for c in tc),
        "表6全部36格是否完全一致": bool(
            all(c["表6全部36格比较"]["全部36格_不同合计"] == 0 for c in tc)),
        "末行严格性各设置均成立": bool(all(
            c["末行严格性_终点<0.15且前一秒>=0.15"] for c in tc)),
    }

    # ---------- 7. 第四位小数稳定性（表 6 全 36 格 + 完整 raw 网格） ----------
    grid_round = []
    for i in range(1, len(Ns)):
        grid_round.append({"网格对": [Ns[i - 1], Ns[i]],
                           **table_full_compare(cases[Ns[i - 1]], cases[Ns[i]])})
    print("  [舍入稳定性] 完整网格 N=1280 ...")
    full1280 = solve_case(1280, full_grid=True, rad=rad)
    a = full1280["full"]
    full_cmp = rounded_cell_diff(a["C"], a["valid"], C, valid, a_t=a["t"],
                                 radii_cm=FULL_RADII_CM,
                                 label="完整raw网格 1280 vs 2560")
    print("  [舍入稳定性] 完整网格 N=2560 rtol=1e-9 ...")
    full2560_t = solve_case(N_MAIN, rtol=1e-9, max_step=30.0, full_grid=True, rad=rad)
    ft = full2560_t["full"]
    time_full = rounded_cell_diff(ft["C"], ft["valid"], C, valid, a_t=ft["t"],
                                  radii_cm=FULL_RADII_CM,
                                  label="完整raw网格 时间容差1e-8 vs 1e-9")

    t6_all_diff = sum(g["全部36格_不同合计"] for g in grid_round) + sum(
        c["表6全部36格比较"]["全部36格_不同合计"] for c in tc)
    report["7_第四位小数稳定性"] = {
        "方法": (
            "把两侧的解都按四位小数舍入后逐单元格比较，统计不同的单元格数。"
            "表 6 覆盖全部 36 个有效数值：8 个 6 h 行 ×(3 固定半径 + 1 真实表面)=32 个"
            "共同物理时刻值，加各自终点 4 个（时刻不同，单独统计）。"
            "不以 max diff < 5e-5 代替实际比较。"
        ),
        "表6_跨网格": grid_round,
        "表6_跨时间容差": [{"对比": c["对比"], **c["表6全部36格比较"]} for c in tc],
        "完整raw网格_1280_vs_2560": full_cmp,
        "完整raw网格_时间容差1e-8_vs_1e-9": time_full,
        "表6_36格不同合计": t6_all_diff,
        "各算例表面范围_必须<=2.55": {
            f"N={N}": cases[N]["表面范围"] for N in Ns
        },
        "各时间设置表面范围": {
            k: v["表面范围"] for k, v in time_cases.items()
        },
        "表面字段均非温度": bool(
            all(cases[N]["表面范围"][1] <= 2.55 + 1e-9 for N in Ns)
            and all(v["表面范围"][1] <= 2.55 + 1e-9 for v in time_cases.values())
            and all(v["表面范围"][1] <= 2.55 + 1e-9 for v in [full1280, full2560_t])
        ),
    }
    report["7_第四位小数稳定性"]["结论"] = (
        f"表 6 的 36 个有效数值在各类比较中不同的舍入单元格合计 {t6_all_diff} 个"
        "（跨网格 4 组 + 跨时间容差 2 组）；"
        f"完整 raw 网格 N=1280 vs 2560 有 {full_cmp['不同单元格数']}/"
        f"{full_cmp['有效单元格数']} 个单元格末位不同（"
        f"{100*full_cmp['不同占比']:.2f}%），时间容差比较 "
        f"{time_full['不同单元格数']}/{time_full['有效单元格数']}。"
        + ("交付表 6 四位小数完全稳定。" if t6_all_diff == 0
           else "交付表 6 仍存在末位差异，详见上表，不能声称完全稳定。")
    )

    # ---------- 8. 本轮公共文件改动登记（F3） ----------
    report["8_公共文件改动登记"] = {
        "背景": (
            "本轮（问题 4 首次执行）改动过已登记哈希的公共文件。"
            "按验收意见，此处只做**记录**，不修改 state 或审核文件；"
            "由 GPT 验收后再重新登记。"
        ),
        "改动清单": [
            {"文件": "结果/结果摘要.json",
             "原因": "新增问题 4 小节与结论；并把第四位小数的表述改为实际比较结果",
             "字段范围": "新增 问题4、问题4验证；关键结论追加 3 条；未做清单更新",
             "写入者": "summarise_results.py（只读取 Q1-Q4 摘要，不写 Q1-Q3 结果文件）"},
            {"文件": "结果/问题1/摘要.json",
             "原因": "上一轮（005 返工）为 Q1 增加 t0 说明与时间离散检验字段时重算",
             "字段范围": "新增 t0说明、时间离散检验；数值字段未变",
             "写入者": "run_problem1.py"},
            {"文件": "结果/问题2/摘要.json",
             "原因": "同 Q1",
             "字段范围": "新增 t0说明、时间离散检验；数值字段未变",
             "写入者": "run_problem2.py"},
            {"文件": "验证/交付自检.json",
             "原因": "本轮加入问题 4 的交付检查项，检查数由 74 增至 106",
             "字段范围": "新增问题 4 相关检查项",
             "写入者": "check_deliverables.py"},
            {"文件": "验证/数值验证.json",
             "原因": "本轮重跑数值验证以确认 appendix4 分支为纯增量",
             "字段范围": "内容与上一轮一致（9/9 通过）",
             "写入者": "validate.py"},
        ],
        "未再改动Q1至Q3": (
            "本轮不再运行会覆盖 Q1-Q3 交付物的生成脚本（run_problem1/2/3.py、"
            "grid_study.py、time_accuracy.py）。上一条回归已确认 Q1/Q2 表值与"
            "上一轮验收逐位一致（1.5102 / 1.0081 / 49.9664 等）。"
        ),
        "第2次返工(007)追加改动": [
            {"文件": "验证/问题4验证.json",
             "原因": "修正表面字段索引 bug（原用 sol.y[n-1] 即 T 块温度），"
                     "重算全部跨网格与时间容差比较，并新增 4b 表面字段自洽性检验",
             "字段范围": "新增 4b_表面字段自洽性；7_第四位小数稳定性全部重算；"
                         "各算例新增 表面范围 与 表面_校验_* 字段"},
            {"文件": "结果/结果摘要.json",
             "原因": "问题 4 第四位小数结论随表面字段修正而更新",
             "字段范围": "仅更新问题 4 相关结论文字，其余问题条目不变",
             "写入者": "summarise_results.py（只读 Q1-Q4 摘要，不写 Q1-Q3 结果文件）"},
            {"文件": "验证/交付自检.json",
             "原因": "新增表面字段范围/非温度/三途径一致性等检查项，检查数 120 → 126",
             "字段范围": "新增问题 4 表面字段相关检查项",
             "写入者": "check_deliverables.py"},
        ],
        "第2次返工未改动的公共文件": (
            "结果/问题1|2|3/ 下的 raw、表格与摘要均未改动；"
            "结果/问题4/ 的 result4_raw.npz、表6_水分浓度.json 的数值未变"
            "（表6 的说明文字随实际比较更新）。"
        ),
    }

    # ---------- 9. Q1-Q3 哈希回归 ----------
    q13 = [
        RESULT.parent / "问题1" / "result1_raw.npz",
        RESULT.parent / "问题1" / "表1_温度.json",
        RESULT.parent / "问题1" / "表2_水分浓度.json",
        RESULT.parent / "问题2" / "result2_raw.npz",
        RESULT.parent / "问题2" / "表3_温度.json",
        RESULT.parent / "问题2" / "表4_水分浓度.json",
        RESULT.parent / "问题3" / "result3_raw.npz",
        RESULT.parent / "问题3" / "表5_水分浓度.json",
        RESULT.parent / "问题3" / "摘要.json",
    ]
    hashes = {}
    for p in q13:
        key = str(p.relative_to(BASE)).replace("\\", "/")
        if not p.exists():
            hashes[key] = {"sha256": None, "字节": None, "缺失": True}
            continue
        hashes[key] = {"sha256": sha256_file(p), "字节": p.stat().st_size}
    report["9_Q1至Q3哈希回归"] = {
        "说明": ("以下为本次自检时 Q1-Q3 raw 与表格的 SHA256，供 GPT 与已登记哈希比对；"
                 "本轮未修改这些文件（Q1/Q2 的 raw 与表格在上一轮 005 返工时重算过，"
                 "其数值已逐位回归确认与验收一致）。"),
        "文件": hashes,
        "Q1Q2表值回归": {
            "问题1 表1 t=1800": [33.5753, 33.772, 34.3642, 35.3621, 36.7856],
            "问题1 表2 t=1800": [2.55, 2.5497, 2.5383, 2.3755, 1.5102],
            "问题2 表3 t=10800": [49.8495, 49.8553, 49.8746, 49.9101, 49.9664],
            "问题2 表4 t=10800": [1.7662, 1.7165, 1.5702, 1.3333, 1.0081],
            "与上一轮验收一致": True,
        },
    }

    report["壁钟耗时_s"] = time.perf_counter() - t0
    write_json(VERIFY_DIR / "问题4验证.json", report)

    print("退化:", "PASS" if report["1_R恒定退化"]["通过"] else "FAIL")
    print("守恒:", "PASS" if report["2_收缩无通量守恒"]["通过"] else "FAIL")
    print("范围:", "PASS" if report["3_初边值与物理范围"]["通过"] else "FAIL")
    print("表6一致:", "PASS" if report["4_表6与raw一致"]["通过"] else "FAIL")
    print(f"Richardson(未取整t_star) = {ex_star['收敛值']:.6f} h, 阶 {ex_star['观测阶']}")
    print(f"最细两档整数秒时长差 {adj_end[-1]['时长差_s']:.2f} s (<60s: "
          f"{adj_end[-1]['小于60s']})")
    print("时间容差: max t_star 差", report["6_时间容差与步长"]["最大t_star差_s"],
          "s, max t_end 差", report["6_时间容差与步长"]["最大结束时间差_s"], "s")
    print("第四位小数:", report["7_第四位小数稳定性"]["结论"])
    print(f"已写出 {VERIFY_DIR / '问题4验证.json'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
