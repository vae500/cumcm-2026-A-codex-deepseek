"""求解阶段的公共输出工具：目录定位、JSON 写出、论文表格构造。"""

import json
from pathlib import Path

import numpy as np

CODE_DIR = Path(__file__).resolve().parents[1]      # 2-解题/代码
SOLVE_DIR = Path(__file__).resolve().parent          # 2-解题/代码/求解
BASE = Path(__file__).resolve().parents[2]           # 2-解题
RESULT_DIR = BASE / "结果"
VERIFY_DIR = BASE / "验证"
MODEL_DIR = BASE / "模型"

PAPER_RADII_CM = [0.0, 0.5, 1.0, 1.5, 2.0]
FULL_RADII_CM = [round(0.1 * i, 1) for i in range(21)]   # 0.0 .. 2.0


def write_json(path: Path, obj) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(obj, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    return path


def write_text(path: Path, text: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


def paper_table(times, values, radii_cm=PAPER_RADII_CM, units=""):
    """构造论文表 1/2/3/4 形式：行为时间，列为到中心距离。"""
    return {
        "单位": units,
        "列_到药材中心的距离_cm": radii_cm,
        "行": [
            {
                "时间": float(t),
                "值": [float(v) for v in row],
                "值_四位小数": [round(float(v), 4) for v in row],
            }
            for t, row in zip(times, values)
        ],
    }


def fmt_row(values, nd=4):
    return "  ".join(f"{v:.{nd}f}" for v in values)


def summarise_solver(sol, extra=None):
    """记录实际使用的数值设置与求解代价。"""
    info = {
        "method": sol.__class__.__name__ if hasattr(sol, "__class__") else "?",
        "status": int(sol.status),
        "message": str(sol.message),
        "nfev": int(sol.nfev),
        "njev": int(getattr(sol, "njev", -1)),
        "nlu": int(getattr(sol, "nlu", -1)),
        "成功": bool(sol.success),
    }
    if extra:
        info.update(extra)
    return info


def quad_row(t, values, radii_cm):
    return {
        "时间": float(t),
        "到中心距离_cm": [float(r) for r in radii_cm],
        "值": [float(v) for v in values],
    }


def npz_save(path: Path, **arrays):
    path.parent.mkdir(parents=True, exist_ok=True)
    np.savez_compressed(path, **arrays)
    return path
