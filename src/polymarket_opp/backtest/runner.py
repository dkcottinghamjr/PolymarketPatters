"""Run every model's signals through the harness and persist results.

Reads price_history / markets / trades / events from DuckDB, runs each
model, and writes a long-format trades frame per model to DuckDB + a CSV
under ./reports/. Called by `opp backtest`.
"""
from __future__ import annotations

import logging
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd

from ..config import Config
from ..ingest.schema import connect, ensure_schema
from ..models import load_all
from ..models.base import ModelInputs
from .harness import HarnessConfig, run_backtest

log = logging.getLogger(__name__)


def run(cfg: Config, *, only_model: str | None = None) -> None:
    con = connect(cfg.duckdb_path, read_only=False)
    ensure_schema(con)

    markets = con.execute("SELECT * FROM markets").df()
    if markets.empty:
        raise RuntimeError("markets table is empty. Run `opp ingest markets` first.")

    price_history = con.execute("SELECT market_id, timestamp, yes_price, no_price, volume_since_last_obs FROM price_history").df()
    if price_history.empty:
        raise RuntimeError("price_history table is empty. Run `opp ingest prices` first.")

    trades_df = con.execute("SELECT * FROM trades").df() if _table_has_rows(con, "trades") else None
    events_df = con.execute("SELECT * FROM events").df() if _table_has_rows(con, "events") else None

    inputs = ModelInputs(price_history=price_history, markets=markets, trades=trades_df, events=events_df)
    harness_cfg = HarnessConfig(
        bankroll_usd=cfg.bankroll_usd,
        fee_bps_per_side=cfg.fee_bps,
        slippage_bps_per_side=cfg.slippage_bps,
    )

    out_dir = cfg.reports_dir / "backtest_trades"
    out_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")

    for model in load_all():
        if only_model and model.name != only_model:
            continue
        log.info("running model %s", model.name)
        signals = model.generate_signals(inputs)
        log.info("  %d signals", len(signals))
        if signals.empty:
            continue
        trades = run_backtest(signals, price_history, markets, harness_cfg)
        path = out_dir / f"{model.name}_{stamp}.csv"
        trades.to_csv(path, index=False)
        log.info("  -> %s", path)


def _table_has_rows(con, table: str) -> bool:
    try:
        return con.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0] > 0
    except Exception:
        return False
