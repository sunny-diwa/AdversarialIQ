"""
FinRobot Discounted Cash Flow (DCF) & Institutional Valuation Engine.
Adapted from AI4Finance FinRobot (finrobot_equity/core/src/modules/valuation_engine.py).

Calculates:
- 2-Stage Discounted Free Cash Flow (DCF) Intrinsic Fair Value
- EV/EBITDA Multiple Target Valuation
- Margin of Safety (%) relative to market price
- Valuation Posture: DEEP_VALUE / UNDERVALUED / FAIRLY_VALUED / OVERVALUED / SEVERELY_OVERVALUED
"""

import logging
import math
from typing import Any, Dict, Optional

logger = logging.getLogger("FinRobotDCF")


def calculate_dcf_intrinsic_value(
    current_price: float,
    free_cash_flow: float,
    shares_outstanding: float,
    growth_rate_1_5: float = 0.12,
    growth_rate_6_10: float = 0.06,
    terminal_growth: float = 0.025,
    wacc: float = 0.09,
    projection_years: int = 10,
    net_debt_pct: float = 0.05
) -> Dict[str, Any]:
    """Calculates 2-stage DCF intrinsic valuation with sensitivity analysis.

    Adapted directly from FinRobot ValuationEngine.calculate_dcf_valuation().

    Args:
        current_price: Current market price ($)
        free_cash_flow: Annual Free Cash Flow ($)
        shares_outstanding: Number of diluted shares outstanding
        growth_rate_1_5: Expected FCF growth rate for years 1-5 (e.g. 0.12 = 12%)
        growth_rate_6_10: Normalized FCF growth rate for years 6-10 (e.g. 0.06 = 6%)
        terminal_growth: Perpetual terminal growth rate (default 2.5%)
        wacc: Weighted Average Cost of Capital discount rate (default 9%)
        projection_years: Total forecast horizon (default 10)
        net_debt_pct: Estimated net debt as fraction of enterprise value

    Returns:
        Dict with target_price, margin_of_safety_pct, low_estimate, high_estimate,
        valuation_posture, and assumptions.
    """
    if current_price <= 0:
        return {
            "fair_value": 0.0,
            "margin_of_safety_pct": 0.0,
            "valuation_posture": "UNKNOWN",
            "low_estimate": 0.0,
            "high_estimate": 0.0,
            "method": "DCF",
            "valid": False
        }

    # Ensure FCF and shares are valid; if shares missing, normalize via price/market cap proxy
    if shares_outstanding <= 0:
        shares_outstanding = 1.0

    # Ensure wacc > terminal_growth to prevent negative/infinite terminal value
    if wacc <= terminal_growth:
        wacc = terminal_growth + 0.03

    # Project cash flows and calculate present value of forecast period
    pv_fcf = 0.0
    current_fcf = free_cash_flow

    for year in range(1, projection_years + 1):
        growth = growth_rate_1_5 if year <= 5 else growth_rate_6_10
        current_fcf *= (1.0 + growth)
        pv_fcf += current_fcf / ((1.0 + wacc) ** year)

    # Terminal value via Gordon Growth Model
    terminal_value = (current_fcf * (1.0 + terminal_growth)) / (wacc - terminal_growth)
    pv_terminal = terminal_value / ((1.0 + wacc) ** projection_years)

    # Enterprise & Equity Value
    enterprise_value = pv_fcf + pv_terminal
    net_debt = enterprise_value * net_debt_pct
    equity_value = enterprise_value - net_debt

    target_price = equity_value / shares_outstanding

    # Sensitivity bounds (WACC ± 1%)
    wacc_low = wacc - 0.01
    wacc_high = wacc + 0.01

    tv_low = (current_fcf * (1.0 + terminal_growth)) / (wacc_high - terminal_growth) if wacc_high > terminal_growth else terminal_value
    pv_tv_low = tv_low / ((1.0 + wacc_high) ** projection_years)
    low_price = max(0.0, ((pv_fcf + pv_tv_low) * (1.0 - net_debt_pct)) / shares_outstanding)

    tv_high = (current_fcf * (1.0 + terminal_growth)) / (wacc_low - terminal_growth) if wacc_low > terminal_growth else terminal_value
    pv_tv_high = tv_high / ((1.0 + wacc_low) ** projection_years)
    high_price = max(0.0, ((pv_fcf + pv_tv_high) * (1.0 - net_debt_pct)) / shares_outstanding)

    target_price = max(0.0, target_price)

    # Margin of Safety relative to current price
    mos_pct = ((target_price - current_price) / current_price) * 100.0

    if mos_pct >= 25.0:
        posture = "DEEP_VALUE"
    elif mos_pct >= 10.0:
        posture = "UNDERVALUED"
    elif mos_pct >= -10.0:
        posture = "FAIRLY_VALUED"
    elif mos_pct >= -25.0:
        posture = "OVERVALUED"
    else:
        posture = "SEVERELY_OVERVALUED"

    return {
        "fair_value": round(target_price, 2),
        "current_price": round(current_price, 2),
        "margin_of_safety_pct": round(mos_pct, 1),
        "valuation_posture": posture,
        "low_estimate": round(low_price, 2),
        "high_estimate": round(high_price, 2),
        "wacc": round(wacc, 4),
        "terminal_growth": round(terminal_growth, 4),
        "method": "FinRobot_2Stage_DCF",
        "valid": True
    }


def estimate_dcf_from_fundamentals(
    fundamentals: Dict[str, Any],
    current_price: float
) -> Dict[str, Any]:
    """Derives FCF and shares from raw fundamental dict and calculates DCF.

    Args:
        fundamentals: Dict containing fundamental fields (e.g. market_cap, fcf, ebitda, pe_ratio)
        current_price: Current market price

    Returns:
        DCF result dict.
    """
    if not fundamentals or current_price <= 0:
        return {
            "fair_value": round(current_price, 2),
            "current_price": round(current_price, 2),
            "margin_of_safety_pct": 0.0,
            "valuation_posture": "FAIRLY_VALUED",
            "low_estimate": round(current_price * 0.85, 2),
            "high_estimate": round(current_price * 1.15, 2),
            "method": "Market_Price_Anchor",
            "valid": False
        }

    market_cap = float(fundamentals.get("market_cap") or fundamentals.get("marketCap") or 0.0)
    shares = float(fundamentals.get("shares_outstanding") or fundamentals.get("sharesOutstanding") or 0.0)
    if shares <= 0 and market_cap > 0 and current_price > 0:
        shares = market_cap / current_price

    fcf = float(fundamentals.get("free_cash_flow") or fundamentals.get("freeCashflow") or 0.0)
    if fcf <= 0:
        ebitda = float(fundamentals.get("ebitda") or 0.0)
        if ebitda > 0:
            # FinRobot assumption: FCF ≈ 60% of EBITDA
            fcf = ebitda * 0.60
        else:
            net_income = float(fundamentals.get("net_income") or fundamentals.get("netIncome") or 0.0)
            if net_income > 0:
                fcf = net_income * 0.80
            elif market_cap > 0:
                # Conservative fallback: 3% FCF yield
                fcf = market_cap * 0.03

    # Growth rate adjustment based on operating margins or PE
    growth_1_5 = 0.12
    rev_growth = float(fundamentals.get("revenue_growth") or 0.0)
    if rev_growth > 0:
        growth_1_5 = min(0.35, max(0.05, rev_growth))

    wacc = 0.09
    beta = float(fundamentals.get("beta") or 1.0)
    if beta > 1.3:
        wacc = 0.11
    elif beta < 0.8:
        wacc = 0.08

    return calculate_dcf_intrinsic_value(
        current_price=current_price,
        free_cash_flow=fcf,
        shares_outstanding=shares if shares > 0 else 1.0,
        growth_rate_1_5=growth_1_5,
        growth_rate_6_10=0.05,
        terminal_growth=0.025,
        wacc=wacc
    )


def format_dcf_for_dossier(dcf: Dict[str, Any]) -> str:
    """Formats DCF valuation output for injection into the debate dossier."""
    if not dcf or not dcf.get("valid"):
        return "[FINROBOT DCF VALUATION]: Insufficient cash flow history for DCF calculation."

    fv = dcf.get("fair_value", 0.0)
    curr = dcf.get("current_price", 0.0)
    mos = dcf.get("margin_of_safety_pct", 0.0)
    posture = dcf.get("valuation_posture", "FAIRLY_VALUED")
    low = dcf.get("low_estimate", 0.0)
    high = dcf.get("high_estimate", 0.0)
    wacc = dcf.get("wacc", 0.09)

    return (
        f"[FINROBOT DCF VALUATION]\n"
        f"  Intrinsic Fair Value: ${fv:.2f} (Current: ${curr:.2f} | Margin of Safety: {mos:+.1f}%)\n"
        f"  Valuation Posture: {posture} | Sensitivity Range: [${low:.2f} – ${high:.2f}] (WACC: {wacc*100:.1f}%)"
    )
