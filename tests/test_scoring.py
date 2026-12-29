"""Tests for staleclaim.scoring module."""

import unittest
from datetime import datetime, timezone, timedelta

from staleclaim.scoring import score, rank, filter_min, summarize
from staleclaim.models import Claim, Finding


class TestScoring(unittest.TestCase):
    """Test the half-life staleness scoring model."""

    def setUp(self):
        self.now = datetime(2030, 1, 1, 0, 0, 0, tzinfo=timezone.utc)

    def test_age_zero_is_low_severity(self):
        """Age 0 days should give staleness 0 and low severity."""
        claim = Claim(
            doc_path="test.md",
            line_no=1,
            sentence="Test",
            trigger="test",
            category="version",
            half_life_days=180.0,
        )
        written_at = self.now
        finding = score(claim, written_at, self.now)
        self.assertEqual(finding.age_days, 0.0)
        self.assertEqual(finding.staleness, 0.0)
        self.assertEqual(finding.severity, "low")

    def test_age_equals_half_life_gives_0_5_and_medium(self):
        """Age equal to half-life should give staleness 0.5 and medium severity."""
        claim = Claim(
            doc_path="test.md",
            line_no=1,
            sentence="Test",
            trigger="test",
            category="version",
            half_life_days=180.0,
        )
        written_at = self.now - timedelta(days=180)
        finding = score(claim, written_at, self.now)
        self.assertAlmostEqual(finding.age_days, 180.0, places=1)
        self.assertEqual(finding.staleness, 0.5)
        self.assertEqual(finding.severity, "medium")

    def test_age_2x_half_life_gives_0_75_and_high(self):
        """Age equal to 2x half-life should give staleness 0.75 and high severity."""
        claim = Claim(
            doc_path="test.md",
            line_no=1,
            sentence="Test",
            trigger="test",
            category="version",
            half_life_days=180.0,
        )
        written_at = self.now - timedelta(days=360)
        finding = score(claim, written_at, self.now)
        self.assertAlmostEqual(finding.age_days, 360.0, places=1)
        self.assertEqual(finding.staleness, 0.75)
        self.assertEqual(finding.severity, "high")

    def test_naive_written_at_raises_value_error(self):
        """Naive datetime for written_at should raise ValueError."""
        claim = Claim(
            doc_path="test.md",
            line_no=1,
            sentence="Test",
            trigger="test",
            category="version",
            half_life_days=180.0,
        )
        naive_written = datetime(2020, 1, 1)  # no timezone
        with self.assertRaises(ValueError) as cm:
            score(claim, naive_written, self.now)
        self.assertIn("timezone-aware", str(cm.exception))

    def test_naive_now_raises_value_error(self):
        """Naive datetime for now should raise ValueError."""
        claim = Claim(
            doc_path="test.md",
            line_no=1,
            sentence="Test",
            trigger="test",
            category="version",
            half_life_days=180.0,
        )
        aware_written = datetime(2020, 1, 1, tzinfo=timezone.utc)
        naive_now = datetime(2030, 1, 1)  # no timezone
        with self.assertRaises(ValueError) as cm:
            score(claim, aware_written, naive_now)
        self.assertIn("timezone-aware", str(cm.exception))

    def test_rank_orders_by_staleness_desc_then_path_then_line(self):
        """Rank should sort by staleness descending, then doc_path, then line_no."""
        claims = [
            Claim("b.md", 10, "s", "t", "cat", 100.0),
            Claim("a.md", 5, "s", "t", "cat", 100.0),
            Claim("a.md", 1, "s", "t", "cat", 100.0),
        ]
        findings = [
            Finding(claims[0], 100.0, 0.5, "medium"),
            Finding(claims[1], 200.0, 0.75, "high"),
            Finding(claims[2], 50.0, 0.25, "low"),
        ]
        ranked = rank(findings)
        # High staleness first
        self.assertEqual(ranked[0].claim.doc_path, "a.md")
        self.assertEqual(ranked[0].claim.line_no, 5)
        # Then medium
        self.assertEqual(ranked[1].claim.doc_path, "b.md")
        self.assertEqual(ranked[1].claim.line_no, 10)
        # Then low
        self.assertEqual(ranked[2].claim.doc_path, "a.md")
        self.assertEqual(ranked[2].claim.line_no, 1)

    def test_filter_min_keeps_at_or_above_threshold(self):
        """filter_min should keep findings at or above the given severity."""
        findings = [
            Finding(Claim("a.md", 1, "s", "t", "cat", 100.0), 10.0, 0.1, "low"),
            Finding(Claim("b.md", 1, "s", "t", "cat", 100.0), 100.0, 0.4, "medium"),
            Finding(Claim("c.md", 1, "s", "t", "cat", 100.0), 200.0, 0.8, "high"),
        ]
        # min low -> all
        self.assertEqual(len(filter_min(findings, "low")), 3)
        # min medium -> medium and high
        self.assertEqual(len(filter_min(findings, "medium")), 2)
        self.assertEqual(filter_min(findings, "medium")[0].severity, "medium")
        self.assertEqual(filter_min(findings, "medium")[1].severity, "high")
        # min high -> high only
        self.assertEqual(len(filter_min(findings, "high")), 1)
        self.assertEqual(filter_min(findings, "high")[0].severity, "high")

    def test_filter_min_invalid_severity_raises(self):
        """filter_min with unknown severity should raise ValueError."""
        findings = [Finding(Claim("a.md", 1, "s", "t", "cat", 100.0), 10.0, 0.1, "low")]
        with self.assertRaises(ValueError) as cm:
            filter_min(findings, "critical")
        self.assertIn("Unknown severity", str(cm.exception))

    def test_summarize_counts_by_severity_category_files(self):
        """summarize should return correct counts."""
        findings = [
            Finding(Claim("a.md", 1, "s", "t", "version", 100.0), 10.0, 0.1, "low"),
            Finding(Claim("a.md", 2, "s", "t", "version", 100.0), 100.0, 0.4, "medium"),
            Finding(Claim("b.md", 1, "s", "t", "price", 100.0), 200.0, 0.8, "high"),
            Finding(Claim("b.md", 2, "s", "t", "status", 100.0), 300.0, 0.9, "high"),
        ]
        summary = summarize(findings)
        self.assertEqual(summary["total"], 4)
        self.assertEqual(summary["by_severity"], {"low": 1, "medium": 1, "high": 2})
        self.assertEqual(summary["by_category"], {"version": 2, "price": 1, "status": 1})
        self.assertEqual(summary["files"], 2)

    def test_zero_half_life_gives_staleness_1(self):
        """Zero or negative half-life should give staleness 1.0 (max)."""
        claim = Claim(
            doc_path="test.md",
            line_no=1,
            sentence="Test",
            trigger="test",
            category="version",
            half_life_days=0.0,
        )
        written_at = self.now - timedelta(days=1)
        finding = score(claim, written_at, self.now)
        self.assertEqual(finding.staleness, 1.0)
        self.assertEqual(finding.severity, "high")


if __name__ == "__main__":
    unittest.main()