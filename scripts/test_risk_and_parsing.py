import tempfile
import shutil
from pathlib import Path
from src.sim.sim_broker import SimulationBroker
from src.sim.adversarial_debate import extract_json_object

def test_parsing():
    t1 = '''```json
{
  "action": "BUY",
  "allocation_pct": 10.0,
  "stop_loss": 165.0,
  "take_profit": 180.0,
  "confidence": 85,
  "reasoning": "Bullish breakout"
}
```'''
    p1 = extract_json_object(t1)
    assert p1 is not None, "Failed to parse standard json inside fences"
    assert p1["action"] == "BUY"
    assert p1["stop_loss"] == 165.0

    t2 = '''Here is my decision:
"action": "SHORT",
"allocation_pct": 10.0,
"stop_loss": 295.0,
"take_profit": 270.0,
"confidence": 80,
"reasoning": "Bearish breakdown below VWAP"'''
    p2 = extract_json_object(t2)
    assert p2 is not None, "Failed regex recovery"
    assert p2["action"] == "SHORT"
    assert p2["stop_loss"] == 295.0

    t3 = '''{{
  "action": "BUY",
  "allocation_pct": 10.0,
  "stop_loss": 52.85,
  "take_profit": 58.0,
  "confidence": 80
}}'''
    p3 = extract_json_object(t3)
    assert p3 is not None, "Failed double braces"
    assert p3["action"] == "BUY"

    print("✅ All JSON parsing tests passed!")

def test_broker_risk():
    tmp_dir = Path(tempfile.mkdtemp())
    try:
        broker = SimulationBroker(run_dir=tmp_dir, initial_capital=100000.0)

        # Long order with too wide stop loss (attempted -10% stop loss)
        fill = broker.execute_decision(
            sym="NVDA",
            action="BUY",
            market_price=165.0,
            allocation_pct=10.0,
            stop_loss=148.0,  # 148 is -10.3%, must be clamped to 3%!
            take_profit=175.0,
            atr_14=4.0,
            rationale="Test",
            ts="2026-11-23 09:30",
            current_prices={"NVDA": 165.0}
        )
        pos = broker.positions["NVDA"]
        print(f"NVDA BUY fill price: {pos['entry_price']} | Stop: {pos['stop_loss']} | Target: {pos['take_profit']}")

        # Max risk must be clamped to max 3.0%
        assert pos["stop_loss"] >= round(pos["entry_price"] * 0.97, 2), f"Stop was {pos['stop_loss']}, should be >= {round(pos['entry_price'] * 0.97, 2)}"
        
        # Min reward:risk must be at least 2:1
        risk = pos["entry_price"] - pos["stop_loss"]
        reward = pos["take_profit"] - pos["entry_price"]
        ratio = reward / risk
        print(f"Risk: ${risk:.2f} | Reward: ${reward:.2f} | Ratio: {ratio:.2f}:1")
        assert ratio >= 1.99, f"Reward:risk ratio was {ratio:.2f}:1, expected >= 2.0:1"

        # Test Trailing Stop: Simulate price moving up by +2.5% then falling back
        import pandas as pd
        # Bar 1: Price rallies to 169.50 (+2.7% gain)
        # Bar 2: Price pulls back to 165.20
        idx1 = pd.Timestamp("2026-11-23 09:35", tz="America/New_York")
        idx2 = pd.Timestamp("2026-11-23 09:40", tz="America/New_York")
        df_bars = pd.DataFrame([
            {"Open": 165.10, "High": 169.50, "Low": 165.05, "Close": 169.00, "Volume": 100000},
            {"Open": 168.90, "High": 169.00, "Low": 165.20, "Close": 165.30, "Volume": 50000}
        ], index=[idx1, idx2])

        hits = broker.process_intrabar_brackets({"NVDA": df_bars})
        assert len(hits) == 1, f"Expected 1 bracket hit, got {len(hits)}"
        hit = hits[0]
        print(f"Trailing Stop Triggered: Action={hit['action']} Price=${hit['price']:.2f} PnL=${hit['realized_pnl']:+.2f} ({hit['pnl_pct']:+.2f}%) | {hit['rationale']}")
        assert hit["realized_pnl"] > 0, "Trailing stop should lock in positive profit!"
        assert "STOP-LOSS TRIGGERED" in hit["rationale"] or "SL" in hit["rationale"]

        print("✅ Trailing stop profit protection verified!")
        print("✅ Broker risk and bracket clamps verified!")
    finally:
        shutil.rmtree(tmp_dir)

if __name__ == "__main__":
    test_parsing()
    test_broker_risk()
