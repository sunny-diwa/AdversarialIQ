"""
FinGPT Forecaster Agent for AdversarialIQ.
Adapted from AI4Finance FinGPT (fingpt/FinGPT_Forecaster).

Synthesizes:
1. Historical price trajectory & technical posture
2. Point-in-time curated news & quantitative sentiment
3. Fundamental basics & quarterly earnings surprise

Produces structured outputs:
- Positive Developments (Fed to Agent Bull)
- Potential Concerns (Fed to Agent Bear)
- Directional Prediction Bin & Confidence (Fed to Chief Judge)
"""

import json
import logging
import re
from typing import Any, Dict, List, Optional

from src.data.quantitative_sentiment import calibrate_linguistic_with_quantitative
from src.llm.manager import LLMManager

logger = logging.getLogger("FinGPTForecaster")

FINGPT_SYSTEM_PROMPT = """You are the FinGPT Forecaster, an elite institutional financial forecasting engine built upon AI4Finance FinGPT methodology.
Your objective is to analyze historical price trends, breaking news, catalysts, and fundamental financial context to formulate a high-conviction forecast.

You MUST analyze the inputs systematically:
1. Positive Developments: Identify 2 to 4 concise, highest-impact bullish factors (catalysts, technical support, earnings beats, institutional buying).
2. Potential Concerns: Identify 2 to 4 concise, highest-impact bearish risks (resistance rejection, earnings misses, sector weakness, macro headwind).
3. Directional Prediction Bin: Select one exact trajectory label from:
   - "UP >5%"
   - "UP 3-4%"
   - "UP 2-3%"
   - "UP 1-2%"
   - "UP 0-1%"
   - "NEUTRAL"
   - "DOWN 0-1%"
   - "DOWN 1-2%"
   - "DOWN 2-3%"
   - "DOWN 3-4%"
   - "DOWN >5%"

Return your forecast STRICTLY as a valid JSON object with this exact schema:
{
  "positive_developments": [
    "Bullish factor 1",
    "Bullish factor 2"
  ],
  "potential_concerns": [
    "Bearish concern 1",
    "Bearish concern 2"
  ],
  "predicted_bin": "UP 1-2%",
  "confidence": 75,
  "summary_rationale": "Crisp 2-sentence synthesis explaining the forecast."
}
Do not include any text outside the JSON object."""


class FinGPTForecaster:
    """FinGPT-powered forecasting and multi-factor extraction engine."""

    def __init__(
        self,
        preferred_provider: str = "ollama",
        preferred_model: str = "llama3.1:8b",
        fallback_provider: str = "groq",
        fallback_model: str = "openai/gpt-oss-120b"
    ):
        self.preferred_provider = preferred_provider
        self.preferred_model = preferred_model
        self.fallback_provider = fallback_provider
        self.fallback_model = fallback_model

    def build_forecaster_prompt(self, dossier: Dict[str, Any]) -> str:
        """Constructs FinGPT-standard forecaster prompt from point-in-time dossier."""
        sym = dossier.get("symbol", "UNKNOWN")
        company_name = dossier.get("company_name", sym)
        sector = dossier.get("sector", "Technology")
        as_of = dossier.get("as_of", "")
        quote = dossier.get("quote", {})
        tech = dossier.get("technicals", {})
        news_raw = dossier.get("news", [])
        if isinstance(news_raw, dict):
            news = news_raw.get("articles", []) or []
        elif isinstance(news_raw, list):
            news = news_raw
        else:
            news = []
        earnings = dossier.get("earnings", {})
        insider = dossier.get("insider", {})

        current_price = quote.get("price", 0.0)
        daily_change = quote.get("change_pct", 0.0)
        vwap = tech.get("vwap", 0.0)
        rsi = tech.get("rsi_14", 50.0)
        sma20 = tech.get("daily_sma20", 0.0)
        sma50 = tech.get("daily_sma50", 0.0)

        # 1. Company Profile
        profile_str = f"[Company Profile]\nSymbol: {sym} | Company: {company_name} | Sector: {sector}\nAs-of Time: {as_of}\n"

        # 2. Historical Price Trajectory (Head)
        price_str = (
            f"[Price & Technical Posture]\n"
            f"Current Price: ${current_price:.2f} (Daily Change: {daily_change:+.2f}%)\n"
            f"VWAP: ${vwap:.2f} | RSI-14: {rsi:.1f}\n"
            f"Daily SMA20: ${sma20:.2f} | Daily SMA50: ${sma50:.2f}\n"
        )

        # 3. News & Calibrated Quantitative Sentiment
        news_items = []
        for n in news[:5]:
            title = n.get("title", "")
            summary = n.get("summary", "")
            ling_score = n.get("sentiment_score", 0.0)
            cal_score, cal_lbl, quant_meta = calibrate_linguistic_with_quantitative(
                linguistic_score=ling_score,
                text_context=f"{title}. {summary}"
            )
            item_str = f"- Headline: {title}\n  Summary: {summary}\n  FinGPT Calibrated Sentiment: {cal_lbl} ({cal_score:+.2f})"
            if quant_meta.get("calibrated"):
                item_str += f" [Earnings Surprise: {quant_meta.get('surprise_pct'):+}%]"
            news_items.append(item_str)

        news_str = "[Recent News & Developments]\n" + ("\n".join(news_items) if news_items else "No breaking news reported.")

        # 4. Fundamentals & Insider Flow
        fund_items = []
        if earnings:
            fund_items.append(f"EPS: {earnings.get('eps', 'N/A')} | P/E: {earnings.get('pe_ratio', 'N/A')}")
        if insider:
            verdict = insider.get("cluster_verdict", "NEUTRAL")
            fund_items.append(f"Insider Cluster Activity: {verdict}")
        fund_str = "[Fundamentals & Insider Intelligence]\n" + ("\n".join(fund_items) if fund_items else "Standard baseline fundamentals.")

        prompt = (
            f"{profile_str}\n"
            f"{price_str}\n"
            f"{news_str}\n\n"
            f"{fund_str}\n\n"
            f"Based on all the above information, generate the FinGPT Forecaster JSON analysis."
        )
        return prompt

    def forecast(self, dossier: Dict[str, Any]) -> Dict[str, Any]:
        """Runs FinGPT forecaster on point-in-time dossier and returns structured predictions."""
        prompt = self.build_forecaster_prompt(dossier)

        try:
            res = LLMManager.generate(
                prompt=prompt,
                system_prompt=FINGPT_SYSTEM_PROMPT,
                preferred_provider=self.preferred_provider,
                model=self.preferred_model
            )
            raw_text = res.get("response", "") if isinstance(res, dict) else str(res)
            parsed = self._parse_json(raw_text)
            if parsed and "predicted_bin" in parsed:
                return parsed
        except Exception as e:
            logger.warning(f"FinGPT forecaster generation failed via {self.preferred_provider}: {e}")

        # Try fallback provider if preferred failed
        if self.fallback_provider and self.fallback_provider != self.preferred_provider:
            try:
                res = LLMManager.generate(
                    prompt=prompt,
                    system_prompt=FINGPT_SYSTEM_PROMPT,
                    preferred_provider=self.fallback_provider,
                    model=self.fallback_model
                )
                raw_text = res.get("response", "") if isinstance(res, dict) else str(res)
                parsed = self._parse_json(raw_text)
                if parsed and "predicted_bin" in parsed:
                    return parsed
            except Exception as e:
                logger.warning(f"FinGPT forecaster fallback generation failed: {e}")

        # Deterministic quantitative rule-based fallback
        return self._generate_rule_based_forecast(dossier)

    def _parse_json(self, raw_text: str) -> Optional[Dict[str, Any]]:
        """Parses JSON from model output, handling thought tags and markdown fences."""
        if not raw_text:
            return None
        cleaned = re.sub(r"<think>.*?</think>", "", raw_text, flags=re.DOTALL).strip()
        cleaned = re.sub(r"^```(?:json)?", "", cleaned, flags=re.MULTILINE).strip()
        cleaned = re.sub(r"```$", "", cleaned, flags=re.MULTILINE).strip()
        start = cleaned.find("{")
        end = cleaned.rfind("}")
        if start != -1 and end > start:
            try:
                return json.loads(cleaned[start:end + 1])
            except Exception:
                pass
        return None

    def _generate_rule_based_forecast(self, dossier: Dict[str, Any]) -> Dict[str, Any]:
        """Robust quantitative rule-based fallback when LLM endpoints are unreachable."""
        sym = dossier.get("symbol", "UNKNOWN")
        quote = dossier.get("quote", {})
        tech = dossier.get("technicals", {})
        news_raw = dossier.get("news", [])
        if isinstance(news_raw, dict):
            news = news_raw.get("articles", []) or []
        elif isinstance(news_raw, list):
            news = news_raw
        else:
            news = []

        price = quote.get("price", 100.0)
        vwap = tech.get("vwap", price)
        daily_chg = quote.get("change_pct", 0.0)
        rsi = tech.get("rsi_14", 50.0)

        positive_factors = []
        potential_concerns = []

        if price >= vwap:
            positive_factors.append(f"Price is trading above intraday VWAP (${vwap:.2f}), confirming institutional bid support.")
        else:
            potential_concerns.append(f"Price is trading below VWAP (${vwap:.2f}), indicating seller distribution pressure.")

        if rsi > 60:
            positive_factors.append(f"RSI-14 ({rsi:.1f}) shows sustained upward momentum.")
        elif rsi < 40:
            potential_concerns.append(f"RSI-14 ({rsi:.1f}) indicates persistent downward momentum.")

        # News factors
        for n in news[:2]:
            t = n.get("title", "")
            s = n.get("sentiment_score", 0.0)
            if s > 0.2:
                positive_factors.append(f"Catalyst: {t}")
            elif s < -0.2:
                potential_concerns.append(f"Headwind: {t}")

        if not positive_factors:
            positive_factors.append(f"Baseline operational valuation support near current market levels for {sym}.")
        if not potential_concerns:
            potential_concerns.append(f"Macro broader market volatility risk and sector rotation.")

        # Determine bin
        if daily_chg > 4.0:
            bin_label = "UP >5%"
            conf = 80
        elif daily_chg > 2.0:
            bin_label = "UP 2-3%"
            conf = 75
        elif daily_chg > 0.5:
            bin_label = "UP 1-2%"
            conf = 65
        elif daily_chg < -4.0:
            bin_label = "DOWN >5%"
            conf = 80
        elif daily_chg < -2.0:
            bin_label = "DOWN 2-3%"
            conf = 75
        elif daily_chg < -0.5:
            bin_label = "DOWN 1-2%"
            conf = 65
        else:
            bin_label = "NEUTRAL"
            conf = 50

        return {
            "positive_developments": positive_factors[:3],
            "potential_concerns": potential_concerns[:3],
            "predicted_bin": bin_label,
            "confidence": conf,
            "summary_rationale": f"FinGPT rule-based forecast: Daily change {daily_chg:+.2f}%, price vs VWAP {price:.2f}/{vwap:.2f}, RSI {rsi:.1f}."
        }


def enrich_dossier_with_fingpt(dossier: Dict[str, Any], forecaster: Optional[FinGPTForecaster] = None) -> Dict[str, Any]:
    """Enriches dossier with FinGPT positive developments, potential concerns, and forecast bin."""
    if forecaster is None:
        forecaster = FinGPTForecaster()
    
    forecast_data = forecaster.forecast(dossier)
    dossier["fingpt_forecast"] = forecast_data
    dossier["fingpt_positive_developments"] = forecast_data.get("positive_developments", [])
    dossier["fingpt_potential_concerns"] = forecast_data.get("potential_concerns", [])
    dossier["fingpt_predicted_bin"] = forecast_data.get("predicted_bin", "NEUTRAL")
    dossier["fingpt_confidence"] = forecast_data.get("confidence", 50)
    return dossier
