"""Normalized domain, page, keyword, competitor, ad, difficulty, and balance models (joined via rb-keys)."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field

__all__ = [
    "AdRecord",
    "AttemptRecord",
    "BalanceRecord",
    "CompetitorRecord",
    "DomainOverview",
    "KeywordDifficulty",
    "KeywordRecord",
    "VisibilityResponse",
]


class AttemptRecord(BaseModel):
    provider: str
    status: str  # ok | unsupported | auth_missing | empty | error
    reason: str = ""


class BalanceRecord(BaseModel):
    provider: str
    ok: bool
    balance: float | None = None
    currency: str = "RUB"
    unlimited: bool = False
    detail: str = ""


class KeywordRecord(BaseModel):
    query: str
    norm_query: str = ""
    position: int | None = None
    url: str | None = None
    norm_url: str | None = None
    freq_broad: int | None = None
    freq_exact: int | None = None
    cpc: float | None = None
    extra: dict[str, Any] = Field(default_factory=dict)


class CompetitorRecord(BaseModel):
    domain: str
    norm_domain: str = ""
    shared_keywords: int | None = None
    total_keywords: int | None = None
    visibility: float | None = None
    extra: dict[str, Any] = Field(default_factory=dict)


class DomainOverview(BaseModel):
    domain: str
    norm_domain: str = ""
    organic_keywords: int | None = None
    ppc_keywords: int | None = None
    organic_traffic: int | None = None
    pages_count: int | None = None
    subdomains_count: int | None = None
    extra: dict[str, Any] = Field(default_factory=dict)


class AdRecord(BaseModel):
    domain: str
    norm_domain: str = ""
    title: str = ""
    text: str = ""
    url: str | None = None
    norm_url: str | None = None
    active: bool | None = None
    extra: dict[str, Any] = Field(default_factory=dict)


class KeywordDifficulty(BaseModel):
    query: str
    norm_query: str = ""
    score: float | None = None  # Mutagen `strong` (0..25) or vendor KD
    scale_max: float = 25.0
    wordstat: int | None = None
    tails: int | None = None
    vital: bool | None = None
    vital_site: str | None = None
    direct_bids: dict[str, float] = Field(default_factory=dict)
    extra: dict[str, Any] = Field(default_factory=dict)


class VisibilityResponse(BaseModel):
    ok: bool = True
    operation: str
    target: str
    provider: str | None = None
    region: str = "213"
    from_cache: bool = False
    tried: list[AttemptRecord] = Field(default_factory=list)
    items: list[dict[str, Any]] = Field(default_factory=list)
    data: dict[str, Any] | None = None
