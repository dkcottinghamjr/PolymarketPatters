"""Ingest hourly price history for every market in `markets` table.

STATUS: stub. Enable after reconnaissance confirms CLOB /prices-history
shape, granularity, max window, and how token_id is surfaced.
"""
from __future__ import annotations

import logging

from ..config import Config
from .schema import connect, ensure_schema

log = logging.getLogger(__name__)


def run(cfg: Config, *, interval: str = "1h", limit_markets: int | None = None) -> None:
    con = connect(cfg.duckdb_path)
    ensure_schema(con)

    raise NotImplementedError(
        "load_prices.run() is a stub. Requires (a) API reconnaissance on "
        "CLOB /prices-history, (b) token_id column populated on `markets`. "
        "Ingest should: for each market, pull price history across its "
        "lifespan, compute hours_since_open / hours_until_close / "
        "pct_of_life_elapsed, and upsert into price_history."
    )
