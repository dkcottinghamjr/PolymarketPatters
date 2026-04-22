"""Base-rate fair price: compare market price to a crude base-rate estimate.

Theory: sports markets with identifiable base rates (e.g., "home team wins
~54% of NFL games," "favorites by 3+ points cover X%") drift away from the
base rate on narrative but eventually snap back. Any deviation >= threshold
is a signal toward the base-rate price.

This is the most data-hungry of the five models — it needs real event
metadata (home/away, favorite/underdog, game state). For Phase 1 we start
with the simplest honest version: per-league "any team wins" ≈ 50% base
rate, plus an optional override dictionary keyed by (category, subcategory).
The fair-price table will be fleshed out during API reconnaissance when we
see what the Gamma event payload actually carries.
"""
from __future__ import annotations

from typing import Any

import numpy as np
import pandas as pd

from .base import Model, ModelInputs, SIGNAL_COLUMNS


# Placeholder base rates by league. Refine during reconnaissance / after
# we know what event metadata is available (home/away splits, pitcher
# handedness, spread, etc.). Keep the defaults honest: pure coin-flip
# where we have nothing better.
DEFAULT_BASE_RATES: dict[str, float] = {
    "nfl": 0.50,
    "nba": 0.50,
    "mlb": 0.50,
    "nhl": 0.50,
    "soccer": 0.50,
    "college": 0.50,
    "other": 0.50,
}


class BaseRateFairPriceModel(Model):
    name = "base_rate_fair_price"
    version = "0.1"

    def __init__(
        self,
        *,
        deviation_threshold: float = 0.10,
        base_rates: dict[str, float] | None = None,
        signal_cooldown_hours: float = 12.0,
        min_hours_until_close: float = 6.0,
    ) -> None:
        self.deviation_threshold = deviation_threshold
        self.base_rates = dict(DEFAULT_BASE_RATES, **(base_rates or {}))
        self.signal_cooldown_hours = signal_cooldown_hours
        self.min_hours_until_close = min_hours_until_close

    def describe(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "version": self.version,
            "theory": (
                "Sports markets deviate from base rates on narrative; deviations "
                "revert to fair price. Signal toward fair price when "
                "|market - fair| >= threshold."
            ),
            "params": {
                "deviation_threshold": self.deviation_threshold,
                "base_rates": self.base_rates,
                "signal_cooldown_hours": self.signal_cooldown_hours,
                "min_hours_until_close": self.min_hours_until_close,
            },
            "caveats": (
                "Placeholder base rates are 50% for every league. Real base "
                "rates require event metadata (home/away, favorite/underdog). "
                "Replace during API reconnaissance."
            ),
        }

    def generate_signals(self, inputs: ModelInputs) -> pd.DataFrame:
        ph = inputs.price_history
        mk = inputs.markets.set_index("market_id")
        if ph.empty:
            return self.empty_signals()

        out: list[dict[str, Any]] = []
        for market_id, g in ph.sort_values("timestamp").groupby("market_id", sort=False):
            if market_id not in mk.index:
                continue
            category = str(mk.loc[market_id].get("category") or "other")
            fair = self.base_rates.get(category, 0.50)
            closed_at = mk.loc[market_id, "closed_at"]

            g = g.reset_index(drop=True)
            last_signal_ts: pd.Timestamp | None = None

            for i in range(len(g)):
                t_now = g["timestamp"].iloc[i]
                if not pd.isna(closed_at):
                    hours_until_close = (closed_at - t_now).total_seconds() / 3600
                    if hours_until_close < self.min_hours_until_close:
                        continue

                if last_signal_ts is not None and (t_now - last_signal_ts).total_seconds() / 3600 < self.signal_cooldown_hours:
                    continue

                p = float(g["yes_price"].iloc[i])
                deviation = p - fair
                if abs(deviation) < self.deviation_threshold:
                    continue

                # Signal toward fair: if p > fair by threshold, signal NO (price too high).
                side = "NO" if deviation > 0 else "YES"
                confidence = float(min(1.0, abs(deviation) / (self.deviation_threshold * 3)))

                out.append({
                    "market_id": market_id,
                    "signal_ts": t_now if t_now.tzinfo else t_now.tz_localize("UTC"),
                    "side": side,
                    "confidence": confidence,
                    "rationale": {
                        "category": category,
                        "fair_price": fair,
                        "market_price": round(p, 4),
                        "deviation_pp": round(deviation, 4),
                    },
                })
                last_signal_ts = t_now

        if not out:
            return self.empty_signals()
        return pd.DataFrame(out, columns=list(SIGNAL_COLUMNS))
