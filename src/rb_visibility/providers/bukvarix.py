"""Free default provider backed by local/ClickHouse `rb-bukvarix` (domain-level visibility, competitors, tails)."""

from __future__ import annotations

import importlib
from typing import Any

from rb_keys import norm_domain

from ..core.models import BalanceRecord, CompetitorRecord, KeywordRecord
from .base import ProviderError, ProviderUnsupported, VisibilityProvider, normalize_competitor, normalize_keyword

__all__ = ["BukvarixProvider"]


def _int_or_none(val: Any) -> int | None:
    try:
        return int(val) if val is not None else None
    except (TypeError, ValueError):
        return None


class BukvarixProvider(VisibilityProvider):
    """Default free provider using `rb_bukvarix` (ClickHouse/DuckDB).

    Covers ~90% of domain-level visibility tasks at 0 cost (`domain_keywords` organic, `domain_competitors` organic,
    `keyword_tails`). Cleanly raises `ProviderUnsupported` for URL-level, PPC, dynamics, or KD queries so the cascade
    automatically escalates to enrichment providers (`mutagen`, `keysso`, `arsenkin`).
    """

    name = "bukvarix"
    env_var = ""

    def __init__(self, *, backend: Any | None = None, token: str | None = None) -> None:
        super().__init__(token=token)
        self._backend = backend

    def _get_backend(self) -> Any:
        if self._backend is not None:
            return self._backend
        try:
            ch_mod = importlib.import_module("rb_bukvarix.core.ch")
            cfg = ch_mod.resolve_config()
            if cfg is not None:
                return ch_mod.ClickHouseBackend(cfg)
        except Exception:  # noqa: S110
            pass
        raise ProviderUnsupported("rb-bukvarix ClickHouse backend is not configured or installed")

    def balance(self) -> BalanceRecord:
        try:
            backend = self._get_backend()
            ok = bool(backend.ping()) if hasattr(backend, "ping") else True
            return BalanceRecord(provider=self.name, ok=ok, balance=None, unlimited=True, detail="local/ClickHouse free")
        except ProviderUnsupported as exc:
            return BalanceRecord(provider=self.name, ok=False, unlimited=True, detail=str(exc))

    def domain_keywords(
        self,
        domain: str,
        *,
        mode: str = "organic",
        region: str = "213",
        limit: int = 100,
    ) -> list[KeywordRecord]:
        if mode != "organic":
            raise ProviderUnsupported(f"bukvarix supports only mode='organic', got '{mode}'")
        if region not in {"213", "msk", ""}:
            raise ProviderUnsupported(f"bukvarix dump covers Moscow (213), got region='{region}'")
        backend = self._get_backend()
        clean = norm_domain(domain) or domain.strip().lower()
        try:
            result = backend.site(clean, limit=limit)
        except Exception as exc:
            raise ProviderError(self.name, f"site({clean}) failed: {exc}") from exc
        rows = result.get("rows", []) if isinstance(result, dict) else result
        return [
            normalize_keyword(
                str(row.get("phrase") or row.get("keyword") or ""),
                position=_int_or_none(row.get("position") or row.get("pos")),
                url=row.get("url"),
                freq_broad=_int_or_none(row.get("broad") or row.get("freq_broad") or row.get("ws")),
                freq_exact=_int_or_none(row.get("exact") or row.get("freq_exact") or row.get("ws_exact")),
            )
            for row in rows
            if row.get("phrase") or row.get("keyword")
        ]

    def domain_competitors(
        self,
        domain: str,
        *,
        mode: str = "organic",
        region: str = "213",
        limit: int = 50,
    ) -> list[CompetitorRecord]:
        if mode != "organic":
            raise ProviderUnsupported(f"bukvarix supports only mode='organic', got '{mode}'")
        if region not in {"213", "msk", ""}:
            raise ProviderUnsupported(f"bukvarix dump covers Moscow (213), got region='{region}'")
        backend = self._get_backend()
        clean = norm_domain(domain) or domain.strip().lower()
        try:
            result = backend.competitors(clean, limit=limit)
        except Exception as exc:
            raise ProviderError(self.name, f"competitors({clean}) failed: {exc}") from exc
        rows = result.get("rows", []) if isinstance(result, dict) else result
        return [
            normalize_competitor(
                str(row.get("domain") or ""),
                shared_keywords=_int_or_none(row.get("shared") or row.get("common") or row.get("overlap")),
                total_keywords=_int_or_none(row.get("total") or row.get("keywords")),
            )
            for row in rows
            if row.get("domain")
        ]

    def keyword_tails(
        self,
        query: str,
        *,
        region: str = "213",
        limit: int = 100,
    ) -> list[KeywordRecord]:
        if region not in {"213", "msk", ""}:
            raise ProviderUnsupported(f"bukvarix dump covers Moscow (213), got region='{region}'")
        backend = self._get_backend()
        try:
            result = backend.search(query, limit=limit)
        except Exception as exc:
            raise ProviderError(self.name, f"search({query!r}) failed: {exc}") from exc
        rows = result.get("rows", []) if isinstance(result, dict) else result
        return [
            normalize_keyword(
                str(row.get("phrase") or row.get("keyword") or ""),
                freq_broad=_int_or_none(row.get("broad") or row.get("freq_broad") or row.get("ws")),
                freq_exact=_int_or_none(row.get("exact") or row.get("freq_exact") or row.get("ws_exact")),
            )
            for row in rows
            if row.get("phrase") or row.get("keyword")
        ]
