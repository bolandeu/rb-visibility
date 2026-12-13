"""Provider registry for `rb-visibility`: bukvarix (free default), mutagen, keysso, arsenkin."""

from __future__ import annotations

from .arsenkin import ArsenkinProvider
from .base import ProviderAuthError, ProviderError, ProviderUnsupported, VisibilityProvider
from .bukvarix import BukvarixProvider
from .keysso import KeysSoProvider
from .mutagen import MutagenProvider

__all__ = [
    "DEFAULT_PROVIDERS",
    "PROVIDERS",
    "ArsenkinProvider",
    "BukvarixProvider",
    "KeysSoProvider",
    "MutagenProvider",
    "ProviderAuthError",
    "ProviderError",
    "ProviderUnsupported",
    "VisibilityProvider",
]

DEFAULT_PROVIDERS: tuple[str, ...] = ("bukvarix", "mutagen", "keysso", "arsenkin")

PROVIDERS: dict[str, type[VisibilityProvider]] = {
    "bukvarix": BukvarixProvider,
    "mutagen": MutagenProvider,
    "keysso": KeysSoProvider,
    "arsenkin": ArsenkinProvider,
}
