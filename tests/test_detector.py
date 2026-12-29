"""Tests for staleclaim.detector module."""

import unittest
import sys
from datetime import datetime, timezone
from pathlib import Path

# Add project root to path
PROJECT_ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

from staleclaim.models import Document, Claim
from staleclaim.detector import detect


class TestDetector(unittest.TestCase):
    """Test claim detection across categories and edge cases."""

    def make_doc(self, path: str, text: str) -> Document:
        """Helper to create a Document with a fixed written_at."""
        lines = text.splitlines()
        return Document(
            path=path,
            text=text,
            written_at=datetime(2024, 1, 1, 0, 0, 0, tzinfo=timezone.utc),
            lines=lines,
        )

    def test_relative_time_category(self):
        """Detect relative time expressions."""
        doc = self.make_doc(
            "guide.md",
            "We currently use Python 3.10.\nRight now it works.\nThis week we released.\n"
            "Next quarter we plan.\nAs of today it works.\nRecently we updated.\n"
            "These days it is fast.\nSoon it will be ready.\nIn the last few days.\nThis year is new.",
        )
        claims = detect(doc)
        triggers = [c.trigger for c in claims]
        categories = [c.category for c in claims]

        # Check expected triggers are found
        self.assertIn("currently", triggers)
        self.assertIn("Right now", triggers)
        self.assertIn("This week", triggers)
        self.assertIn("Next quarter", triggers)
        self.assertIn("As of today", triggers)
        self.assertIn("Recently", triggers)
        self.assertIn("These days", triggers)
        self.assertIn("Soon", triggers)
        self.assertIn("In the last few days", triggers)
        self.assertIn("This year", triggers)

        # All should be relative_time category
        for c in claims:
            if c.trigger in ("currently", "Right now", "This week", "Next quarter",
                            "As of today", "Recently", "These days", "Soon",
                            "In the last few days", "This year"):
                self.assertEqual(c.category, "relative_time")

    def test_version_category(self):
        """Detect version-related claims."""
        doc = self.make_doc(
            "readme.md",
            "The latest version is 3.2.1 and it's great.\nNode 18+ is required.",
        )
        claims = detect(doc)
        triggers = [c.trigger for c in claims]

        self.assertIn("latest version", triggers)
        self.assertIn("Node 18+", triggers)
        for c in claims:
            if c.trigger in ("latest version", "Node 18+"):
                self.assertEqual(c.category, "version")

    def test_status_category(self):
        """Detect status markers."""
        doc = self.make_doc(
            "roadmap.md",
            "The feature is in beta.\nThis API is experimental.\nThe old endpoint is deprecated.\n"
            "Coming soon: new UI.\nNot yet supported.\nWork in progress.\nUnder development.\n"
            "Still in alpha.\nTODO: fix this.",
        )
        claims = detect(doc)
        triggers = [c.trigger for c in claims]

        self.assertIn("is in beta", triggers)
        self.assertIn("experimental", triggers)
        self.assertIn("deprecated", triggers)
        self.assertIn("Coming soon", triggers)
        self.assertIn("Not yet supported", triggers)
        self.assertIn("Work in progress", triggers)
        self.assertIn("Under development", triggers)
        self.assertIn("Still in alpha", triggers)
        self.assertIn("TODO", triggers)

        for c in claims:
            if c.trigger in ("is in beta", "experimental", "deprecated", "Coming soon",
                            "Not yet supported", "Work in progress", "Under development",
                            "Still in alpha", "TODO"):
                self.assertEqual(c.category, "status")

    def test_superlative_category(self):
        """Detect superlative claims."""
        doc = self.make_doc(
            "marketing.md",
            "Our platform is the fastest on the market.\nState of the art technology.\nIndustry-leading performance.",
        )
        claims = detect(doc)
        triggers = [c.trigger for c in claims]

        self.assertIn("the fastest", triggers)
        self.assertIn("State of the art", triggers)
        self.assertIn("Industry-leading", triggers)
        for c in claims:
            if c.trigger in ("the fastest", "State of the art", "Industry-leading"):
                self.assertEqual(c.category, "superlative")
                self.assertEqual(c.half_life_days, 365.0)

    def test_price_category(self):
        """Detect price mentions."""
        doc = self.make_doc(
            "pricing.md",
            "Starter plan is $9/month.\nProfessional costs $49/mo.\nEnterprise is $299/year.\nFree tier available.",
        )
        claims = detect(doc)
        triggers = [c.trigger for c in claims]

        self.assertIn("$9/month", triggers)
        self.assertIn("costs $49/mo", triggers)
        self.assertIn("$299/year", triggers)
        self.assertIn("Free tier", triggers)
        for c in claims:
            if c.trigger in ("$9/month", "costs $49/mo", "$299/year"):
                self.assertEqual(c.category, "price")
                self.assertEqual(c.half_life_days, 150.0)
            if c.trigger == "Free tier":
                self.assertEqual(c.category, "price")
                self.assertEqual(c.half_life_days, 240.0)

    def test_forecast_category(self):
        """Detect forecast/planning statements."""
        doc = self.make_doc(
            "roadmap.md",
            "We plan to add SSO next quarter.\nSupport is coming soon.\nWe will launch in Q3.\n"
            "By end of 2024.\nIn Q2 2025.\nUpcoming features.\nIn a future release.",
        )
        claims = detect(doc)
        triggers = [c.trigger for c in claims]

        self.assertIn("We plan to", triggers)
        self.assertIn("coming soon", triggers)
        self.assertIn("We will launch", triggers)
        self.assertIn("By end of 2024", triggers)
        self.assertIn("In Q2 2025", triggers)
        self.assertIn("Upcoming", triggers)
        self.assertIn("In a future release", triggers)
        for c in claims:
            if c.trigger in ("We plan to", "We will launch",
                            "By end of 2024", "In Q2 2025", "Upcoming", "In a future release"):
                self.assertEqual(c.category, "forecast")
                self.assertEqual(c.half_life_days, 60.0)
            # "coming soon" is categorized as status, not forecast
            if c.trigger == "coming soon":
                self.assertEqual(c.category, "status")
                self.assertEqual(c.half_life_days, 60.0)

    def test_code_fence_ignored(self):
        """Claims inside fenced code blocks should not be detected."""
        doc = self.make_doc(
            "guide.md",
            "We currently support Python 3.10.\n\n```python\ncurrently = 'this should not be flagged'\nprint(currently)\n```\n\nThe latest version is 3.2.",
        )
        claims = detect(doc)
        triggers = [c.trigger for c in claims]

        # Should detect the ones outside code fence
        self.assertIn("currently", triggers)
        self.assertIn("latest version", triggers)
        # Should NOT detect the one inside code fence
        self.assertNotIn("'this should not be flagged'", triggers)
        # The code block content should not produce any claims
        code_triggers = [c.trigger for c in claims if c.line_no >= 4 and c.line_no <= 6]
        self.assertEqual(len(code_triggers), 0)

    def test_inline_code_ignored(self):
        """Claims inside inline code spans should not be detected."""
        doc = self.make_doc(
            "readme.md",
            "The `v2.1` API is deprecated.\nUse `latest` branch for development.\nThe actual latest version is 3.0.",
        )
        claims = detect(doc)
        triggers = [c.trigger for c in claims]

        # Should detect the one outside inline code
        self.assertIn("latest version", triggers)
        self.assertIn("deprecated", triggers)
        # Should NOT detect those inside inline code
        self.assertNotIn("v2.1", triggers)
        self.assertNotIn("latest", [t for t in triggers if t == "latest"])

    def test_url_latest_ignored(self):
        """URLs containing 'latest' should not trigger version detection."""
        doc = self.make_doc(
            "readme.md",
            "See https://docs.example.com/latest/guide.html for details.\nThe latest version is 2.0.",
        )
        claims = detect(doc)
        triggers = [c.trigger for c in claims]

        self.assertIn("latest version", triggers)
        # URL should not produce a claim
        self.assertNotIn("https://docs.example.com/latest/guide.html", triggers)

    def test_line_numbers_are_correct(self):
        """Line numbers should be 1-based and match the sentence's line."""
        doc = self.make_doc(
            "test.md",
            "Line 1: no claim here.\nLine 2: currently using v1.\nLine 3: also fine.\nLine 4: the latest version is 5.0.",
        )
        claims = detect(doc)
        line_map = {c.trigger: c.line_no for c in claims}
        self.assertEqual(line_map.get("currently"), 2)
        self.assertEqual(line_map.get("latest version"), 4)

    def test_claim_has_correct_doc_path(self):
        """Each claim should carry the document's path."""
        doc = self.make_doc("docs/guide.md", "We currently support it.")
        claims = detect(doc)
        for c in claims:
            self.assertEqual(c.doc_path, "docs/guide.md")

    def test_claim_has_full_sentence(self):
        """Claim should include the full sentence containing the trigger."""
        doc = self.make_doc("test.md", "We currently use Python 3.10 for development.")
        claims = detect(doc)
        self.assertEqual(len(claims), 1)
        self.assertEqual(claims[0].sentence, "We currently use Python 3.10 for development.")
        self.assertEqual(claims[0].trigger, "currently")

    def test_case_insensitive_detection(self):
        """Detection should be case-insensitive."""
        doc = self.make_doc(
            "test.md",
            "We CURRENTLY use it.\nThe LATEST VERSION IS 3.0.\nIN BETA feature.",
        )
        claims = detect(doc)
        triggers = [c.trigger for c in claims]
        # Triggers preserve original case
        self.assertIn("CURRENTLY", triggers)
        self.assertIn("LATEST VERSION", triggers)
        self.assertIn("IN BETA", triggers)
        categories = {c.trigger: c.category for c in claims}
        self.assertEqual(categories.get("CURRENTLY"), "relative_time")
        self.assertEqual(categories.get("LATEST VERSION"), "version")
        self.assertEqual(categories.get("IN BETA"), "status")

    def test_multiple_triggers_same_line(self):
        """Multiple triggers on same line should produce separate claims."""
        doc = self.make_doc(
            "test.md",
            "Currently the latest version is 3.0 and it is the fastest.",
        )
        claims = detect(doc)
        triggers = [c.trigger for c in claims]
        categories = [c.category for c in claims]

        self.assertIn("Currently", triggers)
        self.assertIn("latest version", triggers)
        self.assertIn("the fastest", triggers)
        self.assertEqual(len(claims), 3)
        # Check categories
        cat_map = {c.trigger: c.category for c in claims}
        self.assertEqual(cat_map.get("Currently"), "relative_time")
        self.assertEqual(cat_map.get("latest version"), "version")
        self.assertEqual(cat_map.get("the fastest"), "superlative")


if __name__ == "__main__":
    unittest.main()