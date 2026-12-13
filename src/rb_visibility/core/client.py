"""Unified cascade client for `rb-visibility`: one interface across bukvarix, mutagen, keysso, and arsenkin."""

from __future__ import annotations

from collections.abc import Callable, Sequence
from typing import Any

from rb_keys import norm_domain, norm_query, norm_url

from ..providers import (
    DEFAULT_PROVIDERS,
    PROVIDERS,
    ProviderAuthError,
    ProviderError,
    ProviderUnsupported,
    VisibilityProvider,
)
from .cache import DEFAULT_TTL_SECONDS, ResponseCache, make_cache_key
from .errors import InvalidArguments
from .models import AttemptRecord, BalanceRecord, VisibilityResponse

__all__ = ["VisibilityClient", "parse_providers"]


def parse_providers(providers: str | Sequence[str] | None) -> list[str]:
    """Parse provider queue from comma-separated string, sequence, or default cascade."""
    if providers is None:
        return list(DEFAULT_PROVIDERS)
    if isinstance(providers, str):
        names = [p.strip().lower() for p in providers.split(",") if p.strip()]
    else:
        names = [str(p).strip().lower() for p in providers if str(p).strip()]
    if not names:
        return list(DEFAULT_PROVIDERS)
    unknown = [n for n in names if n not in PROVIDERS]
    if unknown:
        raise InvalidArguments(f"unknown provider(s): {', '.join(unknown)}; known: {', '.join(PROVIDERS)}")
    return names


class VisibilityClient:
    """Single domain/URL visibility façade with explicit provider selection or automatic cascade fallback."""

    def __init__(
        self,
        *,
        providers: str | Sequence[str] | None = None,
        instances: dict[str, VisibilityProvider] | None = None,
        tokens: dict[str, str] | None = None,
        cache: ResponseCache | None = None,
        cache_ttl: float = DEFAULT_TTL_SECONDS,
        force: bool = False,
    ) -> None:
        self.provider_order = parse_providers(providers)
        self._instances: dict[str, VisibilityProvider] = dict(instances or {})
        self._tokens: dict[str, str] = dict(tokens or {})
        self._cache = cache if cache is not None else ResponseCache()
        self._cache_ttl = cache_ttl
        self._force = force

    def _get(self, name: str) -> VisibilityProvider:
        if name not in self._instances:
            cls = PROVIDERS[name]
            self._instances[name] = cls(token=self._tokens.get(name))
        return self._instances[name]

    def _cascade_list(
        self,
        *,
        operation: str,
        target: str,
        region: str,
        providers: str | Sequence[str] | None,
        fn: Callable[[VisibilityProvider], list[Any]],
        cache_extra: dict[str, Any] | None = None,
        force: bool | None = None,
    ) -> VisibilityResponse:
        order = parse_providers(providers) if providers is not None else self.provider_order
        bypass = self._force if force is None else force
        cache_key = make_cache_key(operation=operation, target=target, region=region, providers=order, extra=cache_extra)
        if not bypass and self._cache_ttl > 0:
            cached = self._cache.get(cache_key, ttl_seconds=self._cache_ttl)
            if cached is not None:
                return VisibilityResponse.model_validate({**cached, "from_cache": True})

        tried: list[AttemptRecord] = []
        for name in order:
            prov = self._get(name)
            try:
                rows = fn(prov)
            except ProviderUnsupported as exc:
                tried.append(AttemptRecord(provider=name, status="unsupported", reason=str(exc)))
                continue
            except ProviderAuthError as exc:
                tried.append(AttemptRecord(provider=name, status="auth_missing", reason=exc.message))
                continue
            except ProviderError as exc:
                tried.append(AttemptRecord(provider=name, status="error", reason=exc.message))
                continue

            if not rows:
                tried.append(AttemptRecord(provider=name, status="empty", reason="0 items returned"))
                continue

            tried.append(AttemptRecord(provider=name, status="ok"))
            response = VisibilityResponse(
                ok=True,
                operation=operation,
                target=target,
                provider=name,
                region=region,
                from_cache=False,
                tried=tried,
                items=[r.model_dump() for r in rows],
            )
            if self._cache_ttl > 0:
                self._cache.put(
                    cache_key,
                    provider=name,
                    operation=operation,
                    target=target,
                    region=region,
                    payload=response.model_dump(),
                )
            return response

        return VisibilityResponse(
            ok=False,
            operation=operation,
            target=target,
            provider=None,
            region=region,
            tried=tried,
            items=[],
        )

    def _cascade_item(
        self,
        *,
        operation: str,
        target: str,
        region: str,
        providers: str | Sequence[str] | None,
        fn: Callable[[VisibilityProvider], Any],
        cache_extra: dict[str, Any] | None = None,
        force: bool | None = None,
    ) -> VisibilityResponse:
        order = parse_providers(providers) if providers is not None else self.provider_order
        bypass = self._force if force is None else force
        cache_key = make_cache_key(operation=operation, target=target, region=region, providers=order, extra=cache_extra)
        if not bypass and self._cache_ttl > 0:
            cached = self._cache.get(cache_key, ttl_seconds=self._cache_ttl)
            if cached is not None:
                return VisibilityResponse.model_validate({**cached, "from_cache": True})

        tried: list[AttemptRecord] = []
        for name in order:
            prov = self._get(name)
            try:
                item = fn(prov)
            except ProviderUnsupported as exc:
                tried.append(AttemptRecord(provider=name, status="unsupported", reason=str(exc)))
                continue
            except ProviderAuthError as exc:
                tried.append(AttemptRecord(provider=name, status="auth_missing", reason=exc.message))
                continue
            except ProviderError as exc:
                tried.append(AttemptRecord(provider=name, status="error", reason=exc.message))
                continue

            tried.append(AttemptRecord(provider=name, status="ok"))
            response = VisibilityResponse(
                ok=True,
                operation=operation,
                target=target,
                provider=name,
                region=region,
                from_cache=False,
                tried=tried,
                data=item.model_dump(),
            )
            if self._cache_ttl > 0:
                self._cache.put(
                    cache_key,
                    provider=name,
                    operation=operation,
                    target=target,
                    region=region,
                    payload=response.model_dump(),
                )
            return response

        return VisibilityResponse(
            ok=False,
            operation=operation,
            target=target,
            provider=None,
            region=region,
            tried=tried,
            data=None,
        )

    def balances(self, *, providers: str | Sequence[str] | None = None) -> list[BalanceRecord]:
        """Check balances across requested providers (skips providers without balance support)."""
        order = parse_providers(providers) if providers is not None else self.provider_order
        out: list[BalanceRecord] = []
        for name in order:
            prov = self._get(name)
            try:
                out.append(prov.balance())
            except ProviderUnsupported as exc:
                out.append(BalanceRecord(provider=name, ok=False, detail=str(exc)))
        return out

    def domain_overview(
        self,
        domain: str,
        *,
        region: str = "213",
        providers: str | Sequence[str] | None = None,
    ) -> VisibilityResponse:
        target = norm_domain(domain) or domain.strip().lower()
        return self._cascade_item(
            operation="domain_overview",
            target=target,
            region=region,
            providers=providers,
            fn=lambda p: p.domain_overview(target, region=region),
        )

    def domain_keywords(
        self,
        domain: str,
        *,
        mode: str = "organic",
        region: str = "213",
        limit: int = 100,
        providers: str | Sequence[str] | None = None,
    ) -> VisibilityResponse:
        target = norm_domain(domain) or domain.strip().lower()
        return self._cascade_list(
            operation=f"domain_keywords:{mode}",
            target=target,
            region=region,
            providers=providers,
            fn=lambda p: p.domain_keywords(target, mode=mode, region=region, limit=limit),
        )

    def domain_competitors(
        self,
        domain: str,
        *,
        mode: str = "organic",
        region: str = "213",
        limit: int = 50,
        providers: str | Sequence[str] | None = None,
    ) -> VisibilityResponse:
        target = norm_domain(domain) or domain.strip().lower()
        return self._cascade_list(
            operation=f"domain_competitors:{mode}",
            target=target,
            region=region,
            providers=providers,
            fn=lambda p: p.domain_competitors(target, mode=mode, region=region, limit=limit),
        )

    def domain_ads(
        self,
        domain: str,
        *,
        active_only: bool = False,
        region: str = "213",
        limit: int = 50,
        providers: str | Sequence[str] | None = None,
    ) -> VisibilityResponse:
        target = norm_domain(domain) or domain.strip().lower()
        return self._cascade_list(
            operation="domain_ads",
            target=target,
            region=region,
            providers=providers,
            fn=lambda p: p.domain_ads(target, active_only=active_only, region=region, limit=limit),
        )

    def page_keywords(
        self,
        url: str,
        *,
        region: str = "213",
        limit: int = 100,
        providers: str | Sequence[str] | None = None,
    ) -> VisibilityResponse:
        target = norm_url(url) or url.strip()
        return self._cascade_list(
            operation="page_keywords",
            target=target,
            region=region,
            providers=providers,
            fn=lambda p: p.page_keywords(url, region=region, limit=limit),
        )

    def page_missing_keywords(
        self,
        url: str,
        *,
        region: str = "213",
        limit: int = 100,
        providers: str | Sequence[str] | None = None,
    ) -> VisibilityResponse:
        target = norm_url(url) or url.strip()
        return self._cascade_list(
            operation="page_missing_keywords",
            target=target,
            region=region,
            providers=providers,
            fn=lambda p: p.page_missing_keywords(url, region=region, limit=limit),
        )

    def keyword_tails(
        self,
        query: str,
        *,
        region: str = "213",
        limit: int = 100,
        providers: str | Sequence[str] | None = None,
    ) -> VisibilityResponse:
        target = norm_query(query) or query.strip()
        return self._cascade_list(
            operation="keyword_tails",
            target=target,
            region=region,
            providers=providers,
            fn=lambda p: p.keyword_tails(query, region=region, limit=limit),
        )

    def keyword_difficulty(
        self,
        query: str,
        *,
        region: str = "213",
        providers: str | Sequence[str] | None = None,
    ) -> VisibilityResponse:
        target = norm_query(query) or query.strip()
        return self._cascade_item(
            operation="keyword_difficulty",
            target=target,
            region=region,
            providers=providers,
            fn=lambda p: p.keyword_difficulty(query, region=region),
        )
