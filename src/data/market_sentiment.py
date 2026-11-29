"""
FinGPT Multi-Source Market Sentiment & Source Alignment Engine.
Adapted from AI4Finance FinGPT (fingpt/FinGPT_Forecaster/market_sentiment.py).

Aggregates sentiment across news, social momentum, institutional reports, and prediction markets.
Calculates source alignment:
- "aligned" (spread <= 0.15): High-conviction institutional consensus.
- "mixed" (0.15 < spread <= 0.40): Moderate agreement.
- "divergent" (spread > 0.40): High dispersion; warrants caution and reduced position sizing.
"""

import logging
from typing import Any, Dict, List, Optional

logger = logging.getLogger("FinGPTMarketSentiment")


def calculate_source_alignment(scores: List[float]) -> str:
    """Calculates alignment across sentiment channels."""
    if not scores:
        return "unavailable"
    if len(scores) == 1:
        return "single-source"

    spread = max(scores) - min(scores)
    if spread <= 0.15:
        return "aligned"
    elif spread <= 0.40:
        return "mixed"
    return "divergent"


def sentiment_label(score: Optional[float]) -> str:
    """Maps continuous score [-1.0, 1.0] to discrete financial sentiment label."""
    if score is None:
        return "unavailable"
    if score >= 0.20:
        return "bullish"
    elif score <= -0.20:
        return "bearish"
    return "neutral"


def summarize_multi_source_sentiment(sources_dict: Dict[str, Dict[str, Any]]) -> Dict[str, Any]:
    """Summarizes multi-source sentiment with FinGPT consensus and dispersion metrics.
    
    Example input sources_dict:
    {
        "news": {"score": 0.45, "mentions": 12},
        "technical_momentum": {"score": 0.55, "mentions": 1},
        "insider_flow": {"score": 0.30, "mentions": 3}
    }
    """
    valid_scores = []
    total_mentions = 0
    clean_sources = {}

    for source_name, data in sources_dict.items():
        if isinstance(data, dict) and "score" in data and data["score"] is not None:
            sc = float(data["score"])
            mentions = int(data.get("mentions", 1))
            valid_scores.append(sc)
            total_mentions += mentions
            clean_sources[source_name] = {
                "score": round(sc, 3),
                "label": sentiment_label(sc),
                "mentions": mentions
            }

    if not valid_scores:
        return {
            "available": False,
            "average_sentiment_score": 0.0,
            "average_sentiment_label": "neutral",
            "source_alignment": "unavailable",
            "coverage": 0,
            "total_mentions": 0,
            "risk_adjustment": 1.0
        }

    avg_score = sum(valid_scores) / len(valid_scores)
    alignment = calculate_source_alignment(valid_scores)

    # Risk adjustment sizing multiplier based on FinGPT alignment
    # If sources diverge, reduce allocation to protect downside
    if alignment == "divergent":
        risk_adjustment = 0.50
    elif alignment == "mixed":
        risk_adjustment = 0.80
    else:  # aligned
        risk_adjustment = 1.00

    return {
        "available": True,
        "average_sentiment_score": round(avg_score, 3),
        "average_sentiment_label": sentiment_label(avg_score),
        "source_alignment": alignment,
        "coverage": len(valid_scores),
        "total_mentions": total_mentions,
        "sources": clean_sources,
        "risk_adjustment": risk_adjustment
    }
