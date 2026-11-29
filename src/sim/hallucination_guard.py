"""
FinGPT Multi-Agent Fact-Checking & Hallucination Guard.
Adapted from AI4Finance FinGPT (fingpt/FinGPT_MultiAgentsRAG).

Cross-checks numerical statements made by debate agents (Bull and Bear)
against the ground-truth point-in-time market dossier.
Prevents the Execution Chief Judge from acting on fabricated technical levels or prices.
"""

import logging
import re
from typing import Any, Dict, List, Tuple

logger = logging.getLogger("FinGPTHallucinationGuard")


class FinGPTHallucinationGuard:
    """Verifies debate arguments against point-in-time market ground truth."""

    @staticmethod
    def verify_argument(text: str, dossier: Dict[str, Any], tolerance_pct: float = 0.05) -> Tuple[bool, List[str]]:
        """Verifies if prices and key technical indicators mentioned in text match dossier truth.
        
        Returns:
            is_valid: bool
            violations: List of specific discrepancies
        """
        violations = []
        q = dossier.get("quote", {})
        t = dossier.get("technicals", {})

        actual_price = float(q.get("price", 0.0))
        actual_vwap = float(t.get("vwap", actual_price))
        actual_rsi = float(t.get("rsi", t.get("rsi_14", 50.0)))

        # 1. Check cited price
        price_matches = re.findall(r"\$\s*([\d\.]+)", text)
        for pm in price_matches:
            try:
                p_val = float(pm)
                # If cited price is drastically different (>20%) from actual price, flag potential hallucination
                if actual_price > 0 and abs(p_val - actual_price) / actual_price > 0.20:
                    # Ignore if it's explicitly labeled as a target price or SMA200
                    if f"target" not in text.lower() and f"sma" not in text.lower():
                        violations.append(f"Price discrepancy: Cited ${p_val:.2f} vs actual current price ${actual_price:.2f}")
            except ValueError:
                pass

        # 2. Check cited RSI
        rsi_matches = re.findall(r"\brsi\s*(?:of|is|=)?\s*([\d\.]+)", text, re.IGNORECASE)
        for rm in rsi_matches:
            try:
                r_val = float(rm)
                if abs(r_val - actual_rsi) > 15.0:
                    violations.append(f"RSI discrepancy: Cited {r_val:.1f} vs actual RSI {actual_rsi:.1f}")
            except ValueError:
                pass

        # 3. Check VWAP relationship claims (e.g. claiming "trading above VWAP" when below)
        if actual_price < actual_vwap:
            if "above vwap" in text.lower() and "reclaim" not in text.lower() and "fail" not in text.lower():
                violations.append(f"VWAP posture discrepancy: Stock is trading BELOW VWAP (${actual_price:.2f} < ${actual_vwap:.2f})")
        elif actual_price > actual_vwap:
            if "below vwap" in text.lower() and "break" not in text.lower() and "lost" not in text.lower():
                violations.append(f"VWAP posture discrepancy: Stock is trading ABOVE VWAP (${actual_price:.2f} > ${actual_vwap:.2f})")

        is_valid = len(violations) == 0
        return is_valid, violations
