"""Unit tests for the backtest harness.

These tests are the guardrail against silent correctness bugs. Everything here
uses a handcrafted 20-row price series and hand-calculated expected PnLs so a
regression in the harness math produces a loud failure with a specific diff.
"""
from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from polymarket_opp.backtest.harness import (
    HarnessConfig,
    assert_no_lookahead,
    run_backtest,
)


# --------------------------------------------------------------------------- fixtures

def _base_ts() -> pd.Timestamp:
    return pd.Timestamp("2026-01-01 00:00:00", tz="UTC")


def _linear_price_history(market_id: str = "M1") -> pd.DataFrame:
    """20 hourly observations, price rises linearly from 0.40 to 0.59."""
    t0 = _base_ts()
    rows = [{
        "market_id": market_id,
        "timestamp": t0 + pd.Timedelta(hours=i),
        "yes_price": 0.40 + 0.01 * i,
    } for i in range(20)]
    return pd.DataFrame(rows)


def _markets_df(market_id: str = "M1", close_offset_h: int = 30) -> pd.DataFrame:
    return pd.DataFrame([{
        "market_id": market_id,
        "closed_at": _base_ts() + pd.Timedelta(hours=close_offset_h),
        "resolution": "yes",
    }])


def _signal(market_id: str, signal_hour: int, side: str = "YES", confidence: float = 1.0) -> pd.DataFrame:
    return pd.DataFrame([{
        "market_id": market_id,
        "signal_ts": _base_ts() + pd.Timedelta(hours=signal_hour),
        "side": side,
        "confidence": confidence,
        "rationale": {"test": True},
    }])


# --------------------------------------------------------------------------- input validation

def test_missing_signal_columns_raises():
    ph = _linear_price_history()
    mk = _markets_df()
    bad = pd.DataFrame([{"market_id": "M1", "signal_ts": _base_ts(), "side": "YES"}])  # missing confidence, rationale
    with pytest.raises(ValueError, match="signals missing columns"):
        run_backtest(bad, ph, mk)


def test_invalid_side_raises():
    ph = _linear_price_history()
    mk = _markets_df()
    bad = _signal("M1", 0, side="LONG")
    with pytest.raises(ValueError, match="YES or NO"):
        run_backtest(bad, ph, mk)


# --------------------------------------------------------------------------- core PnL math

def test_buy_yes_rising_price_wins_before_costs():
    """Buy YES at hour 5 (price 0.45), exit at +4h (price 0.49). Gross profit."""
    ph = _linear_price_history()
    mk = _markets_df()
    sig = _signal("M1", 5, side="YES", confidence=1.0)
    cfg = HarnessConfig(fee_bps_per_side=0, slippage_bps_per_side=0)

    out = run_backtest(sig, ph, mk, cfg)
    row = out[out["horizon_label"] == "+4h"].iloc[0]

    assert pd.isna(row["skipped_reason"])
    assert row["entry_price_raw"] == pytest.approx(0.45)
    assert row["exit_price_raw"] == pytest.approx(0.49)
    # With zero costs: pnl_pct = (0.49 - 0.45) / 0.45
    expected_pct = (0.49 - 0.45) / 0.45
    assert row["pnl_pct"] == pytest.approx(expected_pct, rel=1e-9)


def test_buy_no_on_rising_price_loses_before_costs():
    """Buy NO (= 1 - YES) when YES is rising: NO price falls, we lose."""
    ph = _linear_price_history()
    mk = _markets_df()
    sig = _signal("M1", 5, side="NO", confidence=1.0)
    cfg = HarnessConfig(fee_bps_per_side=0, slippage_bps_per_side=0)

    out = run_backtest(sig, ph, mk, cfg)
    row = out[out["horizon_label"] == "+4h"].iloc[0]

    assert row["entry_price_raw"] == pytest.approx(1 - 0.45)  # 0.55
    assert row["exit_price_raw"] == pytest.approx(1 - 0.49)   # 0.51
    assert row["pnl_pct"] < 0


def test_costs_eat_into_pnl():
    """With 2% fee + 0.5pp slippage per side, a 4pp raw gain shrinks."""
    ph = _linear_price_history()
    mk = _markets_df()
    sig = _signal("M1", 5, side="YES", confidence=1.0)

    gross = run_backtest(sig, ph, mk, HarnessConfig(fee_bps_per_side=0, slippage_bps_per_side=0))
    net = run_backtest(sig, ph, mk, HarnessConfig(fee_bps_per_side=200, slippage_bps_per_side=50))

    g = gross[gross["horizon_label"] == "+4h"].iloc[0]
    n = net[net["horizon_label"] == "+4h"].iloc[0]
    assert n["pnl_pct"] < g["pnl_pct"]
    # Entry net should be higher than raw (buying is more expensive after costs)
    assert n["entry_price_net"] > n["entry_price_raw"]
    # Exit net should be lower than raw (selling receives less after costs)
    assert n["exit_price_net"] < n["exit_price_raw"]


# --------------------------------------------------------------------------- edge cases

def test_signal_with_no_prior_price_is_skipped():
    """Signal fires at hour -1, before any price observation."""
    ph = _linear_price_history()
    mk = _markets_df()
    sig = pd.DataFrame([{
        "market_id": "M1",
        "signal_ts": _base_ts() - pd.Timedelta(hours=1),
        "side": "YES",
        "confidence": 0.5,
        "rationale": {},
    }])
    out = run_backtest(sig, ph, mk)
    # Single skipped row for the whole signal (no horizons attempted)
    assert (out["skipped_reason"] == "no_entry_price").all()
    assert len(out) == 1


def test_exit_past_close_is_skipped_when_required():
    """Signal at hour 28 with close at hour 30 — +4h exit is past close."""
    ph = _linear_price_history()  # only goes to hour 19 so +4h has no observation anyway
    # Extend to cover the signal time
    extra = pd.DataFrame([
        {"market_id": "M1", "timestamp": _base_ts() + pd.Timedelta(hours=h), "yes_price": 0.59}
        for h in range(20, 31)
    ])
    ph = pd.concat([ph, extra], ignore_index=True)
    mk = _markets_df(close_offset_h=30)
    sig = _signal("M1", 28, side="YES")

    out = run_backtest(sig, ph, mk)
    h4 = out[out["horizon_label"] == "+4h"].iloc[0]
    assert h4["skipped_reason"] == "exit_past_close"
    # +1h should still be valid (28 + 1 = 29 <= 30)
    h1 = out[out["horizon_label"] == "+1h"].iloc[0]
    assert pd.isna(h1["skipped_reason"])


def test_resolution_exit_uses_close_price():
    """Exit at resolution should use the last observation at or before closed_at."""
    ph = _linear_price_history()
    mk = _markets_df(close_offset_h=10)  # close before the full series ends
    sig = _signal("M1", 2, side="YES")

    out = run_backtest(sig, ph, mk, HarnessConfig(fee_bps_per_side=0, slippage_bps_per_side=0))
    res = out[out["horizon_label"] == "resolution"].iloc[0]
    # Last obs at or before hour 10 is hour 10 → price 0.50
    assert res["exit_price_raw"] == pytest.approx(0.50)


def test_unknown_market_is_skipped():
    ph = _linear_price_history()
    mk = _markets_df()
    sig = _signal("MISSING", 5)
    out = run_backtest(sig, ph, mk)
    assert (out["skipped_reason"] == "no_price_history").all()


def test_entry_uses_last_prior_observation_not_future():
    """Signal at hour 5.5 (between obs) should use hour 5's price, not hour 6's.

    This is the single most important no-look-ahead guarantee.
    """
    ph = _linear_price_history()
    mk = _markets_df()
    sig = pd.DataFrame([{
        "market_id": "M1",
        "signal_ts": _base_ts() + pd.Timedelta(hours=5, minutes=30),
        "side": "YES",
        "confidence": 1.0,
        "rationale": {},
    }])
    out = run_backtest(sig, ph, mk, HarnessConfig(fee_bps_per_side=0, slippage_bps_per_side=0))
    row = out[out["horizon_label"] == "+1h"].iloc[0]
    assert row["entry_price_raw"] == pytest.approx(0.45)  # hour 5, NOT hour 6 (0.46)


# --------------------------------------------------------------------------- sizing

def test_confidence_scales_notional():
    ph = _linear_price_history()
    mk = _markets_df()
    low = _signal("M1", 5, confidence=0.0)
    high = _signal("M1", 5, confidence=1.0)
    cfg = HarnessConfig()
    out_low = run_backtest(low, ph, mk, cfg)
    out_high = run_backtest(high, ph, mk, cfg)
    l_notional = out_low[out_low["horizon_label"] == "+1h"].iloc[0]["notional_usd"]
    h_notional = out_high[out_high["horizon_label"] == "+1h"].iloc[0]["notional_usd"]
    assert h_notional > l_notional


# --------------------------------------------------------------------------- no-lookahead enforcement

def test_lookahead_assertion_catches_violation():
    sig = _signal("M1", 5)
    # Feature computation used data from hour 10, but claims signal fired at hour 5.
    feat_max = {"M1": _base_ts() + pd.Timedelta(hours=10)}
    with pytest.raises(AssertionError, match="look-ahead"):
        assert_no_lookahead(sig, feat_max)


def test_lookahead_assertion_passes_clean_signal():
    sig = _signal("M1", 5)
    feat_max = {"M1": _base_ts() + pd.Timedelta(hours=5)}
    assert_no_lookahead(sig, feat_max)  # no raise
