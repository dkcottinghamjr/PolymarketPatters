"""Ingest sports markets from Gamma into DuckDB `markets` table.

STATUS: stub. The `run()` function below lays out the expected flow and
leaves the per-row normalization deliberately empty until API
reconnaissance (step 2 of the project plan) confirms the Gamma response
shape. Calling this before reconnaissance raises NotImplementedError —
better to fail loudly than to pretend success with half-correct data.
"""
from __future__ import annotations

import logging

from ..config import Config
from .schema import connect, ensure_schema

log = logging.getLogger(__name__)


SPORTS_TAG_CANDIDATES: tuple[str, ...] = (
    "sports", "nfl", "nba", "mlb", "nhl", "soccer", "football",
    "college-football", "college-basketball",
)


def run(cfg: Config, *, months: int = 12, include_active: bool = True) -> None:
    con = connect(cfg.duckdb_path)
    ensure_schema(con)

    raise NotImplementedError(
        "load_markets.run() is a stub. Before enabling, complete API "
        "reconnaissance (step 2) to confirm Gamma's /markets response shape, "
        "pagination mechanics, and the tag scheme used for sports markets. "
        "See NOTES.md (created during reconnaissance) for confirmed fields. "
        "Then populate the row-normalization block and remove this raise."
    )
