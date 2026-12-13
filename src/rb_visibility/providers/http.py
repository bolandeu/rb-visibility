"""Shared HTTP retry helper with exponential backoff for visibility API providers."""

from __future__ import annotations

import time
from typing import Any

import httpx

from .base import ProviderAuthError, ProviderError

__all__ = ["RETRYABLE_STATUSES", "request_with_retry"]

RETRYABLE_STATUSES = frozenset({408, 429, 500, 502, 503, 504})


def request_with_retry(
    client: httpx.Client,
    method: str,
    url: str,
    *,
    provider: str,
    label: str,
    max_attempts: int = 3,
    base_delay: float = 0.5,
    **kwargs: Any,
) -> httpx.Response:
    """Execute an HTTP request with exponential backoff on 429/5xx/transport errors.

    Never leaks the full URL in error messages (some vendors embed API tokens in the path).
    """
    attempts = max(1, max_attempts)
    last_reason = "no response"

    for attempt in range(1, attempts + 1):
        try:
            resp = client.request(method, url, **kwargs)
        except httpx.HTTPError as exc:
            last_reason = f"transport error ({type(exc).__name__})"
        else:
            if resp.status_code in {401, 403}:
                raise ProviderAuthError(provider, f"{label}: HTTP {resp.status_code}")
            if resp.status_code not in RETRYABLE_STATUSES:
                if resp.status_code >= 400:
                    raise ProviderError(provider, f"{label}: HTTP {resp.status_code}")
                return resp
            last_reason = f"HTTP {resp.status_code}"
            retry_after = resp.headers.get("Retry-After")
            if attempt < attempts and retry_after and retry_after.isdigit():
                delay = min(float(retry_after), 10.0)
                if base_delay > 0:
                    time.sleep(delay)
                continue

        if attempt < attempts and base_delay > 0:
            time.sleep(base_delay * (2 ** (attempt - 1)))

    raise ProviderError(provider, f"{label}: {last_reason} after {attempts} attempts")
