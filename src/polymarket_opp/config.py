"""Centralized configuration loaded from .env, with typed accessors.

One Config() instance per process; cheap to re-instantiate in tests.
"""
from __future__ import annotations

import logging
import logging.handlers
import os
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

from dotenv import load_dotenv


def _bool(v: str | None, default: bool = False) -> bool:
    if v is None:
        return default
    return v.lower() in {"1", "true", "yes", "y", "on"}


@dataclass(frozen=True)
class Config:
    gamma_url: str
    clob_url: str
    data_url: str
    api_key: str | None

    concurrency: int
    request_timeout: int

    duckdb_path: Path
    raw_cache_dir: Path
    reports_dir: Path
    logs_dir: Path

    bankroll_usd: float
    fee_bps: float       # per side
    slippage_bps: float  # per side

    @classmethod
    def load(cls, env_file: str | None = ".env") -> "Config":
        if env_file and Path(env_file).exists():
            load_dotenv(env_file)

        def _path(key: str, default: str) -> Path:
            p = Path(os.getenv(key, default)).expanduser().resolve()
            p.mkdir(parents=True, exist_ok=True) if key != "DUCKDB_PATH" else p.parent.mkdir(parents=True, exist_ok=True)
            return p

        return cls(
            gamma_url=os.getenv("POLYMARKET_GAMMA_URL", "https://gamma-api.polymarket.com").rstrip("/"),
            clob_url=os.getenv("POLYMARKET_CLOB_URL", "https://clob.polymarket.com").rstrip("/"),
            data_url=os.getenv("POLYMARKET_DATA_URL", "https://data-api.polymarket.com").rstrip("/"),
            api_key=os.getenv("POLYMARKET_API_KEY") or None,
            concurrency=int(os.getenv("POLYMARKET_CONCURRENCY", "5")),
            request_timeout=int(os.getenv("POLYMARKET_REQUEST_TIMEOUT", "30")),
            duckdb_path=_path("DUCKDB_PATH", "./data/polymarket.duckdb"),
            raw_cache_dir=_path("RAW_CACHE_DIR", "./raw"),
            reports_dir=_path("REPORTS_DIR", "./reports"),
            logs_dir=_path("LOGS_DIR", "./logs"),
            bankroll_usd=float(os.getenv("BACKTEST_BANKROLL_USD", "1000")),
            fee_bps=float(os.getenv("BACKTEST_FEE_BPS", "200")),
            slippage_bps=float(os.getenv("BACKTEST_SLIPPAGE_BPS", "50")),
        )


def setup_logging(logs_dir: Path, run_name: str, level: int = logging.INFO) -> Path:
    """Configure root logger to write to both stderr and a per-run file."""
    logs_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    log_path = logs_dir / f"{run_name}_{stamp}.log"

    fmt = logging.Formatter("%(asctime)s %(levelname)s %(name)s - %(message)s")

    root = logging.getLogger()
    root.setLevel(level)
    for h in list(root.handlers):
        root.removeHandler(h)

    sh = logging.StreamHandler()
    sh.setFormatter(fmt)
    root.addHandler(sh)

    fh = logging.FileHandler(log_path, encoding="utf-8")
    fh.setFormatter(fmt)
    root.addHandler(fh)

    return log_path
