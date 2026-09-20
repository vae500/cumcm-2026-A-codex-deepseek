"""A 题 固定半径圆柱的径向一维有限体积模型（问题 1 / 2 / 3）。

几何与近似
    圆柱长 L = 25 cm，半径 R = 2 cm。忽略两个端面，只保留径向一维。
    侧面积 2*pi*R*L = 0.0314159 m^2，端面总面积 2*pi*R^2 = 0.0025133 m^2，
    端面/侧面 = R/L = 0.08；端面占总表面积的比例 = R/(L+R) = 7.41%。
    端面占比小且两端对称，故 1D 径向近似忽略端面散热/散湿；
    该近似的局限见 2-解题/模型/模型说明.md。

控制方程（柱坐标，变系数，守恒通量形式）
    rho(C) * cp(C) * dT/dt = (1/r) * d/dr( r * k(C) * dT/dr )
    dC/dt                  = (1/r) * d/dr( r * D(C,T) * dC/dr )

边界条件
    r = 0 : dT/dr = 0,  dC/dr = 0                     （轴对称）
    r = R : -k * dT/dr = h * (T - T_a(t))             （对流换热, h = 25 W/(m^2 K)）
            -D * dC/dr = h_m * (C - C_a(t))           （对流传质, h_m = 8e-7 m/s）

离散（节点中心有限体积 / vertex-centered FV）
    节点 r_j = j*dr, j = 0..N；节点 j 的控制体为 [rf[j], rf[j+1]]。
    节点 0 与节点 N 的控制体是半单元；面 rf[0] = 0 的面积为 0，
    因此中心零梯度是自动满足的，不需要在 r=0 处做任何除法，无奇异。
    内部面通量取调和平均（串联电阻），保证变系数下的守恒性。
    表面 Robin 条件直接作用在位于 r=R 的节点上，无须再引入半格热阻。
"""

import json
from dataclasses import dataclass
from pathlib import Path

import numpy as np
from scipy.integrate import solve_ivp
from scipy.sparse import lil_matrix

# ---------------------------------------------------------------- 常量（SI）
R_M = 0.02           # 半径 2 cm
L_M = 0.25           # 长 25 cm
T0_C = 28.0          # 初始温度 degC
C0 = 2.55            # 初始干基含水率 kg/kg
H_HEAT = 25.0        # 对流换热系数 W/(m^2 K)
H_MASS = 8.0e-7      # 对流传质系数 m/s
T_KELVIN_OFFSET = 273.15

# 仅用于防止 exp(-0.89/C) 在数值噪声下溢出的保护下限；正常解不会触及。
C_FLOOR = 1e-9

BATH_JSON = Path(__file__).resolve().parents[2] / "资料" / "附件1_完整数据.json"


# ---------------------------------------------------------------- 附件 1 烘房条件
def load_bath(path=BATH_JSON):
    """读取附件 1 的烘房温度与水分浓度（时间单位 s）。"""
    payload = json.loads(Path(path).read_text(encoding="utf-8"))
    rows = payload["数据"]
    t = np.array([r["时间"] for r in rows], dtype=float)
    Ta = np.array([r["温度"] for r in rows], dtype=float)
    Ca = np.array([r["水分浓度"] for r in rows], dtype=float)
    return t, Ta, Ca


# ---------------------------------------------------------------- 长时边界假设
# 用户批准的边界修订（阶段 a-boundary-revision）：
#   附件 1 覆盖 0 ~ 14400 s（含 14400），此前用实测数据分段线性插值；
#   严格 t > 14400 s 之后，烘房条件改为恒定 Ta = 50 degC、Ca = 0.05 kg/kg。
T_BOUNDARY_S = 14400.0     # 附件 1 时域末端（该时刻本身仍用实测值）
TA_CONST = 50.0            # t > 14400 s 的烘房温度 degC
CA_CONST = 0.05            # t > 14400 s 的烘房水分浓度 kg/kg


def bath_at(t, tb, Ta_b, Ca_b):
    """烘房条件（问题 1-4 共用的唯一入口）。

    t <= 14400 s ：对附件 1 的 241 个实测点做分段线性插值；
                   14400 s 处取实测值 Ta = 50.165 degC、Ca = 0.04986 kg/kg。
    t >  14400 s ：恒定 Ta = 50 degC、Ca = 0.05 kg/kg（严格大于才切换）。

    **实现要点**：这里只做精确的条件分支，**绝不修改附件 1 的数组**。
    若改用「把数组末点改写成 50 / 0.05」的做法，会连带改掉
    14340 ~ 14400 s 之间的插值（该区间两端都是实测点），属于篡改实测数据。

    14400 s 处存在跳变：Ta 下降 0.165 degC、Ca 上升 1.4e-4 kg/kg。
    积分因此在 14400 s 处拆段（见 solve_piecewise），由求解器逐段处理，
    避免任何一段的步长估计跨过该跳变。
    """
    if t > T_BOUNDARY_S:
        return TA_CONST, CA_CONST
    return float(np.interp(t, tb, Ta_b)), float(np.interp(t, tb, Ca_b))


def harmonic(a, b):
    """调和平均（面系数的串联电阻写法）。"""
    return 2.0 * a * b / (a + b)


# ---------------------------------------------------------------- 网格
@dataclass
class Grid:
    N: int
    r: np.ndarray    # 节点位置，长度 N+1
    rf: np.ndarray   # 面位置，长度 N+2；rf[0]=0, rf[N+1]=R
    V: np.ndarray    # 控制体体积（单位长度, m^2），长度 N+1
    Af: np.ndarray   # 面面积（单位长度, m），长度 N+2；Af[0]=0, Af[N+1]=2*pi*R
    dr: float

    @staticmethod
    def make(N, R=R_M):
        dr = R / N
        r = np.linspace(0.0, R, N + 1)
        rf = np.empty(N + 2)
        rf[0] = 0.0
        rf[N + 1] = R
        rf[1:N + 1] = (np.arange(1, N + 1) - 0.5) * dr
        V = np.pi * (rf[1:] ** 2 - rf[:-1] ** 2)
        Af = 2.0 * np.pi * rf
        return Grid(N=N, r=r, rf=rf, V=V, Af=Af, dr=dr)


# ---------------------------------------------------------------- 物性
def props(mode, C, T_C):
    """按附录公式返回 rho, cp, k, D。

    mode = "appendix2"：问题 1，常数 rho/cp/k，D = 7e-9*exp(-0.89/C)
    mode = "appendix3"：问题 2/3，全部随 C（D 还随 T）变化，
                        D 中的 T 用热力学温度 T_K = T_C + 273.15
    mode = "appendix4"：问题 4，rho/cp/k 与 appendix3 同为 C 的分式但系数不同，
                        D = 4.2e-4*exp(-0.30/C)*exp(-3850/T_K)

    注意：appendix4 分支是问题 4 阶段新增的**纯增量**分支，不改变 appendix2/3
    的任何行为；问题 4 的收缩域模型用它做「R 恒定退化」对照。
    """
    Cs = np.maximum(C, C_FLOOR)
    if mode == "appendix2":
        rho = np.full_like(Cs, 820.0)
        cp = np.full_like(Cs, 2600.0)
        k = np.full_like(Cs, 0.36)
        D = 7.0e-9 * np.exp(-0.89 / Cs)
    elif mode == "appendix3":
        rho = 650.0 + 128.0 * Cs
        cp = 1450.0 + 2736.0 * Cs / (Cs + 1.0)
        k = 0.21 + 0.38 * Cs / (Cs + 1.0)
        T_K = T_C + T_KELVIN_OFFSET
        D = 2.4e-3 * np.exp(-0.45 / Cs) * np.exp(-3850.0 / T_K)
    elif mode == "appendix4":
        rho = 760.0 + 90.0 * Cs
        cp = 1850.0 + 2150.0 * Cs / (Cs + 1.0)
        k = 0.12 + 0.20 * Cs / (Cs + 1.0)
        T_K = T_C + T_KELVIN_OFFSET
        D = 4.2e-4 * np.exp(-0.30 / Cs) * np.exp(-3850.0 / T_K)
    else:
        raise ValueError(f"未知 mode: {mode}")
    return rho, cp, k, D


# ---------------------------------------------------------------- 模型
class Model:
    """径向一维固定半径模型。状态 y = [T_0..T_N, C_0..C_N]。"""

    def __init__(self, mode, N, bath=None):
        self.mode = mode
        self.grid = Grid.make(N)
        self.n = N + 1
        self.tb, self.Tb, self.Cb = bath if bath is not None else load_bath()

    # ---- 烘房条件
    def bath(self, t):
        return bath_at(t, self.tb, self.Tb, self.Cb)

    # ---- 初值
    def y0(self, T_init=T0_C, C_init=C0):
        return np.concatenate(
            [np.full(self.n, float(T_init)), np.full(self.n, float(C_init))]
        )

    def unpack(self, y):
        return y[: self.n], y[self.n:]

    # ---- 右端项
    def rhs(self, t, y):
        g = self.grid
        n = self.n
        T, C = self.unpack(y)
        Ta, Ca = self.bath(t)
        rho, cp, k, D = props(self.mode, C, T)

        # 内部面 m=1..N 连接节点 m-1 与 m，面上系数取调和平均
        kf = harmonic(k[:-1], k[1:])
        Df = harmonic(D[:-1], D[1:])
        # 内部面通量（由节点 j 流向节点 j+1 为正）
        FT = g.Af[1:n] * kf * (T[:-1] - T[1:]) / g.dr
        FC = g.Af[1:n] * Df * (C[:-1] - C[1:]) / g.dr

        netT = np.zeros(n)
        netC = np.zeros(n)
        netT[1:] += FT      # 节点 j 经左面 rf[j] 与 j-1 交换
        netT[:-1] -= FT     # 节点 j 经右面 rf[j+1] 与 j+1 交换
        netC[1:] += FC
        netC[:-1] -= FC

        # 表面 Robin（节点 N 正好位于 r=R，无半格热阻）
        surf_T = g.Af[n] * H_HEAT * (T[-1] - Ta)
        surf_C = g.Af[n] * H_MASS * (C[-1] - Ca)
        netT[-1] -= surf_T
        netC[-1] -= surf_C

        dTdt = netT / (rho * cp * g.V)
        dCdt = netC / g.V
        return np.concatenate([dTdt, dCdt])

    # ---- 稀疏 Jacobian 结构：T 与 C 两块的 ±1 带宽耦合
    def jac_sparsity(self):
        n = self.n
        S = lil_matrix((2 * n, 2 * n), dtype=np.int8)
        for i in range(n):
            for d in (-1, 0, 1):
                j = i + d
                if 0 <= j < n:
                    S[i, j] = 1
                    S[i, n + j] = 1
                    S[n + i, j] = 1
                    S[n + i, n + j] = 1
        return S.tocsr()

    # ---- 表面通量（用于验证）：正号表示由药材表面向外流出
    def surface_fluxes(self, t, y):
        T, C = self.unpack(y)
        Ta, Ca = self.bath(t)
        A = self.grid.Af[-1]
        return A * H_HEAT * (T[-1] - Ta), A * H_MASS * (C[-1] - Ca)

    # ---- 求解
    def solve(
        self,
        t_end,
        t_eval=None,
        rtol=1e-8,
        atol_T=1e-8,
        atol_C=1e-10,
        max_step=np.inf,
        method="BDF",
        events=None,
        y0=None,
        dense_output=False,
        t0=0.0,
    ):
        n = self.n
        if y0 is None:
            y0 = self.y0()
        atol = np.concatenate([np.full(n, atol_T), np.full(n, atol_C)])
        return solve_ivp(
            self.rhs,
            (float(t0), float(t_end)),
            y0,
            method=method,
            t_eval=t_eval,
            rtol=rtol,
            atol=atol,
            max_step=max_step,
            jac_sparsity=self.jac_sparsity(),
            events=events,
            dense_output=dense_output,
        )


# ---------------------------------------------------------------- 抽样
def radii_cm_to_nodes(grid, radii_cm):
    """把「到中心距离(cm)」映射到节点下标。

    要求该半径正好落在节点上（N 为 20 的倍数时 0.1 cm 网格与节点重合），
    否则报错而不是悄悄插值，避免把插值误差混进结论。
    """
    pos = np.asarray(radii_cm, dtype=float) * 1e-2
    frac = pos / grid.dr
    idx = np.rint(frac).astype(int)
    # 显式 rtol=0：np.allclose 默认 rtol=1e-5，在大下标处会放过真实偏差
    if not np.allclose(frac, idx, rtol=0.0, atol=1e-9):
        raise ValueError(
            f"半径网格与节点不重合：dr={grid.dr} m，请求 {list(radii_cm)}"
        )
    if idx.min() < 0 or idx.max() > grid.N:
        raise ValueError("半径超出 [0, R]")
    return idx


def sample(grid, y, idx):
    T, C = y[: grid.N + 1], y[grid.N + 1:]
    return T[idx], C[idx]


class PiecewiseDenseOutput:
    """分段稠密解接口：按查询时间自动选段，避免用末段外推到早期时间。

    段 i 覆盖 (bounds[i-1], bounds[i]]，第 0 段覆盖 [t_min, bounds[0]]。
    支持标量查询与任意顺序（含跨段、乱序）的时间数组查询。
    dense_output 未启用时，查询会抛出明确的错误而不是给出错误数值。
    """

    def __init__(self, segments, bounds, enabled, t_min, t_max):
        self._segments = list(segments)
        self._bounds = list(bounds)        # 各段右端点，递增
        self.enabled = bool(enabled)
        self.t_min = float(t_min)
        self.t_max = float(t_max)

    def __call__(self, t):
        if not self.enabled:
            raise RuntimeError(
                "dense_output 未启用：本次求解没有保存稠密输出，无法做连续时间查询。"
                "请以 dense_output=True 调用 solve_piecewise。"
            )
        scalar = np.ndim(t) == 0
        t_arr = np.atleast_1d(np.asarray(t, dtype=float)).ravel()
        if t_arr.size == 0:
            n = self._segments[0].y.shape[0]
            return np.zeros((n, 0))
        if np.any(t_arr < self.t_min - 1e-9) or np.any(t_arr > self.t_max + 1e-9):
            raise ValueError(
                f"查询时间超出积分区间 [{self.t_min}, {self.t_max}]："
                f"min={t_arr.min()}, max={t_arr.max()}。"
                "超出区间不做任何外推。"
            )
        # t <= bounds[0] -> 第 0 段；bounds[i-1] < t <= bounds[i] -> 第 i 段
        idx = np.searchsorted(np.asarray(self._bounds, dtype=float), t_arr,
                              side="left")
        n = self._segments[0].y.shape[0]
        out = np.empty((n, t_arr.size))
        for i in np.unique(idx):
            seg = self._segments[int(i)]
            if getattr(seg, "sol", None) is None:
                raise RuntimeError(f"第 {int(i)} 段没有可用的稠密输出")
            m = idx == i
            out[:, m] = np.asarray(seg.sol(t_arr[m]), dtype=float).reshape(n, -1)
        return out[:, 0] if scalar else out


class PiecewiseSolution:
    """把在 t = boundary 处拆分的分段积分结果拼成一个类 solve_ivp 的对象。

    t / y 只包含调用方要求的时间点（或调用方未给 t_eval 时求解器自身的步点），
    内部衔接点不会泄露到返回的时间序列中。
    """

    def __init__(self, segs, seg_t, seg_y, bounds, dense_output,
                 t_min, t_max):
        self.segments = list(segs)
        t_list = [np.asarray(x, dtype=float).ravel() for x in seg_t]
        y_list = [np.asarray(x, dtype=float) for x in seg_y]
        self.t = np.concatenate(t_list) if t_list else np.array([])
        self.y = np.hstack(y_list) if y_list else np.zeros((0, 0))
        self.success = all(bool(s.success) for s in self.segments)
        self.status = 0 if self.success else 1
        self.message = self._describe_status()
        self.nfev = sum(int(getattr(s, "nfev", 0)) for s in self.segments)
        self.njev = sum(int(getattr(s, "njev", 0)) for s in self.segments)
        self.nlu = sum(int(getattr(s, "nlu", 0)) for s in self.segments)
        te = [s.t_events[0] for s in self.segments
              if getattr(s, "t_events", None) and len(s.t_events[0])]
        ye = [s.y_events[0] for s in self.segments
              if getattr(s, "y_events", None) and len(s.y_events[0])]
        self.t_events = [np.concatenate(te) if te else np.array([])]
        self.y_events = [np.vstack(ye) if ye else np.zeros((0, 0))]
        self.sol = PiecewiseDenseOutput(self.segments, bounds, dense_output,
                                        t_min, t_max)

    def _describe_status(self) -> str:
        """如实描述各段终止原因，不把事件终止说成"积分到上限"。"""
        parts = []
        for i, s in enumerate(self.segments):
            fired = bool(getattr(s, "t_events", None) and len(s.t_events[0]))
            if fired:
                parts.append(f"第{i + 1}段：因终止事件在 t={s.t[-1]:.6f} 停止")
            elif bool(s.success):
                parts.append(f"第{i + 1}段：积分至该段终点 t={s.t[-1]:.6f}")
            else:
                parts.append(f"第{i + 1}段：未成功（{s.message}）")
        return "；".join(parts)


def _sol_ty(sol):
    """把 solve_ivp 的解规范成 (t, y)，y 形状 (n, nt)。

    solve_ivp 在 t_eval 为空等情形下会把 y 返回成 list，这里统一处理。
    """
    t = np.asarray(sol.t, dtype=float).ravel()
    y = sol.y
    if isinstance(y, list):
        if len(y) == 0:
            y = np.zeros((0, t.size))
        else:
            y = np.vstack([np.asarray(c, dtype=float).ravel() for c in y]).T
    else:
        y = np.asarray(y, dtype=float)
        if y.ndim == 1:
            y = y.reshape(-1, 1)
    return t, y


def solve_piecewise(model, t_end, t_eval=None, boundary=T_BOUNDARY_S,
                    dense_output=False, **kwargs):
    """在 t = boundary 处拆分积分，处理烘房条件在 14400 s 的跳变。

    衔接状态取「**真正积分到 boundary** 的末态」，与调用方是否在 14400 s
    附近要求了输出点无关：第一段一律积分到 boundary（需要时把 boundary
    并入该段的 t_eval 再剔除），因此不会出现"用较早时刻的状态当作切换状态"。

    返回对象：
      * t / y 只含调用方要求的时间点（t_eval=None 时为求解器自身步点），
        内部衔接点不会出现在 t 中；
      * sol 为 PiecewiseDenseOutput，按时间自动选段，不做跨段外推；
        dense_output=False 时查询会抛出明确错误。

    跳变只发生在边界条件上、状态 y 连续，故分段衔接在数学上是连续的；
    这里**不声称切换误差严格为 0**——衔接状态本身仍受求解器容差支配。
    """
    t_end = float(t_end)
    if t_end <= boundary:
        return model.solve(t_end, t_eval=t_eval, dense_output=dense_output,
                           **kwargs)

    t_arr = None if t_eval is None else np.asarray(t_eval, dtype=float).ravel()
    segs, seg_t, seg_y, bounds = [], [], [], []

    # ---------- 第一段：[0, boundary]，一律真正积分到 boundary ----------
    if t_arr is None:
        s1 = model.solve(boundary, t_eval=None, dense_output=dense_output,
                         **kwargs)
        t1, y1 = _sol_ty(s1)
    else:
        te1_req = t_arr[t_arr <= boundary]
        te1_solve = np.unique(np.concatenate([te1_req, [boundary]]))
        s1 = model.solve(boundary, t_eval=te1_solve,
                         dense_output=dense_output, **kwargs)
        t1_full, y1_full = _sol_ty(s1)
        if t1_full.size == 0 or abs(t1_full[-1] - boundary) > 1e-9:
            raise RuntimeError(
                f"第一段末点不是切换点 {boundary}（实际 {t1_full[-1] if t1_full.size else None}），"
                "无法取得正确的衔接状态"
            )
        y_boundary = np.array(y1_full[:, -1], copy=True)
        # 只保留调用方真正要求的时间点；为取端点而并入的 boundary 需剔除
        keep = np.isin(np.round(t1_full, 9), np.round(te1_req, 9)) \
            if te1_req.size else np.zeros(t1_full.size, dtype=bool)
        t1, y1 = t1_full[keep], y1_full[:, keep]
    segs.append(s1)
    seg_t.append(t1)
    seg_y.append(y1)
    bounds.append(boundary)
    if t_arr is None:
        y_boundary = np.array(y1[:, -1], copy=True)

    # 第一段就触发终止事件（本阶段不会发生，但接口需正确处理）：
    # 此时不再续算，稠密输出也只有第一段。
    # 注意：未配置 events 时 solve_ivp 返回 t_events = None。
    fired1 = bool(getattr(s1, "t_events", None) and len(s1.t_events[0]))
    if (not s1.success) or fired1:
        return PiecewiseSolution(segs, seg_t, seg_y, bounds, dense_output,
                                 0.0, boundary)

    # ---------- 第二段：(boundary, t_end] ----------
    te2_req = None if t_arr is None else t_arr[t_arr > boundary]
    s2 = model.solve(t_end, t0=boundary, y0=y_boundary, t_eval=te2_req,
                     dense_output=dense_output, **kwargs)
    t2, y2 = _sol_ty(s2)
    segs.append(s2)
    seg_t.append(t2)
    seg_y.append(y2)
    bounds.append(t_end)
    return PiecewiseSolution(segs, seg_t, seg_y, bounds, dense_output,
                             0.0, t_end)


def area_summary():
    """侧面/端面面积比，用于说明忽略端面的近似程度。"""
    side = 2 * np.pi * R_M * L_M
    ends = 2 * np.pi * R_M ** 2
    return {
        "侧面面积_m2": side,
        "端面总面积_m2": ends,
        "端面/侧面": ends / side,
        "端面占总表面积比例": ends / (side + ends),
        "等价表达式": "端面/侧面 = R/L = 0.08；端面占比 = R/(L+R)",
    }
