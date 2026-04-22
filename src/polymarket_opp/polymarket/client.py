"""Async HTTP client for Polymarket.

Pulls from Gamma, CLOB, and Data APIs with retries, polite concurrency, and
raw-JSON caching so every response is replayable offline.

The exact response shapes and pagination mechanics are intentionally NOT
baked in here — fetchers.py handles that once API reconnaissance confirms
the actual schema. This client just handles transport.
"""
from __future__ import annotations

import asyncio
import hashlib
import json
import logging
from pathlib import Path
from typing import Any, Mapping

import httpx
from tenacity import (
    AsyncRetrying,
    retry_if_exception_type,
    stop_after_attempt,
    wait_exponential,
)

log = logging.getLogger(__name__)

_RETRYABLE_STATUS = {408, 425, 429, 500, 502, 503, 504}


class PolymarketClient:
    """Thin async wrapper over httpx with disk-cache + retry + rate limit.

    Usage:
        async with PolymarketClient(cfg) as client:
            data = await client.get_json(client.gamma, "/markets", {"limit": 100})
    """

    def __init__(
        self,
        *,
        gamma_url: str,
        clob_url: str,
        data_url: str,
        raw_cache_dir: Path,
        api_key: str | None = None,
        concurrency: int = 5,
        request_timeout: int = 30,
    ) -> None:
        self.gamma = gamma_url.rstrip("/")
        self.clob = clob_url.rstrip("/")
        self.data = data_url.rstrip("/")
        self.api_key = api_key
        self.raw_cache_dir = raw_cache_dir
        self._sem = asyncio.Semaphore(concurrency)
        self._timeout = request_timeout
        self._client: httpx.AsyncClient | None = None

    async def __aenter__(self) -> "PolymarketClient":
        headers: dict[str, str] = {"Accept": "application/json", "User-Agent": "polymarket-opp/0.1"}
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"
        self._client = httpx.AsyncClient(
            timeout=httpx.Timeout(self._timeout),
            headers=headers,
            http2=False,
        )
        return self

    async def __aexit__(self, *exc: object) -> None:
        if self._client is not None:
            await self._client.aclose()
            self._client = None

    async def get_json(
        self,
        base: str,
        path: str,
        params: Mapping[str, Any] | None = None,
        *,
        cache_key: str | None = None,
        use_cache: bool = True,
    ) -> Any:
        """GET JSON. Caches the raw response to disk by (url, params) hash.

        Passing an explicit cache_key groups related calls under a stable name
        (e.g. ``markets_page_3``) so the raw/ folder stays human-browsable.
        """
        assert self._client is not None, "use `async with PolymarketClient(...)`"
        url = f"{base}{path}"
        key = cache_key or self._hash_key(url, params)
        cache_path = self._cache_path(base, key)

        if use_cache and cache_path.exists():
            log.debug("cache hit: %s", cache_path)
            return json.loads(cache_path.read_text())

        data = await self._request_with_retry(url, params)
        cache_path.parent.mkdir(parents=True, exist_ok=True)
        cache_path.write_text(json.dumps(data))
        return data

    async def _request_with_retry(self, url: str, params: Mapping[str, Any] | None) -> Any:
        async for attempt in AsyncRetrying(
            stop=stop_after_attempt(5),
            wait=wait_exponential(multiplier=1, min=1, max=30),
            retry=retry_if_exception_type((httpx.HTTPError, _RetryableStatus)),
            reraise=True,
        ):
            with attempt:
                async with self._sem:
                    assert self._client is not None
                    resp = await self._client.get(url, params=params)
                    if resp.status_code in _RETRYABLE_STATUS:
                        raise _RetryableStatus(resp.status_code, url)
                    resp.raise_for_status()
                    return resp.json()
        raise RuntimeError("unreachable")

    def _hash_key(self, url: str, params: Mapping[str, Any] | None) -> str:
        blob = json.dumps({"url": url, "params": dict(params or {})}, sort_keys=True).encode()
        return hashlib.sha1(blob).hexdigest()[:16]

    def _cache_path(self, base: str, key: str) -> Path:
        # Bucket by host so raw/ stays organized by API surface.
        host = base.split("://", 1)[-1].split("/", 1)[0]
        return self.raw_cache_dir / host / f"{key}.json"


class _RetryableStatus(Exception):
    def __init__(self, status: int, url: str) -> None:
        super().__init__(f"retryable status {status} for {url}")
        self.status = status
        self.url = url
