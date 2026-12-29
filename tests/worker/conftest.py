"""Database fixture for this block. Skips until TEST_DATABASE_URL is set."""
from __future__ import annotations

import os
import uuid
from collections.abc import Iterator
from pathlib import Path
from urllib.parse import urlsplit

import pytest

SCHEMA = Path(__file__).resolve().parents[2] / "contracts" / "001_init.sql"


@pytest.fixture
def database_url() -> Iterator[str]:
    admin = os.environ.get("TEST_DATABASE_URL")
    if not admin:
        pytest.skip("TEST_DATABASE_URL is not set")
    import psycopg

    name = f"test_{uuid.uuid4().hex}"
    with psycopg.connect(admin, autocommit=True) as conn:
        conn.execute(f'CREATE DATABASE "{name}"')
    url = urlsplit(admin)._replace(path=f"/{name}").geturl()
    try:
        with psycopg.connect(url, cursor_factory=psycopg.ClientCursor) as conn:
            conn.execute(SCHEMA.read_text())
            conn.commit()
        yield url
    finally:
        with psycopg.connect(admin, autocommit=True) as conn:
            conn.execute(f'DROP DATABASE "{name}" WITH (FORCE)')
