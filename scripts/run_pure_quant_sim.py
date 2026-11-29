#!/usr/bin/env python3
"""
Autonomous Pure Quantitative (No-LLM) Rule-Based Fast-Forward Simulation.
Implements the exact user strategy:
- Movement score > 70
- BUY when: up_score > 70 AND down_score < 30 (2:1 Reward:Risk)
- SHORT when: up_score < 30 AND down_score > 70 (2:1 Reward:Risk)
- Intrabar 5m bracket execution with trailing stop profit protection.
- Runs without any LLM API dependencies over the historical window.
"""

import json
from datetime import datetime, time as dt_time
from pathlib import Path
from zoneinfo import ZoneInfo
from typing import Dict, Any, List

from src.sim.historical_store import HistoricalMarketStore
from src.sim.sim_broker import SimulationBroker

NY_TZ = ZoneInfo("America/New_York")


def run_pure_quant_backtest(
    run_id: str = "pure_quant_5d_sim",
    start_date: str = "2026-11-19",
    end_date: str = "2026-11-25",
    initial_capital: float = 100000.0,
    min_movement_score: float = 70.0,
    up_threshold: float = 70.0,
    down_threshold: float = 30.0,
    allocation_pct: float = 10.0
):
    run_dir = Path("data/sim_runs") / run_id
    run_dir.mkdir(parents=True, exist_ok=True)

    broker = SimulationBroker(run_dir=run_dir, initial_capital=initial_capital)
    symbols = ["NVDA", "AAPL", "MSFT", "TSLA", "AMZN", "META", "GOOGL", "AMD"]
    store = HistoricalMarketStore(symbols=symbols)
    store.prepare_universe()

    trading_days = store.get_trading_days(start_date=start_date, end_date=end_date)
    print(f"=== STARTING PURE QUANTITATIVE BACKTEST [{run_id}] ===")
    print(f"Trading Days: {[d.strftime('%Y-%m-%d') for d in trading_days]} ({len(trading_days)} days)")
    print(f"Strategy Rules:")
    print(f"  - Movement Score Threshold: >= {min_movement_score}")
    print(f"  - BUY Trigger:  Up > {up_threshold} and Down < {down_threshold} (2:1 Reward:Risk)")
    print(f"  - SHORT Trigger: Up < {down_threshold} and Down > {up_threshold} (2:1 Reward:Risk)")
    print(f"  - Capital: ${initial_capital:,.2f} | Max Risk Cap: 3.0% | Trailing Stops: Enabled")
    print("=" * 65)

    first_open_dt = datetime.combine(trading_days[0], dt_time(9, 30), tzinfo=NY_TZ)
    spy_start_price = store.get_mark_to_market_price("SPY", first_open_dt)

    for day_idx, trade_day in enumerate(trading_days, start=1):
        d_str = trade_day.strftime("%Y-%m-%d")
        print(f"\n>>> TRADING DAY {day_idx}/{len(trading_days)}: {d_str} (Equity: ${broker.cash:,.2f})")

        checkpoints = store.get_hourly_checkpoints(trade_day)
        prev_cp_dt = None

        for cp_dt in checkpoints:
            cp_label = cp_dt.strftime("%Y-%m-%d %H:%M")

            # 1. Check intrabar Stop-Loss / Take-Profit over [prev_cp_dt, cp_dt)
            if prev_cp_dt is not None and broker.positions:
                bar_windows = {
                    s: store.get_bar_window(s, prev_cp_dt, cp_dt)
                    for s in list(broker.positions.keys())
                }
                bracket_hits = broker.process_intrabar_brackets(bar_windows)
                for hit in bracket_hits:
                    print(f"  🎯 [BRACKET HIT {hit['time']}] {hit['action']} {hit['quantity']} {hit['symbol']} @ ${hit['price']:.2f} | PnL=${hit['realized_pnl']:+.2f} ({hit['pnl_pct']:+.2f}%) | {hit['rationale']}")
            prev_cp_dt = cp_dt

            # 2. Dynamic S&P 500 Movement Ranking
            top_movers = store.rank_universe_by_movement_score(cp_dt, top_n=25, is_premarket=False)

            # 3. Active Position Review (Exit if catalyst decayed)
            for pos_sym in list(broker.positions.keys()):
                dossier = store.build_point_in_time_dossier(pos_sym, cp_dt, is_premarket=False)
                sc = dossier["catalyst_scores"]
                pos = broker.positions[pos_sym]
                sq = pos["signed_qty"]
                u_sc = float(sc.get("up_score", 50.0))
                d_sc = float(sc.get("down_score", 50.0))
                cur_p = float(dossier["quote"]["price"])

                if sq > 0 and (d_sc >= 65.0 or u_sc < 40.0):
                    ev = broker._close_position_exact(
                        pos_sym, cur_p,
                        f"Quant Exit: Bullish catalyst decayed (Up={u_sc:.1f}, Down={d_sc:.1f})",
                        cp_label
                    )
                    print(f"  🔻 [QUANT EXIT {cp_label}] SELL {ev['quantity']} {pos_sym} @ ${cur_p:.2f} | PnL=${ev['realized_pnl']:+.2f} ({ev['pnl_pct']:+.2f}%)")
                elif sq < 0 and (u_sc >= 65.0 or d_sc < 40.0):
                    ev = broker._close_position_exact(
                        pos_sym, cur_p,
                        f"Quant Exit: Bearish catalyst decayed (Down={d_sc:.1f}, Up={u_sc:.1f})",
                        cp_label
                    )
                    print(f"  🔺 [QUANT EXIT {cp_label}] COVER {ev['quantity']} {pos_sym} @ ${cur_p:.2f} | PnL=${ev['realized_pnl']:+.2f} ({ev['pnl_pct']:+.2f}%)")

            # 4. Evaluate New Trade Candidates
            for m in top_movers:
                sym = m["symbol"]
                m_score = m["movement_score"]
                if m_score < min_movement_score:
                    continue

                dossier = store.build_point_in_time_dossier(sym, cp_dt, is_premarket=False)
                sc = dossier["catalyst_scores"]
                up_sc = float(sc.get("up_score", 50.0))
                down_sc = float(sc.get("down_score", 50.0))
                mov_prob = float(sc.get("movement_probability_score", m_score))
                cur_p = float(dossier["quote"]["price"])
                atr = float(dossier["technicals"]["atr"])

                if cur_p <= 0:
                    continue

                # Effective movement score
                eff_mov = max(m_score, mov_prob)
                if eff_mov < min_movement_score:
                    continue

                # BUY Condition: Mov >= 70, Up > 70, Down < 30
                if up_sc >= up_threshold and down_sc <= down_threshold:
                    if sym not in broker.positions:
                        # 2:1 Reward:Risk setup
                        stop_dist = max(round(atr * 1.25, 2), round(cur_p * 0.018, 2))
                        max_risk = round(cur_p * 0.030, 2)
                        stop_dist = min(stop_dist, max_risk)
                        sl = round(cur_p - stop_dist, 2)
                        tp = round(cur_p + 2.0 * stop_dist, 2)  # 2:1 Reward:Risk

                        current_prices = {s: store.get_mark_to_market_price(s, cp_dt) for s in broker.positions}
                        current_prices[sym] = cur_p
                        res = broker.execute_decision(
                            sym=sym,
                            action="BUY",
                            market_price=cur_p,
                            allocation_pct=allocation_pct,
                            stop_loss=sl,
                            take_profit=tp,
                            atr_14=atr,
                            rationale=f"Pure Quant BUY: Mov={eff_mov:.1f}>={min_movement_score}, Up={up_sc:.1f}>={up_threshold}, Down={down_sc:.1f}<={down_threshold}. 2:1 R:R (SL=${sl:.2f}, TP=${tp:.2f})",
                            ts=cp_label,
                            current_prices=current_prices
                        )
                        if res.get("status") == "FILLED":
                            print(f"  🟢 [QUANT FILL {cp_label}] BUY {res['quantity']} {sym} @ ${res['price']:.2f} (SL=${res['stop_loss']:.2f}, TP=${res['take_profit']:.2f}) | Mov={eff_mov:.1f}, Up={up_sc:.1f}, Dn={down_sc:.1f}")

                # SHORT Condition: Mov >= 70, Up < 30, Down > 70
                elif down_sc >= up_threshold and up_sc <= down_threshold:
                    if sym not in broker.positions:
                        # 2:1 Reward:Risk setup
                        stop_dist = max(round(atr * 1.25, 2), round(cur_p * 0.018, 2))
                        max_risk = round(cur_p * 0.030, 2)
                        stop_dist = min(stop_dist, max_risk)
                        sl = round(cur_p + stop_dist, 2)
                        tp = round(cur_p - 2.0 * stop_dist, 2)  # 2:1 Reward:Risk

                        current_prices = {s: store.get_mark_to_market_price(s, cp_dt) for s in broker.positions}
                        current_prices[sym] = cur_p
                        res = broker.execute_decision(
                            sym=sym,
                            action="SHORT",
                            market_price=cur_p,
                            allocation_pct=allocation_pct,
                            stop_loss=sl,
                            take_profit=tp,
                            atr_14=atr,
                            rationale=f"Pure Quant SHORT: Mov={eff_mov:.1f}>={min_movement_score}, Down={down_sc:.1f}>={up_threshold}, Up={up_sc:.1f}<={down_threshold}. 2:1 R:R (SL=${sl:.2f}, TP=${tp:.2f})",
                            ts=cp_label,
                            current_prices=current_prices
                        )
                        if res.get("status") == "FILLED":
                            print(f"  🔴 [QUANT FILL {cp_label}] SHORT {res['quantity']} {sym} @ ${res['price']:.2f} (SL=${res['stop_loss']:.2f}, TP=${res['take_profit']:.2f}) | Mov={eff_mov:.1f}, Dn={down_sc:.1f}, Up={up_sc:.1f}")

            # Record hourly equity curve
            cur_prices_all = {s: store.get_mark_to_market_price(s, cp_dt) for s in broker.positions}
            broker.record_equity_point(cp_label, cur_prices_all)

        # EOD intrabar brackets check over [15:30, 16:00]
        eod_dt = datetime.combine(trade_day, dt_time(16, 0), tzinfo=NY_TZ)
        if broker.positions:
            last_cp = checkpoints[-1]
            bar_windows = {s: store.get_bar_window(s, last_cp, eod_dt) for s in list(broker.positions.keys())}
            eod_hits = broker.process_intrabar_brackets(bar_windows)
            for hit in eod_hits:
                print(f"  🎯 [EOD BRACKET HIT {hit['time']}] {hit['action']} {hit['quantity']} {hit['symbol']} @ ${hit['price']:.2f} | PnL=${hit['realized_pnl']:+.2f}")

        eod_prices = {s: store.get_mark_to_market_price(s, eod_dt) for s in broker.positions}
        day_eq = broker.record_equity_point(f"{d_str} 16:00", eod_prices)
        print(f"  >>> EOD {d_str} Equity: ${day_eq:,.2f} | Realized PnL: ${broker.realized_pnl:+,.2f} | Open Positions: {len(broker.positions)}")

    # Final closeout of remaining open positions at final close
    final_dt = datetime.combine(trading_days[-1], dt_time(16, 0), tzinfo=NY_TZ)
    final_ts_str = f"{trading_days[-1].strftime('%Y-%m-%d')} 16:00"
    for pos_sym in list(broker.positions.keys()):
        p_close = store.get_mark_to_market_price(pos_sym, final_dt)
        ev = broker._close_position_exact(
            pos_sym, p_close,
            f"End-of-Simulation Closeout @ ${p_close:.2f}",
            final_ts_str
        )
        print(f"  🏁 [FINAL CLOSEOUT] {ev['action']} {ev['quantity']} {pos_sym} @ ${p_close:.2f} | PnL=${ev['realized_pnl']:+.2f} ({ev['pnl_pct']:+.2f}%)")

    final_prices = {s: store.get_mark_to_market_price(s, final_dt) for s in ["SPY"]}
    spy_end_price = store.get_mark_to_market_price("SPY", final_dt)
    report = broker.compute_performance_report(final_prices, spy_start_price, spy_end_price)
    report["run_id"] = run_id
    report["trading_days"] = [d.strftime("%Y-%m-%d") for d in trading_days]

    with open(run_dir / "simulation_report.json", "w", encoding="utf-8") as f:
        json.dump(report, f, indent=2)

    print("\n" + "=" * 65)
    print("        PURE QUANTITATIVE BACKTEST FINAL REPORT")
    print("=" * 65)
    print(f"Initial Capital:      ${report['initial_capital']:,.2f}")
    print(f"Final Equity (Cash):  ${report['final_equity']:,.2f}")
    print(f"Total Net Return:     {report['total_return_pct']:+.2f}% (PnL: ${report['realized_pnl']:+,.2f})")
    print(f"Benchmark SPY Return: {report['benchmark_spy_pct']:+.2f}%")
    print(f"Alpha vs SPY:         {report['alpha_vs_spy_pct']:+.2f}%")
    print(f"Total Closed Trades:  {report['closed_trades']}")
    print(f"Win Rate:             {report['win_rate_pct']:.1f}%")
    print(f"Profit Factor:        {report['profit_factor']:.2f}")
    print(f"Max Drawdown:         {report['max_drawdown_pct']:.2f}%")
    print(f"Long PnL:             ${report['long_pnl']:+,.2f} ({report['long_trades_closed']} trades)")
    print(f"Short PnL:            ${report['short_pnl']:+,.2f} ({report['short_trades_closed']} trades)")
    print("=" * 65)

    return report


if __name__ == "__main__":
    run_pure_quant_backtest()
