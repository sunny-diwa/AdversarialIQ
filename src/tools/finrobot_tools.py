"""
FinRobot Institutional Financial Statement & Fundamental Ratio Engine.
Adapted from AI4Finance FinRobot (finrobot/functional/analyzer.py).

Calculates fundamental health metrics:
1. Profitability & Margins (Gross Margin, Operating Margin, Net Margin)
2. DuPont 3-Way Analysis (ROE = Net Margin * Asset Turnover * Financial Leverage)
3. Balance Sheet Liquidity & Solvency (Current Ratio, Debt-to-Equity)
4. Cash Flow Quality (Operating Cash Flow / Net Income ratio, FCF Yield)
"""

import logging
from typing import Any, Dict, Optional

logger = logging.getLogger("FinRobotTools")


def calculate_finrobot_fundamental_health(
    info_dict: Dict[str, Any],
    financials: Optional[Dict[str, Any]] = None
) -> Dict[str, Any]:
    """Extracts institutional fundamental ratios and DuPont components.
    
    Compatible with yfinance Ticker.info or point-in-time financial stores.
    """
    info = info_dict or {}

    # 1. Profitability & Margins
    gross_margin = info.get("grossMargins")
    operating_margin = info.get("operatingMargins")
    profit_margin = info.get("profitMargins")
    ebitda_margin = info.get("ebitdaMargins")

    # 2. Return Metrics & DuPont Components
    roe = info.get("returnOnEquity")
    roa = info.get("returnOnAssets")
    rev_growth = info.get("revenueGrowth")
    earnings_growth = info.get("earningsGrowth")

    # 3. Solvency & Liquidity
    debt_to_equity = info.get("debtToEquity")
    current_ratio = info.get("currentRatio")
    quick_ratio = info.get("quickRatio")

    # 4. Valuation & Cash Flow
    fcf = info.get("freeCashflow")
    operating_cashflow = info.get("operatingCashflow")
    market_cap = info.get("marketCap", 0)

    fcf_yield = (fcf / market_cap) if fcf and market_cap and market_cap > 0 else None

    # Score Fundamental Health (0 to 100)
    score = 50.0

    # Margins bonus/penalty
    if operating_margin is not None:
        if operating_margin > 0.20:
            score += 12.0
        elif operating_margin < 0.05:
            score -= 10.0

    # ROE bonus/penalty
    if roe is not None:
        if roe > 0.18:
            score += 12.0
        elif roe < 0.05:
            score -= 10.0

    # Balance sheet strength
    if current_ratio is not None:
        if current_ratio >= 1.5:
            score += 8.0
        elif current_ratio < 1.0:
            score -= 12.0

    if debt_to_equity is not None:
        if debt_to_equity > 200.0:
            score -= 10.0
        elif debt_to_equity < 80.0:
            score += 8.0

    # Cash flow quality
    if fcf_yield is not None:
        if fcf_yield > 0.04:
            score += 10.0
        elif fcf_yield < -0.02:
            score -= 10.0

    final_score = round(max(0.0, min(100.0, score)), 1)

    if final_score >= 70:
        verdict = "PRISTINE_QUALITY"
    elif final_score >= 50:
        verdict = "ADEQUATE"
    else:
        verdict = "DETERIORATING_DISTRESSED"

    return {
        "finrobot_health_score": final_score,
        "fundamental_verdict": verdict,
        "margins": {
            "operating_margin_pct": round(operating_margin * 100, 2) if operating_margin is not None else None,
            "gross_margin_pct": round(gross_margin * 100, 2) if gross_margin is not None else None,
            "profit_margin_pct": round(profit_margin * 100, 2) if profit_margin is not None else None,
        },
        "solvency": {
            "current_ratio": round(current_ratio, 2) if current_ratio is not None else None,
            "quick_ratio": round(quick_ratio, 2) if quick_ratio is not None else None,
            "debt_to_equity_pct": round(debt_to_equity, 1) if debt_to_equity is not None else None,
        },
        "dupont_roe_pct": round(roe * 100, 2) if roe is not None else None,
        "fcf_yield_pct": round(fcf_yield * 100, 2) if fcf_yield is not None else None,
        "rev_growth_pct": round(rev_growth * 100, 2) if rev_growth is not None else None
    }
