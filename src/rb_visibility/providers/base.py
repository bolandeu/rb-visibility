"""Provider base contract and typed errors for cascade fallback across visibility sources."""

from __future__ import annotations

from typing import Any, ClassVar

from rb_credentials import CredentialsUnavailable, providers_for, resolve_credential
from rb_keys import norm_domain, norm_query, norm_url

from ..core.errors import CliError
from ..core.models import (
    AdRecord,
    BalanceRecord,
    CompetitorRecord,
    DomainOverview,
    KeywordDifficulty,
    KeywordRecord,
)

__all__ = [
    "ProviderAuthError",
    "ProviderError",
    "ProviderUnsupported",
    "VisibilityProvider",
    "normalize_keyword",
]


class ProviderUnsupported(Exception):
    """Raised when a provider does not support a specific operation or mode (signals cascade to move on)."""


class ProviderAuthError(CliError):
    """Raised when a provider's API key is missing or rejected."""

    def __init__(self, provider: str, message: str = "missing or invalid API key") -> None:
        super().__init__(
            "AUTH_REQUIRED",
            f"{provider}: {message}",
            exit_code=3,
            action=f"Set the API token env var for {provider} or pass token explicitly.",
        )
        self.provider = provider


class ProviderError(CliError):
    """Raised when a provider fails due to network, HTTP error, or malformed vendor response."""

    def __init__(self, provider: str, message: str) -> None:
        super().__init__("PROVIDER_ERROR", f"{provider}: {message}", exit_code=5)
        self.provider = provider


def normalize_keyword(
    query: str,
    *,
    position: int | None = None,
    url: str | None = None,
    freq_broad: int | None = None,
    freq_exact: int | None = None,
    cpc: float | None = None,
    extra: dict[str, Any] | None = None,
) -> KeywordRecord:
    """Build a normalized `KeywordRecord` using `rb-keys`."""
    return KeywordRecord(
        query=query,
        norm_query=norm_query(query) or query.strip().lower(),
        position=position,
        url=url,
        norm_url=norm_url(url) if url else None,
        freq_broad=freq_broad,
        freq_exact=freq_exact,
        cpc=cpc,
        extra=extra or {},
    )


def normalize_competitor(
    domain: str,
    *,
    shared_keywords: int | None = None,
    total_keywords: int | None = None,
    visibility: float | None = None,
    extra: dict[str, Any] | None = None,
) -> CompetitorRecord:
    """Build a normalized `CompetitorRecord` using `rb-keys`."""
    return CompetitorRecord(
        domain=domain,
        norm_domain=norm_domain(domain) or domain.strip().lower(),
        shared_keywords=shared_keywords,
        total_keywords=total_keywords,
        visibility=visibility,
        extra=extra or {},
    )


class VisibilityProvider:
    """Base class for every visibility data source (`bukvarix`, `mutagen`, `keysso`, `arsenkin`)."""

    name: ClassVar[str] = "base"
    env_var: ClassVar[str] = ""

    def __init__(self, *, token: str | None = None) -> None:
        self._explicit_token = token

    def resolve_token(self) -> str:
        """Resolve token via explicit DI first, then `rb-credentials` (`env:<ENV_VAR>`)."""
        if self._explicit_token:
            return self._explicit_token
        if not self.env_var:
            return ""
        try:
            cred = resolve_credential(*providers_for({self.name: f"env:{self.env_var}"}), name=self.name)
            return cred.token.get_secret_value()
        except CredentialsUnavailable as exc:
            raise ProviderAuthError(self.name, f"env var {self.env_var} is not set") from exc

    def balance(self) -> BalanceRecord:
        raise ProviderUnsupported(f"{self.name} does not expose balance()")

    def domain_overview(self, domain: str, *, region: str = "213") -> DomainOverview:
        raise ProviderUnsupported(f"{self.name} does not support domain_overview")

    def domain_keywords(
        self,
        domain: str,
        *,
        mode: str = "organic",
        region: str = "213",
        limit: int = 100,
    ) -> list[KeywordRecord]:
        raise ProviderUnsupported(f"{self.name} does not support domain_keywords (mode={mode})")

    def domain_competitors(
        self,
        domain: str,
        *,
        mode: str = "organic",
        region: str = "213",
        limit: int = 50,
    ) -> list[CompetitorRecord]:
        raise ProviderUnsupported(f"{self.name} does not support domain_competitors (mode={mode})")

    def domain_ads(
        self,
        domain: str,
        *,
        active_only: bool = False,
        region: str = "213",
        limit: int = 50,
    ) -> list[AdRecord]:
        raise ProviderUnsupported(f"{self.name} does not support domain_ads")

    def page_keywords(
        self,
        url: str,
        *,
        region: str = "213",
        limit: int = 100,
    ) -> list[KeywordRecord]:
        raise ProviderUnsupported(f"{self.name} does not support page_keywords")

    def page_missing_keywords(
        self,
        url: str,
        *,
        region: str = "213",
        limit: int = 100,
    ) -> list[KeywordRecord]:
        raise ProviderUnsupported(f"{self.name} does not support page_missing_keywords")

    def keyword_tails(
        self,
        query: str,
        *,
        region: str = "213",
        limit: int = 100,
    ) -> list[KeywordRecord]:
        raise ProviderUnsupported(f"{self.name} does not support keyword_tails")

    def keyword_difficulty(
        self,
        query: str,
        *,
        region: str = "213",
    ) -> KeywordDifficulty:
        raise ProviderUnsupported(f"{self.name} does not support keyword_difficulty")
