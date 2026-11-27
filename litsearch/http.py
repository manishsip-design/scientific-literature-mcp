"""Shared async HTTP client with per-host rate limiting, retries and a TTL cache."""

from __future__ import annotations

import asyncio
import json
import time
from typing import Any
from urllib.parse import urlparse

import httpx

from .config import log, settings

# Minimum seconds between requests to the same host.
# NCBI: 3 req/s without key, 10 with key. arXiv asks for one request every 3 s.
_MIN_INTERVAL = {
    "eutils.ncbi.nlm.nih.gov": 0.11 if settings.ncbi_api_key else 0.34,
    "export.arxiv.org": 3.0,
    "api.semanticscholar.org": 1.0,
    "api.openalex.org": 0.1,
    "www.ebi.ac.uk": 0.1,
    "api.unpaywall.org": 0.1,
    "api.crossref.org": 0.1,
    "api.elsevier.com": 0.2,
}
_RETRY_STATUS = {429, 500, 502, 503, 504}
_MAX_ATTEMPTS = 3

_client: httpx.AsyncClient | None = None
_transport: httpx.AsyncBaseTransport | None = None  # tests inject a MockTransport here
_locks: dict[str, asyncio.Lock] = {}
_last_call: dict[str, float] = {}
_cache: dict[str, tuple[float, Any]] = {}


class HttpError(Exception):
    """Raised when a request fails after retries."""


def set_transport_for_tests(transport: httpx.AsyncBaseTransport | None) -> None:
    global _transport, _client
    _transport = transport
    _client = None
    _cache.clear()
    _last_call.clear()
    _locks.clear()


def _get_client() -> httpx.AsyncClient:
    global _client
    if _client is None or _client.is_closed:
        _client = httpx.AsyncClient(
            timeout=settings.http_timeout,
            headers={"User-Agent": settings.user_agent},
            follow_redirects=True,
            transport=_transport,
        )
    return _client


async def _respect_rate_limit(host: str) -> None:
    interval = _MIN_INTERVAL.get(host, 0.05)
    lock = _locks.setdefault(host, asyncio.Lock())
    async with lock:
        wait = _last_call.get(host, 0.0) + interval - time.monotonic()
        if wait > 0:
            await asyncio.sleep(wait)
        _last_call[host] = time.monotonic()


async def request(
    method: str,
    url: str,
    *,
    params: dict[str, Any] | None = None,
    headers: dict[str, str] | None = None,
    json_body: Any = None,
    use_cache: bool = True,
    timeout: float | None = None,
) -> httpx.Response:
    """Send a request with rate limiting and retries. Returns the final response.

    Raises HttpError on network failure or a non-2xx status after retries.
    """
    clean_params = {k: v for k, v in (params or {}).items() if v is not None}
    cache_key = json.dumps([method, url, clean_params, json_body], sort_keys=True, default=str)
    if use_cache and method in ("GET", "PUT", "POST"):
        hit = _cache.get(cache_key)
        if hit and hit[0] > time.monotonic():
            return hit[1]

    host = urlparse(url).hostname or ""
    client = _get_client()
    last_error: str = ""
    for attempt in range(1, _MAX_ATTEMPTS + 1):
        await _respect_rate_limit(host)
        try:
            resp = await client.request(
                method, url, params=clean_params, headers=headers, json=json_body,
                timeout=timeout or settings.http_timeout,
            )
        except httpx.HTTPError as exc:
            last_error = f"{type(exc).__name__}: {exc}"
            log.info("Network error %s (attempt %d): %s", host, attempt, last_error)
        else:
            if resp.status_code < 400:
                if use_cache:
                    _cache[cache_key] = (time.monotonic() + settings.cache_ttl_seconds, resp)
                return resp
            last_error = f"HTTP {resp.status_code} from {host}"
            if resp.status_code not in _RETRY_STATUS:
                break
            retry_after = resp.headers.get("Retry-After", "")
            if retry_after.isdigit():
                await asyncio.sleep(min(int(retry_after), 20))
                continue
        if attempt < _MAX_ATTEMPTS:
            await asyncio.sleep(1.5 * 2 ** (attempt - 1))
    raise HttpError(last_error or f"Request to {host} failed")


async def get_json(url: str, **kwargs: Any) -> Any:
    resp = await request("GET", url, **kwargs)
    try:
        return resp.json()
    except ValueError as exc:
        raise HttpError(f"Invalid JSON from {urlparse(url).hostname}") from exc


async def get_text(url: str, **kwargs: Any) -> str:
    resp = await request("GET", url, **kwargs)
    return resp.text
