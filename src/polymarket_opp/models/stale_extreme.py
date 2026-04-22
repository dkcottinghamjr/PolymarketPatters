"""Stale extreme: prices pinned at 95%+ or 5%- that still see volume revert.

Theory: when a market is >= 95% YES (or <= 5%) but still has meaningful
volume and non-trivial time until close, contrarian flow tends to drag the
price toward the middle. The market has effectively priced the outcome as
near-certain, but residual uncertainty + hedging demand creates reversion.

Signal: toward the middle.
  - price >= 0.95 → signal NO
  - price <= 0.05 → signal YES
"""
from __future__ import annotations

from typing import Any

import numpy as np
import pandas as pd

from .base import Model, ModelInputs, SIGNAL_COLUMNS


class StaleExtremeModel(Model):
    name = "stale_extreme"
    version = "0.1"

    def __init__(
        self,
        *,
        high_threshold: float = 0.95,
        low_threshold: float = 0.05,
        min_hours_until_close: float = 12.0,
        min_recent_volume_usd: float = 500.0,
        recent_window_hours: float = 24.0,
        signal_cooldown_hours: float = 24.0,
    ) -> None:
        self.high_threshold = high_threshold
        self.low_threshold = low_threshold
        self.min_hours_until_close = min_hours_until_close
        self.min_recent_volume_usd = min_recent_volume_usd
        self.recent_window_hours = recent_window_hours
        self.signal_cooldown_hours = signal_cooldown_hours

    def describe(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "version": self.version,
            "theory": (
                "Extreme prices (>=95% or <=5%) that still see meaningful "
                "volume with non-trivial time until close attract contrarian "
                "flow that drags price toward the middle."
            ),
            "params": {
                "high_threshold": self.high_threshold,
                "low_threshold": self.low_threshold,
                "min_hours_until_close": self.min_hours_until_close,
                "min_recent_volume_usd": self.min_recent_volume_usd,
                "recent_window_hours": self.recent_window_hours,
                "signal_cooldown_hours": self.signal_cooldown_hours,
            },
        }

    def generate_signals(self, inputs: ModelInputs) -> pd.DataFrame:
        ph = inputs.price_history
        mk = inputs.markets.set_index("market_id")
        if ph.empty:
            return self.empty_signals()

        has_volume = "volume_since_last_obs" in ph.columns
        out: list[dict[str, Any]] = []

        for market_id, g in ph.sort_values("timestamp").groupby("market_id", sort=False):
            if market_id not in mk.index:
                continue
            closed_at = mk.loc[market_id, "closed_at"]
            g = g.reset_index(drop=True)

            ts = g["timestamp"].to_numpy()
            px = g["yes_price"].to_numpy()
            vol = g["volume_since_last_obs"].fillna(0).to_numpy() if has_volume else None

            last_signal_ts: pd.Timestamp | None = None

            for i in range(len(g)):
                t_now = pd.Timestamp(ts[i])
                if not pd.isna(closed_at):
                    hours_until_close = (closed_at - t_now).total_seconds() / 3600
                    if hours_until_close < self.min_hours_until_close:
                        continue

                # cooldown
                if last_signal_ts is not None and (t_now - last_signal_ts).total_seconds() / 3600 < self.signal_cooldown_hours:
                    continue

                p = float(px[i])
                # check recent volume (if we have it)
                if has_volume:
                    window_start = t_now - pd.Timedelta(hours=self.recent_window_hours)
                    mask = (g["timestamp"] >= window_start) & (g["timestamp"] <= t_now)
                    recent_vol = float(vol[mask.to_numpy()].sum())
                    if recent_vol < self.min_recent_volume_usd:
                        continue
                else:
                    recent_vol = float("nan")

                if p >= self.high_threshold:
                    side = "NO"
                elif p <= self.low_threshold:
                    side = "YES"
                else:
                    continue

                extremity = max(p - self.high_threshold, self.low_threshold - p, 0.0)
                confidence = float(min(1.0, 0.5 + extremity * 5))  # 0.5 baseline, caps at ~1 for 1-p=0 or p=0

                out.append({
                    "market_id": market_id,
                    "signal_ts": t_now if t_now.tzinfo else t_now.tz_localize("UTC"),
                    "side": side,
                    "confidence": confidence,
                    "rationale": {
                        "price_at_signal": round(p, 4),
                        "recent_volume_usd": round(recent_vol, 2) if has_volume else None,
                        "hours_until_close": round((closed_at - t_now).total_seconds() / 3600, 2) if not pd.isna(closed_at) else None,
                    },
                })
                last_signal_ts = t_now

        if not out:
            return self.empty_signals()
        return pd.DataFrame(out, columns=list(SIGNAL_COLUMNS))
