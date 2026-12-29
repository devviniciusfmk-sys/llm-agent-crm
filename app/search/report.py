"""Recall@5 for the frozen question file. One row per question, then the mean."""
from __future__ import annotations

import json
from collections.abc import Callable
from pathlib import Path

Key = tuple[str, int, int]
Finder = Callable[[str], list[Key]]


def questions_path() -> Path:
    return Path(__file__).resolve().parents[2] / "evals" / "search" / "questions.json"


def load_questions(path: Path | None = None) -> dict[str, object]:
    file = path or questions_path()
    payload = json.loads(file.read_text(encoding="utf-8"))
    if not isinstance(payload, dict):
        raise ValueError("questions file must be an object")
    return payload


def score_questions(find: Finder, questions: dict[str, object]) -> dict[str, object]:
    rows = questions["questions"]
    if not isinstance(rows, list):
        raise ValueError("questions must be a list")
    failures: list[str] = []
    recalls: list[float] = []
    hits = 0
    relevant = 0
    empty_ok = 0
    empty_total = 0
    by_lang: dict[str, int] = {}
    for item in rows:
        if not isinstance(item, dict):
            raise ValueError("question must be an object")
        by_lang[str(item["lang"])] = by_lang.get(str(item["lang"]), 0) + 1
        found = find(str(item["question"]))[:5]
        expected = _expected(item["relevant"])
        label = str(item["id"])
        if not expected:
            empty_total += 1
            if found:
                failures.append(f"{label} expected an empty list, got {found}")
            else:
                empty_ok += 1
            continue
        matched = len(set(found) & set(expected))
        hits += matched
        relevant += len(expected)
        recalls.append(matched / len(expected))
        if matched < len(expected):
            failures.append(f"{label} recall {matched}/{len(expected)} found {found}")
    macro = sum(recalls) / len(recalls) if recalls else 0.0
    return {
        "recall_macro": macro,
        "hits": hits,
        "relevant": relevant,
        "empty_ok": empty_ok,
        "empty_total": empty_total,
        "failures": failures,
        "by_lang": by_lang,
        "answerable": len(recalls),
    }


def _expected(raw: object) -> list[Key]:
    if not isinstance(raw, list):
        raise ValueError("relevant must be a list")
    keys: list[Key] = []
    for item in raw:
        if not isinstance(item, dict):
            raise ValueError("relevant entry must be an object")
        keys.append((str(item["slug"]), int(item["version"]), int(item["ordinal"])))
    return keys
