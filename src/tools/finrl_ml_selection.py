"""
FinRL ML-Based Stock Selection & Sector Rotation for AdversarialIQ.
Adapted from AI4Finance FinRL-Trading:
- ml_strategy.py (MLStockSelectionStrategy)
- group_selection_by_gics.py (GICS bucket preclassification & sector selection)

NO ML model training here — we extract the pure algorithmic signal logic:
- Composite momentum score ranking across a universe of dossiers
- GICS-aware allocation weights (bull/bear regime-aware)
- Sector rotation scoring for top-N stock selection
"""

import logging
import math
from typing import Any, Dict, List, Optional, Tuple

logger = logging.getLogger("FinRLMLSelection")

# ---------------------------------------------------------------------------
# GICS Bucket regime weights — from FinRL group_selection_by_gics.py
# Bull regime: overweight growth_tech; Bear regime: rotate to defensive
# ---------------------------------------------------------------------------
REGIME_BUCKET_WEIGHTS = {
    "BULL": {
        "growth_tech": 1.40,   # Over-weight high-beta growth in uptrends
        "cyclical":    1.10,   # Moderate cyclical exposure
        "real_assets": 0.90,   # Slight underweight
        "defensive":   0.60,   # Underweight defensives in bull
    },
    "BEAR": {
        "growth_tech": 0.50,   # Avoid high-beta in downtrends
        "cyclical":    0.70,   # Reduce cyclicals
        "real_assets": 1.20,   # Commodities can be inflation hedge
        "defensive":   1.60,   # Over-weight defensives
    },
    "NEUTRAL": {
        "growth_tech": 1.00,
        "cyclical":    1.00,
        "real_assets": 1.00,
        "defensive":   1.00,
    },
}

# GICS sector-to-bucket mapping (mirror of finrl_tools.py SECTOR_TO_BUCKET)
SECTOR_TO_BUCKET = {
    "information technology": "growth_tech",
    "technology": "growth_tech",
    "communication services": "growth_tech",
    "semiconductors": "growth_tech",
    "consumer discretionary": "cyclical",
    "consumer cyclical": "cyclical",
    "financials": "cyclical",
    "financial services": "cyclical",
    "industrials": "cyclical",
    "energy": "real_assets",
    "materials": "real_assets",
    "basic materials": "real_assets",
    "real estate": "real_assets",
    "consumer staples": "defensive",
    "consumer defensive": "defensive",
    "health care": "defensive",
    "healthcare": "defensive",
    "utilities": "defensive",
}


def _infer_bucket(sector: Optional[str]) -> str:
    """Map sector string to GICS bucket. Unknown → growth_tech."""
    if not sector:
        return "growth_tech"
    return SECTOR_TO_BUCKET.get(str(sector).strip().lower(), "growth_tech")


def _infer_regime(macro: Optional[Dict[str, Any]]) -> str:
    """Infer market regime from macro context dict.

    Uses VIX level and trend from dossier macro block.
    Returns: "BULL", "BEAR", or "NEUTRAL"
    """
    if not macro:
        return "NEUTRAL"

    vix = macro.get("vix", 20.0)
    spy_trend = str(macro.get("spy_trend", "")).upper()
    fear_greed = macro.get("fear_greed_index", 50)

    if vix < 16 and fear_greed > 60:
        return "BULL"
    elif vix > 25 or fear_greed < 30:
        return "BEAR"
    elif "UPTREND" in spy_trend or "ABOVE" in spy_trend:
        return "BULL"
    elif "DOWNTREND" in spy_trend or "BELOW" in spy_trend:
        return "BEAR"
    return "NEUTRAL"


# ---------------------------------------------------------------------------
# Core scoring function: composite momentum score per stock
# ---------------------------------------------------------------------------

def compute_composite_score(dossier: Dict[str, Any], regime: str = "NEUTRAL") -> float:
    """Compute composite ML-style selection score for a stock dossier.

    Combines:
    1. FinRL TS-MOM signal (from dossier["finrl"])
    2. FinRobot fundamental health score (from dossier["finrobot"])
    3. FinGPT forecast confidence (from dossier["fingpt_forecast"])
    4. GICS bucket weight for the current regime
    5. A-CIS (agent conviction spread) if available

    Score range: typically -3.0 to +3.0 (higher = stronger BUY candidate)
    """
    score = 0.0
    sym = dossier.get("symbol", "UNKNOWN")

    # --- 1. FinRL TS-MOM ---
    finrl = dossier.get("finrl", {})
    tsmom_raw = finrl.get("tsmom_signal", 0.0)
    tsmom_label = finrl.get("tsmom_label", "CHOPPY_NEUTRAL")
    tsmom_contribution = max(-2.0, min(2.0, float(tsmom_raw)))  # clamp
    score += tsmom_contribution * 0.35  # 35% weight

    # --- 2. FinRobot Fundamental Health ---
    finrobot = dossier.get("finrobot", {})
    health_raw = finrobot.get("health_score", 50.0)
    # Normalize from [0,100] to [-1, +1]
    health_normalized = (float(health_raw) - 50.0) / 50.0
    score += health_normalized * 0.25  # 25% weight

    # --- 3. FinGPT Forecast ---
    fingpt = dossier.get("fingpt_forecast", {})
    predicted_bin = str(fingpt.get("predicted_bin", "NEUTRAL"))
    confidence = float(fingpt.get("confidence", 50.0))
    conf_factor = (confidence - 50.0) / 50.0  # range [-1, +1]

    # Map bin to directional score
    bin_to_score = {
        "UP >5%": 2.0, "UP 3-4%": 1.5, "UP 2-3%": 1.2, "UP 1-2%": 0.8, "UP 0-1%": 0.3,
        "NEUTRAL": 0.0,
        "DOWN 0-1%": -0.3, "DOWN 1-2%": -0.8, "DOWN 2-3%": -1.2, "DOWN 3-4%": -1.5, "DOWN >5%": -2.0,
    }
    bin_score = bin_to_score.get(predicted_bin, 0.0)
    gpt_contribution = bin_score * max(0.3, (confidence / 100.0))
    score += gpt_contribution * 0.25  # 25% weight

    # --- 4. GICS Regime Multiplier ---
    sector = dossier.get("sector") or finrobot.get("sector", "")
    bucket = _infer_bucket(sector)
    regime_weights = REGIME_BUCKET_WEIGHTS.get(regime, REGIME_BUCKET_WEIGHTS["NEUTRAL"])
    regime_mult = regime_weights.get(bucket, 1.0)
    score *= regime_mult

    # --- 5. Price Momentum from dossier (raw 5-day return) ---
    technicals = dossier.get("technicals", {})
    pct_5d = technicals.get("pct_5d", technicals.get("pct_change_5d", 0.0))
    if pct_5d is not None:
        try:
            pct_5d_norm = max(-0.5, min(0.5, float(pct_5d) / 20.0))  # normalize ±20% → ±0.5
            score += pct_5d_norm * 0.15  # 15% weight
        except (TypeError, ValueError):
            pass

    logger.debug(
        f"[FinRL-ML] {sym}: tsmom={tsmom_contribution:.2f} health={health_normalized:.2f} "
        f"gpt={gpt_contribution:.2f} regime_mult={regime_mult:.2f} → score={score:.3f}"
    )
    return round(score, 3)


# ---------------------------------------------------------------------------
# Rank full universe by composite score
# ---------------------------------------------------------------------------

def rank_stocks_by_momentum_score(
    dossiers: Dict[str, Dict[str, Any]],
    macro: Optional[Dict[str, Any]] = None,
    top_n: int = 20,
) -> List[Dict[str, Any]]:
    """Rank a universe of stock dossiers by FinRL composite momentum score.

    Adapted from FinRL-Trading's MLStockSelectionStrategy.generate_weights()
    but WITHOUT any ML model — pure signal aggregation.

    Args:
        dossiers: Dict mapping symbol → dossier dict (must have finrl, finrobot, fingpt_forecast).
        macro: Optional macro context dict (for regime detection).
        top_n: Return only top N stocks.

    Returns:
        List of dicts sorted descending by composite_score, each with:
        {symbol, composite_score, tsmom_label, bucket, regime, predicted_bin, confidence, health_score}
    """
    regime = _infer_regime(macro)
    rankings: List[Dict[str, Any]] = []

    for sym, dossier in dossiers.items():
        try:
            score = compute_composite_score(dossier, regime)
            finrl = dossier.get("finrl", {})
            finrobot = dossier.get("finrobot", {})
            fingpt = dossier.get("fingpt_forecast", {})
            sector = dossier.get("sector") or finrobot.get("sector", "")
            bucket = _infer_bucket(sector)

            rankings.append({
                "symbol": sym,
                "composite_score": score,
                "tsmom_label": finrl.get("tsmom_label", "UNKNOWN"),
                "tsmom_signal": finrl.get("tsmom_signal", 0.0),
                "bucket": bucket,
                "regime": regime,
                "predicted_bin": fingpt.get("predicted_bin", "NEUTRAL"),
                "confidence": fingpt.get("confidence", 50),
                "health_score": finrobot.get("health_score", 50.0),
                "health_verdict": finrobot.get("verdict", "UNKNOWN"),
            })
        except Exception as e:
            logger.warning(f"[FinRL-ML] Scoring failed for {sym}: {e}")
            rankings.append({
                "symbol": sym,
                "composite_score": 0.0,
                "tsmom_label": "UNKNOWN",
                "tsmom_signal": 0.0,
                "bucket": "growth_tech",
                "regime": regime,
                "predicted_bin": "NEUTRAL",
                "confidence": 50,
                "health_score": 50.0,
                "health_verdict": "UNKNOWN",
            })

    # Sort descending by composite score
    rankings.sort(key=lambda x: x["composite_score"], reverse=True)
    top = rankings[:top_n]

    logger.info(
        f"[FinRL-ML] Regime={regime}, Universe={len(dossiers)}, Top-{top_n}: "
        + " | ".join(f"{r['symbol']}({r['composite_score']:+.2f})" for r in top[:5])
    )
    return top


# ---------------------------------------------------------------------------
# GICS-aware allocation weight assignment
# ---------------------------------------------------------------------------

def assign_sector_allocation_weights(
    ranked_symbols: List[Dict[str, Any]],
    max_per_bucket: int = 7,
    equal_weight: bool = False,
) -> List[Dict[str, Any]]:
    """Assign position allocation weights using FinRL GICS bucket-aware logic.

    Adapted from FinRL-Trading's group_selection_by_gics.py:
    - Selects top symbols per GICS bucket (up to max_per_bucket)
    - Weights proportional to composite_score within each bucket
    - Score-proportional allocation (or equal weight if equal_weight=True)

    Args:
        ranked_symbols: Output of rank_stocks_by_momentum_score().
        max_per_bucket: Max stocks to select from each GICS bucket.
        equal_weight: If True, equal allocation regardless of score.

    Returns:
        Same list with added "allocation_weight" (0.0–1.0) and "selected" (bool).
    """
    # Bucket → top symbols (by composite_score, only positive scores)
    bucket_groups: Dict[str, List[Dict]] = {}
    for item in ranked_symbols:
        bucket = item.get("bucket", "growth_tech")
        if bucket not in bucket_groups:
            bucket_groups[bucket] = []
        if item["composite_score"] > 0.0:
            bucket_groups[bucket].append(item)

    selected: List[Dict[str, Any]] = []
    for bucket, items in bucket_groups.items():
        # Sort within bucket (already sorted globally, but re-sort for safety)
        items_sorted = sorted(items, key=lambda x: x["composite_score"], reverse=True)
        chosen = items_sorted[:max_per_bucket]
        for item in chosen:
            item = dict(item)
            item["selected"] = True
            selected.append(item)

    if not selected:
        # Fallback: take top 5 regardless of score
        for item in ranked_symbols[:5]:
            item = dict(item)
            item["selected"] = True
            selected.append(item)

    # Assign weights
    if equal_weight or len(selected) == 0:
        w = 1.0 / max(1, len(selected))
        for item in selected:
            item["allocation_weight"] = round(w, 4)
    else:
        # Score-proportional weights (clamp negatives to small positive)
        scores = [max(0.01, item["composite_score"]) for item in selected]
        total = sum(scores)
        for item, s in zip(selected, scores):
            item["allocation_weight"] = round(s / total, 4)

    # Mark non-selected and assign weights to result
    weights_by_sym = {item["symbol"]: item["allocation_weight"] for item in selected}
    result = []
    for item in ranked_symbols:
        item = dict(item)
        if item["symbol"] in weights_by_sym:
            item["selected"] = True
            item["allocation_weight"] = weights_by_sym[item["symbol"]]
        else:
            item["selected"] = False
            item["allocation_weight"] = 0.0
        result.append(item)

    logger.info(
        f"[FinRL-ML] Selected {len(selected)} stocks. "
        + " ".join(
            f"{i['symbol']}({i['allocation_weight']:.1%})"
            for i in selected[:8]
        )
    )
    return result


# ---------------------------------------------------------------------------
# Formatting for simulation use
# ---------------------------------------------------------------------------

def format_selection_for_triage(ranked: List[Dict[str, Any]], top_n: int = 10) -> str:
    """Format FinRL-ML stock selection output for the debate triage block."""
    lines = ["[FINRL ML STOCK SELECTION — FinRL-Trading GICS Sector Rotation]"]
    regime = ranked[0].get("regime", "NEUTRAL") if ranked else "NEUTRAL"
    lines.append(f"Market Regime: {regime}")
    lines.append(f"{'Rank':<4} {'Symbol':<8} {'Score':>6} {'TS-MOM':<18} {'Bucket':<14} {'GPT Bin':<14} {'Health':>6}")
    lines.append("-" * 80)

    top = [r for r in ranked if r.get("selected", True)][:top_n]
    for i, r in enumerate(top, 1):
        lines.append(
            f"{i:<4} {r['symbol']:<8} {r['composite_score']:>+6.2f} "
            f"{r.get('tsmom_label','?'):<18} {r.get('bucket','?'):<14} "
            f"{r.get('predicted_bin','?'):<14} {r.get('health_score',0):>6.1f}"
        )

    return "\n".join(lines)
