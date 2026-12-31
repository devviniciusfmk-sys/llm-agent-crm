from __future__ import annotations

from app.search import create_search
from app.search.corpus import load_documents
from app.search.index import chunk_keys, sync


def test_reload_keeps_ids_and_hides_the_retired_clause(database_url: str) -> None:
    import psycopg

    documents = load_documents()
    with psycopg.connect(database_url) as conn:
        sync(conn, documents)
        first = chunk_keys(conn)
        sync(conn, documents)
        second = chunk_keys(conn)
        conn.commit()
    assert first == second
    assert len(first) >= 6

    search = create_search(database_url)
    assert search.find("Onde leio a cláusula gp10legado?") == []
    assert search.find("   ") == []
    assert search.find("Quanto custa a bateria estacionária de 550 watts?") == []

    hits = search.find("¿Se instala sobre amianto?", limit=5)
    assert hits
    assert hits[0].document_title.startswith("Instalación")
    assert "amianto" in hits[0].body
    assert len(search.find("¿Se instala sobre amianto?", limit=1)) == 1
