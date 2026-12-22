#!/usr/bin/env python3
"""时间线趋势计算 —— open-medical-skills v1.3.0 父侧增强脚本。

纯标准库、离线、无密钥。两种模式：
  values  : 检验/指标时间序列 → 逐段变化率、相对基线偏离、趋势方向、拐点
  imaging : 影像结节/病灶时间序列 → 直径/体积变化率、新发/增大/稳定/缩小判定

仅做数学计算与结构化归纳，不构成诊断或治疗建议；趋势判读须医师结合临床确认。

用法示例：
  python timeline_calc.py --mode values --points "2026-02=12.5,2026-06=14.0,2026-10=18.2"
  python timeline_calc.py --mode values --points "2026-02=12.5,2026-06=14.0" --reference-max 13.0
  python timeline_calc.py --mode imaging --points "2026-05=8:低密度,2026-11=11:低密度"
"""
from __future__ import annotations

import argparse
import json
import sys
from typing import Dict, List, Tuple


def parse_points(raw: str) -> List[Tuple[str, str]]:
    """解析 '日期=值,日期=值' 为有序点列，保留输入顺序。"""
    points = []
    for seg in raw.split(","):
        seg = seg.strip()
        if not seg:
            continue
        if "=" not in seg:
            raise ValueError(f"点格式错误（应为 日期=值）：{seg}")
        label, value = seg.split("=", 1)
        label, value = label.strip(), value.strip()
        if not label or not value:
            raise ValueError(f"点格式错误（日期或值为空）：{seg}")
        points.append((label, value))
    if len(points) < 2:
        raise ValueError("至少需要 2 个时间点才能计算趋势。")
    return points


def calc_values(points: List[Tuple[str, str]], reference_max: float | None = None) -> Dict:
    """数值时间序列：变化率、基线偏离、趋势方向、拐点。"""
    values = []
    for label, value in points:
        try:
            values.append((label, float(value)))
        except ValueError:
            raise ValueError(f"数值点无法解析为数字：{label}={value}")

    baseline = values[0][1]
    segments = []
    for i in range(1, len(values)):
        prev_label, prev = values[i - 1]
        cur_label, cur = values[i]
        if prev == 0:
            rate = None  # 避免除零
        else:
            rate = round((cur - prev) / abs(prev) * 100, 2)
        segments.append({
            "区间": f"{prev_label} → {cur_label}",
            "变化率%": rate if rate is not None else "无法计算（前值为0）",
            "绝对变化": round(cur - prev, 4),
        })

    # 趋势方向与拐点（基于相邻差符号 + 峰值/谷值位置 + 末段方向）
    # 修复记录：旧版仅看首尾符号，把「3.38→2.80→5.73→2.22→2.04（峰值后回落）」
    # 误判为「波动（无单向趋势）」，丢失临床关键的"峰值后连续下降"信号。
    vals = [v for _, v in values]
    diffs = [vals[i] - vals[i - 1] for i in range(1, len(vals))]
    signs = [1 if d > 0 else (-1 if d < 0 else 0) for d in diffs]
    nonzero = [s for s in signs if s != 0]
    peak_idx = vals.index(max(vals))
    trough_idx = vals.index(min(vals))
    tail_negative = bool(nonzero) and nonzero[-1] < 0
    tail_positive = bool(nonzero) and nonzero[-1] > 0
    # 峰谷幅度门槛：避免把 10→10.5→10.2 这类无临床意义的微波动
    # 误判为"峰值后回落"（不得过度覆盖红线）。相对基线 ≥10% 才认定为显著峰谷。
    PEAK_SIGNIFICANCE = 10.0
    peak_span_pct = (abs(max(vals) - min(vals)) / abs(baseline) * 100) if baseline else 0.0
    significant_peak = peak_span_pct >= PEAK_SIGNIFICANCE
    if not nonzero:
        direction = "稳定"
    elif all(s > 0 for s in nonzero):
        direction = "持续上升"
    elif all(s < 0 for s in nonzero):
        direction = "持续下降"
    elif significant_peak and 0 < peak_idx < len(vals) - 1 and tail_negative and vals[-1] < max(vals):
        # 显著单峰且末段持续下行（如标志物峰值后回落）——独立于首尾符号判定
        direction = "先升后降（峰值后回落）"
    elif significant_peak and 0 < trough_idx < len(vals) - 1 and tail_positive and vals[-1] > min(vals):
        direction = "先降后升（谷值后回升）"
    elif nonzero[0] > 0 and nonzero[-1] < 0:
        direction = "先升后降（拐点）"
    elif nonzero[0] < 0 and nonzero[-1] > 0:
        direction = "先降后升（拐点）"
    else:
        direction = "波动（无单向趋势）"

    last = vals[-1]
    # 基线偏离判读修复：旧版用 direction != "波动" 作条件，导致
    # -39.64% 的显著偏离被误判为「无明显单向偏离」。改为按偏离幅度阈值判定。
    deviation_rate = round((last - baseline) / abs(baseline) * 100, 2) if baseline else None
    SIGNIFICANT_DEVIATION = 20.0  # 百分比阈值：≥20% 视为显著偏离（大白话：变化超过五分之一）
    if deviation_rate is None:
        deviation_reading = "基线为0，无法计算相对变化率；请按绝对值与趋势方向判读，不以百分比偏离定性"
    elif abs(deviation_rate) >= SIGNIFICANT_DEVIATION:
        deviation_reading = f"显著基线偏离（{deviation_rate:+}%，阈值 ±{SIGNIFICANT_DEVIATION}%）；须结合临床与趋势方向判读"
    elif abs(last - baseline) > 0:
        deviation_reading = f"轻度基线偏离（{deviation_rate:+}%，未达 ±{SIGNIFICANT_DEVIATION}% 阈值）；结合临床观察"
    else:
        deviation_reading = "与基线持平，无明显偏离"

    result = {
        "模式": "values",
        "时间点": [{"日期": l, "值": v} for l, v in values],
        "个人基线": baseline,
        "基线偏离": {
            "末值相对基线变化率%": deviation_rate if deviation_rate is not None else "无法计算（基线为0）",
            "判读": deviation_reading,
            "显著性阈值%": SIGNIFICANT_DEVIATION,
        },
        "逐段变化": segments,
        "趋势方向": direction,
        "峰值位置": {"索引": peak_idx, "日期": values[peak_idx][0], "值": max(vals)},
        "谷值位置": {"索引": trough_idx, "日期": values[trough_idx][0], "值": min(vals)},
        "峰谷幅度%": round(peak_span_pct, 2),
        "显著峰谷阈值%": PEAK_SIGNIFICANCE,
    }
    if reference_max is not None:
        result["参考上限比对"] = {
            "参考上限": reference_max,
            "各点是否超出": [{"日期": l, "超出": v > reference_max} for l, v in values],
            "提示": "超出参考区间不等于事件；结合个人基线与趋势判读。",
        }
    result["提示"] = "趋势为辅助信号；正常范围内的持续单向漂移同样有意义。须医师确认，不确诊不处方。"
    return result


def calc_imaging(points: List[Tuple[str, str]]) -> Dict:
    """影像时间序列：解析 '日期=直径mm:密度描述'，计算变化与判定。"""
    parsed = []
    for label, value in points:
        # value 形如 "8:低密度" 或 "8"（mm:描述）
        parts = value.split(":", 1)
        try:
            diameter = float(parts[0])
        except ValueError:
            raise ValueError(f"直径无法解析为数字：{label}={value}")
        density = parts[1].strip() if len(parts) > 1 else "未描述"
        parsed.append({"日期": label, "直径mm": diameter, "密度/信号": density})

    segments = []
    for i in range(1, len(parsed)):
        prev, cur = parsed[i - 1], parsed[i]
        d_prev, d_cur = prev["直径mm"], cur["直径mm"]
        diam_rate = round((d_cur - d_prev) / d_prev * 100, 2) if d_prev else "无法计算（前值为0）"
        vol_rate = round(((d_cur / d_prev) ** 3 - 1) * 100, 2) if d_prev else "无法计算（前值为0）"
        # 判定（直径变化阈值：±2mm 或 ±20% 作为粗略提示，非临床标准）
        if d_cur > d_prev:
            verdict = "增大"
        elif d_cur < d_prev:
            verdict = "缩小"
        else:
            verdict = "直径稳定"
        density_changed = prev["密度/信号"] != cur["密度/信号"]
        segments.append({
            "区间": f"{prev['日期']} → {cur['日期']}",
            "直径变化率%": diam_rate,
            "体积变化率%(球形近似)": vol_rate,
            "直径判定": verdict,
            "密度/信号变化": f"{prev['密度/信号']} → {cur['密度/信号']}" if density_changed else "无变化",
        })

    return {
        "模式": "imaging",
        "时间序列": parsed,
        "逐段变化": segments,
        "提示": (
            "体积按球形近似仅作参考；跨机构/跨设备/跨层厚的测量不可直接比较，"
            "误差可能掩盖真实变化。本归纳为文字比对，非放射诊断，须专科医师复核。"
        ),
    }


def main() -> int:
    parser = argparse.ArgumentParser(
        description="时间线趋势计算（检验数值 / 影像描述）",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""示例：
  python timeline_calc.py --mode values --points "2026-02=12.5,2026-06=14.0,2026-10=18.2"
  python timeline_calc.py --mode values --points "2026-02=12.5,2026-06=14.0" --reference-max 13.0
  python timeline_calc.py --mode imaging --points "2026-05=8:低密度,2026-11=11:低密度"
""",
    )
    parser.add_argument("--mode", "-m", choices=["values", "imaging"], required=True)
    parser.add_argument("--points", required=True, help="时间点序列：日期=值[,日期=值...]")
    parser.add_argument("--reference-max", type=float, help="values 模式的参考上限（可选）")
    parser.add_argument("--output", "-o", help="结果 JSON 输出路径（可选）")
    args = parser.parse_args()

    try:
        points = parse_points(args.points)
        result = calc_values(points, args.reference_max) if args.mode == "values" else calc_imaging(points)
    except ValueError as exc:
        print(f"错误：{exc}", file=sys.stderr)
        return 1

    output = json.dumps(result, ensure_ascii=False, indent=2)
    if args.output:
        with open(args.output, "w", encoding="utf-8") as f:
            f.write(output)
        print(f"结果已保存：{args.output}")
    else:
        print(output)
    return 0


if __name__ == "__main__":
    sys.exit(main())
