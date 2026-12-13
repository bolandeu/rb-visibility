"""Mutagen JSON API provider (`http://api.mutagen.ru/json/{token}/{method}/`)."""

from __future__ import annotations

import time
from typing import Any

import httpx
from rb_keys import norm_domain, norm_query, norm_url

from ..core.models import (
    AdRecord,
    BalanceRecord,
    CompetitorRecord,
    DomainOverview,
    KeywordDifficulty,
    KeywordRecord,
)
from .base import (
    ProviderAuthError,
    ProviderError,
    ProviderUnsupported,
    VisibilityProvider,
    normalize_competitor,
    normalize_keyword,
)
from .http import request_with_retry

__all__ = ["MutagenProvider"]

_API_BASE = "https://api.mutagen.ru/json"
_MODE_TO_REPORT: dict[str, str] = {
    "organic": "report_keywords_organic",
    "up": "report_keywords_organic_up",
    "down": "report_keywords_organic_down",
    "new": "report_keywords_organic_new",
    "lost": "report_keywords_organic_lost",
    "ppc": "report_keywords_ppc",
}

_REGION_MAP: dict[str, str] = {
    "213": "ym",
    "2": "ys",
    "msk": "ym",
    "spb": "ys",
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


class MutagenProvider(VisibilityProvider):
    """Mutagen API provider: domain/page visibility, PPC/ads, tails, and Keyword Difficulty (`strong`)."""

    name = "mutagen"
    env_var = "MUTAGEN_API_KEY"

    def __init__(
        self,
        *,
        token: str | None = None,
        transport: httpx.BaseTransport | None = None,
        timeout: float = 30.0,
        poll_interval: float = 1.0,
        max_polls: int = 20,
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

    def _region_code(self, region: str) -> str:
        return _REGION_MAP.get(region.lower(), region)

    def _call(self, method: str, params: dict[str, Any] | None = None) -> Any:
        token = self.resolve_token()
        url = f"{_API_BASE}/{token}/{method}/"
        http_method = "POST" if params is not None else "GET"
        req_kwargs: dict[str, Any] = {"json": params} if params is not None else {}
        with httpx.Client(transport=self._transport, timeout=self._timeout) as client:
            resp = request_with_retry(
                client,
                http_method,
                url,
                provider=self.name,
                label=method,
                max_attempts=self._max_retries,
                base_delay=self._retry_delay,
                **req_kwargs,
            )
        try:
            data = resp.json()
        except ValueError as exc:
            raise ProviderError(self.name, f"{method}: invalid JSON response") from exc

        if isinstance(data, dict) and data.get("error"):
            err_msg = str(data["error"])
            if "auth" in err_msg.lower() or "token" in err_msg.lower() or "key" in err_msg.lower():
                raise ProviderAuthError(self.name, err_msg)
            raise ProviderError(self.name, f"{method}: {err_msg}")
        return data

    def _serp_report(
        self,
        *,
        region: str,
        target: str,
        report: str,
        limit: int = 100,
    ) -> list[dict[str, Any]]:
        payload = {
            "region": self._region_code(region),
            "item": target,
            "report": report,
            "limit": limit,
        }
        data = self._call("mutagen.serp.report", payload)
        if isinstance(data, list):
            return [row for row in data if isinstance(row, dict)]
        if isinstance(data, dict):
            rows = data.get("data") or data.get("rows") or data.get("items") or []
            if isinstance(rows, list):
                return [row for row in rows if isinstance(row, dict)]
            if isinstance(rows, dict):
                return [rows]
            return [data]
        return []

    def balance(self) -> BalanceRecord:
        try:
            data = self._call("mutagen.balance")
            bal = _float_or_none(data.get("balance") if isinstance(data, dict) else data)
            return BalanceRecord(provider=self.name, ok=bal is not None, balance=bal, currency="RUB")
        except (ProviderAuthError, ProviderError) as exc:
            return BalanceRecord(provider=self.name, ok=False, detail=str(exc))

    def domain_overview(self, domain: str, *, region: str = "213") -> DomainOverview:
        clean = norm_domain(domain) or domain.strip().lower()
        rows = self._serp_report(region=region, target=clean, report="report_domain_info", limit=1)
        row = rows[0] if rows else {}
        return DomainOverview(
            domain=clean,
            norm_domain=clean,
            organic_keywords=_int_or_none(row.get("keywords_organic") or row.get("it") or row.get("keys")),
            ppc_keywords=_int_or_none(row.get("keywords_ppc") or row.get("ad_keys")),
            organic_traffic=_int_or_none(row.get("traffic") or row.get("vis")),
            pages_count=_int_or_none(row.get("pages")),
            subdomains_count=_int_or_none(row.get("subdomains")),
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
        report = _MODE_TO_REPORT.get(mode)
        if report is None:
            raise ProviderUnsupported(f"mutagen does not support mode='{mode}'")
        clean = norm_domain(domain) or domain.strip().lower()
        rows = self._serp_report(region=region, target=clean, report=report, limit=limit)
        return self._parse_keywords(rows)

    def domain_competitors(
        self,
        domain: str,
        *,
        mode: str = "organic",
        region: str = "213",
        limit: int = 50,
    ) -> list[CompetitorRecord]:
        report = "report_domain_competitors_ppc" if mode == "ppc" else "report_domain_competitors"
        clean = norm_domain(domain) or domain.strip().lower()
        rows = self._serp_report(region=region, target=clean, report=report, limit=limit)
        return [
            normalize_competitor(
                str(row.get("domain") or row.get("host") or ""),
                shared_keywords=_int_or_none(row.get("cnt") or row.get("shared") or row.get("common")),
                total_keywords=_int_or_none(row.get("it") or row.get("total")),
                visibility=_float_or_none(row.get("vis") or row.get("visibility")),
                extra=row,
            )
            for row in rows
            if row.get("domain") or row.get("host")
        ]

    def domain_ads(
        self,
        domain: str,
        *,
        active_only: bool = False,
        region: str = "213",
        limit: int = 50,
    ) -> list[AdRecord]:
        clean = norm_domain(domain) or domain.strip().lower()
        report = "report_domain_advert_active" if active_only else "report_domain_advert"
        rows = self._serp_report(region=region, target=clean, report=report, limit=limit)
        return [
            AdRecord(
                domain=clean,
                norm_domain=clean,
                title=str(row.get("title") or row.get("header") or ""),
                text=str(row.get("text") or row.get("body") or ""),
                url=row.get("url"),
                norm_url=norm_url(row["url"]) if row.get("url") else None,
                active=True if active_only else row.get("active"),
                extra=row,
            )
            for row in rows
        ]

    def page_keywords(
        self,
        url: str,
        *,
        region: str = "213",
        limit: int = 100,
    ) -> list[KeywordRecord]:
        rows = self._serp_report(region=region, target=url, report="report_keywords_organic", limit=limit)
        return self._parse_keywords(rows)

    def page_missing_keywords(
        self,
        url: str,
        *,
        region: str = "213",
        limit: int = 100,
    ) -> list[KeywordRecord]:
        rows = self._serp_report(region=region, target=url, report="report_page_recommended_keywords", limit=limit)
        return self._parse_keywords(rows)

    def keyword_tails(
        self,
        query: str,
        *,
        region: str = "213",
        limit: int = 100,
    ) -> list[KeywordRecord]:
        rows = self._serp_report(region=region, target=query, report="report_keyword_tailings", limit=limit)
        return self._parse_keywords(rows)

    def keyword_difficulty(
        self,
        query: str,
        *,
        region: str = "213",
    ) -> KeywordDifficulty:
        created = self._call("mutagen.check_key.new", {"key": query})
        task_id = created.get("task_id") if isinstance(created, dict) else None
        if not task_id:
            raise ProviderError(self.name, "mutagen.check_key.new did not return task_id")

        data: dict[str, Any] = {}
        for _ in range(self._max_polls):
            res = self._call("mutagen.check_key.get", {"task_id": int(task_id)})
            if isinstance(res, dict) and res.get("status") == "completed":
                data = res
                break
            if self._poll_interval > 0:
                time.sleep(self._poll_interval)
        else:
            raise ProviderError(self.name, f"mutagen.check_key.get timed out for task_id={task_id}")

        direct = data.get("direct") if isinstance(data.get("direct"), dict) else {}
        direct_bids = {
            str(k): float(v)
            for k, v in direct.items()
            if isinstance(v, (int, float))
        }
        vital_site = str(data.get("vital_site") or "").strip() or None
        return KeywordDifficulty(
            query=query,
            norm_query=norm_query(query) or query.strip().lower(),
            score=_float_or_none(data.get("strong")),
            scale_max=25.0,
            wordstat=_int_or_none(data.get("wordstat")),
            tails=_int_or_none(data.get("tails")),
            vital=bool(data.get("vital") or vital_site),
            vital_site=vital_site,
            direct_bids=direct_bids,
            extra=data,
        )

    @staticmethod
    def _parse_keywords(rows: list[dict[str, Any]]) -> list[KeywordRecord]:
        return [
            normalize_keyword(
                str(row.get("word") or row.get("key") or row.get("phrase") or ""),
                position=_int_or_none(row.get("pos") or row.get("position")),
                url=row.get("url"),
                freq_broad=_int_or_none(row.get("ws") or row.get("wordstat") or row.get("freq")),
                freq_exact=_int_or_none(row.get("wsk") or row.get("ws_exact") or row.get("exact")),
                cpc=_float_or_none(row.get("cpc")),
                extra=row,
            )
            for row in rows
            if row.get("word") or row.get("key") or row.get("phrase")
        ]
