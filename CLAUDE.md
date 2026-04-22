# CLAUDE.md — Polymarket Opportunity Finder

Orientation doc for future Claude Code sessions. Read this first.

## What this project is

A research pipeline to answer one question: **which analytical lenses, applied
to historical Polymarket data, would have found exploitable mispricing?** We
don't know the answer. So we pull a rich dataset, run several independent lenses
over it, and let the backtest adjudicate.

This is **not** a live-trading product. It's a batch job Daniel runs, reviews,
and iterates on. The deliverables are a comparison report and `FINDINGS.md`.

## Premise

Polymarket positions can be bought and sold at any time. Profit requires
finding **mispriced markets** and exiting at a better price — not predicting
final resolution. The lens that finds persistent, tradeable mispricing wins.

## Phase 1 scope

- Ingest all resolved sports markets from the last 12 months + all currently
  active sports markets into local DuckDB.
- Implement 5 analytical lenses as independent models.
- Run a single shared backtest harness against all of them.
- Produce a comparison report.
- Write `FINDINGS.md` — Claude's own read on what the data shows.

Sports first because base rates are most tractable. If sports coverage is
thinner than ~200 resolved markets, note the limitation and proceed (do not
expand scope automatically).

## Non-goals (Phase 1)

- No dashboard, no scheduler, no live trading.
- No Supabase / Postgres — DuckDB only.
- No "optimal" model — the goal is comparison, not a champion.

## Tech stack

- Python 3.11+, pip + venv (not uv — decision in DECISIONS.md)
- DuckDB (`./data/polymarket.duckdb`) — single file, SQL queryable
- `httpx` async client for Polymarket APIs
- `pandas` / `numpy` for analysis
- `matplotlib` for plots → `./reports/`
- `.env` + `python-dotenv` for config
- stdlib `logging`, INFO, one log file per run

## Repo layout

```
polymarket-opportunity/
├── CLAUDE.md                  # this file
├── DECISIONS.md               # running architectural decisions
├── NOTES.md                   # API reconnaissance findings (created in step 2)
├── FINDINGS.md                # Claude's read on the data (created at end)
├── README.md
├── .env.example
├── pyproject.toml
├── src/polymarket_opp/
│   ├── config.py
│   ├── polymarket/
│   │   ├── client.py          # async HTTP client, retries, rate limiting
│   │   └── fetchers.py        # high-level pulls: markets, prices, trades
│   ├── ingest/
│   │   ├── load_markets.py
│   │   ├── load_prices.py
│   │   └── load_trades.py
│   ├── models/
│   │   ├── base.py            # Model base class
│   │   ├── base_rate_fair_price.py
│   │   ├── path_reversion.py
│   │   ├── volume_price_divergence.py
│   │   ├── stale_extreme.py
│   │   └── momentum_continuation.py
│   ├── backtest/
│   │   ├── harness.py         # simulates buy-at-signal, sell-at-exit, PnL
│   │   └── metrics.py         # win rate, PnL, Sharpe, drawdown, n
│   ├── reports/
│   │   └── compare_models.py
│   └── cli.py
├── tests/
├── data/                      # duckdb file, gitignored
├── raw/                       # raw API json, gitignored
└── reports/                   # generated md + png, gitignored
```

## Working agreements

- **Plan before building.** Every phase gets a short plan step.
- **`DECISIONS.md` captures every non-obvious choice** with a one-line rationale.
- **No look-ahead bias, ever.** Every signal must be computable from data
  available at the signal timestamp. The harness asserts this.
- **Cache raw API responses.** Pull once, analyze many times. Raw JSON lives
  under `./raw/` and is never re-pulled unless explicitly asked.
- **If the API disagrees with this doc, the API wins.** Adjust and update
  `DECISIONS.md` / `NOTES.md`.
- **Don't fake confidence.** If a model's sample size is too small to trust,
  say so in the report.
- **Secrets never get committed.**

## Current state (as of last update)

- Scaffold complete (repo layout, pyproject, env template, CLAUDE + DECISIONS).
- Backtest harness **built + 13 unit tests pass** (handcrafted price series,
  known-correct PnL). This is the piece the whole project's integrity rests on.
- Five models implemented as first-cut skeletons with honest no-lookahead
  feature computation. Smoke-tested end-to-end through the harness on
  synthetic data (3 passing tests).
- CLI wired up (`opp`, `opp ingest markets|prices|trades`, `opp backtest`,
  `opp report`, `opp list-models`). Ingest and report subcommands raise
  NotImplementedError with clear messages until reconnaissance completes.
- **BLOCKED — sandbox network proxy** denies outbound to all Polymarket hosts
  (`gamma-api`, `clob`, `data-api`) and most generic internet hosts with
  `x-deny-reason: host_not_allowed`. Confirmed:
  - `api.github.com`, `pypi.org` → allowed (200)
  - everything else tested → 403
  - The Claude Code UI "allowed domains" setting (set to "allow all") does
    NOT control this proxy. The allowlist is workspace/infra-level and
    appears to need admin or Anthropic-support intervention to modify.

## Plan-B: GitHub data conduit (if network stays blocked)

Since `api.github.com` is reachable, a minimal workflow is possible:

1. Daniel runs a small fetcher script (see `scripts/offline_fetch.py` —
   create when needed) on a machine with internet access.
2. Script writes raw JSON into the repo's `raw/` folder and commits to a
   branch in this repo.
3. Claude Code pulls the branch, then the ingest loaders parse the raw
   JSON files into DuckDB. No live network from the sandbox required.

This adds a round-trip per pull but is viable for a one-time Phase 1 dataset.

## Next steps (in order)

1. Daniel to resolve sandbox-proxy allowlist (or confirm we go plan-B).
2. Once unblocked: run API reconnaissance → write `NOTES.md` → pause for
   review if the data shape differs materially from what the scaffolding
   assumes. Key things to verify:
   - Gamma `/markets` response shape, pagination (offset vs cursor),
     sports tag slugs.
   - CLOB `/prices-history` params (`interval` vs `fidelity`), time units,
     max window per call.
   - Where `token_id` appears on the market object.
   - Trade endpoint + coverage for older markets.
   - Real fee structure — currently using 2% per side as a placeholder in
     `DECISIONS.md`; verify and refine.
3. Implement the loader bodies (currently NotImplementedError stubs).
4. Ingest markets → prices → trades/events.
5. Validate harness against a small real slice (run backtest, inspect a
   few trades by hand).
6. Run all 5 models, build the `compare_models` report (also currently a
   stub), write `FINDINGS.md`.

## Branch

`claude/polymarket-opportunity-phase-1-3t8TB` — all Phase 1 commits live here.
