"""The six fictional Sol do Pampa documents. Search reads only the active version."""
from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

CORPUS_VERSION = "sol-do-pampa-demo-1"
_LANGS = frozenset({"pt", "en", "es"})


@dataclass(frozen=True)
class Section:
    heading: str
    body: str


@dataclass(frozen=True)
class DocVersion:
    version: int
    active: bool
    sections: tuple[Section, ...]


@dataclass(frozen=True)
class Document:
    slug: str
    title: str
    lang: str
    versions: tuple[DocVersion, ...]


def documents_dir() -> Path:
    return Path(__file__).resolve().parents[2] / "demo" / "documents"


def load_documents(folder: Path | None = None) -> list[Document]:
    root = folder or documents_dir()
    documents: list[Document] = []
    slugs: set[str] = set()
    for path in sorted(root.glob("*.json")):
        payload = json.loads(path.read_text(encoding="utf-8"))
        document = _parse(payload, path.name)
        if document.slug in slugs:
            raise ValueError(f"duplicate slug {document.slug}")
        slugs.add(document.slug)
        documents.append(document)
    if len(documents) != 6:
        raise ValueError(f"expected 6 documents, found {len(documents)}")
    return documents


def _parse(payload: dict[str, object], name: str) -> Document:
    slug = str(payload["slug"])
    title = str(payload["title"])
    lang = str(payload["lang"])
    if lang not in _LANGS:
        raise ValueError(f"{name}: lang must be pt, en or es")
    raw_versions = payload["versions"]
    if not isinstance(raw_versions, list) or not raw_versions:
        raise ValueError(f"{name}: versions missing")
    versions: list[DocVersion] = []
    seen: set[int] = set()
    active = 0
    for item in raw_versions:
        if not isinstance(item, dict):
            raise ValueError(f"{name}: version must be an object")
        number = int(item["version"])
        if number in seen or number < 1:
            raise ValueError(f"{name}: bad version {number}")
        seen.add(number)
        flag = bool(item["active"])
        active += int(flag)
        sections = _sections(item.get("sections"), name)
        versions.append(DocVersion(number, flag, sections))
    if active != 1:
        raise ValueError(f"{name}: exactly one active version is required")
    return Document(slug, title, lang, tuple(versions))


def _sections(raw: object, name: str) -> tuple[Section, ...]:
    if not isinstance(raw, list) or not raw:
        raise ValueError(f"{name}: sections missing")
    sections: list[Section] = []
    for item in raw:
        if not isinstance(item, dict):
            raise ValueError(f"{name}: section must be an object")
        heading = str(item.get("heading", "")).strip()
        body = str(item.get("body", "")).strip()
        if not heading or not body:
            raise ValueError(f"{name}: heading and body are required")
        sections.append(Section(heading, body))
    return tuple(sections)
