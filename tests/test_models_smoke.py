"""End-to-end smoke test: every model produces well-formed signals, every
signal survives the backtest harness without crashing.

This does NOT assert PnL — with synthetic data the PnL numbers are
meaningless. It asserts:
  - each model returns a DataFrame with the required columns
  - sides are valid
  - no model raises
  - harness consumes each model's output and returns a trades frame
"""
from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from polymarket_opp.backtest.harness import run_backtest
from polymarket_opp.models import SIGNAL_COLUMNS, load_all
from polymarket_opp.models.base import ModelInputs


def _synthetic_data(n_markets: int = 3, hours: int = 48, seed: int = 7):
    rng = np.random.default_rng(seed)
    t0 = pd.Timestamp("2026-01-01 00:00:00", tz="UTC")

    markets_rows = []
    ph_rows = []
    for m in range(n_markets):
        mid = f"M{m}"
        category = ["nfl", "nba", "mlb"][m % 3]
        closed_at = t0 + pd.Timedelta(hours=hours + 1)
        markets_rows.append({
            "market_id": mid,
            "slug": f"mkt-{m}",
            "category": category,
            "closed_at": closed_at,
            "resolution": "yes",
        })

        # random walk with the occasional jump + volume spike
        price = 0.50
        for h in range(hours):
            price += rng.normal(0, 0.01)
            if h == 10 and m == 0:
                price += 0.15  # simulate sharp up move
            if h == 30 and m == 1:
                price -= 0.12  # simulate sharp down move
            price = float(np.clip(price, 0.02, 0.98))
            vol = float(abs(rng.normal(200, 50)))
            if (h == 10 and m == 0) or (h == 30 and m == 1):
                vol *= 5  # volume spike with the move (momentum regime)
            ph_rows.append({
                "market_id": mid,
                "timestamp": t0 + pd.Timedelta(hours=h),
                "yes_price": price,
                "volume_since_last_obs": vol,
            })

    return pd.DataFrame(markets_rows), pd.DataFrame(ph_rows)


@pytest.fixture
def inputs():
    markets, ph = _synthetic_data()
    return ModelInputs(price_history=ph, markets=markets), markets, ph


def test_every_model_returns_valid_schema(inputs):
    model_inputs, _, _ = inputs
    for model in load_all():
        signals = model.generate_signals(model_inputs)
        assert set(SIGNAL_COLUMNS).issubset(signals.columns), f"{model.name} missing cols"
        if not signals.empty:
            assert set(signals["side"]).issubset({"YES", "NO"})
            assert (signals["confidence"].between(0.0, 1.0)).all()


def test_harness_consumes_every_models_signals(inputs):
    model_inputs, markets, ph = inputs
    for model in load_all():
        signals = model.generate_signals(model_inputs)
        if signals.empty:
            continue
        trades = run_backtest(signals, ph, markets)
        assert not trades.empty, f"{model.name}: harness returned no rows"
        assert "pnl_usd" in trades.columns


def test_all_models_describe(inputs):
    for model in load_all():
        desc = model.describe()
        assert "name" in desc and "theory" in desc and "params" in desc
