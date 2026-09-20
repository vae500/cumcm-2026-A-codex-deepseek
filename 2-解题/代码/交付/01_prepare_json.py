"""任务011 步骤1：把已验收的 raw 结果整理成 JSON 中间文件，供 Node 生成器写入 Excel。

只读 `2-解题/结果/问题1..4/` 下的 npz 与摘要；中间文件写入
`2-解题/结果/正式Excel/辅助/`。不修改任何源文件。

约定（见 2-解题/资料/需求清单.md 第 4 节）：
  * 固定径向列为 0~2 cm、步长 0.1 cm，共 21 列；模板省略号须展开。
  * result1/result2 正式数据为 1~1800 s、1~10800 s，raw 中 t=0 仅用于验证，不写入。
  * result3/result4 从 60 s 起每 60 s，含正式终点、已去重。
  * result4 另列「药材表面」= C_surface；固定半径列按 valid 掩码，域外留空（null）。
"""

import hashlib
import json
from pathlib import Path

import numpy as np

BASE = Path(__file__).resolve().parents[3]      # 项目根
RES = BASE / "2-解题" / "结果"
AUX = RES / "正式Excel" / "辅助"

HDR_TIME = "时间\\到药材中心的距离"
RADII = [round(0.1 * i, 1) for i in range(21)]
HEADER = [HDR_TIME] + RADII


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def write_json(name: str, payload: dict) -> Path:
    AUX.mkdir(parents=True, exist_ok=True)
    p = AUX / name
    p.write_text(json.dumps(payload, ensure_ascii=False, indent=1) + "\n",
                 encoding="utf-8")
    return p


def rows_from(t, mat, skip_t0):
    """把 (时间, 数值矩阵) 变成行列表；skip_t0 时跳过 t=0 行。"""
    out = []
    for i, tt in enumerate(t):
        if skip_t0 and float(tt) == 0.0:
            continue
        out.append([float(tt)] + [float(x) for x in mat[i]])
    return out


def main() -> int:
    manifest = {"说明": "任务011 Excel 交付的 JSON 中间文件清单与源文件哈希",
                "表头固定列_cm": RADII, "文件": {}}
    src_hashes = {}

    # ---------------- 问题 1 / 2：温度、水分浓度 ----------------
    for prob, n, tmax in (("问题1", 1, 1800), ("问题2", 2, 10800)):
        d = np.load(RES / prob / f"result{n}_raw.npz")
        t = d["t"]
        for sheet, key in (("温度", "T"), ("水分浓度", "C")):
            rows = rows_from(t, d[key], skip_t0=True)
            fn = f"result{n}_{sheet}.json"
            write_json(fn, {"说明": f"{prob} {sheet}", "表头": HEADER,
                            "数值列数": len(RADII), "行数": len(rows),
                            "行": rows})
            manifest["文件"][fn] = {"问题": prob, "工作表": sheet,
                                    "行数": len(rows), "列数": len(HEADER)}
        src = RES / prob / f"result{n}_raw.npz"
        src_hashes[str(src.relative_to(BASE)).replace("\\", "/")] = sha256(src)
        assert len(rows) == tmax, f"{prob} 行数 {len(rows)} != {tmax}"

    # ---------------- 问题 3 ----------------
    d = np.load(RES / "问题3" / "result3_raw.npz")
    rows = rows_from(d["t"], d["C"], skip_t0=False)
    write_json("result3_水分浓度.json", {
        "说明": "问题3 水分浓度", "表头": HEADER, "数值列数": len(RADII),
        "行数": len(rows), "行": rows,
        "正式终点_s": float(d["t_end_formal"]),
    })
    manifest["文件"]["result3_水分浓度.json"] = {
        "问题": "问题3", "工作表": "Sheet1", "行数": len(rows),
        "列数": len(HEADER), "正式终点_s": float(d["t_end_formal"])}
    src = RES / "问题3" / "result3_raw.npz"
    src_hashes[str(src.relative_to(BASE)).replace("\\", "/")] = sha256(src)

    # ---------------- 问题 4 ----------------
    d = np.load(RES / "问题4" / "result4_raw.npz")
    t, C, valid = d["t"], d["C"], d["valid"]
    C_surface = d["C_surface"]
    header4 = HEADER + ["药材表面"]
    rows4 = []
    n_blank = 0
    for i, tt in enumerate(t):
        row = [float(tt)]
        for j in range(len(RADII)):
            if bool(valid[i, j]):
                row.append(float(C[i, j]))
            else:
                row.append(None)          # 域外：留空，不写 NaN 文本、不写 0
                n_blank += 1
        row.append(float(C_surface[i]))
        rows4.append(row)
    write_json("result4_水分浓度.json", {
        "说明": "问题4 水分浓度（固定半径列按 valid 掩码，域外为 null；末列为药材表面）",
        "表头": header4, "数值列数": len(RADII), "行数": len(rows4),
        "行": rows4, "正式终点_s": float(d["t_end_formal"]),
        "域外空白单元格数": n_blank,
    })
    manifest["文件"]["result4_水分浓度.json"] = {
        "问题": "问题4", "工作表": "Sheet1", "行数": len(rows4),
        "列数": len(header4), "正式终点_s": float(d["t_end_formal"]),
        "域外空白单元格数": n_blank}
    src = RES / "问题4" / "result4_raw.npz"
    src_hashes[str(src.relative_to(BASE)).replace("\\", "/")] = sha256(src)

    manifest["源文件SHA256_读取前"] = src_hashes
    write_json("_manifest.json", manifest)

    print("中间文件已写入", AUX)
    for k, v in manifest["文件"].items():
        print(f"  {k}: {v['行数']} 行 × {v['列数']} 列")
    print("Q4 域外空白单元格数:", n_blank)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
