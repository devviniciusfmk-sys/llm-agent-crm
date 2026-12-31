"""Block E. One search instance for the API, the worker and the evals."""
from __future__ import annotations

from app.search.embed import embed
from app.search.rank import MIN_COSINE, POOL, fuse
from app.search.text import to_tsquery_or
from contracts.interfaces import Passage, Search


class PgSearch:
    """Hybrid search: `simple` text index plus cosine on the local lexical hash.

    The hash is what `vector(384)` stores. It is not a neural embedding.
    """

    def __init__(self, database_url: str) -> None:
        if not database_url:
            raise ValueError("database_url is required")
        self._database_url = database_url

    def find(self, question: str, *, limit: int = 5) -> list[Passage]:
        if limit < 1 or not question.strip():
            return []
        import psycopg

        with psycopg.connect(self._database_url) as conn:
            fused = fuse(_text_ids(conn, question), _vector_ids(conn, question))[:limit]
            if not fused:
                return []
            ids = [chunk_id for chunk_id, _score in fused]
            rows = conn.execute(
                """
                SELECT c.id, d.title, c.heading, c.body
                FROM kb_chunks AS c
                JOIN kb_documents AS d ON d.id = c.document_id
                WHERE d.active AND c.id = ANY(%s)
                """,
                (ids,),
            ).fetchall()
        by_id = {row[0]: row for row in rows}
        passages: list[Passage] = []
        for chunk_id, score in fused:
            row = by_id.get(chunk_id)
            if row is None:
                continue
            passages.append(Passage(int(row[0]), str(row[1]), str(row[2]), str(row[3]), float(score)))
        return passages


def create_search(database_url: str) -> Search:
    return PgSearch(database_url)


def _text_ids(conn: object, question: str) -> list[int]:
    query = to_tsquery_or(question)
    if query is None:
        return []
    rows = conn.execute(  # type: ignore[attr-defined]
        """
        WITH query AS (SELECT to_tsquery('simple', %s) AS tsq)
        SELECT c.id
        FROM kb_chunks AS c
        JOIN kb_documents AS d ON d.id = c.document_id
        CROSS JOIN query
        WHERE d.active AND c.search @@ query.tsq
        ORDER BY ts_rank(c.search, query.tsq) DESC, c.id ASC
        LIMIT %s
        """,
        (query, POOL),
    ).fetchall()
    return [int(row[0]) for row in rows]


def _vector_ids(conn: object, question: str) -> list[int]:
    vector = embed(question)
    if not any(vector):
        return []
    rows = conn.execute(  # type: ignore[attr-defined]
        """
        WITH scored AS (
            SELECT c.id, (c.embedding <=> %s::vector) AS dist
            FROM kb_chunks AS c
            JOIN kb_documents AS d ON d.id = c.document_id
            WHERE d.active
        )
        SELECT id
        FROM scored
        WHERE (1 - dist) >= %s
        ORDER BY dist ASC, id ASC
        LIMIT %s
        """,
        (_literal(vector), MIN_COSINE, POOL),
    ).fetchall()
    return [int(row[0]) for row in rows]


def _literal(vector: list[float]) -> str:
    return "[" + ",".join(f"{value:.6f}" for value in vector) + "]"
