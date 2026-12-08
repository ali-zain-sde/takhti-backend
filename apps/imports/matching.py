import re
from collections.abc import Sequence
from dataclasses import dataclass
from difflib import SequenceMatcher

from apps.imports.fields import ImportField

MINIMUM_CONFIDENCE = 0.75
_NOISE = re.compile(r"[^\w\s]|_")
_SPACES = re.compile(r"\s+")
_FILLER_WORDS = frozenset({"of", "the", "s", "number", "no", "num"})


@dataclass(frozen=True, slots=True)
class ColumnMatch:
    column: int
    header: str
    field: str | None
    confidence: float


def normalise(header: str) -> str:
    return _SPACES.sub(" ", _NOISE.sub(" ", header.casefold())).strip()


def suggest_mapping(headers: Sequence[str], fields: Sequence[ImportField]) -> list[ColumnMatch]:
    candidates = sorted(
        (
            (_score(header, field), column, field.key)
            for column, header in enumerate(headers)
            for field in fields
        ),
        reverse=True,
    )
    assigned: dict[int, tuple[str, float]] = {}
    used_fields: set[str] = set()
    for score, column, key in candidates:
        if score < MINIMUM_CONFIDENCE or column in assigned or key in used_fields:
            continue
        assigned[column] = (key, score)
        used_fields.add(key)
    return [
        ColumnMatch(
            column=column,
            header=header,
            field=assigned[column][0] if column in assigned else None,
            confidence=round(assigned[column][1], 2) if column in assigned else 0.0,
        )
        for column, header in enumerate(headers)
    ]


def _score(header: str, field: ImportField) -> float:
    cleaned = normalise(header)
    if not cleaned:
        return 0.0
    essential = _essential(cleaned)
    best = 0.0
    for alias in field.aliases:
        candidate = normalise(alias)
        if cleaned == candidate or (essential and essential == _essential(candidate)):
            return 1.0
        best = max(best, SequenceMatcher(None, cleaned, candidate).ratio())
    return best


def _essential(text: str) -> str:
    return " ".join(word for word in text.split() if word not in _FILLER_WORDS)
