"""Controlled tag vocabulary: normalize whatever a person or the model proposes."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path
from typing import Any

import yaml

from .settings import PKG, get_settings

SINGLE = ("type", "maturity")
MULTI = ("discipline", "topics")
CATEGORIES = MULTI + SINGLE


def slug(value: str) -> str:
    value = str(value).strip().lower()
    value = re.sub(r"[\s_/]+", "-", value)
    return re.sub(r"[^a-z0-9+\-]", "", value)


@dataclass
class Taxonomy:
    allowed: dict[str, list[str]]
    synonyms: dict[str, str] = field(default_factory=dict)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "Taxonomy":
        data = dict(data or {})
        syn = {slug(k): slug(v) for k, v in (data.pop("synonyms", None) or {}).items()}
        allowed = {k: [slug(v) for v in (vals or [])] for k, vals in data.items()}
        for c in CATEGORIES:
            allowed.setdefault(c, [])
        return cls(allowed=allowed, synonyms=syn)

    @classmethod
    def load(cls, path: Path | None = None) -> "Taxonomy":
        path = Path(path) if path else get_settings().taxonomy_file
        if not path.is_file():
            path = PKG / "taxonomy.default.yaml"
        return cls.from_dict(yaml.safe_load(path.read_text()) or {})

    def canonical(self, category: str, value: Any) -> str | None:
        s = slug(value)
        s = self.synonyms.get(s, s)
        return s if s in self.allowed.get(category, []) else None

    def normalize(self, tags: dict[str, Any] | None) -> tuple[dict[str, Any], list[str]]:
        """Return (clean_tags, rejected) where rejected look like 'topics:foo'."""
        tags = tags or {}
        clean: dict[str, Any] = {}
        rejected: list[str] = []
        for cat in MULTI:
            raw = tags.get(cat) or []
            if isinstance(raw, str):
                raw = [raw]
            vals: list[str] = []
            for v in raw:
                c = self.canonical(cat, v)
                if c and c not in vals:
                    vals.append(c)
                elif not c and slug(v):
                    rejected.append(f"{cat}:{slug(v)}")
            clean[cat] = vals
        for cat in SINGLE:
            raw = tags.get(cat)
            if isinstance(raw, list):
                raw = raw[0] if raw else None
            c = self.canonical(cat, raw) if raw else None
            if raw and not c:
                rejected.append(f"{cat}:{slug(raw)}")
            clean[cat] = c
        return clean, rejected

    def flat(self, tags: dict[str, Any] | None) -> list[str]:
        """['discipline:cfd', 'type:tool', ...] for matching follows."""
        out = []
        for cat in CATEGORIES:
            v = (tags or {}).get(cat)
            for x in (v if isinstance(v, list) else [v] if v else []):
                out.append(f"{cat}:{x}")
        return out

    def prompt_block(self) -> str:
        lines = []
        for cat in CATEGORIES:
            rule = "exactly one" if cat in SINGLE else "zero or more"
            lines.append(f"- {cat} ({rule}): {', '.join(self.allowed.get(cat, []))}")
        return "\n".join(lines)

    def as_dict(self) -> dict[str, Any]:
        return {**{c: self.allowed.get(c, []) for c in CATEGORIES}, "synonyms": self.synonyms}


@lru_cache
def get_taxonomy() -> Taxonomy:
    return Taxonomy.load()
