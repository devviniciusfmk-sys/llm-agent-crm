"""Same fusion as Postgres, over the files. Used when no database is configured."""
from __future__ import annotations

from dataclasses import dataclass

from app.search.corpus import Document, load_documents
from app.search.embed import cosine, embed
from app.search.rank import MIN_COSINE, POOL, fuse
from app.search.text import simple_tokens, sql_terms


@dataclass(frozen=True)
class Chunk:
    chunk_id: int
    slug: str
    version: int
    ordinal: int
    title: str
    heading: str
    body: str
    active: bool
    tokens: frozenset[str]
    vector: tuple[float, ...]


def index_documents(documents: list[Document] | None = None) -> list[Chunk]:
    chunks: list[Chunk] = []
    next_id = 1
    for document in documents or load_documents():
        for version in document.versions:
            for ordinal, section in enumerate(version.sections):
                text = f"{section.heading} {section.body}"
                chunks.append(
                    Chunk(
                        chunk_id=next_id,
                        slug=document.slug,
                        version=version.version,
                        ordinal=ordinal,
                        title=document.title,
                        heading=section.heading,
                        body=section.body,
                        active=version.active,
                        tokens=frozenset(simple_tokens(text)),
                        vector=tuple(embed(text)),
                    )
                )
                next_id += 1
    return chunks


def find_keys(question: str, chunks: list[Chunk] | None = None, *, limit: int = 5) -> list[tuple[str, int, int]]:
    """Active hits as (slug, version, ordinal), best first. Empty when nothing is relevant."""
    if limit < 1 or not question.strip():
        return []
    rows = chunks if chunks is not None else index_documents()
    active = [chunk for chunk in rows if chunk.active]
    terms = sql_terms(question)
    text_hits: list[tuple[float, int]] = []
    if terms:
        for chunk in active:
            overlap = sum(1 for term in terms if term in chunk.tokens)
            if overlap:
                text_hits.append((overlap / len(terms), chunk.chunk_id))
        text_hits.sort(key=lambda item: (-item[0], item[1]))
    query_vector = embed(question)
    vector_hits: list[tuple[float, int]] = []
    if any(query_vector):
        for chunk in active:
            similarity = cosine(query_vector, list(chunk.vector))
            if similarity >= MIN_COSINE:
                vector_hits.append((similarity, chunk.chunk_id))
        vector_hits.sort(key=lambda item: (-item[0], item[1]))
    by_id = {chunk.chunk_id: chunk for chunk in active}
    fused = fuse(
        [chunk_id for _, chunk_id in text_hits[:POOL]],
        [chunk_id for _, chunk_id in vector_hits[:POOL]],
    )
    return [(by_id[chunk_id].slug, by_id[chunk_id].version, by_id[chunk_id].ordinal) for chunk_id, _ in fused[:limit]]
