#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""保险合同精算引擎：IRR / 现金价值回本 / 万能账户 / 身故场景 / 银行与通胀对比。

全部算法为确定性、不依赖 scipy。所有口径定义见 references/calculation-and-report.md。

用法：
  uv run --project <myenv> python actuarial.py --demo
  （实际使用时由 agent 按合同条款填参数，或改写入参；脚本打印可直接贴入报告的表格数据）

设计：各函数独立、带文档字符串与参数说明，便于 agent 读取后按具体合同调整。
"""
import sys


# ---------- 通用 ----------
def npv(rate, flows):
    """flows: [(t, amount), ...]"""
    return sum(amount / ((1 + rate) ** t) for t, amount in flows)


def irr(flows, lo=-0.9, hi=1.0, n=300):
    """二分法求内部收益率，返回小数（如 0.006 表示 0.6%）。"""
    flo, fhi = npv(lo, flows), npv(hi, flows)
    if flo * fhi > 0:
        return None
    for _ in range(n):
        mid = (lo + hi) / 2
        fmid = npv(mid, flows)
        if flo * fmid <= 0:
            hi = mid
        else:
            lo = mid
            flo = fmid
    return (lo + hi) / 2


# ---------- 1. 名义 IRR ----------
def nominal_irr(annual_premium, years, annuity, annuity_count, special, maturity,
                annuity_start_t=1, maturity_t=20):
    """名义 IRR：保费为负、生存金按面值为正。

    返回 dict 的 irr 可能为 None（当现金流全正/全负、IRR 无解时）。
    调用方必须先判 None 再做数值运算，禁止直接 r['irr']*100。

    annual_premium: 每期保费
    years: 缴费年数
    annuity: 每笔年金金额
    annuity_count: 年金领取次数
    special: 特别生存金（在开始领取日）
    maturity: 满期金
    annuity_start_t: 年金开始领取的 t（默认第2年，即生效满1年）
    maturity_t: 满期金所在 t
    """
    flows = {}
    for k in range(years):
        flows[k] = flows.get(k, 0) - annual_premium
    flows[annuity_start_t] = flows.get(annuity_start_t, 0) + special
    for i in range(annuity_count):
        t = annuity_start_t + i
        flows[t] = flows.get(t, 0) + annuity
    flows[maturity_t] = flows.get(maturity_t, 0) + maturity
    fl = [(t, flows.get(t, 0)) for t in range(0, max(flows) + 1)]
    # 现金流全零时 IRR 无意义（npv 恒为 0，二分法会误返回下界），直接置 None
    r = None if all(v == 0 for _, v in fl) else irr(fl)
    total_in = annual_premium * years
    total_back = special + annuity * annuity_count + maturity
    return {
        "irr": r,
        "flows": fl,
        "total_in": total_in,
        "total_back": total_back,
        "net": total_back - total_in,
    }


# ---------- 2. 现金价值回本 ----------
def cash_value_table(cv, annual_premium, years):
    """cv: {保单年度末: 现金价值}。返回逐行差额与最大亏损点、回本年度。"""
    rows = []
    max_loss_year, max_loss = None, 0
    breakeven = None
    for t, v in sorted(cv.items()):
        paid = min(t, years) * annual_premium
        gap = v - paid
        rows.append((t, paid, v, gap))
        if gap < max_loss:
            max_loss, max_loss_year = gap, t
        if breakeven is None and gap >= 0:
            breakeven = t
    return {"rows": rows, "max_loss": max_loss, "max_loss_year": max_loss_year,
            "breakeven_year": breakeven}


# ---------- 3. 万能账户终值 ----------
def universal_fv(one_time=50.0, fee_rate=0.02, credit=0.01,
                 inflows=None, risk_table=None, base_ratio=1.2, end_year=20,
                 start_age=None):
    """万能账户终值。

    one_time: 一次性趸交保费
    fee_rate: 初始费用比例
    credit: 结算利率（小数）
    inflows: {年: 金额} 每年转入的生存金/满期金
    risk_table: {年龄: 年风险保障费率(每千元风险保额)}，缺失取最大已知
    base_ratio: 保险金额相对基本保额的比例（按所审合同年龄段条款填入，常见1.2）
    end_year: 模拟到第几年
    start_age: 被保险人投保时年龄（必填，由 agent 按实际合同填入）
    """
    if start_age is None:
        raise ValueError("start_age 必填：请按所审合同被保险人的实际年龄传入")
    inflows = inflows or {}
    risk_table = risk_table or {}
    bal = one_time * (1 - fee_rate)
    base = one_time
    for y in range(0, end_year):
        inflow = inflows.get(y, 0)
        if inflow:
            bal += inflow * (1 - fee_rate)
            base += inflow
        age = start_age + y
        rate = risk_table.get(age, max(risk_table.values()) if risk_table else 0)
        risk_amt = max(base * base_ratio - bal, 0)
        bal -= risk_amt / 1000 * rate
        # 账户价值不得为负：风险费最多扣到 0（现实中的账户不会倒欠）
        bal = max(bal, 0)
        bal *= (1 + credit)
    return bal, base


# ---------- 4. 身故场景 ----------
def death_scenario(age, birth_year, annual_premium, years, cv,
                   universal_bal, universal_base, risk_ratio=1.2,
                   maturity_year_offset=20, maturity=None, base_year=None):
    """单档年龄身故测算。返回 dict。

    cv: 现金价值表 {保单年度末: 现金价值}
    universal_bal/base: 该时点万能账户价值与基本保额
    maturity: 满期保险金（必填，按所审合同填入）
    base_year: 保单生效年份（必填，t=0 对应年份）
    maturity_year_offset: 满期对应的保单年度 t
    """
    if maturity is None or base_year is None:
        raise ValueError("maturity 与 base_year 必填：请按所审合同填入")
    dy = birth_year + age
    paid = min(years, max(0, dy - base_year)) * annual_premium
    if dy <= base_year + maturity_year_offset:
        py = dy - base_year
        # 现金价值表通常从保单年度1起；py=0（投保当年）钳制到表内最小年度。
        # py 不在表中时向下取最近年度（保守，不高估）；禁止用表末值作默认值。
        if cv:
            py_clamped = min(max(py, min(cv)), max(cv))
            if py_clamped in cv:
                cvv = cv[py_clamped]
            else:
                lower = [k for k in cv if k <= py_clamped]
                cvv = cv[max(lower)] if lower else 0
        else:
            cvv = 0
        main = max(paid, cvv)
    else:
        main = 0
    uni = max(universal_bal, universal_base * risk_ratio)
    return {"age": age, "year": dy, "paid": paid, "main": main,
            "universal": uni, "total": main + uni}


# ---------- 5. 银行对比 ----------
def bank_fv(annual, years, rate, total_years, start_with_index=True):
    """公平口径：每年存 annual，连存 years 年，各笔按实际存期滚到 total_years 年末。"""
    total = 0
    for k in range(years):
        periods = total_years - k if start_with_index else total_years - k - 1
        total += annual * ((1 + rate) ** periods)
    return total


# ---------- 6. 通胀 ----------
def inflation(cpi, years, principal, final_amount):
    """通胀换算。cpi 须 > -1（物价不会跌破零），否则除零/负数幂会失真。"""
    if cpi <= -1:
        raise ValueError("cpi 必须大于 -1（物价不可能跌破零），请传入合法通胀率")
    factor = (1 + cpi) ** years
    return {
        "cumulative_pct": (factor - 1) * 100,
        "needed_to_keep_purchase": principal * factor,
        "real_purchase_power": final_amount / factor,
    }


# ---------- demo ----------
def _demo():
    """用示意数字自检脚本可用性；实际审计时由 agent 按所审合同填入真实参数。"""
    p, years, annuity, annuity_n, special, maturity = 10000, 10, 500, 19, 600, 100000
    print(f"=== 名义IRR示例（年交{p}×{years}年，年金{annuity}×{annuity_n}，满期{maturity}）===")
    r = nominal_irr(p, years, annuity, annuity_n, special, maturity)
    irr_txt = f"{r['irr']*100:.3f}%" if r["irr"] is not None else "无解（现金流不构成IRR）"
    print(f"名义IRR={irr_txt} 名义回流={r['total_back']:,} 净收益={r['net']:,}")

    print(f"\n=== 银行对比（每年{p}×{years}年，滚到第20年末）===")
    for rate in (0.0125, 0.013, 0.0155):
        print(f"rate={rate:.2%}: {bank_fv(p, years, rate, 20):,.0f}")

    print("\n=== 通胀（CPI 0.9%，20年，示意本金与终值）===")
    inf = inflation(0.009, 20, 100000, 105000)
    for k, v in inf.items():
        print(f"  {k}: {v:,.2f}")


if __name__ == "__main__":
    if "--demo" in sys.argv:
        _demo()
    else:
        print(__doc__)
