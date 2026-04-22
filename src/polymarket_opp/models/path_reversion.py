"""Path reversion: sharp moves on thin volume tend to revert.

Theory: when a Polymarket YES price moves >= 10pp in under 2 hours without a
commensurate spike in volume, that move is probably noise (one or two
retail orders chewing through thin liquidity) and the price reverts.

Signal: opposite direction of the recent sharp move.
  - If YES jumped +10pp without volume spike  → signal NO.
  - If YES dropped -10pp without volume spike → signal YES.

Look-ahead discipline: for a signal fired at timestamp t, features use only
observations with timestamp <= t. Since we evaluate the pattern at every
observation, the earliest t satisfying the pattern is when it triggers —
no peeking into t+1.
"""
from __future__ import annotations

from typing import Any

import numpy as np
import pandas as pd

from .base import Model, ModelInputs, SIGNAL_COLUMNS


class PathReversionModel(Model):
    name = "path_reversion"
    version = "0.1"

    def __init__(
        self,
        *,
        window_hours: float = 2.0,
        price_move_threshold: float = 0.10,
        max_volume_percentile: float = 0.60,   # "thin" = below 60th pctile for this market
        min_price_for_signal: float = 0.05,
        max_price_for_signal: float = 0.95,
    ) -> None:
        self.window_hours = window_hours
        self.price_move_threshold = price_move_threshold
        self.max_volume_percentile = max_volume_percentile
        self.min_price_for_signal = min_price_for_signal
        self.max_price_for_signal = max_price_for_signal

    def describe(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "version": self.version,
            "theory": (
                "Sharp moves (>=10pp in <2h) on thin volume are likely noise "
                "and mean-revert. Signal the opposite direction at the moment "
                "the pattern triggers."
            ),
            "params": {
                "window_hours": self.window_hours,
                "price_move_threshold": self.price_move_threshold,
                "max_volume_percentile": self.max_volume_percentile,
                "min_price_for_signal": self.min_price_for_signal,
                "max_price_for_signal": self.max_price_for_signal,
            },
        }

    def generate_signals(self, inputs: ModelInputs) -> pd.DataFrame:
        ph = inputs.price_history
        if ph.empty:
            return self.empty_signals()

        has_volume = "volume_since_last_obs" in ph.columns

        out: list[dict[str, Any]] = []
        for market_id, g in ph.sort_values("timestamp").groupby("market_id", sort=False):
            g = g.reset_index(drop=True)
            if len(g) < 3:
                continue

            # Pre-compute the volume percentile for this market (expanding, to avoid look-ahead).
            if has_volume:
                vol = g["volume_since_last_obs"].fillna(0).to_numpy()
                # expanding rank / n — percentile of each obs vs all PRIOR obs
                # (strict < so a sudden spike doesn't inflate its own percentile)
                pct = np.zeros_like(vol, dtype=float)
                for i in range(len(vol)):
                    if i == 0:
                        pct[i] = 0.5
                    else:
                        pct[i] = float((vol[:i] < vol[i]).sum()) / max(i, 1)
            else:
                pct = np.full(len(g), 0.0)  # treat all as "thin" when we have no volume data

            ts = g["timestamp"].to_numpy()
            px = g["yes_price"].to_numpy()

            for i in range(1, len(g)):
                t_now = ts[i]
                p_now = float(px[i])
                if not (self.min_price_for_signal <= p_now <= self.max_price_for_signal):
                    continue
                # Find earliest j with (t_now - ts[j]) <= window_hours
                window_start_ts = t_now - np.timedelta64(int(self.window_hours * 3600), "s")
                j = np.searchsorted(ts, window_start_ts, side="left")
                if j >= i:
                    continue
                delta = p_now - float(px[j])
                if abs(delta) < self.price_move_threshold:
                    continue
                if pct[i] > self.max_volume_percentile:
                    continue  # volume spike => not thin => not a pure-noise move

                side = "NO" if delta > 0 else "YES"
                # Confidence rises with size of move and thinness of volume.
                move_frac = min(1.0, abs(delta) / (self.price_move_threshold * 2))
                thin_frac = 1.0 - min(1.0, pct[i] / max(self.max_volume_percentile, 1e-9))
                confidence = float(0.5 * move_frac + 0.5 * thin_frac)

                out.append({
                    "market_id": market_id,
                    "signal_ts": pd.Timestamp(t_now).tz_convert("UTC") if pd.Timestamp(t_now).tzinfo else pd.Timestamp(t_now, tz="UTC"),
                    "side": side,
                    "confidence": confidence,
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
