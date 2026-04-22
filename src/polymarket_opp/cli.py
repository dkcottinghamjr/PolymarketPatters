"""`opp` CLI. Phase 1 subcommands: ingest, backtest, report.

Ingest subcommands are implemented as thin entry points that import the
corresponding loader module. Loaders themselves are stubs until API
reconnaissance completes — they will raise NotImplementedError with a
clear message so a premature `opp ingest markets` call fails loudly
rather than pretending to work.
"""
from __future__ import annotations

import logging

import typer
from rich.console import Console
from rich.table import Table

from .config import Config, setup_logging
from .models import load_all

app = typer.Typer(add_completion=False, no_args_is_help=True, help="Polymarket Opportunity Finder — Phase 1")
ingest = typer.Typer(help="Pull data from Polymarket APIs into DuckDB")
app.add_typer(ingest, name="ingest")

log = logging.getLogger(__name__)


@ingest.command("markets")
def ingest_markets(
    months: int = typer.Option(12, help="Look back this many months for resolved markets"),
    include_active: bool = typer.Option(True, help="Also pull currently active markets"),
) -> None:
    """Pull resolved + active sports markets into `markets` table."""
    cfg = Config.load()
    setup_logging(cfg.logs_dir, "ingest_markets")
    from .ingest import load_markets
    load_markets.run(cfg, months=months, include_active=include_active)


@ingest.command("prices")
def ingest_prices(
    interval: str = typer.Option("1h", help="Price-history interval"),
    limit_markets: int = typer.Option(0, help="Dev convenience: cap number of markets (0 = all)"),
) -> None:
    """Pull hourly price histories for every market in the `markets` table."""
    cfg = Config.load()
    setup_logging(cfg.logs_dir, "ingest_prices")
    from .ingest import load_prices
    load_prices.run(cfg, interval=interval, limit_markets=limit_markets or None)


@ingest.command("trades")
def ingest_trades() -> None:
    """Pull trade prints where available."""
    cfg = Config.load()
    setup_logging(cfg.logs_dir, "ingest_trades")
    from .ingest import load_trades
    load_trades.run(cfg)


@app.command()
def backtest(
    model: str | None = typer.Option(None, help="Run only this model name (default: all)"),
) -> None:
    """Run every model against the DuckDB dataset and store per-trade results."""
    cfg = Config.load()
    setup_logging(cfg.logs_dir, "backtest")
    from .backtest.runner import run as _run
    _run(cfg, only_model=model)


@app.command()
def report() -> None:
    """Generate the comparison report under ./reports/."""
    cfg = Config.load()
    setup_logging(cfg.logs_dir, "report")
    from .reports.compare_models import generate
    generate(cfg)


@app.command("list-models")
def list_models() -> None:
    """Print the registered models and their theory paragraphs."""
    console = Console()
    table = Table("name", "version", "theory")
    for m in load_all():
        d = m.describe()
        table.add_row(d["name"], d.get("version", ""), d["theory"])
    console.print(table)


if __name__ == "__main__":
    app()
