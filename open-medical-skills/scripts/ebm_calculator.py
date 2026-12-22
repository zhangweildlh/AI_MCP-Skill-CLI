#!/usr/bin/env python3
"""循证医学（EBM）统计计算器 —— open-medical-skills 父侧增强脚本。

纯标准库、离线、无密钥。提供三种计算模式：
  diagnostic  : 诊断四格表 → 敏感度/特异度/PPV/NPV/LR+/LR-/准确率
  nnt         : 对照/实验事件率 → ARR/RRR/NNT/NNH
  probability : 验前概率 + 似然比 → 验后概率（Bayes）

来源与许可：移植自 AIPOCH/ebm-calculator（MIT，见 THIRD_PARTY_NOTICES.md）。
本地化增强：全中文输出、输入取值范围校验、修正原脚本 LR− 在特异度=0 时的
边界处理（返回 "Infinity" 而非误判）、新增 NNH 与结果解释字段。
本脚本仅做数学计算，不构成诊断或治疗建议。
"""
from __future__ import annotations

import argparse
import json
import sys
from typing import Dict, Optional


class EBMCalculator:
    """循证医学诊断统计计算。"""

    def calculate(self, tp: int, fn: int, tn: int, fp: int,
                  prevalence: Optional[float] = None) -> Dict:
        """由混淆矩阵计算全部诊断指标。"""
        total = tp + fn + tn + fp
        if total == 0:
            raise ValueError("四格表各项之和为 0，无法计算。")
        disease_total = tp + fn
        healthy_total = tn + fp

        sensitivity = tp / disease_total if disease_total else 0.0
        specificity = tn / healthy_total if healthy_total else 0.0

        # PPV/NPV：给定患病率时用 Bayes 做人群校正，否则用样本比例
        if prevalence is not None:
            self._check_rate(prevalence, "prevalence")
            if not 0 < prevalence < 1:
                raise ValueError("患病率必须在 (0,1) 之间；0 或 1 时人群校正失去意义。")
            p_d, p_h = prevalence, 1 - prevalence
            ppv = (sensitivity * p_d) / (sensitivity * p_d + (1 - specificity) * p_h) \
                if (sensitivity * p_d + (1 - specificity) * p_h) else 0.0
            npv = (specificity * p_h) / (specificity * p_h + (1 - sensitivity) * p_d) \
                if (specificity * p_h + (1 - sensitivity) * p_d) else 0.0
        else:
            ppv = tp / (tp + fp) if (tp + fp) else 0.0
            npv = tn / (tn + fn) if (tn + fn) else 0.0

        # 似然比：修正边界（spec=1 → LR+ 无穷；spec=0 → LR− 无穷）
        lr_positive = sensitivity / (1 - specificity) if specificity < 1 else float("inf")
        lr_negative = (1 - sensitivity) / specificity if specificity > 0 else float("inf")

        accuracy = (tp + tn) / total

        return {
            "敏感度": round(sensitivity, 4),
            "特异度": round(specificity, 4),
            "PPV": round(ppv, 4),
            "NPV": round(npv, 4),
            "LR+": round(lr_positive, 4) if lr_positive != float("inf") else "无穷大（分母为0）",
            "LR-": round(lr_negative, 4) if lr_negative != float("inf") else "无穷大（分母为0）",
            "准确率": round(accuracy, 4),
            "患病率校正": prevalence if prevalence is not None else "未校正（用样本比例）",
            "解释": self._interpret(sensitivity, specificity),
            "样本量": total,
            "提示": "PPV/NPV 依赖患病率；敏感/特异与 LR 为检验属性。请标注输入来源，未核实则标 [输入未核实]。",
        }

    def calculate_nnt(self, control_event_rate: float, experimental_event_rate: float) -> Dict:
        """计算 ARR/RRR/NNT（及 NNH）。"""
        self._check_rate(control_event_rate, "control-rate")
        self._check_rate(experimental_event_rate, "experimental-rate")
        arr = control_event_rate - experimental_event_rate
        if arr > 0:
            nnt, nnh = round(1 / arr, 1), "不适用（本例为获益）"
            explanation = f"需治疗约 {nnt} 人可避免 1 例事件"
        elif arr < 0:
            nnt, nnh = "不适用（本例为伤害）", round(1 / abs(arr), 1)
            explanation = f"实验组风险更高，NNH={nnh}（每 {nnh} 人多 1 例事件），需警惕危害"
        else:
            nnt, nnh = "无穷大（无差异）", "无穷大（无差异）"
            explanation = "两组事件率无差异，未见净获益或净伤害"
        return {
            "对照组事件率": control_event_rate,
            "实验组事件率": experimental_event_rate,
            "ARR": round(arr, 4),
            "RRR": round(arr / control_event_rate, 4) if control_event_rate > 0 else 0,
            "NNT": nnt,
            "NNH": nnh,
            "解释": explanation,
            "提示": "NNT<10 通常值得考虑；NNH<NNT 需谨慎。具体数值须标 [待核实] 并由医师核对指南。",
        }

    def pretest_to_posttest(self, pretest_prob: float, lr: float) -> Dict:
        """验前概率经似然比换算为验后概率。"""
        self._check_rate(pretest_prob, "pretest")
        # 边界防护：pretest=1.0 会使 (1-pretest)=0 触发除零；0.0 虽可算但概率为 0 无临床意义。
        if not 0 < pretest_prob < 1:
            raise ValueError("验前概率必须在 (0,1) 之间；0 或 1 会使 odds 换算失去意义或除零。")
        if lr <= 0:
            raise ValueError("似然比 LR 必须为正数。")
        pretest_odds = pretest_prob / (1 - pretest_prob)
        posttest_odds = pretest_odds * lr
        posttest_prob = posttest_odds / (1 + posttest_odds)
        return {
            "验前概率": round(pretest_prob, 4),
            "似然比": round(lr, 4),
            "验后概率": round(posttest_prob, 4),
            "概率变化": round(posttest_prob - pretest_prob, 4),
            "LR+判定": "LR>10 显著上抬概率" if lr > 10 else ("LR≈1 几乎无用" if 0.9 <= lr <= 1.1 else "中等强度"),
            "提示": "检查是否进入清单取决于验后概率是否跨过决策阈值；两条分支都不跨阈值则不应开具。",
        }

    @staticmethod
    def _check_rate(value: float, name: str) -> None:
        if not 0 <= value <= 1:
            raise ValueError(f"{name} 必须在 0–1 之间，收到 {value}。")

    @staticmethod
    def _interpret(sens: float, spec: float) -> str:
        if sens >= 0.95 and spec >= 0.95:
            return "优秀诊断试验"
        if sens >= 0.90 and spec >= 0.90:
            return "良好诊断试验"
        if sens < 0.70 or spec < 0.70:
            return "较差诊断试验，考虑替代"
        return "中等诊断试验"


def main() -> int:
    parser = argparse.ArgumentParser(
        description="循证医学（EBM）统计计算器 —— 诊断试验/NNT/验前验后",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""示例：
  python ebm_calculator.py --mode diagnostic --tp 90 --fn 10 --tn 80 --fp 20 --prevalence 0.1
  python ebm_calculator.py --mode nnt --control-rate 0.25 --experimental-rate 0.15
  python ebm_calculator.py --mode probability --pretest 0.3 --lr 4.5
""",
    )
    parser.add_argument("--mode", "-m", choices=["diagnostic", "nnt", "probability"],
                        default="diagnostic", help="计算模式（默认 diagnostic）")
    parser.add_argument("--tp", "--true-pos", type=int, help="真阳性")
    parser.add_argument("--fn", "--false-neg", type=int, help="假阴性")
    parser.add_argument("--tn", "--true-neg", type=int, help="真阴性")
    parser.add_argument("--fp", "--false-pos", type=int, help="假阳性")
    parser.add_argument("--prevalence", "-p", type=float, help="患病率 0–1")
    parser.add_argument("--control-rate", type=float, help="对照组事件率 0–1")
    parser.add_argument("--experimental-rate", type=float, help="实验组事件率 0–1")
    parser.add_argument("--pretest", type=float, help="验前概率 0–1")
    parser.add_argument("--lr", type=float, help="似然比（>0）")
    parser.add_argument("--output", "-o", help="结果 JSON 输出路径（可选）")
    args = parser.parse_args()

    calc = EBMCalculator()
    try:
        if args.mode == "diagnostic":
            if None in (args.tp, args.fn, args.tn, args.fp):
                raise ValueError("diagnostic 模式需要 --tp --fn --tn --fp")
            result = calc.calculate(args.tp, args.fn, args.tn, args.fp, args.prevalence)
        elif args.mode == "nnt":
            if None in (args.control_rate, args.experimental_rate):
                raise ValueError("nnt 模式需要 --control-rate --experimental-rate")
            result = calc.calculate_nnt(args.control_rate, args.experimental_rate)
        else:
            if None in (args.pretest, args.lr):
                raise ValueError("probability 模式需要 --pretest --lr")
            result = calc.pretest_to_posttest(args.pretest, args.lr)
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
