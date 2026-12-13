"""CLI commands for `visibility`: domain/URL keywords, competitors, ads, tails, difficulty, and balances."""

from __future__ import annotations

from typing import Any

import typer
from rich.table import Table

from .. import output
from ..core.client import VisibilityClient
from ..core.models import BalanceRecord, VisibilityResponse

_ProviderOpt = typer.Option(
    None,
    "--provider",
    "-p",
    help="Comma-separated provider cascade (default: bukvarix,mutagen,keysso,arsenkin).",
)
_RegionOpt = typer.Option("213", "--region", "-r", help="Region code (213/msk, 2/spb, gru).")
_LimitOpt = typer.Option(100, "--limit", "-l", min=1, max=5000, help="Maximum number of rows to return.")
_ForceOpt = typer.Option(False, "--force", help="Bypass the 5-minute short-term cache and call the API live.")
_CacheTtlOpt = typer.Option(300.0, "--cache-ttl", min=0.0, help="Short-term cache TTL in seconds (default 300s; 0 disables).")


def _render_response(resp: dict[str, Any]) -> None:
    provider = resp.get("provider") or "none"
    output.human.echo(f"{resp['operation']} ({resp['target']}) via {provider} — ok={resp['ok']}")
    items = resp.get("items") or []
    if items:
        table = Table(title=f"Results ({len(items)})")
        keys = [k for k in items[0] if k != "extra"][:6]
        for col in keys:
            table.add_column(col)
        for row in items[:25]:
            table.add_row(*(str(row.get(col) if row.get(col) is not None else "") for col in keys))
        output.human.console.print(table)
    elif resp.get("data"):
        for k, v in resp["data"].items():
            if k != "extra":
                output.human.echo(f"  {k}: {v}")


def _render_balances(payload: dict[str, Any]) -> None:
    table = Table(title="Visibility Provider Balances")
    table.add_column("Provider")
    table.add_column("OK")
    table.add_column("Balance", justify="right")
    table.add_column("Detail")
    for row in payload["balances"]:
        bal = "unlimited" if row["unlimited"] else (f"{row['balance']} {row['currency']}" if row["balance"] is not None else "—")
        table.add_row(row["provider"], "✓" if row["ok"] else "✗", bal, row.get("detail", ""))
    output.human.console.print(table)


def _emit_response(ctx: typer.Context, resp: VisibilityResponse) -> None:
    output.emit_success(ctx, resp.model_dump(), render_human=_render_response)


@output.guard
def balance(
    ctx: typer.Context,
    provider: str | None = _ProviderOpt,
    json_output: bool = output.JsonOption,
    quiet: bool = output.QuietOption,
) -> None:
    """Check balances and readiness across configured visibility providers.

    Example: {cli} balance --provider bukvarix,mutagen --json
    """
    client = VisibilityClient(providers=provider)
    rows: list[BalanceRecord] = client.balances()
    payload = {"balances": [r.model_dump() for r in rows]}
    output.emit_success(ctx, payload, render_human=_render_balances)


@output.guard
def domain_overview(
    ctx: typer.Context,
    domain: str = typer.Argument(..., help="Domain name (e.g. example.ru)."),
    region: str = _RegionOpt,
    provider: str | None = _ProviderOpt,
    force: bool = _ForceOpt,
    cache_ttl: float = _CacheTtlOpt,
    json_output: bool = output.JsonOption,
    quiet: bool = output.QuietOption,
) -> None:
    """Fetch aggregate organic & PPC visibility overview for a domain.

    Example: {cli} domain-overview example.ru --provider mutagen,keysso --json
    """
    resp = VisibilityClient(providers=provider, force=force, cache_ttl=cache_ttl).domain_overview(domain, region=region)
    _emit_response(ctx, resp)


@output.guard
def domain_keywords(
    ctx: typer.Context,
    domain: str = typer.Argument(..., help="Domain name (e.g. example.ru)."),
    mode: str = typer.Option("organic", "--mode", "-m", help="Mode: organic, ppc, up, down, new, lost."),
    region: str = _RegionOpt,
    limit: int = _LimitOpt,
    provider: str | None = _ProviderOpt,
    force: bool = _ForceOpt,
    cache_ttl: float = _CacheTtlOpt,
    json_output: bool = output.JsonOption,
    quiet: bool = output.QuietOption,
) -> None:
    """List ranking organic or PPC keywords for a domain (defaults to free bukvarix, cascades to paid enrichment).

    Example: {cli} domain-keywords example.ru --mode organic --json
    """
    resp = VisibilityClient(providers=provider, force=force, cache_ttl=cache_ttl).domain_keywords(
        domain, mode=mode, region=region, limit=limit
    )
    _emit_response(ctx, resp)


@output.guard
def domain_competitors(
    ctx: typer.Context,
    domain: str = typer.Argument(..., help="Domain name (e.g. example.ru)."),
    mode: str = typer.Option("organic", "--mode", "-m", help="Mode: organic or ppc."),
    region: str = _RegionOpt,
    limit: int = typer.Option(50, "--limit", "-l", min=1, max=1000, help="Maximum competitors to return."),
    provider: str | None = _ProviderOpt,
    json_output: bool = output.JsonOption,
    quiet: bool = output.QuietOption,
) -> None:
    """List organic or PPC competitor domains for a domain.

    Example: {cli} domain-competitors example.ru --json
    """
    resp = VisibilityClient(providers=provider).domain_competitors(domain, mode=mode, region=region, limit=limit)
    _emit_response(ctx, resp)


@output.guard
def domain_ads(
    ctx: typer.Context,
    domain: str = typer.Argument(..., help="Domain name (e.g. example.ru)."),
    active_only: bool = typer.Option(False, "--active-only", help="Return only currently active ads."),
    region: str = _RegionOpt,
    limit: int = typer.Option(50, "--limit", "-l", min=1, max=1000, help="Maximum ads to return."),
    provider: str | None = _ProviderOpt,
    json_output: bool = output.JsonOption,
    quiet: bool = output.QuietOption,
) -> None:
    """List PPC ads run by a domain (cascades to providers with ad indexes such as mutagen).

    Example: {cli} domain-ads example.ru --provider mutagen --json
    """
    resp = VisibilityClient(providers=provider).domain_ads(domain, active_only=active_only, region=region, limit=limit)
    _emit_response(ctx, resp)


@output.guard
def page_keywords(
    ctx: typer.Context,
    url: str = typer.Argument(..., help="Full page URL (e.g. https://example.ru/catalog)."),
    region: str = _RegionOpt,
    limit: int = _LimitOpt,
    provider: str | None = _ProviderOpt,
    force: bool = _ForceOpt,
    cache_ttl: float = _CacheTtlOpt,
    json_output: bool = output.JsonOption,
    quiet: bool = output.QuietOption,
) -> None:
    """Fetch ranking keywords for a specific page URL (auto-cascades mutagen -> keysso -> arsenkin).

    Example: {cli} page-keywords https://example.ru/catalog --json
    """
    resp = VisibilityClient(providers=provider, force=force, cache_ttl=cache_ttl).page_keywords(
        url, region=region, limit=limit
    )
    _emit_response(ctx, resp)


@output.guard
def page_missing(
    ctx: typer.Context,
    url: str = typer.Argument(..., help="Full page URL (e.g. https://example.ru/catalog)."),
    region: str = _RegionOpt,
    limit: int = _LimitOpt,
    provider: str | None = _ProviderOpt,
    json_output: bool = output.JsonOption,
    quiet: bool = output.QuietOption,
) -> None:
    """Fetch missing/recommended keywords that competing pages rank for but this URL misses.

    Example: {cli} page-missing https://example.ru/catalog --provider mutagen --json
    """
    resp = VisibilityClient(providers=provider).page_missing_keywords(url, region=region, limit=limit)
    _emit_response(ctx, resp)


@output.guard
def keyword_tails(
    ctx: typer.Context,
    query: str = typer.Argument(..., help="Seed keyword phrase."),
    region: str = _RegionOpt,
    limit: int = _LimitOpt,
    provider: str | None = _ProviderOpt,
    json_output: bool = output.JsonOption,
    quiet: bool = output.QuietOption,
) -> None:
    """Fetch long-tail keyword expansions for a seed phrase (defaults to free bukvarix, cascades to paid APIs).

    Example: {cli} keyword-tails "купить диван" --json
    """
    resp = VisibilityClient(providers=provider).keyword_tails(query, region=region, limit=limit)
    _emit_response(ctx, resp)


@output.guard
def keyword_difficulty(
    ctx: typer.Context,
    query: str = typer.Argument(..., help="Keyword phrase to score."),
    region: str = _RegionOpt,
    provider: str | None = _ProviderOpt,
    force: bool = _ForceOpt,
    cache_ttl: float = _CacheTtlOpt,
    json_output: bool = output.JsonOption,
    quiet: bool = output.QuietOption,
) -> None:
    """Estimate keyword competition/difficulty, vitality, and Direct bids (cascades to mutagen.check_key).

    Example: {cli} keyword-difficulty "ремонт квартир" --provider mutagen --json
    """
    resp = VisibilityClient(providers=provider, force=force, cache_ttl=cache_ttl).keyword_difficulty(query, region=region)
    _emit_response(ctx, resp)
