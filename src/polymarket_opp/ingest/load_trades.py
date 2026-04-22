"""Ingest trade prints + events where available.

STATUS: stub. Coverage is the big unknown — document findings in NOTES.md
after reconnaissance. Older markets may have no trade-level data.
"""
from __future__ import annotations

import logging

from ..config import Config
from .schema import connect, ensure_schema

log = logging.getLogger(__name__)


def run(cfg: Config) -> None:
    con = connect(cfg.duckdb_path)
    ensure_schema(con)

    raise NotImplementedError(
        "load_trades.run() is a stub. Needs reconnaissance on (a) which "
        "endpoint exposes historical trades (CLOB /trades vs Data API), "
        "(b) auth requirements, (c) coverage — likely thin for older "
        "markets. Also responsible for ingesting the `events` table from "
        "Gamma /events."
    )
