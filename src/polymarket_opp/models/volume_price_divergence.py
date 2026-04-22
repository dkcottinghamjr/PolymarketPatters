"""Volume / price divergence: high volume with stuck price — accumulation.

Theory: when 24h volume is in the top decile for a market but price has
moved <5pp in that same window, someone is taking a position without
moving the market. That's "accumulation," and directional breaks often
follow it.

Signal direction is the delicate part. The prompt says "signal in the
direction of the next price break," which is look-ahead. Honest
reinterpretation: at the moment the pattern triggers, signal in the
direction of the prior 6h *drift* (most recent minus 6h-prior), falling
back to a neutral 50/50 YES default if drift is zero. This is explicitly
documented in the rationale dict so the backtest report can pick apart
whether the signal direction is useful independent of the trigger.
"""
from __future__ import annotations

from typing import Any

import numpy as np
import pandas as pd

from .base import Model, ModelInputs, SIGNAL_COLUMNS


class VolumePriceDivergenceModel(Model):
    name = "volume_price_divergence"
    version = "0.1"

    def __init__(
        self,
        *,
        window_hours: float = 24.0,
        min_volume_percentile: float = 0.90,
        max_price_move_pp: float = 0.05,
        drift_lookback_hours: float = 6.0,
        min_price_for_signal: float = 0.05,
        max_price_for_signal: float = 0.95,
        signal_cooldown_hours: float = 24.0,
    ) -> None:
        self.window_hours = window_hours
        self.min_volume_percentile = min_volume_percentile
        self.max_price_move_pp = max_price_move_pp
        self.drift_lookback_hours = drift_lookback_hours
        self.min_price_for_signal = min_price_for_signal
        self.max_price_for_signal = max_price_for_signal
        self.signal_cooldown_hours = signal_cooldown_hours

    def describe(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "version": self.version,
            "theory": (
                "High volume + stuck price = accumulation. Direction of break "
                "is inferred from prior short-window drift (honest proxy for "
                "the prompt's 'next break' direction, which would be lookahead)."
            ),
            "params": {
                "window_hours": self.window_hours,
                "min_volume_percentile": self.min_volume_percentile,
                "max_price_move_pp": self.max_price_move_pp,
                "drift_lookback_hours": self.drift_lookback_hours,
                "min_price_for_signal": self.min_price_for_signal,
                "max_price_for_signal": self.max_price_for_signal,
                "signal_cooldown_hours": self.signal_cooldown_hours,
            },
        }

    def generate_signals(self, inputs: ModelInputs) -> pd.DataFrame:
        ph = inputs.price_history
        if ph.empty or "volume_since_last_obs" not in ph.columns:
            return self.empty_signals()

        out: list[dict[str, Any]] = []
        for market_id, g in ph.sort_values("timestamp").groupby("market_id", sort=False):
            g = g.reset_index(drop=True)
            if len(g) < 5:
                continue

            ts = g["timestamp"]
            px = g["yes_price"].to_numpy()
            vol = g["volume_since_last_obs"].fillna(0).to_numpy()

            last_signal_ts: pd.Timestamp | None = None

            for i in range(len(g)):
                t_now = ts.iloc[i]
                p_now = float(px[i])
                if not (self.min_price_for_signal <= p_now <= self.max_price_for_signal):
                    continue

                if last_signal_ts is not None and (t_now - last_signal_ts).total_seconds() / 3600 < self.signal_cooldown_hours:
                    continue

                window_start = t_now - pd.Timedelta(hours=self.window_hours)
                in_window = (ts >= window_start) & (ts <= t_now)
                if in_window.sum() < 3:
                    continue

                window_vol_total = float(vol[in_window.to_numpy()].sum())
                # Percentile of this 24h rolling sum vs all prior rolling sums for this market.
                # Approximate: compute percentile using prior obs' trailing window sums.
                # To keep this tractable (and no-lookahead), compute vs the distribution of
                # all trailing sums up to i-1.
                prior_sums = []
                for k in range(i):
                    ws = ts.iloc[k] - pd.Timedelta(hours=self.window_hours)
                    prior_sums.append(float(vol[((ts >= ws) & (ts <= ts.iloc[k])).to_numpy()].sum()))
                if not prior_sums:
                    continue
                pct = float((np.array(prior_sums) < window_vol_total).sum()) / len(prior_sums)
                if pct < self.min_volume_percentile:
                    continue

                window_prices = px[in_window.to_numpy()]
                price_range_pp = float(window_prices.max() - window_prices.min())
                if price_range_pp > self.max_price_move_pp:
                    continue

                # Drift over recent lookback
                drift_start = t_now - pd.Timedelta(hours=self.drift_lookback_hours)
                drift_mask = (ts >= drift_start) & (ts <= t_now)
                if drift_mask.sum() < 2:
                    drift = 0.0
                else:
                    dp = px[drift_mask.to_numpy()]
                    drift = float(dp[-1] - dp[0])

                side = "YES" if drift >= 0 else "NO"
                confidence = float(min(1.0, 0.3 + abs(drift) * 10 + max(0, pct - self.min_volume_percentile) * 2))

                out.append({
                    "market_id": market_id,
                    "signal_ts": t_now if t_now.tzinfo else t_now.tz_localize("UTC"),
                    "side": side,
                    "confidence": confidence,
                    "rationale": {
                        "window_volume_usd": round(window_vol_total, 2),
                        "volume_pctile": round(pct, 3),
                        "price_range_pp": round(price_range_pp, 4),
                        "recent_drift_pp": round(drift, 4),
                        "price_at_signal": round(p_now, 4),
                    },
                })
                last_signal_ts = t_now

        if not out:
            return self.empty_signals()
        return pd.DataFrame(out, columns=list(SIGNAL_COLUMNS))
