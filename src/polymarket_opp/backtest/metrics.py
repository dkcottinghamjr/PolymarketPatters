"""Per-model summary metrics computed over the harness' long-format trades frame.

Everything here is pure pandas/numpy — no IO.
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd


@dataclass
class HorizonMetrics:
    horizon_label: str
    n_signals: int
    n_skipped: int
    win_rate: float
    mean_pnl_usd: float
    median_pnl_usd: float
    mean_pnl_pct: float
    sharpe: float            # mean/std of pnl_pct, no annualization (short horizons)
    max_drawdown_usd: float  # running min of cumulative pnl


def compute_metrics_by_horizon(trades: pd.DataFrame) -> pd.DataFrame:
    """One row per horizon_label. `trades` is the output of run_backtest."""
    rows: list[HorizonMetrics] = []
    for label, g in trades.groupby("horizon_label", sort=False):
        if label == "":
            continue
        valid = g[g["skipped_reason"].isna()]
        skipped = len(g) - len(valid)
        if valid.empty:
            rows.append(HorizonMetrics(label, 0, skipped, np.nan, np.nan, np.nan, np.nan, np.nan, np.nan))
            continue
        pnl_usd = valid["pnl_usd"].to_numpy()
        pnl_pct = valid["pnl_pct"].to_numpy()
        wins = (pnl_usd > 0).mean() if len(pnl_usd) else np.nan
        std_pct = np.nanstd(pnl_pct, ddof=1) if len(pnl_pct) > 1 else np.nan
        sharpe = float(np.nanmean(pnl_pct) / std_pct) if std_pct and std_pct > 0 else np.nan
        cum = np.cumsum(pnl_usd)
        running_max = np.maximum.accumulate(cum)
        drawdown = float(np.min(cum - running_max)) if len(cum) else 0.0
        rows.append(HorizonMetrics(
            horizon_label=label,
            n_signals=len(valid),
            n_skipped=skipped,
            win_rate=float(wins),
            mean_pnl_usd=float(np.nanmean(pnl_usd)),
            median_pnl_usd=float(np.nanmedian(pnl_usd)),
            mean_pnl_pct=float(np.nanmean(pnl_pct)),
            sharpe=sharpe,
            max_drawdown_usd=drawdown,
        ))
    return pd.DataFrame([r.__dict__ for r in rows])


def best_worst(trades: pd.DataFrame, horizon_label: str, k: int = 5) -> tuple[pd.DataFrame, pd.DataFrame]:
    g = trades[(trades["horizon_label"] == horizon_label) & trades["skipped_reason"].isna()]
    best = g.nlargest(k, "pnl_usd")[["market_id", "signal_ts", "side", "confidence", "entry_price_raw", "exit_price_raw", "pnl_usd"]]
    worst = g.nsmallest(k, "pnl_usd")[["market_id", "signal_ts", "side", "confidence", "entry_price_raw", "exit_price_raw", "pnl_usd"]]
    return best, worst
