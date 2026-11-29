"""
Multi-Factor Investment Committee Agent for AdversarialIQ.
Adapted from AI4Finance FinRobot (finrobot_autogen/experiments/multi_factor_agents.py).

The FinRobot multi_factor_agents.py uses an autogen GroupChat with named specialists.
Here we port that PATTERN into our LLM debate architecture:
  - Instead of autogen agents, we aggregate signals from our existing toolchain
  - Each "committee member" is a named signal source
  - The committee produces a consensus verdict injected into Execution Judge

Committee Members (mirroring FinRobot's quant group):
  1. FinGPT Forecaster   — LLM-driven price direction & catalysts
  2. FinRobot Fundamental — Fundamental health (margins, ratios, FCF)
  3. FinRL TS-MOM         — Time-series momentum signal
  4. FinRobot Report Analyst — Financial statement quality verdict
  5. Technical Analyst    — RSI, VWAP, support/resistance posture
"""

import logging
from typing import Any, Dict, List, Optional

logger = logging.getLogger("MultiFactor")

# ---------------------------------------------------------------------------
# Scoring helpers
# ---------------------------------------------------------------------------

# Map FinGPT predicted_bin to numeric direction score [-2, +2]
_BIN_TO_SCORE = {
    "UP >5%": 2.0, "UP 3-4%": 1.6, "UP 2-3%": 1.2, "UP 1-2%": 0.8, "UP 0-1%": 0.3,
    "NEUTRAL": 0.0,
    "DOWN 0-1%": -0.3, "DOWN 1-2%": -0.8, "DOWN 2-3%": -1.2, "DOWN 3-4%": -1.6, "DOWN >5%": -2.0,
}

# Map FinRL TS-MOM label to numeric score
_TSMOM_TO_SCORE = {
    "STRONG_UPTREND": 1.5,
    "MILD_UPTREND": 0.75,
    "CHOPPY_NEUTRAL": 0.0,
    "MILD_DOWNTREND": -0.75,
    "STRONG_DOWNTREND": -1.5,
}

# Map FinRobot fundamental verdict to numeric score
_HEALTH_TO_SCORE = {
    "PRISTINE_QUALITY": 1.0,
    "ADEQUATE": 0.0,
    "DETERIORATING_DISTRESSED": -1.0,
}


def _score_to_label(score: float) -> str:
    """Convert numeric committee consensus score to human-readable label."""
    if score >= 1.2:
        return "STRONG_BUY"
    elif score >= 0.5:
        return "BUY"
    elif score >= -0.3:
        return "NEUTRAL"
    elif score >= -0.9:
        return "SELL"
    else:
        return "STRONG_SELL"


# ---------------------------------------------------------------------------
# Individual committee member signal extractors
# ---------------------------------------------------------------------------

def _get_fingpt_signal(dossier: Dict[str, Any]) -> Dict[str, Any]:
    """Extract FinGPT Forecaster committee member signal."""
    fg = dossier.get("fingpt_forecast", {})
    predicted_bin = str(fg.get("predicted_bin", "NEUTRAL"))
    confidence = float(fg.get("confidence", 50.0))
    score = _BIN_TO_SCORE.get(predicted_bin, 0.0) * max(0.3, confidence / 100.0)
    return {
        "member": "FinGPT_Forecaster",
        "signal": f"{predicted_bin} ({confidence:.0f}% conf)",
        "score": round(score, 2),
        "positive_developments": fg.get("positive_developments", []),
        "potential_concerns": fg.get("potential_concerns", []),
        "summary": fg.get("summary_rationale", ""),
    }


def _get_finrl_tsmom_signal(dossier: Dict[str, Any]) -> Dict[str, Any]:
    """Extract FinRL TS-MOM committee member signal."""
    finrl = dossier.get("finrl", {})
    label = str(finrl.get("tsmom_label", "CHOPPY_NEUTRAL"))
    tsmom_val = float(finrl.get("tsmom_signal", 0.0))
    vol = finrl.get("volatility_annualized", 0.0)
    score = _TSMOM_TO_SCORE.get(label, 0.0)
    return {
        "member": "FinRL_TSMOM",
        "signal": f"{label} (signal={tsmom_val:+.2f}, vol={vol:.1f}%)",
        "score": round(score, 2),
        "tsmom_signal": tsmom_val,
        "volatility_annualized": vol,
    }


def _get_finrobot_fundamental_signal(dossier: Dict[str, Any]) -> Dict[str, Any]:
    """Extract FinRobot Fundamental Health committee member signal."""
    fr = dossier.get("finrobot", {})
    health = float(fr.get("health_score", 50.0))
    verdict = str(fr.get("verdict", "ADEQUATE"))
    roe = fr.get("roe", None)
    debt_equity = fr.get("debt_to_equity", None)
    score = _HEALTH_TO_SCORE.get(verdict, 0.0)
    # Also weight by absolute health score
    score += (health - 50.0) / 100.0  # adds max ±0.5

    details = []
    if roe is not None:
        details.append(f"ROE={roe:.1f}%")
    if debt_equity is not None:
        details.append(f"D/E={debt_equity:.2f}")
    curr = fr.get("current_ratio", None)
    if curr is not None:
        details.append(f"CR={curr:.2f}")

    detail_str = ", ".join(details) if details else "data limited"
    return {
        "member": "FinRobot_Fundamental",
        "signal": f"{verdict} ({health:.1f}/100) [{detail_str}]",
        "score": round(score, 2),
        "health_score": health,
        "verdict": verdict,
    }


def _get_report_analyst_signal(dossier: Dict[str, Any]) -> Dict[str, Any]:
    """Extract FinRobot Report Analyst committee member signal (if available)."""
    ra = dossier.get("finrobot_report", {})
    synthesis = ra.get("synthesis", "")
    # Simple heuristic: scan synthesis for STRONG_BUY/BUY/SELL signals
    score = 0.0
    signal = "NEUTRAL"
    if synthesis:
        syn_upper = synthesis.upper()
        if "STRONG_BUY" in syn_upper:
            score, signal = 1.5, "STRONG_BUY"
        elif "BUY" in syn_upper and "SELL" not in syn_upper:
            score, signal = 0.75, "BUY"
        elif "STRONG_SELL" in syn_upper:
            score, signal = -1.5, "STRONG_SELL"
        elif "SELL" in syn_upper:
            score, signal = -0.75, "SELL"
        elif "NEUTRAL" in syn_upper:
            score, signal = 0.0, "NEUTRAL"
        elif synthesis.strip():
            signal = "ANALYZED"

    return {
        "member": "FinRobot_ReportAnalyst",
        "signal": signal,
        "score": round(score, 2),
        "synthesis_excerpt": synthesis[:120] if synthesis else "Not available",
    }


def _get_technical_signal(dossier: Dict[str, Any]) -> Dict[str, Any]:
    """Extract technical posture committee member signal from dossier."""
    tech = dossier.get("technicals", {})
    rsi = tech.get("rsi_14", tech.get("rsi", 50.0))
    vwap_posture = str(tech.get("vwap_posture", tech.get("price_vs_vwap", ""))).upper()
    price = dossier.get("price") or tech.get("current_price", 0.0)

    score = 0.0
    signals = []

    # RSI signal
    try:
        rsi_val = float(rsi)
        if rsi_val < 30:
            score += 0.5
            signals.append(f"RSI={rsi_val:.0f} OVERSOLD")
        elif rsi_val > 70:
            score -= 0.5
            signals.append(f"RSI={rsi_val:.0f} OVERBOUGHT")
        else:
            signals.append(f"RSI={rsi_val:.0f}")
    except (TypeError, ValueError):
        signals.append("RSI=N/A")

    # VWAP posture
    if "ABOVE" in vwap_posture:
        score += 0.3
        signals.append("ABOVE_VWAP")
    elif "BELOW" in vwap_posture:
        score -= 0.3
        signals.append("BELOW_VWAP")

    # Trend from dossier
    trend = str(dossier.get("trend", tech.get("trend", ""))).upper()
    if "UPTREND" in trend:
        score += 0.3
        signals.append("UPTREND")
    elif "DOWNTREND" in trend:
        score -= 0.3
        signals.append("DOWNTREND")

    return {
        "member": "Technical_Analyst",
        "signal": " | ".join(signals) if signals else "NEUTRAL",
        "score": round(score, 2),
        "rsi": rsi,
        "vwap_posture": vwap_posture,
    }


# ---------------------------------------------------------------------------
# Main committee aggregator
# ---------------------------------------------------------------------------

def build_committee_summary(
    sym: str,
    dossier: Dict[str, Any],
    weights: Optional[Dict[str, float]] = None,
) -> Dict[str, Any]:
    """Aggregate all five committee member signals into a consensus verdict.

    Adapted from FinRobot multi_factor_agents.py Group_Leader aggregation pattern.

    Args:
        sym: Ticker symbol.
        dossier: Full point-in-time dossier for this symbol.
        weights: Optional override for member weights (default shown below).

    Returns:
        Dict with:
            members: list of individual member dicts
            weighted_score: float consensus score
            consensus: label string (STRONG_BUY/BUY/NEUTRAL/SELL/STRONG_SELL)
            committee_line: single formatted line for Execution Judge dossier
            bull_points: list of bull arguments
            bear_points: list of bear arguments
            confidence_pct: 0-100 based on member agreement
    """
    # Default weights (sum to 1.0)
    if weights is None:
        weights = {
            "FinGPT_Forecaster":       0.30,
            "FinRL_TSMOM":             0.25,
            "FinRobot_Fundamental":    0.20,
            "FinRobot_ReportAnalyst":  0.10,
            "Technical_Analyst":       0.15,
        }

    # Gather all signals
    members = [
        _get_fingpt_signal(dossier),
        _get_finrl_tsmom_signal(dossier),
        _get_finrobot_fundamental_signal(dossier),
        _get_report_analyst_signal(dossier),
        _get_technical_signal(dossier),
    ]

    # Weighted consensus score
    weighted_score = 0.0
    for m in members:
        w = weights.get(m["member"], 0.2)
        weighted_score += m["score"] * w

    consensus = _score_to_label(weighted_score)

    # Collect bull and bear arguments from FinGPT
    fg_signal = next((m for m in members if m["member"] == "FinGPT_Forecaster"), {})
    bull_points = fg_signal.get("positive_developments", [])
    bear_points = fg_signal.get("potential_concerns", [])

    # Add technical and fundamental highlights
    tech_m = next((m for m in members if m["member"] == "Technical_Analyst"), {})
    fund_m = next((m for m in members if m["member"] == "FinRobot_Fundamental"), {})
    if tech_m.get("score", 0) > 0.3:
        bull_points = bull_points + [f"Technical: {tech_m['signal']}"]
    elif tech_m.get("score", 0) < -0.3:
        bear_points = bear_points + [f"Technical weakness: {tech_m['signal']}"]

    if fund_m.get("score", 0) > 0.4:
        bull_points = bull_points + [f"Fundamentals: {fund_m['signal']}"]
    elif fund_m.get("score", 0) < -0.4:
        bear_points = bear_points + [f"Fundamental risk: {fund_m['signal']}"]

    # Confidence: based on member agreement (all pointing same direction)
    scores = [m["score"] for m in members]
    bull_count = sum(1 for s in scores if s > 0.1)
    bear_count = sum(1 for s in scores if s < -0.1)
    max_agree = max(bull_count, bear_count)
    confidence_pct = int((max_agree / len(scores)) * 100)

    # Committee line for Execution Judge
    member_summary = " | ".join(
        f"{m['member'].split('_')[0]}={m['signal'][:25]}"
        for m in members
    )
    committee_line = (
        f"[MULTI-FACTOR COMMITTEE — {sym}]: "
        f"Score={weighted_score:+.2f} → {consensus} "
        f"(Conf={confidence_pct}%)\n"
        f"  Members: {member_summary}"
    )

    logger.info(
        f"[Committee] {sym}: score={weighted_score:+.2f} → {consensus} "
        f"(bull={bull_count}/5, bear={bear_count}/5, conf={confidence_pct}%)"
    )

    return {
        "symbol": sym,
        "members": members,
        "weighted_score": round(weighted_score, 3),
        "consensus": consensus,
        "committee_line": committee_line,
        "bull_points": bull_points[:4],
        "bear_points": bear_points[:4],
        "confidence_pct": confidence_pct,
        "regime_signal": dossier.get("finrl", {}).get("tsmom_label", "NEUTRAL"),
    }


def format_committee_for_judge(committee: Dict[str, Any]) -> str:
    """Format committee summary as a dossier block for the Execution Judge."""
    sym = committee.get("symbol", "?")
    score = committee.get("weighted_score", 0.0)
    consensus = committee.get("consensus", "NEUTRAL")
    conf = committee.get("confidence_pct", 50)

    lines = [
        f"\n[MULTI-FACTOR COMMITTEE — {sym}]",
        f"Consensus: {consensus} | Score: {score:+.2f} | Agreement: {conf}%",
        "",
        "Committee Votes:",
    ]
    for m in committee.get("members", []):
        polarity = "▲" if m.get("score", 0) > 0.1 else ("▼" if m.get("score", 0) < -0.1 else "→")
        lines.append(f"  {polarity} {m['member']}: {m['signal']} (score={m['score']:+.2f})")

    if committee.get("bull_points"):
        lines.append("\nBull Arguments:")
        for p in committee["bull_points"]:
            lines.append(f"  + {p}")

    if committee.get("bear_points"):
        lines.append("\nBear Arguments:")
        for p in committee["bear_points"]:
            lines.append(f"  - {p}")

    return "\n".join(lines)
