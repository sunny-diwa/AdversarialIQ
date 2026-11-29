#!/usr/bin/env python3
"""
FinGPT Institutional Research & Multi-Factor Forecast Runner.
Runs end-to-end FinGPT analysis for any equity on Apple Silicon Metal or cloud LLMs.

Usage:
    python scripts/run_fingpt_analysis.py --symbol NVDA
    python scripts/run_fingpt_analysis.py --symbol AAPL --provider ollama --model fingpt:8b
"""

import argparse
import datetime
import json
import logging
import os
import sys
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT_DIR))

# Disable Alpaca execution in research mode
os.environ["ALPACA_ENABLED"] = "false"

from src.agents.fingpt_forecaster import FinGPTForecaster, enrich_dossier_with_fingpt
from src.data.market_sentiment import summarize_multi_source_sentiment
from src.data.news import calculate_sentiment, fetch_breaking_news
from src.llm.manager import LLMManager
from src.sim.adversarial_debate import AdversarialDebateEngine
from src.sim.hallucination_guard import FinGPTHallucinationGuard
from src.sim.historical_store import HistoricalMarketStore

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger("FinGPTResearch")


def main():
    parser = argparse.ArgumentParser(description="Run FinGPT Institutional Research on Any Equity")
    parser.add_argument("--symbol", type=str, default="NVDA", help="Ticker symbol (e.g. NVDA, AAPL, TSLA)")
    parser.add_argument("--provider", type=str, default="ollama", help="LLM Provider: ollama | groq | gemini")
    parser.add_argument("--model", type=str, default="fingpt:8b", help="Model name: fingpt:8b | llama3.1:8b | openai/gpt-oss-120b")
    parser.add_argument("--debate", action="store_true", default=True, help="Run interactive Bull vs Bear debate round")
    args = parser.parse_args()

    sym = args.symbol.strip().upper()
    print(f"\n=======================================================")
    print(f"🏛️ FinGPT Institutional Research Report: {sym}")
    print(f"Engine: {args.provider} ({args.model})")
    print(f"=======================================================\n")

    # 1. Fetch Market Dossier
    from src.sim.historical_store import NY_TZ
    store = HistoricalMarketStore([sym])
    now_dt = datetime.datetime.now(NY_TZ)
    dossier = store.build_point_in_time_dossier(sym, now_dt)

    quote = dossier.get("quote", {})
    tech = dossier.get("technicals", {})
    news = dossier.get("news", [])
    price = float(quote.get("price", 100.0))
    vwap = float(tech.get("vwap", price))
    rsi = float(tech.get("rsi", tech.get("rsi_14", 50.0)))
    day_chg = float(quote.get("change_pct", 0.0))

    print(f"📊 [MARKET & TECHNICAL POSTURE]")
    print(f"Price: ${price:.2f} ({day_chg:+.2f}%) | Intraday VWAP: ${vwap:.2f} ({'ABOVE' if price >= vwap else 'BELOW'})")
    print(f"RSI-14: {rsi:.1f} | SMA20: ${tech.get('daily_sma20', 0):.2f} | SMA50: ${tech.get('daily_sma50', 0):.2f}\n")

    # 2. Multi-Source Sentiment & Alignment
    news_articles = news.get("articles", []) if isinstance(news, dict) else news
    news_scores = [float(a.get("sentiment_score", 0.0)) for a in news_articles[:5] if "sentiment_score" in a]
    avg_news_sc = sum(news_scores) / len(news_scores) if news_scores else 0.0

    sentiment_sources = {
        "curated_news": {"score": avg_news_sc, "mentions": len(news_articles)},
        "momentum_indicator": {"score": 0.50 if price >= vwap else -0.50, "mentions": 1},
        "rsi_trend": {"score": (rsi - 50.0) / 50.0, "mentions": 1}
    }
    multi_sent = summarize_multi_source_sentiment(sentiment_sources)
    print(f"🌐 [FINGPT MULTI-SOURCE SENTIMENT]")
    print(f"Average Score: {multi_sent['average_sentiment_score']:+.2f} ({multi_sent['average_sentiment_label'].upper()})")
    print(f"Source Alignment: {multi_sent['source_alignment'].upper()} (Risk Sizing Multiplier: {multi_sent['risk_adjustment']:.2f}x)\n")

    # 2b. FinRobot & FinRL Institutional Quant Suite
    finrobot = dossier.get("finrobot", {})
    finrl = dossier.get("finrl", {})
    dcf = dossier.get("dcf") or finrobot.get("dcf", {})
    print(f"🔬 [FINROBOT & FINRL QUANT SUITE]")
    print(f"FinRobot Health Score: {finrobot.get('finrobot_health_score', 'N/A')}/100 ({finrobot.get('fundamental_verdict', 'N/A')}) | DuPont ROE: {finrobot.get('dupont_roe_pct', 'N/A')}%")
    if dcf and dcf.get("valid"):
        print(f"FinRobot 2-Stage DCF: Fair Value ${dcf.get('fair_value', 0):.2f} (Margin of Safety: {dcf.get('margin_of_safety_pct', 0):+.1f}%, Posture: {dcf.get('valuation_posture', 'N/A')})")
    tsmom = finrl.get("tsmom", {})
    print(f"FinRL TS-MOM Momentum: {tsmom.get('tsmom_signal', 0.0)} ({tsmom.get('tsmom_label', 'NEUTRAL')}) | GICS Bucket: {finrl.get('gics_bucket', 'growth_tech').upper()}\n")

    # 3. FinGPT Forecaster
    print(f"🔮 [RUNNING FINGPT FORECASTER AGENT...]")
    forecaster = FinGPTForecaster(preferred_provider=args.provider, preferred_model=args.model)
    dossier = enrich_dossier_with_fingpt(dossier, forecaster)
    forecast = dossier.get("fingpt_forecast", {})

    print(f"Directional Prediction Bin: {forecast.get('predicted_bin', 'NEUTRAL')}")
    print(f"Confidence: {forecast.get('confidence', 50)}%")
    print(f"Positive Developments (Bull Catalysts):")
    for b in forecast.get("positive_developments", []):
        print(f"  + {b}")
    print(f"Potential Concerns (Bear Risks):")
    for r in forecast.get("potential_concerns", []):
        print(f"  - {r}")
    print(f"Summary Rationale: {forecast.get('summary_rationale', '')}\n")

    # 3b. Multi-Factor Investment Committee
    from src.agents.multi_factor_committee import build_committee_summary
    committee = build_committee_summary(sym, dossier)
    print(f"👥 [MULTI-FACTOR INVESTMENT COMMITTEE]")
    print(f"Consensus: {committee.get('consensus')} | Score: {committee.get('weighted_score'):+.2f} | Member Agreement: {committee.get('confidence_pct')}%")
    for m in committee.get("members", []):
        print(f"  • {m['member']}: {m['signal']} (score={m['score']:+.2f})")
    print()

    # 4. Adversarial Debate & Fact Check
    if args.debate:
        print(f"⚔️ [ADVERSARIALIQ DEBATE & EXECUTION JUDGMENT]")
        debate_engine = AdversarialDebateEngine(
            bull_provider=args.provider,
            bull_model=args.model,
            bear_provider=args.provider,
            bear_model=args.model,
            judge_provider=args.provider,
            judge_model=args.model,
            max_debate_rounds=1
        )
        debate_res = debate_engine.run_stock_debate_and_order(
            dossier=dossier,
            bull_memory_str="First research round.",
            bear_memory_str="First research round.",
            executor_memory_str="First research round.",
            session_context_str="Interactive research memo.",
            current_position_str="FLAT",
            equity=100000.0,
            buying_power=90000.0,
            open_count=0,
            max_pos=5
        )
        decision = debate_res.get("decision", {})
        print(f"Chief Judge Action: {decision.get('action', 'HOLD')}")
        print(f"Suggested Allocation: {decision.get('allocation_pct', 10.0)}%")
        print(f"Stop Loss: ${decision.get('stop_loss', 0.0):.2f} | Take Profit: ${decision.get('take_profit', 0.0):.2f}")
        print(f"Reasoning: {decision.get('reasoning', '')}\n")

        # 5. Hallucination Guard Verification
        transcript_text = "\n".join([f"{t.get('agent')}: {t.get('argument')}" for t in debate_res.get("transcript", [])])
        is_valid, violations = FinGPTHallucinationGuard.verify_argument(transcript_text, dossier)
        if is_valid:
            print(f"🛡️ [FINGPT HALLUCINATION GUARD]: 100% Grounded. Zero numerical discrepancies detected.")
        else:
            print(f"⚠️ [FINGPT HALLUCINATION GUARD]: Notice: {violations}")

    print(f"\n=======================================================")
    print(f"✅ FinGPT Research Completed Successfully.")
    print(f"=======================================================\n")


if __name__ == "__main__":
    main()
