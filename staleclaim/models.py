from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime


CATEGORIES = (
    "relative_time",
    "version",
    "status",
    "superlative",
    "price",
    "forecast",
)

SEVERITIES = (
    "low",
    "medium",
    "high",
)


@dataclass(frozen=True)
class Document:
    path: str
    text: str
    written_at: datetime
    lines: list[str]


@dataclass(frozen=True)
class Claim:
    doc_path: str
    line_no: int
    sentence: str
    trigger: str
    category: str
    half_life_days: float


@dataclass(frozen=True)
class Finding:
    claim: Claim
    age_days: float
    staleness: float
    severity: str