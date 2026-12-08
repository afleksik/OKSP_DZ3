"""Соединения с PostgreSQL 16 через psycopg 3 (синхронный драйвер)."""
from __future__ import annotations

from flask import g
from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool

from .config import settings

_pool: ConnectionPool | None = None


def init_pool() -> ConnectionPool:
    global _pool
    if _pool is not None:
        return _pool
    _pool = ConnectionPool(
        settings.DATABASE_URL,
        min_size=settings.POOL_MIN,
        max_size=settings.POOL_MAX,
        kwargs={
            "row_factory": dict_row,
            "application_name": "lancet-dz1",
            "prepare_threshold": None,
            "options": f"-c search_path={settings.DB_SCHEMA}",
        },
        configure=_prepare_connection,
        open=False,
    )
    _pool.open(wait=True)
    return _pool


def _prepare_connection(conn) -> None:
    conn.execute("SET TIME ZONE 'Europe/Moscow'")
    conn.commit()


def pool() -> ConnectionPool:
    return _pool or init_pool()


def connection():
    """Одно соединение на запрос: так страница видит согласованный снимок."""
    if "db_conn" not in g:
        g.db_conn = pool().getconn()
    return g.db_conn


def release(exc: BaseException | None = None) -> None:
    conn = g.pop("db_conn", None)
    if conn is None:
        return
    try:
        conn.rollback()
    except Exception:
        pass
    pool().putconn(conn)


def close_pool() -> None:
    global _pool
    if _pool is not None:
        _pool.close()
        _pool = None
