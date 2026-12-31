"""PostgreSQL access. Autocommit: every write opens its own `with conn.transaction()`."""
from __future__ import annotations

import os
from typing import Any

import psycopg
from psycopg.rows import dict_row

Conn = psycopg.Connection[dict[str, Any]]


def connect() -> Conn:
    return psycopg.connect(os.environ["DATABASE_URL"], autocommit=True, row_factory=dict_row)
