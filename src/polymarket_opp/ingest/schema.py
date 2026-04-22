"""DuckDB schema for Phase 1. Idempotent: safe to run on every ingest.

All timestamps are TIMESTAMPTZ. Every analytical table carries a `raw` JSON
column so we can recover fields we didn't schematize without re-pulling the API.
"""
from __future__ import annotations

import logging
from pathlib import Path

import duckdb

log = logging.getLogger(__name__)


DDL = """
CREATE TABLE IF NOT EXISTS ingest_runs (
    run_id         VARCHAR PRIMARY KEY,
    started_at     TIMESTAMPTZ NOT NULL,
    finished_at    TIMESTAMPTZ,
    endpoint       VARCHAR,
    row_count      BIGINT,
    notes          VARCHAR
);

CREATE TABLE IF NOT EXISTS markets (
    market_id          VARCHAR PRIMARY KEY,
    slug               VARCHAR,
    question           VARCHAR,
    category           VARCHAR,      -- nfl / nba / mlb / nhl / soccer / college / other
    subcategory        VARCHAR,      -- derived from tags
    event_id           VARCHAR,
    created_at         TIMESTAMPTZ,
    closed_at          TIMESTAMPTZ,
    resolution         VARCHAR,      -- yes / no / invalid / active
    total_volume       DOUBLE,
    liquidity_at_close DOUBLE,
    polymarket_url     VARCHAR,
    yes_token_id       VARCHAR,      -- CLOB token id for YES outcome
    no_token_id        VARCHAR,      -- CLOB token id for NO outcome
    raw                JSON,
    ingested_at        TIMESTAMPTZ DEFAULT now()
);

CREATE TABLE IF NOT EXISTS price_history (
    market_id               VARCHAR NOT NULL,
    timestamp               TIMESTAMPTZ NOT NULL,
    yes_price               DOUBLE,
    no_price                DOUBLE,
    volume_since_last_obs   DOUBLE,
    hours_since_open        DOUBLE,
    hours_until_close       DOUBLE,
    pct_of_life_elapsed     DOUBLE,
    raw                     JSON,
    PRIMARY KEY (market_id, timestamp)
);

CREATE TABLE IF NOT EXISTS trades (
    market_id   VARCHAR NOT NULL,
    timestamp   TIMESTAMPTZ NOT NULL,
    side        VARCHAR,       -- BUY_YES / SELL_YES / BUY_NO / SELL_NO (normalized)
    price       DOUBLE,
    size_usd    DOUBLE,
    raw         JSON
);

CREATE INDEX IF NOT EXISTS trades_market_ts ON trades (market_id, timestamp);

CREATE TABLE IF NOT EXISTS events (
    event_id     VARCHAR PRIMARY KEY,
    league       VARCHAR,
    home_team    VARCHAR,
    away_team    VARCHAR,
    start_time   TIMESTAMPTZ,
    final_score  VARCHAR,
    raw          JSON,
    ingested_at  TIMESTAMPTZ DEFAULT now()
);

CREATE INDEX IF NOT EXISTS markets_category_closed ON markets (category, closed_at);
CREATE INDEX IF NOT EXISTS markets_event ON markets (event_id);
"""


def connect(db_path: Path, read_only: bool = False) -> duckdb.DuckDBPyConnection:
    db_path.parent.mkdir(parents=True, exist_ok=True)
    return duckdb.connect(str(db_path), read_only=read_only)


def ensure_schema(con: duckdb.DuckDBPyConnection) -> None:
    for stmt in filter(None, (s.strip() for s in DDL.split(";"))):
        con.execute(stmt)
    log.info("schema ensured")
