"""Hybrid search: keyword TF-IDF (always) + semantic embeddings (when EMBEDDING_MODEL is set).

Keyword search finds exact terms ("HDF5", "NASTRAN"); embeddings find the same idea in
different words ("convert tunnel data" ~ "wind tunnel CSV to standard format").
"""

from __future__ import annotations

import math
import re
from collections import Counter
from typing import Any, Iterable

_TOKEN = re.compile(r"[a-z0-9][a-z0-9+\-]*")
_STOP = set(
    "a an and are as at be by for from has have in into is it its of on or that the this to was were will with "
    "we our you your can i me my do does any anyone someone something there their them".split()
)
FIELD_WEIGHTS = {"name": 3.0, "summary": 2.0, "tags": 2.0, "problem_solved": 1.5, "description": 1.0,
                 "owner": 1.0, "packages": 2.0}
SEMANTIC_WEIGHT = 0.6
RELATIVE_CUTOFF = 0.45


def tokenize(text: str) -> list[str]:
    return [t for t in _TOKEN.findall((text or "").lower()) if t not in _STOP and len(t) > 1]


def entry_fields(e: dict[str, Any]) -> dict[str, str]:
    tags = e.get("tags") or {}
    words: list[str] = []
    for v in tags.values():
        words.extend(v if isinstance(v, list) else [v] if v else [])
    return {
        "name": e.get("name") or "",
        "summary": e.get("summary") or "",
        "tags": " ".join(str(w).replace("-", " ") + " " + str(w) for w in words),
        "problem_solved": e.get("problem_solved") or "",
        "description": e.get("description") or "",
        "owner": " ".join(str(e.get(k) or "") for k in ("owner_name", "owner_username", "owner_team")),
        "packages": " ".join(e.get("package_names") or []),
    }


def embedding_text(e: dict[str, Any]) -> str:
    f = entry_fields(e)
    return f"{f['name']}. {f['summary']} {f['problem_solved']} {f['description']} Tags: {f['tags']}"[:6000]


def cosine(a: list[float] | None, b: list[float] | None) -> float:
    if not a or not b or len(a) != len(b):
        return 0.0
    dot = sum(x * y for x, y in zip(a, b))
    na = math.sqrt(sum(x * x for x in a)) or 1.0
    nb = math.sqrt(sum(y * y for y in b)) or 1.0
    return dot / (na * nb)


class SearchIndex:
    def __init__(self, entries: Iterable[dict[str, Any]]):
        self.entries = list(entries)
        docs = []
        for e in self.entries:
            c: Counter = Counter()
            for field, text in entry_fields(e).items():
                for tok in tokenize(text):
                    c[tok] += FIELD_WEIGHTS.get(field, 1.0)
            docs.append(c)
        df: Counter = Counter()
        for d in docs:
            df.update(d.keys())
        n = max(len(docs), 1)
        self.idf = {t: math.log((1 + n) / (1 + f)) + 1 for t, f in df.items()}
        self.vectors = [self._vec(d) for d in docs]

    def _vec(self, counts: Counter) -> dict[str, float]:
        v = {t: (1 + math.log(c)) * self.idf.get(t, 1.0) for t, c in counts.items() if c > 0}
        norm = math.sqrt(sum(x * x for x in v.values())) or 1.0
        return {t: x / norm for t, x in v.items()}

    @staticmethod
    def _dot(a: dict[str, float], b: dict[str, float]) -> float:
        if len(a) > len(b):
            a, b = b, a
        return sum(x * b.get(t, 0.0) for t, x in a.items())

    def search(
        self,
        query: str = "",
        *,
        query_embedding: list[float] | dict[str, list[float]] | None = None,
        filters: dict[str, str | None] | None = None,
        limit: int = 20,
        offset: int = 0,
        min_score: float = 0.0,
        exclude_ids: set[str] | None = None,
    ) -> tuple[int, list[tuple[float, dict[str, Any]]]]:
        """Return (total_matches, [(score, entry), ...]) for the requested page.
        `query_embedding` may be a dict of embedding_key -> vector: each entry is then compared only with the
        query vector from the same AI and model (vectors from different models aren't comparable)."""
        filters = {k: v for k, v in (filters or {}).items() if v}
        qv = self._vec(Counter(tokenize(query))) if query.strip() else None
        hits = []
        for vec, e in zip(self.vectors, self.entries):
            if exclude_ids and e.get("id") in exclude_ids:
                continue
            if not _passes(e, filters):
                continue
            if qv is None and not query_embedding:
                score = 1.0
            else:
                kw = self._dot(qv, vec) if qv else 0.0
                qe = query_embedding.get(e.get("embedding_key") or "") if isinstance(query_embedding, dict) else query_embedding
                sem = cosine(qe, e.get("embedding")) if qe and e.get("embedding") else None
                score = kw if sem is None else (SEMANTIC_WEIGHT * sem + (1 - SEMANTIC_WEIGHT) * kw)
                if score <= min_score:
                    continue
            hits.append((round(score, 4), e))
        if qv is None and not query_embedding:
            hits.sort(key=lambda h: (str(h[1].get("updated_at") or "")), reverse=True)
        else:
            hits.sort(key=lambda h: (-h[0], h[1].get("name") or ""))
            # Embeddings give every document some similarity; keep only results reasonably
            # close to the best match so "convert tunnel data" doesn't return the whole catalog.
            if hits:
                floor = hits[0][0] * RELATIVE_CUTOFF
                hits = [h for h in hits if h[0] >= floor]
        return len(hits), hits[offset : offset + limit]


def _passes(e: dict[str, Any], f: dict[str, str]) -> bool:
    tags = e.get("tags") or {}
    if f.get("discipline") and f["discipline"] not in (tags.get("discipline") or []):
        return False
    if f.get("topic") and f["topic"] not in (tags.get("topics") or []):
        return False
    if f.get("type") and tags.get("type") != f["type"]:
        return False
    if f.get("maturity") and tags.get("maturity") != f["maturity"]:
        return False
    if f.get("owner"):
        o = f["owner"].lower()
        if o not in " ".join(str(e.get(k) or "") for k in ("owner_username", "owner_name", "owner_team")).lower():
            return False
    if f.get("team") and f["team"].lower() != str(e.get("owner_team") or "").lower():
        return False
    return True
