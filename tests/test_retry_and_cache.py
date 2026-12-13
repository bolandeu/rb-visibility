"""Tests for HTTP exponential-backoff retries and 5-minute short-term response cache (SQLite + --force)."""

from __future__ import annotations

from pathlib import Path

import httpx
import pytest

from rb_visibility import MutagenProvider, ProviderError, ResponseCache, VisibilityClient


def test_http_retry_recovers_on_transient_502_and_429() -> None:
    calls = {"n": 0}

    def flaky(request: httpx.Request) -> httpx.Response:
        calls["n"] += 1
        if calls["n"] == 1:
            return httpx.Response(502, text="bad gateway")
        if calls["n"] == 2:
            return httpx.Response(429, headers={"Retry-After": "1"}, text="rate limited")
        return httpx.Response(200, json={"balance": 99.5})

    mut = MutagenProvider(token="tok", transport=httpx.MockTransport(flaky), max_retries=3, retry_delay=0.0)
    bal = mut.balance()
    assert bal.ok is True
    assert bal.balance == 99.5
    assert calls["n"] == 3


def test_http_retry_exhausts_after_max_attempts() -> None:
    calls = {"n": 0}

    def always_503(request: httpx.Request) -> httpx.Response:
        calls["n"] += 1
        return httpx.Response(503, text="unavailable")

    mut = MutagenProvider(token="tok", transport=httpx.MockTransport(always_503), max_retries=3, retry_delay=0.0)
    with pytest.raises(ProviderError, match="after 3 attempts"):
        mut.domain_overview("example.ru")
    assert calls["n"] == 3


def test_short_term_cache_hit_force_bypass_and_prune(tmp_path: Path) -> None:
    calls = {"n": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        calls["n"] += 1
        return httpx.Response(
            200,
            json=[{"word": f"диван v{calls['n']}", "pos": 1, "url": "https://example.ru/a", "ws": 1000}],
        )

    cache = ResponseCache(database_url="", sqlite_path=tmp_path / "vis.sqlite")
    assert cache.backend_kind == "sqlite"

    mut = MutagenProvider(token="tok", transport=httpx.MockTransport(handler), retry_delay=0.0)
    client = VisibilityClient(instances={"mutagen": mut}, cache=cache, cache_ttl=300.0)

    # First call hits API and caches
    r1 = client.page_keywords("https://example.ru/a", providers="mutagen")
    assert r1.ok is True and r1.from_cache is False and calls["n"] == 1

    # Second call within 5 min returns cached response — zero API calls!
    r2 = client.page_keywords("https://example.ru/a", providers="mutagen")
    assert r2.ok is True and r2.from_cache is True and calls["n"] == 1
    assert r2.items[0]["query"] == "диван v1"

    # --force bypasses cache and hits API live
    client_force = VisibilityClient(instances={"mutagen": mut}, cache=cache, cache_ttl=300.0, force=True)
    r3 = client_force.page_keywords("https://example.ru/a", providers="mutagen")
    assert r3.ok is True and r3.from_cache is False and calls["n"] == 2
    assert r3.items[0]["query"] == "диван v2"

    # Prune with older_than_seconds=0 clears entries
    deleted = cache.prune(older_than_seconds=0.0)
    assert deleted >= 1


def test_postgres_cache_backend_path(monkeypatch: pytest.MonkeyPatch) -> None:
    store: dict[str, tuple[str, float]] = {}

    class _FakeCursor:
        def __init__(self) -> None:
            self._row: tuple[str] | None = None
            self.rowcount = 0

        def __enter__(self) -> _FakeCursor:
            return self

        def __exit__(self, *args: object) -> None:
            return None

        def execute(self, sql: str, params: tuple | None = None) -> None:
            if "INSERT INTO" in sql and params:
                store[params[0]] = (params[5], float(params[6]))
            elif "SELECT payload_json" in sql and params:
                entry = store.get(params[0])
                self._row = (entry[0],) if entry and entry[1] >= float(params[1]) else None
            elif "DELETE FROM" in sql and params:
                cutoff = float(params[0])
                dead = [k for k, (_, ts) in store.items() if ts < cutoff]
                for k in dead:
                    del store[k]
                self.rowcount = len(dead)

        def fetchone(self) -> tuple[str] | None:
            return self._row

    class _FakeConn:
        def __enter__(self) -> _FakeConn:
            return self

        def __exit__(self, *args: object) -> None:
            return None

        def cursor(self) -> _FakeCursor:
            return _FakeCursor()

    class _FakePsycopg:
        @staticmethod
        def connect(url: str, autocommit: bool = True) -> _FakeConn:
            return _FakeConn()

    monkeypatch.setitem(__import__("sys").modules, "psycopg", _FakePsycopg)

    pg_cache = ResponseCache(database_url="postgresql://u:p@localhost:5432/cache")
    assert pg_cache.backend_kind == "postgres"
    pg_cache.put("k1", provider="mutagen", operation="page_keywords", target="u", region="213", payload={"ok": True})
    assert pg_cache.get("k1", ttl_seconds=300.0) == {"ok": True}
    assert pg_cache.get("k1", ttl_seconds=0.0) is None
    assert pg_cache.prune(older_than_seconds=0.0) == 1
