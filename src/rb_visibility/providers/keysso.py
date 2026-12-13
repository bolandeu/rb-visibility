"""Keys.so REST API provider (`https://api.keys.so/report/simple/...`)."""

from __future__ import annotations

from typing import Any

import httpx
from rb_keys import norm_domain

from ..core.models import CompetitorRecord, DomainOverview, KeywordRecord
from .base import (
    ProviderError,
    ProviderUnsupported,
    VisibilityProvider,
    normalize_competitor,
    normalize_keyword,
)
from .http import request_with_retry

__all__ = ["KeysSoProvider"]

_API_BASE = "https://api.keys.so"
_BASE_MAP: dict[str, str] = {
    "213": "msk",
    "2": "spb",
    "msk": "msk",
    "spb": "spb",
    "gru": "gru",
}


def _int_or_none(val: Any) -> int | None:
    try:
        return int(val) if val is not None and val != "" else None
    except (TypeError, ValueError):
        return None


def _float_or_none(val: Any) -> float | None:
    try:
        return float(val) if val is not None and val != "" else None
    except (TypeError, ValueError):
        return None


class KeysSoProvider(VisibilityProvider):
    """Keys.so API provider for domain/URL organic & PPC visibility and competitors."""

    name = "keysso"
    env_var = "KEYSSO_API_KEY"

    def __init__(
        self,
        *,
        token: str | None = None,
        transport: httpx.BaseTransport | None = None,
        timeout: float = 30.0,
        max_retries: int = 3,
        retry_delay: float = 0.5,
    ) -> None:
        super().__init__(token=token)
        self._transport = transport
        self._timeout = timeout
        self._max_retries = max_retries
        self._retry_delay = retry_delay

    def _base(self, region: str) -> str:
        return _BASE_MAP.get(region.lower(), region)

    def _get(self, path: str, params: dict[str, Any]) -> Any:
        token = self.resolve_token()
        headers = {"X-Keyso-TOKEN": token}
        with httpx.Client(base_url=_API_BASE, transport=self._transport, timeout=self._timeout) as client:
            resp = request_with_retry(
                client,
                "GET",
                path,
                provider=self.name,
                label=path,
                max_attempts=self._max_retries,
                base_delay=self._retry_delay,
                params=params,
                headers=headers,
            )
        try:
            return resp.json()
        except ValueError as exc:
            raise ProviderError(self.name, f"{path}: invalid JSON response") from exc

    def domain_overview(self, domain: str, *, region: str = "213") -> DomainOverview:
        clean = norm_domain(domain) or domain.strip().lower()
        data = self._get("/report/simple/domain_dashboard", {"base": self._base(region), "domain": clean})
        row = data if isinstance(data, dict) else {}
        return DomainOverview(
            domain=clean,
            norm_domain=clean,
            organic_keywords=_int_or_none(row.get("it50") or row.get("it10") or row.get("keys")),
            ppc_keywords=_int_or_none(row.get("adkeys") or row.get("ad_keys")),
            organic_traffic=_int_or_none(row.get("vis")),
            pages_count=_int_or_none(row.get("pagesinindex") or row.get("pages")),
            extra=row,
        )

    def domain_keywords(
        self,
        domain: str,
        *,
        mode: str = "organic",
        region: str = "213",
        limit: int = 100,
    ) -> list[KeywordRecord]:
        if mode not in {"organic", "ppc"}:
            raise ProviderUnsupported(f"keysso supports organic/ppc modes, got '{mode}'")
        clean = norm_domain(domain) or domain.strip().lower()
        path = "/report/simple/context/keywords" if mode == "ppc" else "/report/simple/organic/keywords"
        data = self._get(path, {"base": self._base(region), "domain": clean, "per_page": limit})
        rows = data.get("data", []) if isinstance(data, dict) else (data if isinstance(data, list) else [])
        return self._parse_keywords(rows)

    def domain_competitors(
        self,
        domain: str,
        *,
        mode: str = "organic",
        region: str = "213",
        limit: int = 50,
    ) -> list[CompetitorRecord]:
        clean = norm_domain(domain) or domain.strip().lower()
        path = "/report/simple/context/concurents" if mode == "ppc" else "/report/simple/organic/concurents"
        data = self._get(path, {"base": self._base(region), "domain": clean, "per_page": limit})
        rows = data.get("data", []) if isinstance(data, dict) else (data if isinstance(data, list) else [])
        return [
            normalize_competitor(
                str(row.get("name") or row.get("domain") or ""),
                shared_keywords=_int_or_none(row.get("cnt")),
                total_keywords=_int_or_none(row.get("it50") or row.get("it10")),
                visibility=_float_or_none(row.get("vis")),
                extra=row,
            )
            for row in rows
            if isinstance(row, dict) and (row.get("name") or row.get("domain"))
        ]

    def page_keywords(
        self,
        url: str,
        *,
        region: str = "213",
        limit: int = 100,
    ) -> list[KeywordRecord]:
        data = self._get(
            "/report/simple/organic/keywords/bypage",
            {"base": self._base(region), "page_url": url, "per_page": limit},
        )
        rows = data.get("data", []) if isinstance(data, dict) else (data if isinstance(data, list) else [])
        return self._parse_keywords(rows)

    def keyword_tails(
        self,
        query: str,
        *,
        region: str = "213",
        limit: int = 100,
    ) -> list[KeywordRecord]:
        data = self._get(
            "/report/simple/keyword/bykeyword",
            {"base": self._base(region), "keyword": query, "per_page": limit},
        )
        rows = data.get("data", []) if isinstance(data, dict) else (data if isinstance(data, list) else [])
        return self._parse_keywords(rows)

    @staticmethod
    def _parse_keywords(rows: list[Any]) -> list[KeywordRecord]:
        return [
            normalize_keyword(
                str(row.get("word") or row.get("phrase") or ""),
                position=_int_or_none(row.get("pos")),
                url=row.get("url"),
                freq_broad=_int_or_none(row.get("ws")),
                freq_exact=_int_or_none(row.get("wsk")),
                cpc=_float_or_none(row.get("avbid")),
                extra=row,
            )
            for row in rows
            if isinstance(row, dict) and (row.get("word") or row.get("phrase"))
        ]
