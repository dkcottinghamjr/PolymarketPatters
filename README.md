# Polymarket Opportunity Finder — Phase 1

Research pipeline to pull 12 months of Polymarket sports-market data and evaluate
several independent analytical lenses to see which ones would have found
profitable mispricing.

This is **not** a product. It's a batch research job whose output is a comparison
report ranking which models find signal that survives contact with historical prices.

## Status

Phase 1 in progress. See `CLAUDE.md` for project charter and `DECISIONS.md` for
architectural choices.

## Setup

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
cp .env.example .env
```

## Usage

```bash
opp ingest markets     # pull 12mo resolved + active sports markets
opp ingest prices      # pull hourly price history for every market
opp ingest trades      # pull trade prints where available
opp backtest           # run every model against the dataset
opp report             # generate reports/comparison_YYYYMMDD.md
```

## Layout

See the project tree in `CLAUDE.md`.

## Tests

```bash
pytest
```
