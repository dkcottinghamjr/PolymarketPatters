# DECISIONS.md

Running log of non-obvious architectural/research choices. One line of rationale
each. Newest at top.

---

## 2026-04-22 — Scaffold + offline build

- **pip + venv, not uv.** User preference. `uv` would be a one-line swap later.
- **DuckDB single-file store.** Prompt directive. Kills the need for a server
  and makes every table queryable from the CLI. No Supabase, no Postgres.
- **Raw JSON cached on disk under `./raw/`.** Pull once, analyze many times.
  Also lets us recover fields we didn't schematize.
- **`raw` JSONB column on every analytical table.** Same reason — future
  schema evolution without re-pulling.
- **Placeholder fees = 2.0% per side (`BACKTEST_FEE_BPS=200`).** User asked
  for "as close to reality as possible." Polymarket's actual fee structure
  has changed over time and needs verification during API reconnaissance;
  2% is a conservative upper bound typical of CLOB taker fees. **To verify.**
- **Placeholder slippage = 0.50pp per side (`BACKTEST_SLIPPAGE_BPS=50`).**
  Prompt suggested 0.5pp. Will refine once we have order-book depth data.
- **Trade sizing: $1000 bankroll, $100 default notional per trade, scaled by
  signal confidence.** User directive. Keeps the math simple and comparable
  across models. Also capped by observed market liquidity (if 24h volume
  < $1k, flag as low-confidence rather than suppress).
- **Multiple exit horizons recorded per signal (+1h, +4h, +12h, +24h,
  resolution).** Prompt directive. Lets us study holding-period sensitivity
  without re-running the backtest.
- **No look-ahead bias, enforced in the harness.** Signals dataframe's
  `signal_ts` must be ≤ the max timestamp of any feature input used to
  compute it. The harness asserts this.
- **Sports scope fallback = option (c): proceed with what's there and note
  the limitation.** User chose (c). Do not auto-expand to other categories.
- **One model per file in `src/polymarket_opp/models/`, inheriting from a
  shared `Model` ABC.** Prompt structure. Shared feature computation via
  helpers in the same package where it makes sense, but the model classes
  themselves stay independent so comparison is honest.
- **Contradictory models (`path_reversion` vs `momentum_continuation`) both
  live in the first cut.** The point is to let the data adjudicate.
- **Sandbox egress to Polymarket hosts is blocked (step 2 and later).
  Working offline on scaffold + harness + tests in parallel while user
  resolves the allowlist.** See `CLAUDE.md` for status.
