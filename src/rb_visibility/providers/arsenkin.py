"""Arsenkin TOOLS API provider for URL/domain semantics (`tools_name=semantics`)."""

from __future__ import annotations

import time
from typing import Any

import httpx
from rb_keys import norm_domain

from ..core.models import KeywordRecord
from .base import (
    ProviderError,
    ProviderUnsupported,
    VisibilityProvider,
    normalize_keyword,
)
from .http import request_with_retry

__all__ = ["ArsenkinProvider"]

_API_BASE = "https://arsenkin.ru/api/tools"
_REGION_MAP: dict[str, str] = {
    "213": "msk",
    "msk": "msk",
    "gru": "gru",
}


def _int_or_none(val: Any) -> int | None:
    try:
        return int(val) if val is not None and val != "" else None
    except (TypeError, ValueError):
        return None


class ArsenkinProvider(VisibilityProvider):
    """Arsenkin `semantics` provider: collects ranking keywords by URL or domain."""

    name = "arsenkin"
    env_var = "ARSENKIN_API_KEY"

    def __init__(
        self,
        *,
        token: str | None = None,
        transport: httpx.BaseTransport | None = None,
        timeout: float = 30.0,
        poll_interval: float = 1.0,
        max_polls: int = 30,
        max_retries: int = 3,
        retry_delay: float = 0.5,
    ) -> None:
        super().__init__(token=token)
        self._transport = transport
        self._timeout = timeout
        self._poll_interval = poll_interval
        self._max_polls = max_polls
        self._max_retries = max_retries
        self._retry_delay = retry_delay

    def _run_semantics(self, *, mode: str, target: str, region: str, limit: int) -> list[KeywordRecord]:
        token = self.resolve_token()
        reg = _REGION_MAP.get(region.lower(), region)
        with httpx.Client(base_url=_API_BASE, transport=self._transport, timeout=self._timeout) as client:
            set_resp = request_with_retry(
                client,
                "POST",
                "/set",
                provider=self.name,
                label="/set",
                max_attempts=self._max_retries,
                base_delay=self._retry_delay,
                json={
                    "token": token,
                    "tools_name": "semantics",
                    "data": {"mode": mode, "queries": [target], "region": reg},
                },
            )
            set_data = set_resp.json()
            task_id = set_data.get("task_id") if isinstance(set_data, dict) else None
            if not task_id:
                raise ProviderError(self.name, f"no task_id in /set response: {set_data!r}")

            for _ in range(self._max_polls):
                chk = request_with_retry(
                    client,
                    "GET",
                    "/check",
                    provider=self.name,
                    label="/check",
                    max_attempts=self._max_retries,
                    base_delay=self._retry_delay,
                    params={"token": token, "task_id": task_id},
                )
                chk_data = chk.json()
                status = str(chk_data.get("status", "")).lower() if isinstance(chk_data, dict) else ""
                if status in {"done", "completed", "ready", "finished"}:
                    break
                if status in {"error", "failed", "cancelled"}:
                    raise ProviderError(self.name, f"task {task_id} ended with status='{status}'")
                if self._poll_interval > 0:
                    time.sleep(self._poll_interval)
            else:
                raise ProviderError(self.name, f"task {task_id} timed out")

            res = request_with_retry(
                client,
                "GET",
                "/get",
                provider=self.name,
                label="/get",
                max_attempts=self._max_retries,
                base_delay=self._retry_delay,
                params={"token": token, "task_id": task_id},
            ).json()

        raw_rows = self._extract_rows(res)
        return [
            normalize_keyword(
                str(row.get("phrase") or row.get("query") or row.get("word") or ""),
                position=_int_or_none(row.get("position") or row.get("pos")),
                url=row.get("url") or (target if mode == "url" else None),
                freq_broad=_int_or_none(row.get("ws") or row.get("freq")),
                freq_exact=_int_or_none(row.get("ws_exact") or row.get("exact")),
                extra=row,
            )
            for row in raw_rows[:limit]
            if row.get("phrase") or row.get("query") or row.get("word")
        ]

    @staticmethod
    def _extract_rows(res: Any) -> list[dict[str, Any]]:
        if isinstance(res, list):
            return [r for r in res if isinstance(r, dict)]
        if isinstance(res, dict):
            result = res.get("result", res)
            if isinstance(result, list):
                return [r for r in result if isinstance(r, dict)]
            if isinstance(result, dict):
                rows = result.get("rows") or result.get("phrases") or result.get("data")
                if isinstance(rows, list):
                    return [r for r in rows if isinstance(r, dict)]
                # Arsenkin sometimes maps {url: [phrase_dicts...]}
                collected: list[dict[str, Any]] = []
                for val in result.values():
                    if isinstance(val, list):
                        collected.extend(r for r in val if isinstance(r, dict))
                return collected
        return []

    def page_keywords(self, url: str, *, region: str = "213", limit: int = 100) -> list[KeywordRecord]:
        return self._run_semantics(mode="url", target=url, region=region, limit=limit)

    def domain_keywords(
        self,
        domain: str,
        *,
        mode: str = "organic",
        region: str = "213",
        limit: int = 100,
    ) -> list[KeywordRecord]:
        if mode != "organic":
            raise ProviderUnsupported(f"arsenkin semantics supports only mode='organic', got '{mode}'")
        clean = norm_domain(domain) or domain.strip().lower()
        return self._run_semantics(mode="domain", target=clean, region=region, limit=limit)
