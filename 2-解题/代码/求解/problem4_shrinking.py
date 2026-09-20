"""问题 4：半径随时间收缩的圆柱烘干模型（问题 4 专用模块）。

一、坐标变换与对流项（关键，不能漏也不能重复）
    均匀径向收缩下，半径 R(t) 减小，材料点的径向速度为
        u(r,t) = r * Rdot(t) / R(t)
    令归一化坐标
        x = r / R(t)  ∈ [0, 1]
    对任意标量 f：
        df/dr|_t   = (1/R) * df/dx
        df/dt|_r   = df/dt|_x - (x*Rdot/R) * df/dx
    于是材料导数（随材料点求导）
        Df/Dt = df/dt|_r + u * df/dr                  （对流项在物理 r 坐标下）
              = [df/dt|_x - (x*Rdot/R) df/dx] + (x*Rdot/R) df/dx
              = df/dt|_x
    **两项严格相消**。这是因为均匀收缩是仿射映射，x = r/R(t) 本身就是材料坐标
    （材料点的 x 恒定）。所以：

        在 x 坐标下写方程时，不能再另外加对流项（会重复计入）；
        在物理 r 坐标下写方程时，不能丢掉 u·∂/∂r（会漏掉）。

二、C 的口径（干基质量比，不是体积浓度）
    C 是干基含水率（kg 水 / kg 干物质）。水分的守恒量是
        c_w = rho_d * C        （rho_d = 干物质的质量浓度）
    干物质质量守恒：rho_d(t) * pi*R(t)^2*L = M_d = const，故
        d(rho_d)/dt = -2*rho_d*Rdot/R,   div(u) = (1/r) d(r*u)/dr = 2*Rdot/R
    在欧拉形式 ∂(rho_d C)/∂t + div(rho_d C u) = div(rho_d D grad C) 中，
    C*∂rho_d/∂t 与 C*rho_d*div(u) **严格相消**，得到
        ∂C/∂t|_r + u ∂C/∂r = (1/r) ∂/∂r( r D ∂C/∂r )
    ——这正是材料导数形式，(rho_d 在空间上均匀而自动约掉)。
    **因此不能把 C 当体积浓度、因收缩而额外添加“压缩源项”。**

三、x 坐标下的模型（本模块实际求解的形式）
    把上面的式子用 x 改写，对流项相消后得到
        ∂T/∂t = (1/(rho*cp*x*R^2)) ∂/∂x( x*k*∂T/∂x )
        ∂C/∂t = (1/(x*R^2))          ∂/∂x( x*D*∂C/∂x )
    边界：
        x = 0 : ∂T/∂x = 0, ∂C/∂x = 0                       （对称）
        x = 1 : -k ∂T/∂x = R*h*(T - T_a)                   （Robin，注意多出的 R 因子）
                -D ∂C/∂x = R*h_m*(C - C_a)
    初值：T = 28 degC，C = 2.55 kg/kg，全场均匀。

四、本模块采用的假设（其余见 模型/问题4模型说明.md）
    * 半径以外的几何量按附件 2 实测 R(t) 分段线性插值，不做任何拟合改动；
    * 忽略轴向：长度 L = 25 cm 恒定，只发生径向收缩；
    * 端面忽略（与问题 1-3 相同的径向一维近似）；
    * 能量方程采用 (rho*cp) DT/Dt = div(k grad T)，忽略 T*D(rho*cp)/Dt 项；
      固定半径时该式与问题 1-3 的模型**完全一致**（见验证中的退化检验）；
    * 烘房条件 T_a(t)、C_a(t) 完全继承问题 2/3：附件 1 分段线性插值，
      t > 14400 s 后保持末个实测值（恒温恒湿假设）。

五、R(t) 超出附件 2 时域的说明
    附件 2 只给到 t = 259200 s（72 h）。超过后 np.interp 会保持末值（1.198 cm），
    这是**显式记录在案的假设**，不是实测数据；若烘干在 72 h 内结束则不会用到。
"""

import json
from pathlib import Path

import numpy as np
from scipy.integrate import solve_ivp
from scipy.sparse import lil_matrix

from cylinder_fv import (
    C0,
    H_HEAT,
    H_MASS,
    T0_C,
    Grid,
    bath_at,
    harmonic,
    load_bath,
    props,
    solve_piecewise,
)

BASE = Path(__file__).resolve().parents[2]
RADIUS_JSON = BASE / "资料" / "附件2_完整数据.json"
R0_M = 0.02           # 初始半径 2 cm
TWO_PI = 2.0 * np.pi


def load_radius(path=RADIUS_JSON):
    """读取附件 2 的 R(t)，单位换算为米。"""
    payload = json.loads(Path(path).read_text(encoding="utf-8"))
    rows = payload["数据"]
    t = np.array([r["时间"] for r in rows], dtype=float)
    R = np.array([r["半径"] for r in rows], dtype=float) * 1e-2   # cm -> m
    return t, R


class Radius:
    """R(t)：附件 2 实测点的分段线性插值；超出时域保持末值（显式假设）。"""

    def __init__(self, t=None, R=None, hold_last=True):
        if t is None:
            t, R = load_radius()
        self.t = np.asarray(t, dtype=float)
        self.R = np.asarray(R, dtype=float)
        self.hold_last = hold_last
        self.t_max = float(self.t[-1])
        self.R_last = float(self.R[-1])
        self.R0 = float(self.R[0])

    def __call__(self, t):
        return float(np.interp(t, self.t, self.R))

    def dRdt(self, t):
        """分段常数导数（用于文档中的 u 说明，不进入方程）。"""
        i = int(np.searchsorted(self.t, t, side="right") - 1)
        i = min(max(i, 0), len(self.t) - 2)
        return float((self.R[i + 1] - self.R[i]) / (self.t[i + 1] - self.t[i]))

    def used_extrapolation(self, t_end):
        return bool(t_end > self.t_max)

    def describe(self):
        return {
            "来源": str(RADIUS_JSON),
            "点数": int(self.t.size),
            "时间范围_s": [float(self.t[0]), float(self.t[-1])],
            "时间步长_s": float(np.unique(np.diff(self.t))[0]),
            "R_起始_cm": self.R0 * 100,
            "R_末端_cm": self.R_last * 100,
            "总收缩比例": float(1.0 - self.R_last / self.R0),
            "首次达到末端半径的时刻_s": float(self.t[np.argmax(self.R <= self.R_last + 1e-12)]),
            "单调不增": bool(np.all(np.diff(self.R) <= 1e-12)),
            "超出时域处理": "保持末值 1.198 cm（显式假设，非实测）",
        }


class ShrinkingModel:
    """x = r/R(t) 坐标下的径向一维模型。状态 y = [T_0..T_N, C_0..C_N]。"""

    def __init__(self, mode="appendix4", N=80, bath=None, radius=None,
                 h_heat=H_HEAT, h_mass=H_MASS):
        self.mode = mode
        self.N = N
        # x 域上的网格：直接复用 cylinder_fv 的 Grid（R=1），再除以 2*pi 换成
        # “∫x dx”与“x”这两种无量纲几何量
        self.gx = Grid.make(N, 1.0)
        self.n = N + 1
        self.W = self.gx.V / TWO_PI          # 控制体的 ∫x dx
        self.Ax = self.gx.Af / TWO_PI        # 面位置的 x
        self.dx = self.gx.dr                 # = 1/N
        self.tb, self.Tb, self.Cb = bath if bath is not None else load_bath()
        self.radius = radius if radius is not None else Radius()
        self.h_heat = h_heat
        self.h_mass = h_mass

    # ---- 烘房
    def bath(self, t):
        """与问题 1-3 共用同一个烘房函数（含 14400 s 后的恒定边界分支）。"""
        return bath_at(t, self.tb, self.Tb, self.Cb)

    def y0(self, T_init=T0_C, C_init=C0):
        return np.concatenate([np.full(self.n, float(T_init)),
                               np.full(self.n, float(C_init))])

    def unpack(self, y):
        return y[: self.n], y[self.n :]

    # ---- 右端项（x 坐标；对流项已相消，不再出现）
    def rhs(self, t, y):
        T, C = self.unpack(y)
        Ta, Ca = self.bath(t)
        R = self.radius(t)
        rho, cp, k, D = props(self.mode, C, T)

        kf = harmonic(k[:-1], k[1:])
        Df = harmonic(D[:-1], D[1:])
        FT = self.Ax[1:self.n] * kf * (T[:-1] - T[1:]) / self.dx
        FC = self.Ax[1:self.n] * Df * (C[:-1] - C[1:]) / self.dx

        netT = np.zeros(self.n)
        netC = np.zeros(self.n)
        netT[1:] += FT
        netT[:-1] -= FT
        netC[1:] += FC
        netC[:-1] -= FC

        # 表面 Robin：x=1 处 -k ∂T/∂x = R*h*(T-Ta)，故表面项带 R 因子
        netT[-1] -= R * self.h_heat * (T[-1] - Ta)
        netC[-1] -= R * self.h_mass * (C[-1] - Ca)

        capT = rho * cp * (R ** 2) * self.W
        capC = (R ** 2) * self.W
        return np.concatenate([netT / capT, netC / capC])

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

    def solve(self, t_end, t_eval=None, rtol=1e-8, atol_T=1e-8, atol_C=1e-10,
              max_step=np.inf, method="BDF", events=None, y0=None,
              dense_output=False, t0=0.0):
        n = self.n
        if y0 is None:
            y0 = self.y0()
        atol = np.concatenate([np.full(n, atol_T), np.full(n, atol_C)])
        return solve_ivp(
            self.rhs, (float(t0), float(t_end)), y0, method=method, t_eval=t_eval,
            rtol=rtol, atol=atol, max_step=max_step,
            jac_sparsity=self.jac_sparsity(), events=events,
            dense_output=dense_output,
        )

    # ---- 抽样：物理半径(cm) -> 归一化 x -> 节点
    def nodes_for_physical_radius_cm(self, radii_cm, R):
        """返回 (节点下标, 是否在域内)。域外的点不插值、标记为无效。"""
        x = np.asarray(radii_cm, dtype=float) * 1e-2 / R
        frac = x / self.dx
        idx = np.rint(frac).astype(int)
        exact = np.abs(frac - idx) < 1e-9
        inside = exact & (idx >= 0) & (idx <= self.N)
        return idx, inside

    def surface_values(self, y):
        T, C = self.unpack(y)
        return float(T[-1]), float(C[-1])


def fixed_radius_radius(R0=R0_M):
    """构造恒定半径的 Radius 对象，用于退化检验。"""
    return Radius(t=np.array([0.0, 1e9]), R=np.array([R0, R0]))


C_TARGET = 0.15
T_CAP = 60 * 86400.0


def find_end_time(model, rtol=1e-8, atol_T=1e-8, atol_C=1e-10,
                  max_step=60.0, t_cap=T_CAP, c_target=C_TARGET):
    """事件探测 + 整数秒扫描，定位「首个 max_r C 严格 < 阈值」的整数秒。

    返回 (t_star, t_end, maxC_at_t_star, probe)。t_end 只是候选值，
    调用方必须再用实际积分到 t_end 与 t_end-1 s 的真实端点值确认。
    """
    n = model.n

    def event_maxC(t, y):
        return float(np.max(y[n:])) - c_target

    event_maxC.terminal = True
    event_maxC.direction = -1
    # 在 14400 s 处拆段积分，精确处理烘房条件跳变
    probe = solve_piecewise(model, t_cap, rtol=rtol, atol_T=atol_T,
                            atol_C=atol_C, max_step=max_step,
                            events=event_maxC, dense_output=True)
    if not probe.success:
        raise RuntimeError(f"事件探测求解失败: {probe.message}")
    if len(probe.t_events[0]) == 0:
        return None, None, float(np.max(probe.y[n:, -1])), probe

    t_star = float(probe.t_events[0][0])
    maxC_star = float(np.max(probe.y_events[0][0][n:]))
    k0 = int(np.floor(t_star))
    for k in range(k0 - 2, k0 + 21):
        if k < 0:
            continue
        if float(np.max(probe.sol(float(k))[n:])) < c_target:
            return t_star, float(k), maxC_star, probe
    raise RuntimeError("在 t_star 附近 20 秒内未找到严格达标的整数秒")
