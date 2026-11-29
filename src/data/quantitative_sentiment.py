"""
FinGPT Quantitative Sentiment & Earnings Surprise Engine.
Adapted from AI4Finance FinGPT (FinGPT_Sentiment_Analysis_v3/quantitative_sentiment.py).

Decouples linguistic tone from numerical earnings/financial surprise to prevent
false-positive or false-negative classifications from neutral financial reporting prose.
"""

import re
import logging
from typing import Dict, Any, Optional, Tuple

logger = logging.getLogger("QuantitativeSentiment")


def earnings_surprise(actual: float, consensus: float) -> float:
    """Return the percentage difference between actual and consensus EPS/revenue.
    
    Formula: (actual - consensus) / abs(consensus)
    """
    if consensus == 0:
        if actual > 0:
            return 1.0
        elif actual < 0:
            return -1.0
        return 0.0
    return (actual - consensus) / abs(consensus)


def earnings_impact(actual: float, consensus: float, threshold: float = 0.05) -> Dict[str, Any]:
    """Classify an earnings result as positive, neutral, or negative impact.
    
    threshold: Configurable minimum surprise percentage (default 5.0%).
    """
    if threshold < 0:
        raise ValueError("threshold must not be negative")

    surprise = earnings_surprise(actual, consensus)
    if surprise > threshold:
        label = "positive"
    elif surprise < -threshold:
        label = "negative"
    else:
        label = "neutral"

    return {
        "label": label,
        "surprise": surprise,
        "surprise_pct": round(surprise * 100, 2),
        "actual": actual,
        "consensus": consensus
    }


# Regex patterns to parse earnings surprise directly from headlines/news summaries
EPS_BEAT_PATTERNS = [
    r"(?:eps|earnings)\s+of\s+\$?([\d\.]+)\s+(?:vs\.?|versus|beats?)\s+\$?([\d\.]+)",
    r"beats?\s+(?:eps|earnings)\s+estimates?\s+(?:by\s+)?(\d+(?:\.\d+)?)\s*%",
    r"q[1-4]\s+(?:eps|profit)\s+beats?\s+(?:street\s+)?by\s+(\d+(?:\.\d+)?)\s*%",
]

EPS_MISS_PATTERNS = [
    r"(?:eps|earnings)\s+of\s+\$?([\d\.]+)\s+(?:vs\.?|versus|misses?)\s+\$?([\d\.]+)",
    r"misses?\s+(?:eps|earnings)\s+estimates?\s+(?:by\s+)?(\d+(?:\.\d+)?)\s*%",
    r"q[1-4]\s+(?:eps|profit)\s+misses?\s+(?:street\s+)?by\s+(\d+(?:\.\d+)?)\s*%",
]


def extract_surprise_from_text(text: str) -> Optional[Dict[str, Any]]:
    """Extract quantitative earnings surprise from financial headline or text."""
    lower = text.lower()
    
    # Check beat patterns with actual vs consensus values
    m = re.search(r"(?:eps|earnings)\s+(?:of\s+)?\$?([\d\.]+)\s+(?:vs\.?|versus|against)\s+\$?([\d\.]+)", lower)
    if m:
        try:
            actual = float(m.group(1))
            consensus = float(m.group(2))
            return earnings_impact(actual, consensus)
        except (ValueError, ZeroDivisionError):
            pass

    # Check percentage beat
    m_pct_beat = re.search(r"beats?\s+(?:by|consensus\s+by|estimates?\s+by)\s+(\d+(?:\.\d+)?)\s*%", lower)
    if m_pct_beat:
        try:
            pct = float(m_pct_beat.group(1)) / 100.0
            return {
                "label": "positive",
                "surprise": pct,
                "surprise_pct": round(pct * 100, 2),
                "actual": None,
                "consensus": None
            }
        except ValueError:
            pass

    # Check percentage miss
    m_pct_miss = re.search(r"misses?\s+(?:by|consensus\s+by|estimates?\s+by)\s+(\d+(?:\.\d+)?)\s*%", lower)
    if m_pct_miss:
        try:
            pct = -float(m_pct_miss.group(1)) / 100.0
            return {
                "label": "negative",
                "surprise": pct,
                "surprise_pct": round(pct * 100, 2),
                "actual": None,
                "consensus": None
            }
        except ValueError:
            pass

    return None


def calibrate_linguistic_with_quantitative(
    linguistic_score: float,
    actual_eps: Optional[float] = None,
    consensus_eps: Optional[float] = None,
    text_context: Optional[str] = None
) -> Tuple[float, str, Dict[str, Any]]:
    """Calibrate linguistic sentiment score using FinGPT quantitative earnings context.
    
    Returns:
        calibrated_score: float in [-1.0, 1.0]
        calibrated_label: 'BULLISH', 'BEARISH', or 'NEUTRAL'
        quant_meta: metadata dictionary
    """
    quant_meta: Dict[str, Any] = {"calibrated": False}

    impact = None
    if actual_eps is not None and consensus_eps is not None:
        impact = earnings_impact(actual_eps, consensus_eps)
    elif text_context:
        impact = extract_surprise_from_text(text_context)

    if impact:
        quant_meta = {
            "calibrated": True,
            "surprise_pct": impact.get("surprise_pct"),
            "impact_label": impact.get("label"),
            "original_linguistic_score": linguistic_score
        }
        surprise = impact["surprise"]
        # In financial markets, quantitative earnings surprise dominates linguistic PR prose.
        # An earnings miss (>5%) must never be masked by positive corporate words.
        if surprise < -0.05:
            calibrated_score = min(-0.40, (linguistic_score * 0.2) + (surprise * 2.0))
        elif surprise > 0.05:
            calibrated_score = max(0.40, (linguistic_score * 0.2) + (surprise * 2.0))
        else:
            calibrated_score = linguistic_score * 0.8 + (surprise * 1.5)

        calibrated_score = max(min(calibrated_score, 1.0), -1.0)
    else:
        calibrated_score = linguistic_score

    if calibrated_score >= 0.15:
        calibrated_label = "BULLISH"
    elif calibrated_score <= -0.15:
        calibrated_label = "BEARISH"
    else:
        calibrated_label = "NEUTRAL"

    return calibrated_score, calibrated_label, quant_meta
