"""Staleness scoring using a half-life decay model.

A claim's staleness grows as 1 - 0.5**(age_days / half_life_days), reaching 0.5 at
one half-life, 0.75 at two half-lives, and asymptotically approaching 1.0.
"""

from __future__ import annotations

from datetime import datetime
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from .models import Claim, Finding


MEDIUM_AT = 0.25
HIGH_AT = 0.6


def score(claim: Claim, written_at: datetime, now: datetime) -> Finding:
    """Score a claim's staleness based on its age and half-life.

    Args:
        claim: The claim to score.
        written_at: When the document was written (timezone-aware).
        now: Current time (timezone-aware).

    Returns:
        A Finding with the claim, its age, staleness score, and severity.

    Raises:
        ValueError: If either datetime is naive (lacks timezone info).
    """
    if written_at.tzinfo is None or written_at.tzinfo.utcoffset(written_at) is None:
        raise ValueError("written_at must be timezone-aware")
    if now.tzinfo is None or now.tzinfo.utcoffset(now) is None:
        raise ValueError("now must be timezone-aware")

    age_seconds = (now - written_at).total_seconds()
    age_days = max(0.0, age_seconds / 86400.0)

    if claim.half_life_days <= 0:
        staleness = 1.0
    else:
        staleness = 1.0 - 0.5 ** (age_days / claim.half_life_days)

    staleness = round(staleness, 4)

    if staleness >= HIGH_AT:
        severity = "high"
    elif staleness >= MEDIUM_AT:
        severity = "medium"
    else:
        severity = "low"

    from .models import Finding

    return Finding(
        claim=claim,
        age_days=age_days,
        staleness=staleness,
        severity=severity,
    )


def rank(findings: list[Finding]) -> list[Finding]:
    """Rank findings by staleness descending, then doc_path, then line_no.

    Args:
        findings: List of findings to rank.

    Returns:
        New list sorted by the ranking criteria.
    """
    return sorted(
        findings,
        key=lambda f: (-f.staleness, f.claim.doc_path, f.claim.line_no),
    )


def filter_min(findings: list[Finding], min_severity: str) -> list[Finding]:
    """Keep findings at or above the given severity threshold.

    Args:
        findings: List of findings to filter.
        min_severity: Minimum severity to keep ('low', 'medium', or 'high').

    Returns:
        Filtered list of findings.

    Raises:
        ValueError: If min_severity is not a known severity name.
    """
    severity_order = {"low": 0, "medium": 1, "high": 2}
    if min_severity not in severity_order:
        raise ValueError(f"Unknown severity: {min_severity!r}. Expected one of: low, medium, high")

    min_level = severity_order[min_severity]
    return [f for f in findings if severity_order[f.severity] >= min_level]


def summarize(findings: list[Finding]) -> dict:
    """Summarize findings by counts across severities, categories, and files.

    Args:
        findings: List of findings to summarize.

    Returns:
        Dictionary with total count, by_severity, by_category, and files count.
    """
    by_severity = {"low": 0, "medium": 0, "high": 0}
    by_category = {}
    doc_paths = set()

    for f in findings:
        by_severity[f.severity] += 1
        by_category[f.claim.category] = by_category.get(f.claim.category, 0) + 1
        doc_paths.add(f.claim.doc_path)

    return {
        "total": len(findings),
        "by_severity": by_severity,
        "by_category": by_category,
        "files": len(doc_paths),
    }