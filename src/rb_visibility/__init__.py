"""Public Python API for rb-visibility: unified domain/URL SEO & PPC visibility with cascade providers."""

from .core.cache import DEFAULT_TTL_SECONDS, ResponseCache, make_cache_key
from .core.client import VisibilityClient, parse_providers
from .core.models import (
    AdRecord,
    AttemptRecord,
    BalanceRecord,
    CompetitorRecord,
    DomainOverview,
    KeywordDifficulty,
    KeywordRecord,
    VisibilityResponse,
)
from .providers import (
    DEFAULT_PROVIDERS,
    PROVIDERS,
    ArsenkinProvider,
    BukvarixProvider,
    KeysSoProvider,
    MutagenProvider,
    ProviderAuthError,
    ProviderError,
    ProviderUnsupported,
    VisibilityProvider,
)

__all__ = [
    "DEFAULT_PROVIDERS",
    "DEFAULT_TTL_SECONDS",
    "PROVIDERS",
    "AdRecord",
    "ArsenkinProvider",
    "AttemptRecord",
    "BalanceRecord",
    "BukvarixProvider",
    "CompetitorRecord",
    "DomainOverview",
    "KeysSoProvider",
    "KeywordDifficulty",
    "KeywordRecord",
    "MutagenProvider",
    "ProviderAuthError",
    "ProviderError",
    "ProviderUnsupported",
    "ResponseCache",
    "VisibilityClient",
    "VisibilityProvider",
    "VisibilityResponse",
    "make_cache_key",
    "parse_providers",
]
