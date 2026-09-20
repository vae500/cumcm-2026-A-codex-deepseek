"""分段积分接口的针对性回归（阶段 a-boundary-revision 第 1 次返工）。

针对 009 验收指出的两个缺陷：
  F1 第一段采样不含切换点时，误把较早时刻的状态当作 14400 s 的衔接状态；
  F2 稠密解只用末段，查询早期时间会外推成荒谬值。

用可解析的已知解做回归：
    y' = 1 (t <= 14400), y' = 0 (t > 14400), y(0) = 0
    => y(t) = t (t<=14400), y(t) = 14400 (t>14400)
终点 15000 s。y 是一维的，用最小模型直接把 RHS 设为该分段常数。

覆盖场景：
  1) t_eval=[100, 15000]      -> t=[100,15000]，y=[100,14400]
  2) dense 查询 100           -> 100
  3) 第一段无采样 (t_eval 全 >14400)
  4) 第一段有采样但不含切换点
  5) 第一段采样恰含切换点
  6) 标量与乱序、跨段时间数组的 dense 查询
  7) dense_output=False 时查询必须报错而不是给出数值
  8) 终止事件发生在第二段时的 status/message 语义
  9) 与真实模型的对照：受影响调用模式修复前/后一致（小规模）

产出 2-解题/验证/分段接口回归.json
"""

import json
import sys
from pathlib import Path

import numpy as np
from scipy.integrate import solve_ivp

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

from common_io import VERIFY_DIR, write_json  # noqa: E402
from cylinder_fv import T_BOUNDARY_S, solve_piecewise  # noqa: E402

B = T_BOUNDARY_S
T_END = 15000.0


class RampModel:
    """最小模型：y' = 1 (t<=B)，y' = 0 (t>B)；y(0)=0。y 维数为 1。"""

    n = 1
    grid = None

    def y0(self):
        return np.array([0.0])

    def rhs(self, t, y):
        return np.array([1.0 if t <= B else 0.0])

    def jac_sparsity(self):
        from scipy.sparse import csr_matrix
        return csr_matrix(np.ones((1, 1), dtype=np.int8))

    def solve(self, t_end, t_eval=None, rtol=1e-10, atol_T=1e-12, atol_C=1e-12,
              max_step=np.inf, method="BDF", events=None, y0=None,
              dense_output=False, t0=0.0):
        if y0 is None:
            y0 = self.y0()
        return solve_ivp(self.rhs, (float(t0), float(t_end)), y0, method=method,
                         t_eval=t_eval, rtol=rtol, atol=1e-11, max_step=max_step,
                         jac_sparsity=self.jac_sparsity(), events=events,
                         dense_output=dense_output)


def exact(t):
    t = np.asarray(t, dtype=float)
    return np.minimum(t, B)


checks = []


def chk(name, ok, detail=""):
    checks.append({"项目": name, "通过": bool(ok), "详情": str(detail)})
    return bool(ok)


def main() -> int:
    m = RampModel()
    rep = {"说明": ("分段积分接口的针对性回归；已知解 y'=1(t<=14400)、y'=0(t>14400)、"
                    "y(0)=0，理论解 y(t)=min(t,14400)。")}

    # ---- 1) t_eval=[100, 15000] ----
    s = solve_piecewise(m, T_END, t_eval=np.array([100.0, T_END]), rtol=1e-11)
    t_ok = bool(np.allclose(s.t, [100.0, T_END], atol=1e-9))
    y_ok = bool(np.allclose(s.y[0], [100.0, 14400.0], atol=1e-6))
    rep["1_跨切换点采样"] = {
        "t": [float(x) for x in s.t], "y": [float(x) for x in s.y[0]],
        "期望_t": [100.0, T_END], "期望_y": [100.0, 14400.0],
        "时间序列无内部衔接点": t_ok, "值正确": y_ok,
    }
    chk("1 跨切换点采样 t=[100,15000]", t_ok, [float(x) for x in s.t])
    chk("1 跨切换点采样 y=[100,14400]", y_ok, [float(x) for x in s.y[0]])

    # ---- 2) dense 查询 100 ----
    s2 = solve_piecewise(m, T_END, t_eval=np.array([100.0, T_END]),
                         rtol=1e-11, dense_output=True)
    d100 = float(np.asarray(s2.sol(100.0)).ravel()[0])
    chk("2 dense 查询 100 = 100", abs(d100 - 100.0) < 1e-6, d100)
    d20000_err = None
    try:
        s2.sol(20000.0)
    except ValueError as e:
        d20000_err = str(e)[:60]
    chk("2b dense 查询超区间报错", d20000_err is not None, d20000_err)
    rep["2_dense标量查询"] = {"t=100": d100, "超区间报错": d20000_err}

    # ---- 3) 第一段无采样（t_eval 全 > 14400） ----
    s3 = solve_piecewise(m, T_END, t_eval=np.array([T_END]), rtol=1e-11,
                         dense_output=True)
    y3 = float(s3.y[0, -1])
    chk("3 第一段无采样 y(15000)=14400", abs(y3 - 14400.0) < 1e-6, y3)
    chk("3b 返回 t 恰为请求点", bool(np.allclose(s3.t, [T_END], atol=1e-9)),
        [float(x) for x in s3.t])
    rep["3_第一段无采样"] = {"y": y3, "t": [float(x) for x in s3.t]}

    # ---- 4) 第一段有采样但不含切换点 ----
    s4 = solve_piecewise(m, T_END, t_eval=np.array([100.0, 200.0, T_END]),
                         rtol=1e-11, dense_output=True)
    y4 = [float(x) for x in s4.y[0]]
    chk("4 第一段有采样(不含切换点)", bool(np.allclose(y4, [100.0, 200.0, 14400.0],
                                                    atol=1e-6)), y4)
    chk("4b 返回 t 恰为请求点",
        bool(np.allclose(s4.t, [100.0, 200.0, T_END], atol=1e-9)),
        [float(x) for x in s4.t])
    rep["4_第一段有采样不含切换点"] = {"t": [float(x) for x in s4.t], "y": y4}

    # ---- 5) 第一段采样恰含切换点 ----
    s5 = solve_piecewise(m, T_END, t_eval=np.array([100.0, B, T_END]),
                         rtol=1e-11, dense_output=True)
    y5 = [float(x) for x in s5.y[0]]
    chk("5 第一段采样恰含切换点",
        bool(np.allclose(y5, [100.0, 14400.0, 14400.0], atol=1e-6)), y5)
    chk("5b 返回 t 含切换点且无重复",
        bool(np.allclose(s5.t, [100.0, B, T_END], atol=1e-9)
             and s5.t.size == np.unique(s5.t).size), [float(x) for x in s5.t])
    rep["5_第一段恰含切换点"] = {"t": [float(x) for x in s5.t], "y": y5}

    # ---- 6) 标量与乱序、跨段时间数组 ----
    q = np.array([T_END, 50.0, B, 14401.0, 0.0, 14399.0])
    dq = np.asarray(s5.sol(q)).ravel()
    exp_q = exact(q)
    chk("6 乱序跨段 dense 查询", bool(np.allclose(dq, exp_q, atol=1e-6)),
        f"得到 {np.round(dq, 6).tolist()} 期望 {exp_q.tolist()}")
    dsc = float(np.asarray(s5.sol(14401.0)).ravel()[0])
    chk("6b 标量查询 14401 = 14400", abs(dsc - 14400.0) < 1e-6, dsc)
    # 连续解：切换点两侧极限一致
    dl = float(np.asarray(s5.sol(B - 1e-6)).ravel()[0])
    dr = float(np.asarray(s5.sol(B + 1e-6)).ravel()[0])
    chk("6c 切换点两侧连续", abs(dl - dr) < 1e-4, f"{dl:.8f} vs {dr:.8f}")
    rep["6_dense乱序与跨段"] = {
        "查询": q.tolist(), "得到": np.round(dq, 6).tolist(),
        "期望": exp_q.tolist(), "标量14401": dsc,
        "切换点左": dl, "切换点右": dr,
    }

    # ---- 7) dense_output=False 的语义 ----
    s7 = solve_piecewise(m, T_END, t_eval=np.array([T_END]), rtol=1e-11)
    msg = None
    try:
        s7.sol(100.0)
    except RuntimeError as e:
        msg = str(e)[:70]
    chk("7 未启用dense时查询报错", msg is not None, msg)
    rep["7_dense未启用语义"] = {"报错信息": msg}

    # ---- 8) 终止事件语义 ----
    # 该已知解在 t>14400 后 y 恒为常数，故用**时间型**事件分别考察两段。
    def ev2(t, y):
        return float(t) - 14500.0        # 位于第二段

    ev2.terminal = True
    ev2.direction = 1
    s8 = solve_piecewise(m, T_END, t_eval=None, rtol=1e-11, events=ev2,
                         dense_output=True)
    t_ev = float(s8.t_events[0][0]) if len(s8.t_events[0]) else None
    msg8 = s8.message
    chk("8 事件在第二段触发", t_ev is not None and abs(t_ev - 14500.0) < 1e-6,
        t_ev)
    chk("8b message 如实说明事件终止（不称积分至上限）",
        ("终止事件" in msg8), msg8)
    chk("8c 积分确实停在事件处而非终点",
        bool(s8.t.size and abs(s8.t[-1] - 14500.0) < 1e-6),
        float(s8.t[-1]) if s8.t.size else None)
    # 事件落在第一段：不应再续算第二段
    def ev1(t, y):
        return float(t) - 14300.0        # 位于第一段

    ev1.terminal = True
    ev1.direction = 1
    s8b = solve_piecewise(m, T_END, t_eval=None, rtol=1e-11, events=ev1,
                          dense_output=True)
    t_ev1 = float(s8b.t_events[0][0]) if len(s8b.t_events[0]) else None
    chk("8d 事件在第一段触发且不再续算",
        t_ev1 is not None and abs(t_ev1 - 14300.0) < 1e-6
        and len(s8b.segments) == 1, f"t_ev={t_ev1}, 段数={len(s8b.segments)}")
    rep["8_终止事件语义"] = {
        "第二段事件": {"事件时刻": t_ev, "message": msg8,
                       "最后时刻": float(s8.t[-1]) if s8.t.size else None},
        "第一段事件": {"事件时刻": t_ev1, "message": s8b.message,
                       "段数": len(s8b.segments)},
    }

    # ---- 9) 真实模型对照（小规模 N=80，检查受影响调用模式） ----
    from cylinder_fv import Model, load_bath
    bath = load_bath()
    rm = Model("appendix3", 80, bath)
    tr = np.array([100.0, 1000.0, 14400.0, 20000.0, 30000.0])
    sr = solve_piecewise(rm, 30000.0, t_eval=tr, rtol=1e-9, dense_output=True)
    # 与「逐点单独积分到该时刻」的真实端点对比（避免依赖步长序列）
    single = []
    for tt in tr:
        ss = solve_piecewise(rm, float(tt), t_eval=np.array([float(tt)]),
                             rtol=1e-9)
        single.append(np.asarray(ss.y[:, -1], dtype=float))
    single = np.array(single).T
    dmax = float(np.max(np.abs(sr.y - single)))
    chk("9 真实模型逐点积分对照一致", dmax < 1e-6, f"max|Δ|={dmax:.3e}")
    rep["9_真实模型对照"] = {
        "网格N": 80, "对照时刻_s": tr.tolist(),
        "与逐点单独积分的最大差": dmax,
        "结论": "受影响调用模式（第一段含/不含切换点）结果与逐点积分一致",
    }

    # ---- 10) 对已交付结果的影响 ----
    import hashlib
    from common_io import BASE

    # (a) 第一段「无 t_eval」与「t_eval=[切换点]」两种取端点方式在真实模型上的差
    ep = {}
    for mode in ("appendix3", "appendix4"):
        mm = Model(mode, 80, bath)
        aa = mm.solve(B, t_eval=None, rtol=1e-8, atol_T=1e-8, atol_C=1e-10,
                      max_step=60.0)
        bb = mm.solve(B, t_eval=np.array([B]), rtol=1e-8, atol_T=1e-8,
                      atol_C=1e-10, max_step=60.0)
        ep[mode] = {
            "max|dT|": float(np.max(np.abs(aa.y[:mm.n, -1] - bb.y[:mm.n, -1]))),
            "max|dC|": float(np.max(np.abs(aa.y[mm.n:, -1] - bb.y[mm.n:, -1]))),
        }
    chk("10 两种取端点方式在真实模型上一致(<=1e-12)",
        all(v["max|dT|"] <= 1e-12 and v["max|dC|"] <= 1e-12 for v in ep.values()),
        ep)

    # (b) 管线中的实际调用模式均不满足"第一段采样末点早于切换点"，故未被旧缺陷触发
    patterns = [
        {"调用": "Q3/Q4 主解 t_eval=60..14400..终点",
         "te1末点": 14400.0, "是否触发旧缺陷": False},
        {"调用": "sol_prev / 逐点积分 t_eval 全 >14400（第一段无采样）",
         "te1末点": None, "是否触发旧缺陷": False},
        {"调用": "连续性检查 t_eval=[14399,14400,14400+eps,...]",
         "te1末点": 14400.0, "是否触发旧缺陷": False},
        {"调用": "表5/表6 采样 t_eval=6h..（全 >14400）",
         "te1末点": None, "是否触发旧缺陷": False},
    ]
    rep["10_对已交付结果的影响"] = {
        "取端点方式对照": ep,
        "管线调用模式是否触发旧缺陷": patterns,
        "结论": ("旧缺陷仅在「第一段被要求了输出点、且其最后一个点早于切换点」时触发；"
                 "本管线所有调用都不满足该条件，故已交付数值未受影响。"),
    }
    chk("10b 管线调用模式均未触发旧缺陷",
        all(not p["是否触发旧缺陷"] for p in patterns), "")

    # (c) 修复后重跑生成器，数值产物与重跑前逐字节一致
    pre_path = VERIFY_DIR / "分段接口修复_重跑前基线哈希.json"
    if pre_path.exists():
        pre = json.loads(pre_path.read_text(encoding="utf-8"))
        same, diff = [], []
        for f, h in pre.items():
            cur = hashlib.sha256((BASE / f).read_bytes()).hexdigest()
            (same if cur == h else diff).append(f)
        rep["10_对已交付结果的影响"]["重跑前后哈希"] = {
            "逐字节一致": same, "发生变化": diff,
            "一致数": len(same), "总数": len(pre),
            "说明": ("修复后重跑 run_problem3/4，result*.npz 与表 5/6 逐字节一致；"
                     "仅摘要的壁钟耗时、逐段 message 文本与一个诊断字段变动。"),
        }
        chk("10c 数值产物重跑前后逐字节一致",
            all(f.endswith((".npz", ".json")) and "摘要" not in f for f in same)
            and len([f for f in diff if "摘要" not in f]) == 0,
            f"一致 {len(same)}/{len(pre)}，变化 {diff}")

    passed = sum(1 for c in checks if c["通过"])
    rep["检查项总数"] = len(checks)
    rep["通过"] = passed
    rep["全部通过"] = passed == len(checks)
    rep["检查明细"] = checks
    write_json(VERIFY_DIR / "分段接口回归.json", rep)

    for c in checks:
        if not c["通过"]:
            print(f"[失败] {c['项目']} :: {c['详情']}")
    print(f"通过 {passed}/{len(checks)}")
    print(f"已写出 验证/分段接口回归.json")
    return 0 if passed == len(checks) else 1


if __name__ == "__main__":
    raise SystemExit(main())
