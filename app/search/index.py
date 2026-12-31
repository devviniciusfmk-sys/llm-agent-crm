"""Load demo/documents into kb_documents and kb_chunks. `python -m app.search.index`."""
from __future__ import annotations

import os
from pathlib import Path

from app.search.corpus import CORPUS_VERSION, Document, Section, load_documents
from app.search.embed import embed

_SCHEMA = Path(__file__).resolve().parents[2] / "contracts" / "001_init.sql"


def main() -> None:
    url = os.environ.get("DATABASE_URL")
    if not url:
        raise SystemExit("DATABASE_URL is required")
    count = sync_database(url)
    print(f"indexed {count} chunks from {CORPUS_VERSION}")


def sync_database(database_url: str) -> int:
    import psycopg

    documents = load_documents()
    with psycopg.connect(database_url) as conn:
        ensure_schema(conn)
        sync(conn, documents)
        count = conn.execute("SELECT count(*) FROM kb_chunks").fetchone()[0]
        conn.commit()
    return int(count)


def ensure_schema(conn: object) -> None:
    exists = conn.execute("SELECT to_regclass('public.kb_chunks')").fetchone()[0]  # type: ignore[attr-defined]
    if exists is not None:
        return
    conn.execute(_SCHEMA.read_text(encoding="utf-8"))  # type: ignore[attr-defined]


def sync(conn: object, documents: list[Document]) -> None:
    for document in documents:
        for version in document.versions:
            _sync_version(conn, document, version.version, version.active, version.sections)


def chunk_keys(conn: object) -> dict[int, tuple[str, int, int]]:
    rows = conn.execute(  # type: ignore[attr-defined]
        """
        SELECT c.id, d.slug, d.version, c.ordinal
        FROM kb_chunks AS c
        JOIN kb_documents AS d ON d.id = c.document_id
        """
    ).fetchall()
    return {int(row[0]): (str(row[1]), int(row[2]), int(row[3])) for row in rows}


def _sync_version(
    conn: object,
    document: Document,
    version: int,
    active: bool,
    sections: tuple[Section, ...],
) -> None:
    with conn.transaction():  # type: ignore[attr-defined]
        row = conn.execute(  # type: ignore[attr-defined]
            "SELECT id, active FROM kb_documents WHERE slug = %s AND version = %s",
            (document.slug, version),
        ).fetchone()
        if row is None:
            inserted = conn.execute(  # type: ignore[attr-defined]
                """
                INSERT INTO kb_documents (slug, title, lang, version, active)
                VALUES (%s, %s, %s, %s, false)
                RETURNING id
                """,
                (document.slug, document.title, document.lang, version),
            ).fetchone()
            document_id = int(inserted[0])
            for ordinal, section in enumerate(sections):
                vector = embed(f"{section.heading} {section.body}")
                conn.execute(  # type: ignore[attr-defined]
                    """
                    INSERT INTO kb_chunks (document_id, ordinal, heading, body, embedding)
                    VALUES (%s, %s, %s, %s, %s::vector)
                    """,
                    (document_id, ordinal, section.heading, section.body, _literal(vector)),
                )
            if active:
                _activate(conn, document.slug, document_id)
            return
        document_id = int(row[0])
        is_active = bool(row[1])
        if active and not is_active:
            _activate(conn, document.slug, document_id)
        elif not active and is_active:
            conn.execute(  # type: ignore[attr-defined]
                "UPDATE kb_documents SET active = false WHERE id = %s",
                (document_id,),
            )


def _activate(conn: object, slug: str, document_id: int) -> None:
    conn.execute(  # type: ignore[attr-defined]
        "UPDATE kb_documents SET active = false WHERE slug = %s AND id <> %s",
        (slug, document_id),
    )
    conn.execute(  # type: ignore[attr-defined]
        "UPDATE kb_documents SET active = true WHERE id = %s",
        (document_id,),
    )


def _literal(vector: list[float]) -> str:
    return "[" + ",".join(f"{value:.6f}" for value in vector) + "]"


if __name__ == "__main__":
    main()
