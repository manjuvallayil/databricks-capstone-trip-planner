"""
Lakebase connection helper for the AI Trip Planner capstone.

Reuses the existing Databricks secret scope 'weather-vector-search' / key 'lakebase-url'
from Day 2. Connection resolution:
1. LAKEBASE_URL environment variable (local dev)
2. Databricks secret scope (deployed as Databricks App)
"""

import base64
import os
from contextlib import contextmanager

import pg8000.native

_SCOPE = os.environ.get("LAKEBASE_SECRET_SCOPE", "weather-vector-search")
_KEY = os.environ.get("LAKEBASE_SECRET_KEY", "lakebase-url")


def _lakebase_url() -> str:
    url = os.environ.get("LAKEBASE_URL")
    if url:
        return url
    from databricks.sdk import WorkspaceClient
    w = WorkspaceClient()
    secret = w.secrets.get_secret(scope=_SCOPE, key=_KEY)
    return base64.b64decode(secret.value).decode("utf-8")


def _parse_url():
    from urllib.parse import urlparse
    parsed = urlparse(_lakebase_url())
    return {
        "host": parsed.hostname,
        "port": parsed.port or 5432,
        "database": parsed.path.lstrip('/'),
        "user": parsed.username,
        "password": parsed.password,
    }


def get_connection():
    """Return a pg8000 native connection to Lakebase."""
    params = _parse_url()
    return pg8000.native.Connection(
        host=params["host"],
        port=params["port"],
        database=params["database"],
        user=params["user"],
        password=params["password"],
        ssl_context=True,
    )


def run_query(sql: str, **params) -> list[dict]:
    """Run a read query and return rows as list of dicts.
    
    Use :name placeholders in SQL and pass values as keyword args:
        run_query("SELECT * FROM trips WHERE id = :tid", tid="abc123")
    """
    conn = get_connection()
    try:
        rows = conn.run(sql, **params) if params else conn.run(sql)
        if conn.columns:
            cols = [col["name"] for col in conn.columns]
            return [dict(zip(cols, row)) for row in rows]
        return rows
    finally:
        conn.close()


def run_write(sql: str, **params) -> int:
    """Run an INSERT/UPDATE/DELETE.
    
    Use :name placeholders in SQL and pass values as keyword args:
        run_write("INSERT INTO x (id) VALUES (:id)", id="abc123")
    """
    conn = get_connection()
    try:
        conn.run(sql, **params) if params else conn.run(sql)
        return 1
    finally:
        conn.close()
