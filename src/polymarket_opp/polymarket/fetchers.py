"""High-level fetch functions: markets, events, price history, trades.

These intentionally keep the response shape as-is (dict/list) and defer
normalization to the ingest layer. The exact query parameters and pagination
mechanics are *assumed* here and flagged with TODO(recon) — they must be
verified during API reconnaissance (step 2 of the execution plan) before
being trusted.
"""
from __future__ import annotations

import logging
from typing import Any, AsyncIterator

from .client import PolymarketClient

log = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Markets + events (Gamma API)
# ---------------------------------------------------------------------------

async def iter_markets(
    client: PolymarketClient,
    *,
    closed: bool | None = None,
    active: bool | None = None,
    tag_slug: str | None = None,
    page_size: int = 100,
) -> AsyncIterator[dict[str, Any]]:
    """Yield market dicts across all pages of Gamma /markets.

    TODO(recon): confirm Gamma supports `closed` / `active` booleans and
    `tag_slug` filter. Some deployments use `tag` or `tags` differently; if
    the API rejects these, fall back to unfiltered pulls and filter in Python.
    """
    offset = 0
    while True:
        params: dict[str, Any] = {"limit": page_size, "offset": offset}
        if closed is not None:
            params["closed"] = str(closed).lower()
        if active is not None:
            params["active"] = str(active).lower()
        if tag_slug is not None:
            params["tag_slug"] = tag_slug

        page = await client.get_json(
            client.gamma, "/markets", params,
            cache_key=f"markets_{closed=}_{active=}_{tag_slug=}_off{offset}".replace(" ", ""),
        )
        if not page:
            return
        # Gamma returns either a raw list or a paginated envelope depending on
        # the deployment. Handle both. TODO(recon): lock this down.
        rows = page if isinstance(page, list) else page.get("data") or page.get("markets") or []
        if not rows:
            return
        for row in rows:
            yield row
        if len(rows) < page_size:
            return
        offset += page_size


async def iter_events(
    client: PolymarketClient,
    *,
    closed: bool | None = None,
    page_size: int = 100,
) -> AsyncIterator[dict[str, Any]]:
    """Yield event dicts across all pages of Gamma /events.

    TODO(recon): confirm filter params.
    """
    offset = 0
    while True:
        params: dict[str, Any] = {"limit": page_size, "offset": offset}
        if closed is not None:
            params["closed"] = str(closed).lower()
        page = await client.get_json(
            client.gamma, "/events", params,
            cache_key=f"events_{closed=}_off{offset}",
        )
        rows = page if isinstance(page, list) else page.get("data") or []
        if not rows:
            return
        for row in rows:
            yield row
        if len(rows) < page_size:
            return
        offset += page_size


# ---------------------------------------------------------------------------
# Price history (CLOB API)
# ---------------------------------------------------------------------------

async def fetch_price_history(
    client: PolymarketClient,
    *,
    token_id: str,
    interval: str = "1h",
    start_ts: int | None = None,
    end_ts: int | None = None,
) -> list[dict[str, Any]]:
    """Pull hourly-ish price history for a single CLOB token.

    Polymarket's CLOB exposes /prices-history keyed by token_id (the YES or NO
    outcome's CLOB token). Each market has two tokens; we fetch the YES token
    and derive NO as (1 - YES) since they sum to 1.

    TODO(recon): confirm interval keyword (`interval` vs `fidelity`), units
    (seconds vs hours), max window per call, and whether start/end are unix
    seconds or ISO strings. Also confirm token_id is surfaced on the market
    object from Gamma.
    """
    params: dict[str, Any] = {"market": token_id, "interval": interval}
    if start_ts is not None:
        params["startTs"] = start_ts
    if end_ts is not None:
        params["endTs"] = end_ts
    data = await client.get_json(
        client.clob, "/prices-history", params,
        cache_key=f"prices_{token_id}_{interval}_{start_ts}_{end_ts}",
    )
    # Typical shape: {"history": [{"t": 123, "p": 0.42}, ...]}  TODO(recon).
    if isinstance(data, dict) and "history" in data:
        return data["history"]
    if isinstance(data, list):
        return data
    return []


# ---------------------------------------------------------------------------
# Trades (CLOB + Data API)
# ---------------------------------------------------------------------------

async def fetch_trades_for_market(
    client: PolymarketClient,
    *,
    market_id: str,
    limit: int = 500,
) -> list[dict[str, Any]]:
    """Pull trade prints for a single market.

    TODO(recon): figure out the right endpoint. Candidates:
      - CLOB /trades?market=<condition_id>
      - Data API /trades?market=<slug>
    Coverage may be thin for older markets; document what's available in NOTES.md.
    """
    data = await client.get_json(
        client.data, "/trades", {"market": market_id, "limit": limit},
        cache_key=f"trades_{market_id}",
    )
    if isinstance(data, list):
        return data
    if isinstance(data, dict):
        return data.get("data") or data.get("trades") or []
    return []
