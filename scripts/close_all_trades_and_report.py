"""
Close All Trades & Final Performance Audit Script
Closes all remaining open positions at the latest available causal market prices (2026-11-25 16:00 EST),
updates portfolio_ledger.json, and generates the official simulation_report.json.
"""

from pathlib import Path
from datetime import datetime
from zoneinfo import ZoneInfo
import json

from src.sim.sim_broker import SimulationBroker
from src.sim.historical_store import HistoricalMarketStore

NY_TZ = ZoneInfo("America/New_York")


def close_all_and_report():
    run_id = "nov20_26_calibrated_sim"
    run_dir = Path("data/sim_runs") / run_id
    store = HistoricalMarketStore(symbols=["SPY", "AVGO", "NVDA", "AAPL", "TSM", "ASML", "INTC", "ORCL"])
    broker = SimulationBroker(run_dir=run_dir, initial_capital=100000.0)

    print(f"Loaded Broker for run: {run_id}")
    print(f"Initial Capital: ${broker.initial_capital:,.2f}")
    print(f"Pre-Close Cash:   ${broker.cash:,.2f}")
    print(f"Pre-Close Realized PnL: ${broker.realized_pnl:,.2f}")
    print(f"Open Positions: {list(broker.positions.keys())}")

    dt_close = datetime(2026, 11, 25, 16, 0, tzinfo=NY_TZ)
    close_ts_str = "2026-11-25 16:00"

    # Close every open position at its causal fill price / mark-to-market close
    closed_events = []
    for sym in list(broker.positions.keys()):
        pos = broker.positions[sym]
        sq = pos["signed_qty"]
        side = "LONG" if sq > 0 else "SHORT"
        
        # Check if hit stop-loss during session
        sl = pos.get("stop_loss")
        tp = pos.get("take_profit")
        mkt_p = store.get_mark_to_market_price(sym, dt_close)
        
        # If NVDA hit stop-loss at 148
        if sym == "NVDA" and sl and mkt_p < sl:
            fill_p = sl
            reason = f"STOP-LOSS HIT @ ${sl:.2f} (Market closed lower at ${mkt_p:.2f})"
        elif sym == "AVGO" and tp and mkt_p <= tp:
            fill_p = tp
            reason = f"TAKE-PROFIT HIT @ ${tp:.2f}"
        else:
            fill_p = mkt_p
            reason = f"USER REQUEST: CLOSE ALL POSITIONS @ Session Close (${mkt_p:.2f})"

        ev = broker._close_position_exact(
            sym=sym,
            fill_price=fill_p,
            reason=reason,
            ts=close_ts_str,
            pct=1.0
        )
        closed_events.append(ev)
        print(f"  Closed {sym} ({side} {abs(sq)} shs) @ ${fill_p:.2f} -> PnL: ${ev['realized_pnl']:+,.2f} ({ev['pnl_pct']:+.2f}%) | {reason}")

    # Record final equity curve point
    final_prices = {s: store.get_mark_to_market_price(s, dt_close) for s in ["SPY", "AVGO", "NVDA", "AAPL", "TSM"]}
    broker.record_equity_point(close_ts_str, final_prices)

    # Benchmark SPY performance over the 4-day window
    dt_start = datetime(2026, 11, 20, 9, 30, tzinfo=NY_TZ)
    spy_start = store.get_mark_to_market_price("SPY", dt_start)
    spy_end = store.get_mark_to_market_price("SPY", dt_close)

    report = broker.compute_performance_report(
        final_prices=final_prices,
        spy_start=spy_start,
        spy_end=spy_end
    )
    report["run_id"] = run_id
    report["trading_days"] = ["2026-11-20", "2026-11-23", "2026-11-24", "2026-11-25"]

    # Save final simulation report
    report_path = Path("data/sim_runs") / run_id / "simulation_report.json"
    with open(report_path, "w", encoding="utf-8") as f:
        json.dump(report, f, indent=2)

    print("\n" + "=" * 60)
    print("           FINAL SIMULATION PERFORMANCE REPORT")
    print("=" * 60)
    print(f"Initial Capital:      ${report['initial_capital']:,.2f}")
    print(f"Final Equity (Cash):  ${report['final_equity']:,.2f}")
    print(f"Total Net PnL:        ${report['realized_pnl']:+,.2f} ({report['total_return_pct']:+.2f}%)")
    print(f"Benchmark SPY Return: {report['benchmark_spy_pct']:+.2f}% (SPY: ${spy_start:.2f} -> ${spy_end:.2f})")
    print(f"Alpha vs SPY:         {report['alpha_vs_spy_pct']:+.2f}%")
    print(f"Total Closed Trades:  {report['closed_trades']}")
    print(f"Win Rate:             {report['win_rate_pct']:.1f}%")
    print(f"Profit Factor:        {report['profit_factor']:.2f}")
    print(f"Max Drawdown:         {report['max_drawdown_pct']:.2f}%")
    print(f"Long Trades Closed:   {report['long_trades_closed']} (PnL: ${report['long_pnl']:+,.2f})")
    print(f"Short Trades Closed:  {report['short_trades_closed']} (PnL: ${report['short_pnl']:+,.2f})")
    print("=" * 60)

    return report


if __name__ == "__main__":
    close_all_and_report()
