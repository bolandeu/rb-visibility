"""Public Python API for rb-visibility: unified domain/URL SEO & PPC visibility with cascade providers."""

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
    "VisibilityClient",
    "VisibilityProvider",
    "VisibilityResponse",
    "parse_providers",
]
