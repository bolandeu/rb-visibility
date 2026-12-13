"""Short-term response cache (default 5 min TTL) backed by PostgreSQL (`VISIBILITY_DATABASE_URL`) or local SQLite.

Prevents paying twice when a pipeline crashes and restarts within the TTL window; pass `force=True` (`--force`) to bypass.
"""

from __future__ import annotations

import contextlib
import hashlib
import importlib
import json
import os
import sqlite3
import time
from pathlib import Path
from typing import Any

from platformdirs import user_cache_dir

__all__ = ["DEFAULT_TTL_SECONDS", "ResponseCache", "make_cache_key"]

DEFAULT_TTL_SECONDS = 300.0  # 5 minutes short-term crash-recovery cache
_TABLE = "visibility_cache"

_DDL = f"""
CREATE TABLE IF NOT EXISTS {_TABLE} (
    cache_key TEXT PRIMARY KEY,
    provider TEXT NOT NULL,
    operation TEXT NOT NULL,
    target TEXT NOT NULL,
    region TEXT NOT NULL,
    payload_json TEXT NOT NULL,
    fetched_at DOUBLE PRECISION NOT NULL
)
"""


def make_cache_key(
    *,
    operation: str,
    target: str,
    region: str,
    providers: list[str],
    extra: dict[str, Any] | None = None,
) -> str:
    """Build a deterministic SHA-256 cache key for a visibility query."""
    canonical = json.dumps(
        {
            "op": operation,
            "target": target,
            "region": region,
            "providers": providers,
            "extra": extra or {},
        },
        sort_keys=True,
        ensure_ascii=False,
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


class ResponseCache:
    """Short-term TTL cache supporting PostgreSQL (`VISIBILITY_DATABASE_URL`) and local SQLite."""

    def __init__(
        self,
        *,
        database_url: str | None = None,
        sqlite_path: Path | None = None,
    ) -> None:
        env_url = os.environ.get("VISIBILITY_DATABASE_URL", "").strip()
        self._pg_url = (database_url if database_url is not None else env_url).strip() or None
        if self._pg_url and not self._pg_url.startswith(("postgres://", "postgresql://")):
            self._pg_url = None
        self._sqlite_path = sqlite_path or (Path(user_cache_dir("rb-visibility")) / "cache.sqlite")
        self._initialized = False

    @property
    def backend_kind(self) -> str:
        return "postgres" if self._pg_url else "sqlite"

    def _connect_sqlite(self) -> sqlite3.Connection:
        self._sqlite_path.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(str(self._sqlite_path), timeout=10.0)
        if not self._initialized:
            conn.execute(_DDL)
            conn.commit()
            self._initialized = True
        return conn

    def _connect_pg(self) -> Any:
        psycopg = importlib.import_module("psycopg")

        conn = psycopg.connect(self._pg_url or "", autocommit=True)
        if not self._initialized:
            with conn.cursor() as cur:
                cur.execute(_DDL)
            self._initialized = True
        return conn

    def get(self, cache_key: str, *, ttl_seconds: float = DEFAULT_TTL_SECONDS) -> dict[str, Any] | None:
        """Return cached response dict if present and younger than `ttl_seconds`, else `None`."""
        if ttl_seconds <= 0:
            return None
        cutoff = time.time() - ttl_seconds
        if self._pg_url:
            try:
                with self._connect_pg() as conn, conn.cursor() as cur:
                    cur.execute(
                        f"SELECT payload_json FROM {_TABLE} WHERE cache_key = %s AND fetched_at >= %s",  # noqa: S608
                        (cache_key, cutoff),
                    )
                    row = cur.fetchone()
                    return json.loads(row[0]) if row else None
            except Exception:
                return None

        try:
            with contextlib.closing(self._connect_sqlite()) as conn:
                row = conn.execute(
                    f"SELECT payload_json FROM {_TABLE} WHERE cache_key = ? AND fetched_at >= ?",  # noqa: S608
                    (cache_key, cutoff),
                ).fetchone()
                return json.loads(row[0]) if row else None
        except Exception:
            return None

    def put(
        self,
        cache_key: str,
        *,
        provider: str,
        operation: str,
        target: str,
        region: str,
        payload: dict[str, Any],
    ) -> None:
        """Upsert a successful response into the short-term cache (never raises on cache I/O failure)."""
        now = time.time()
        blob = json.dumps(payload, ensure_ascii=False)
        if self._pg_url:
            try:
                with self._connect_pg() as conn, conn.cursor() as cur:
                    cur.execute(
                        f"""
                        INSERT INTO {_TABLE} (cache_key, provider, operation, target, region, payload_json, fetched_at)
                        VALUES (%s, %s, %s, %s, %s, %s, %s)
                        ON CONFLICT (cache_key) DO UPDATE SET
                            provider = EXCLUDED.provider,
                            payload_json = EXCLUDED.payload_json,
                            fetched_at = EXCLUDED.fetched_at
                        """,  # noqa: S608
                        (cache_key, provider, operation, target, region, blob, now),
                    )
            except Exception:  # noqa: S110
                pass
            return

        try:
            with contextlib.closing(self._connect_sqlite()) as conn:
                conn.execute(
                    f"""
                    INSERT INTO {_TABLE} (cache_key, provider, operation, target, region, payload_json, fetched_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT(cache_key) DO UPDATE SET
                        provider = excluded.provider,
                        payload_json = excluded.payload_json,
                        fetched_at = excluded.fetched_at
                    """,  # noqa: S608
                    (cache_key, provider, operation, target, region, blob, now),
                )
                conn.commit()
        except Exception:  # noqa: S110
            pass

    def prune(self, *, older_than_seconds: float = DEFAULT_TTL_SECONDS) -> int:
        """Delete expired rows older than `older_than_seconds`; returns deleted row count."""
        cutoff = time.time() - max(0.0, older_than_seconds)
        if self._pg_url:
            with self._connect_pg() as conn, conn.cursor() as cur:
                cur.execute(f"DELETE FROM {_TABLE} WHERE fetched_at < %s", (cutoff,))  # noqa: S608
                return int(cur.rowcount or 0)
        with contextlib.closing(self._connect_sqlite()) as conn:
            cur = conn.execute(f"DELETE FROM {_TABLE} WHERE fetched_at < ?", (cutoff,))  # noqa: S608
            conn.commit()
            return int(cur.rowcount or 0)
