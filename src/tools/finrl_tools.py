"""
FinRL Institutional Momentum, Sector Rotation & Risk Tools.
Adapted from AI4Finance FinRL-Trading:
- Time-Series Momentum (TSMOM) with Volatility Scaling (Moskowitz et al., 2012)
- GICS Sector Grouping & Relative Sector Alpha (group_selection_by_gics.py)
- Institutional Risk & Performance Analytics (performance_analyzer.py)
"""

import math
import logging
from typing import Any, Dict, List, Optional
import numpy as np
import pandas as pd

logger = logging.getLogger("FinRLTools")

# GICS Classification Buckets from FinRL-Trading group_selection_by_gics.py
SECTOR_TO_BUCKET = {
    # Growth Tech (High growth, high valuation beta)
    "information technology": "growth_tech",
    "technology": "growth_tech",
    "communication services": "growth_tech",
    "semiconductors": "growth_tech",

    # Cyclical (Economic-cycle dependent)
    "consumer discretionary": "cyclical",
    "consumer cyclical": "cyclical",
    "financials": "cyclical",
    "financial services": "cyclical",
    "industrials": "cyclical",

    # Real Assets (Inflation & commodity-linked)
    "energy": "real_assets",
    "materials": "real_assets",
    "basic materials": "real_assets",
    "real estate": "real_assets",

    # Defensive (Recession-resilient, low beta)
    "consumer staples": "defensive",
    "consumer defensive": "defensive",
    "health care": "defensive",
    "healthcare": "defensive",
    "utilities": "defensive",
}


def get_gics_bucket(sector: Optional[str]) -> str:
    """Maps industry/sector to FinRL 4-Bucket GICS classification."""
    if not sector:
        return "growth_tech"
    sec_lower = str(sector).strip().lower()
    return SECTOR_TO_BUCKET.get(sec_lower, "growth_tech")


def calculate_tsmom_signal(
    prices: List[float],
    annualized_target_vol: float = 0.40,
    lookback_periods: int = 20
) -> Dict[str, Any]:
    """Calculates FinRL Time-Series Momentum (TSMOM) with volatility scaling.
    
    Formula:
        Signal = Return / (Realized Volatility * sqrt(252))
    Positive signal > 1.0 indicates strong institutional trend; < -1.0 indicates severe breakdown.
    """
    if not prices or len(prices) < 5:
        return {
            "tsmom_signal": 0.0,
            "tsmom_label": "NEUTRAL",
            "volatility_annualized": 0.0,
            "raw_return_pct": 0.0
        }

    s = pd.Series(prices, dtype=float)
    ret = s.iloc[-1] / s.iloc[0] - 1.0
    daily_rets = s.pct_change().dropna()

    if len(daily_rets) < 2:
        return {
            "tsmom_signal": 0.0,
            "tsmom_label": "NEUTRAL",
            "volatility_annualized": 0.0,
            "raw_return_pct": round(ret * 100, 2)
        }

    daily_vol = float(daily_rets.std(ddof=1))
    ann_vol = daily_vol * math.sqrt(252)

    eps = 1e-6
    if ann_vol > eps:
        # Volatility-scaled momentum score
        scaled_score = ret / ann_vol
    else:
        scaled_score = 0.0

    if scaled_score >= 1.0:
        label = "STRONG_UPTREND"
    elif scaled_score >= 0.3:
        label = "MILD_UPTREND"
    elif scaled_score <= -1.0:
        label = "STRONG_DOWNTREND"
    elif scaled_score <= -0.3:
        label = "MILD_DOWNTREND"
    else:
        label = "CHOPPY_NEUTRAL"

    return {
        "tsmom_signal": round(scaled_score, 2),
        "tsmom_label": label,
        "volatility_annualized": round(ann_vol * 100, 2),
        "raw_return_pct": round(ret * 100, 2)
    }


def compute_institutional_performance(
    equity_curve: List[float],
    benchmark_curve: Optional[List[float]] = None,
    risk_free_rate: float = 0.02
) -> Dict[str, float]:
    """Computes FinRL institutional portfolio metrics:
    - Total Return %
    - Annualized Volatility %
    - Sharpe Ratio
    - Sortino Ratio (downside volatility only)
    - Maximum Drawdown %
    - Calmar Ratio (Annualized Return / Max Drawdown)
    """
    res = {
        "total_return_pct": 0.0,
        "annual_volatility_pct": 0.0,
        "sharpe_ratio": 0.0,
        "sortino_ratio": 0.0,
        "max_drawdown_pct": 0.0,
        "calmar_ratio": 0.0
    }
    if not equity_curve or len(equity_curve) < 2:
        return res

    s = pd.Series(equity_curve, dtype=float).dropna()
    if len(s) < 2:
        return res

    tot_ret = (s.iloc[-1] / s.iloc[0] - 1.0) * 100.0
    daily_rets = s.pct_change().dropna()
    n = len(daily_rets)
    if n == 0:
        res["total_return_pct"] = round(tot_ret, 2)
        return res

    # Annualized return
    compounded = (1.0 + daily_rets).prod()
    ann_ret = (compounded ** (252.0 / max(1, n)) - 1.0) * 100.0

    # Annualized vol
    ann_vol = daily_rets.std(ddof=1) * math.sqrt(252.0) * 100.0

    # Max Drawdown
    cummax = s.cummax()
    drawdowns = (s - cummax) / cummax
    max_dd = float(drawdowns.min()) * 100.0

    # Sharpe
    eps = 1e-8
    sharpe = 0.0
    if ann_vol > eps:
        sharpe = ((ann_ret / 100.0) - risk_free_rate) / (ann_vol / 100.0)

    # Sortino (downside deviation only)
    downside_rets = daily_rets[daily_rets < 0]
    if len(downside_rets) > 1:
        downside_std = downside_rets.std(ddof=1) * math.sqrt(252.0) * 100.0
        sortino = ((ann_ret / 100.0) - risk_free_rate) / (downside_std / 100.0) if downside_std > eps else 0.0
    else:
        sortino = sharpe

    # Calmar
    calmar = (ann_ret / abs(max_dd)) if abs(max_dd) > eps else 0.0

    return {
        "total_return_pct": round(tot_ret, 2),
        "annual_volatility_pct": round(ann_vol, 2),
        "sharpe_ratio": round(sharpe, 2),
        "sortino_ratio": round(sortino, 2),
        "max_drawdown_pct": round(max_dd, 2),
        "calmar_ratio": round(calmar, 2)
    }
