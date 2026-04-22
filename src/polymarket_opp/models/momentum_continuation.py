"""Momentum continuation: sharp moves on rising volume tend to continue.

The inverse of path_reversion. Theory: when a move is accompanied by
rising volume (and — if we had order book depth — rising depth on the
leading side), informed flow is driving it and the move continues.

Signal: same direction as the move.
  - YES jumped +X pp with volume in top decile  → signal YES.
  - YES dropped -X pp with volume in top decile → signal NO.

Look-ahead discipline: features use only observations <= signal_ts.
"""
from __future__ import annotations

from typing import Any

import numpy as np
import pandas as pd

from .base import Model, ModelInputs, SIGNAL_COLUMNS


class MomentumContinuationModel(Model):
    name = "momentum_continuation"
    version = "0.1"

    def __init__(
        self,
        *,
        window_hours: float = 2.0,
        price_move_threshold: float = 0.05,
        min_volume_percentile: float = 0.90,
        min_price_for_signal: float = 0.05,
        max_price_for_signal: float = 0.95,
    ) -> None:
        self.window_hours = window_hours
        self.price_move_threshold = price_move_threshold
        self.min_volume_percentile = min_volume_percentile
        self.min_price_for_signal = min_price_for_signal
        self.max_price_for_signal = max_price_for_signal

    def describe(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "version": self.version,
            "theory": (
                "Moves accompanied by rising volume reflect informed flow and "
                "tend to continue. Signal the direction of the move."
            ),
            "params": {
                "window_hours": self.window_hours,
                "price_move_threshold": self.price_move_threshold,
                "min_volume_percentile": self.min_volume_percentile,
                "min_price_for_signal": self.min_price_for_signal,
                "max_price_for_signal": self.max_price_for_signal,
            },
        }

    def generate_signals(self, inputs: ModelInputs) -> pd.DataFrame:
        ph = inputs.price_history
        if ph.empty or "volume_since_last_obs" not in ph.columns:
            # Without volume we cannot distinguish momentum from noise — be honest and return empty.
            return self.empty_signals()

        out: list[dict[str, Any]] = []
        for market_id, g in ph.sort_values("timestamp").groupby("market_id", sort=False):
            g = g.reset_index(drop=True)
            if len(g) < 3:
                continue

            vol = g["volume_since_last_obs"].fillna(0).to_numpy()
            pct = np.zeros_like(vol, dtype=float)
            for i in range(len(vol)):
                if i == 0:
                    pct[i] = 0.5
                else:
                    pct[i] = float((vol[:i] < vol[i]).sum()) / max(i, 1)

            ts = g["timestamp"].to_numpy()
            px = g["yes_price"].to_numpy()

            for i in range(1, len(g)):
                t_now = ts[i]
                p_now = float(px[i])
                if not (self.min_price_for_signal <= p_now <= self.max_price_for_signal):
                    continue
                window_start_ts = t_now - np.timedelta64(int(self.window_hours * 3600), "s")
                j = np.searchsorted(ts, window_start_ts, side="left")
                if j >= i:
                    continue
                delta = p_now - float(px[j])
                if abs(delta) < self.price_move_threshold:
                    continue
                if pct[i] < self.min_volume_percentile:
                    continue

                side = "YES" if delta > 0 else "NO"
                move_frac = min(1.0, abs(delta) / (self.price_move_threshold * 3))
                vol_frac = (pct[i] - self.min_volume_percentile) / max(1 - self.min_volume_percentile, 1e-9)
                confidence = float(0.5 * move_frac + 0.5 * vol_frac)

                out.append({
                    "market_id": market_id,
                    "signal_ts": pd.Timestamp(t_now).tz_convert("UTC") if pd.Timestamp(t_now).tzinfo else pd.Timestamp(t_now, tz="UTC"),
                    "side": side,
                    "confidence": max(0.0, min(1.0, confidence)),
                    "rationale": {
                        "delta_pp": round(delta, 4),
                        "window_hours": self.window_hours,
                        "volume_pctile": round(float(pct[i]), 3),
                        "price_at_signal": round(p_now, 4),
                    },
                })

        if not out:
            return self.empty_signals()
        return pd.DataFrame(out, columns=list(SIGNAL_COLUMNS))
