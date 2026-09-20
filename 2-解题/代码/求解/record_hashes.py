"""登记交付物哈希，用于证明「未重写的文件确实未被改动」。

用法：
    python record_hashes.py before    # 阶段开始前
    python record_hashes.py after     # 阶段结束后（并与 before 比对）

产出 2-解题/验证/哈希登记.json（含 before / after / 比对三部分）。
"""

import hashlib
import json
import sys
from datetime import datetime
from pathlib import Path

BASE = Path(__file__).resolve().parents[2]      # 2-解题
OUT = BASE / "验证" / "哈希登记.json"

TARGETS = [
    # 问题 1（本阶段不得重写）
    "结果/问题1/result1_raw.npz",
    "结果/问题1/表1_温度.json",
    "结果/问题1/表2_水分浓度.json",
    "结果/问题1/摘要.json",
    # 问题 2（本阶段不得重写）
    "结果/问题2/result2_raw.npz",
    "结果/问题2/表3_温度.json",
    "结果/问题2/表4_水分浓度.json",
    "结果/问题2/摘要.json",
    # 问题 3（本阶段会按新边界重算）
    "结果/问题3/result3_raw.npz",
    "结果/问题3/表5_水分浓度.json",
    "结果/问题3/摘要.json",
    # 问题 4（本阶段会按新边界重算）
    "结果/问题4/result4_raw.npz",
    "结果/问题4/表6_水分浓度.json",
    "结果/问题4/摘要.json",
    # 验证文件
    "验证/数值验证.json",
    "验证/时间精度.json",
    "验证/网格收敛.json",
    "验证/交付自检.json",
    "验证/问题4验证.json",
]


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def snapshot() -> dict:
    out = {}
    for rel in TARGETS:
        p = BASE / rel
        out[rel] = sha256(p) if p.exists() else None
    return out


def main() -> int:
    label = sys.argv[1] if len(sys.argv) > 1 else "after"
    if label not in ("before", "after"):
        sys.exit("标签只能是 before 或 after")

    data = {}
    if OUT.exists():
        data = json.loads(OUT.read_text(encoding="utf-8"))
    data.setdefault("说明", "交付物 SHA256 登记；before 为本阶段改动前，after 为改动后")
    data[label] = {"时间": datetime.now().astimezone().isoformat(), "哈希": snapshot()}

    if "before" in data and "after" in data:
        cmp = []
        for rel in TARGETS:
            b = data["before"]["哈希"].get(rel)
            a = data["after"]["哈希"].get(rel)
            cmp.append({
                "文件": rel,
                "before": b,
                "after": a,
                "是否变化": (b != a),
                "状态": ("缺失" if a is None else
                         ("已重算(变化)" if b != a else "未改动(一致)")),
            })
        data["比对"] = {
            "未改动": [c["文件"] for c in cmp if not c["是否变化"] and c["after"]],
            "已变化": [c["文件"] for c in cmp if c["是否变化"]],
            "明细": cmp,
        }
        # 问题 1/2 必须完全未变
        q12 = [c for c in cmp if c["文件"].startswith(("结果/问题1/", "结果/问题2/"))]
        data["比对"]["问题1和2全部未改动"] = all(not c["是否变化"] for c in q12)
        data["比对"]["问题1和2未改动文件数"] = sum(1 for c in q12 if not c["是否变化"])
        data["比对"]["问题1和2文件数"] = len(q12)

    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    print(f"[{label}] 已登记 {len(TARGETS)} 个文件 -> {OUT}")
    if "比对" in data:
        c = data["比对"]
        print(f"  未改动 {len(c['未改动'])} 个，已变化 {len(c['已变化'])} 个")
        print(f"  问题1/2 全部未改动: {c['问题1和2全部未改动']} "
              f"({c['问题1和2未改动文件数']}/{c['问题1和2文件数']})")
        for f in c["已变化"]:
            print(f"    [变化] {f}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
