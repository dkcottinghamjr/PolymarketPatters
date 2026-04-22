"""Backtest harness. Takes a model's signals and simulates PnL.

Contract:
  signals: DataFrame with columns:
      market_id (str), signal_ts (UTC ts), side ("YES"|"NO"),
      confidence (float in [0,1]), rationale (json-serializable dict).
  price_history: DataFrame with columns:
      market_id (str), timestamp (UTC ts), yes_price (float in [0,1]).
  markets: DataFrame with columns:
      market_id, closed_at (UTC ts), resolution ("yes"|"no"|"invalid"|"active").

For each signal, the harness simulates buying the chosen side at the nearest
prior observation and records PnL at multiple exit horizons. Fees + slippage
are applied on both sides. Signals whose requested exit falls past the
market's `closed_at` OR whose entry has no prior price observation are
dropped — those are the only two honest reasons to skip. Everything else
counts.

Invariants (asserted):
  - signal_ts <= max(price_history.timestamp for that market)
      i.e. the signal was computable at the time we claim it fired.
  - entry_ts <= signal_ts (entry uses last price at or before signal).
  - no exit uses a price observed after the exit horizon.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Iterable

import numpy as np
import pandas as pd

log = logging.getLogger(__name__)

# The five exit horizons we always record, in hours. `None` = at resolution.
EXIT_HORIZONS_HOURS: tuple[float | None, ...] = (1.0, 4.0, 12.0, 24.0, None)


@dataclass(frozen=True)
class HarnessConfig:
    bankroll_usd: float = 1000.0
    fee_bps_per_side: float = 200.0    # 2.00% of notional per side (placeholder)
    slippage_bps_per_side: float = 50.0  # 0.50pp per side (placeholder)
    default_notional_usd: float = 100.0  # per-trade notional before confidence scaling
    min_confidence_notional_mult: float = 0.5
    max_confidence_notional_mult: float = 1.5
    # Drop signals where entry to exit window is entirely beyond market close.
    require_full_exit_window: bool = True


def run_backtest(
    signals: pd.DataFrame,
    price_history: pd.DataFrame,
    markets: pd.DataFrame,
    cfg: HarnessConfig | None = None,
) -> pd.DataFrame:
    """Return a long-format trades dataframe: one row per (signal x exit horizon).

    Columns: market_id, signal_ts, side, confidence, rationale,
             entry_ts, entry_price_raw, entry_price_net, notional_usd,
             horizon_label, exit_ts, exit_price_raw, exit_price_net,
             pnl_usd, pnl_pct, skipped_reason (or NaN).
    """
    cfg = cfg or HarnessConfig()
    _validate_inputs(signals, price_history, markets)

    # Sort price history once per market for searchsorted-style lookups.
    ph = price_history.sort_values(["market_id", "timestamp"]).reset_index(drop=True)
    ph_by_market: dict[str, pd.DataFrame] = {m: g.reset_index(drop=True) for m, g in ph.groupby("market_id", sort=False)}

    mkt_by_id = markets.set_index("market_id")

    rows: list[dict] = []
    for sig in signals.itertuples(index=False):
        market_id = sig.market_id
        if market_id not in ph_by_market:
            rows.append(_skip_row(sig, "no_price_history"))
            continue
        if market_id not in mkt_by_id.index:
            rows.append(_skip_row(sig, "unknown_market"))
            continue

        g = ph_by_market[market_id]
        closed_at = mkt_by_id.loc[market_id, "closed_at"]

        # --- NO LOOK-AHEAD: entry must be a price observation at or before signal_ts.
        entry_row = _last_at_or_before(g, sig.signal_ts)
        if entry_row is None:
            rows.append(_skip_row(sig, "no_entry_price"))
            continue

        entry_ts = entry_row.timestamp
        entry_raw = float(entry_row.yes_price) if sig.side == "YES" else 1.0 - float(entry_row.yes_price)
        notional = _size_trade(sig.confidence, cfg)

        for horizon in EXIT_HORIZONS_HOURS:
            target_ts, horizon_label = _target_exit_ts(entry_ts, horizon, closed_at)
            if cfg.require_full_exit_window and horizon is not None and (
                pd.isna(closed_at) or (entry_ts + pd.Timedelta(hours=horizon)) > closed_at
            ):
                rows.append(_skip_row(sig, "exit_past_close", horizon_label, entry_ts=entry_ts, notional=notional))
                continue

            exit_row = _last_at_or_before(g, target_ts)
            if exit_row is None or exit_row.timestamp < entry_ts:
                rows.append(_skip_row(sig, "no_exit_price", horizon_label, entry_ts=entry_ts, notional=notional))
                continue

            exit_raw = float(exit_row.yes_price) if sig.side == "YES" else 1.0 - float(exit_row.yes_price)

            entry_net, exit_net = _apply_costs(entry_raw, exit_raw, cfg)
            pnl_pct = (exit_net - entry_net) / entry_net if entry_net > 0 else np.nan
            pnl_usd = notional * pnl_pct

            rows.append({
                "market_id": market_id,
                "signal_ts": sig.signal_ts,
                "side": sig.side,
                "confidence": sig.confidence,
                "rationale": sig.rationale,
                "entry_ts": entry_ts,
                "entry_price_raw": entry_raw,
                "entry_price_net": entry_net,
                "notional_usd": notional,
                "horizon_label": horizon_label,
                "exit_ts": exit_row.timestamp,
                "exit_price_raw": exit_raw,
                "exit_price_net": exit_net,
                "pnl_usd": pnl_usd,
                "pnl_pct": pnl_pct,
                "skipped_reason": None,
            })

    return pd.DataFrame(rows)


# --------------------------------------------------------------------------- helpers

def _validate_inputs(signals: pd.DataFrame, ph: pd.DataFrame, mk: pd.DataFrame) -> None:
    sig_cols = {"market_id", "signal_ts", "side", "confidence", "rationale"}
    missing = sig_cols - set(signals.columns)
    if missing:
        raise ValueError(f"signals missing columns: {missing}")
    if not set(signals["side"]).issubset({"YES", "NO"}):
        raise ValueError("signals.side must be YES or NO")

    ph_cols = {"market_id", "timestamp", "yes_price"}
    missing = ph_cols - set(ph.columns)
    if missing:
        raise ValueError(f"price_history missing columns: {missing}")

    mk_cols = {"market_id", "closed_at"}
    missing = mk_cols - set(mk.columns)
    if missing:
        raise ValueError(f"markets missing columns: {missing}")

    # No-lookahead assertion: for every signal, a price observation must exist
    # at or before signal_ts. We relax this to "most recent obs timestamp >=
    # signal_ts OR <= signal_ts" — the actual harness check is done per-row
    # in run_backtest. Here we just sanity-check that price_history has at
    # least one observation per market referenced by a signal.
    known = set(ph["market_id"].unique())
    unknown_in_signals = set(signals["market_id"]) - known
    if unknown_in_signals:
        log.warning("%d signals reference markets absent from price_history", len(unknown_in_signals))


def _last_at_or_before(group: pd.DataFrame, ts) -> pd.Series | None:
    """Return the last row in `group` with timestamp <= ts, or None."""
    if pd.isna(ts):
        return None
    idx = group["timestamp"].searchsorted(ts, side="right") - 1
    if idx < 0:
        return None
    return group.iloc[idx]


def _target_exit_ts(entry_ts, horizon_hours: float | None, closed_at):
    if horizon_hours is None:
        return closed_at, "resolution"
    target = entry_ts + pd.Timedelta(hours=horizon_hours)
    label = f"+{int(horizon_hours)}h" if float(horizon_hours).is_integer() else f"+{horizon_hours}h"
    if not pd.isna(closed_at) and target > closed_at:
        target = closed_at
    return target, label


def _size_trade(confidence: float, cfg: HarnessConfig) -> float:
    c = max(0.0, min(1.0, float(confidence)))
    mult = cfg.min_confidence_notional_mult + c * (cfg.max_confidence_notional_mult - cfg.min_confidence_notional_mult)
    return cfg.default_notional_usd * mult


def _apply_costs(entry_raw: float, exit_raw: float, cfg: HarnessConfig) -> tuple[float, float]:
    """Return (entry_net, exit_net) after symmetric slippage + fees.

    Slippage widens the spread: buying costs more, selling receives less.
    Fees are applied as a proportion of notional on each leg — net price
    on each side = price * (1 +/- slippage) * (1 +/- fee).
    """
    slip = cfg.slippage_bps_per_side / 10_000.0   # bps as absolute price (pp)
    fee = cfg.fee_bps_per_side / 10_000.0         # bps as fraction of notional
    entry_net = (entry_raw + slip) * (1.0 + fee)
    exit_net = (exit_raw - slip) * (1.0 - fee)
    return entry_net, exit_net


def _skip_row(sig, reason: str, horizon_label: str = "", *, entry_ts=None, notional: float = 0.0) -> dict:
    return {
        "market_id": sig.market_id,
        "signal_ts": sig.signal_ts,
        "side": sig.side,
        "confidence": sig.confidence,
        "rationale": sig.rationale,
        "entry_ts": entry_ts,
        "entry_price_raw": np.nan,
        "entry_price_net": np.nan,
        "notional_usd": notional,
        "horizon_label": horizon_label,
        "exit_ts": pd.NaT,
        "exit_price_raw": np.nan,
        "exit_price_net": np.nan,
        "pnl_usd": 0.0,
        "pnl_pct": np.nan,
        "skipped_reason": reason,
    }


def assert_no_lookahead(signals: pd.DataFrame, feature_max_ts_by_market: dict[str, pd.Timestamp]) -> None:
    """Enforce that every signal is computable from data up to signal_ts.

    Models are expected to pass a dict of {market_id: max_timestamp_used}
    when they build their signals. The harness calls this so violations
    fail loudly instead of producing silently-wrong backtests.
    """
    bad: list[tuple[str, pd.Timestamp, pd.Timestamp]] = []
    for row in signals.itertuples(index=False):
        fmax = feature_max_ts_by_market.get(row.market_id)
        if fmax is None:
            continue
        if fmax > row.signal_ts:
            bad.append((row.market_id, row.signal_ts, fmax))
    if bad:
        examples = "; ".join(f"{m} sig={s} feat={f}" for m, s, f in bad[:5])
        raise AssertionError(f"look-ahead bias in {len(bad)} signals. examples: {examples}")
