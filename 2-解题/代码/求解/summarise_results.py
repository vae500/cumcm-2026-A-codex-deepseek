"""从已验收数据生成四问当前摘要；不求解、不复制整表或历史验证。"""
import json
from pathlib import Path

BASE = Path(__file__).resolve().parents[2]

def read(relative):
    return json.loads((BASE / relative).read_text(encoding="utf-8"))

def build_summary():
    q = {i: read(f"结果/问题{i}/摘要.json") for i in range(1, 5)}
    boundary = read("验证/边界修订验证.json")
    v4 = read("验证/问题4验证.json")
    result = {
        "任务": "A题四问当前数值摘要",
        "边界": "t≤14400 s用附件1实测分段线性插值；其后Ta=50 °C、Ca=0.05 kg/kg；在14400 s拆段，状态连续。",
        "判据": "全域未舍入C<0.15 kg/kg，交付使用首个达标整数秒；事件根单独报告。",
    }
    for i in (1, 2):
        result[f"问题{i}"] = {
            "径向区间数N": q[i]["径向区间数N"],
            "末态": q[i]["末态"],
            "来源": f"结果/问题{i}/摘要.json",
        }
    for i in (3, 4):
        keys = ["径向区间数N", "烘干结束时间_s", "烘干结束时间_h",
                "临界时刻_t_star_s", "严格达标自检通过"]
        keys += (["maxC_at_end", "maxC_at_end_minus_1s"] if i == 3 else
                 ["末端半径_cm", "maxC_at_end_真实端点", "maxC_at_end_minus_1s_真实端点",
                  "是否用到附件2时域之外"])
        result[f"问题{i}"] = {k: q[i][k] for k in keys}
        result[f"问题{i}"]["来源"] = f"结果/问题{i}/摘要.json"
        b = boundary[f"{i+1}_问题{i}_新边界"]
        result[f"问题{i}"]["表格精度"] = {
            "有效数值总数": b[f"表{i+2}有效数值总数"],
            "空间1280vs2560不同数": b["空间对照_1280vs2560"]["不同合计"],
            "时间容差最大不同数": max(b["时间对照_1e-9vs1e-8"]["不同合计"],
                                      b["时间对照_1e-10vs1e-8"]["不同合计"]),
            "正式终点网格差_s": abs(b["N2560"]["t_end_s"] - b["N1280"]["t_end_s"]),
        }
    result["问题4验证"] = {
        "R恒定退化": v4["1_R恒定退化"]["通过"],
        "收缩无通量守恒": v4["2_收缩无通量守恒"]["通过"],
        "表6与raw一致": v4["4_表6与raw一致"]["通过"],
        "详细空间及raw比较": "验证/问题4验证.json#7_第四位小数稳定性",
    }
    result["限制"] = [
        "四位小数为输出格式，非精度保证；Q3/Q4连续模型终点不能宣称精确到1秒。",
        "忽略端面，未做二维/三维对照，缺少药材内部实测验证。",
        "烘房水分浓度用作经验平衡含水率，缺少吸附等温关系。",
        "Q4规定实测几何并使用有效物性，不声称严格混合物与能量闭合；完整raw第四位小数仍有空间差异。",
    ]
    result["证据"] = ["验证/边界修订验证.json", "验证/分段接口回归.json",
                      "验证/交付自检.json", "验证/问题4验证.json"]
    result["说明"] = "表1至表6及raw在各问题目录；交付进度见进度/当前进度.md，验收与维护哈希见自动化/state.json。"
    return result

def main():
    output = BASE / "结果/结果摘要.json"
    output.write_text(json.dumps(build_summary(), ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print("已生成当前四问摘要")
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
