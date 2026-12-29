"""Tests for staleclaim.cli module."""

import unittest
import tempfile
import json
import os
import sys
import shutil
from pathlib import Path

# Add project root to path so we can import staleclaim
PROJECT_ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

from staleclaim.cli import main


class TestCLI(unittest.TestCase):
    """Test the command-line interface."""

    def setUp(self):
        self.tmpdir = tempfile.mkdtemp(prefix="staleclaim_cli_test_")
        self.root = Path(self.tmpdir)

    def tearDown(self):
        shutil.rmtree(self.tmpdir, ignore_errors=True)

    def write(self, rel_path: str, content: str):
        """Helper to write a file under the temp root."""
        path = self.root / rel_path
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")

    def test_json_output_has_findings(self):
        """CLI with --format json should output findings."""
        # Write example docs that will trigger claims
        self.write(
            "guide.md",
            "We currently use Python 3.10.\nThe latest version is 3.2.\nThe feature is in beta.",
        )
        self.write(
            "pricing.md",
            "Starter plan is $9/month.\nWe plan to add SSO next quarter.",
        )

        output_file = self.root / "output.json"
        # Use a far-future date so claims have high staleness
        exit_code = main([
            str(self.root),
            "--format", "json",
            "--now", "2030-01-01T00:00:00Z",
            "-o", str(output_file),
        ])

        self.assertEqual(exit_code, 0, "CLI should exit with code 0")
        self.assertTrue(output_file.exists(), "Output file should be created")

        with output_file.open("r", encoding="utf-8") as f:
            data = json.load(f)

        # Check JSON structure
        self.assertIn("version", data)
        self.assertIn("findings", data)
        self.assertIn("summary", data)
        self.assertEqual(data["version"], 1)

        # Should have findings from the test documents
        self.assertGreater(len(data["findings"]), 0, "Should detect at least one claim")

        # Check finding structure
        for finding in data["findings"]:
            self.assertIn("path", finding)
            self.assertIn("line", finding)
            self.assertIn("category", finding)
            self.assertIn("trigger", finding)
            self.assertIn("sentence", finding)
            self.assertIn("age_days", finding)
            self.assertIn("staleness", finding)
            self.assertIn("severity", finding)

        # Check summary structure
        summary = data["summary"]
        self.assertIn("total", summary)
        self.assertIn("by_severity", summary)
        self.assertIn("by_category", summary)
        self.assertIn("files", summary)

    def test_fail_on_high_returns_1_for_far_future_date(self):
        """--fail-on high should return exit code 1 when high-severity findings exist."""
        self.write(
            "guide.md",
            "We currently use Python 3.10.\nThe latest version is 3.2.\nThe feature is in beta.",
        )

        output_file = self.root / "output.json"
        # Far future date ensures high staleness (age >> half-life)
        exit_code = main([
            str(self.root),
            "--format", "json",
            "--now", "2030-01-01T00:00:00Z",
            "--fail-on", "high",
            "-o", str(output_file),
        ])

        self.assertEqual(exit_code, 1, "Should exit with code 1 when high-severity findings exist")

    def test_fail_on_high_returns_0_when_no_high_findings(self):
        """--fail-on high should return 0 when no high-severity findings."""
        # Use a recent date so staleness is low
        self.write(
            "guide.md",
            "We currently use Python 3.10.\nThe latest version is 3.2.",
        )

        output_file = self.root / "output.json"
        exit_code = main([
            str(self.root),
            "--format", "json",
            "--now", "2024-01-15T00:00:00Z",  # Only 2 weeks after written_at (assumed ~2024-01-01)
            "--fail-on", "high",
            "-o", str(output_file),
        ])

        self.assertEqual(exit_code, 0, "Should exit with code 0 when no high-severity findings")

    def test_fail_on_never_always_returns_0(self):
        """--fail-on never should always return 0."""
        self.write("guide.md", "We currently use Python 3.10.")

        output_file = self.root / "output.json"
        exit_code = main([
            str(self.root),
            "--format", "json",
            "--now", "2030-01-01T00:00:00Z",
            "--fail-on", "never",
            "-o", str(output_file),
        ])

        self.assertEqual(exit_code, 0)

    def test_min_severity_filters_output(self):
        """--min-severity should filter findings in output."""
        self.write("guide.md", "We currently use Python 3.10.\nThe latest version is 3.2.")

        output_file = self.root / "output.json"
        # Far future -> high staleness
        exit_code = main([
            str(self.root),
            "--format", "json",
            "--now", "2030-01-01T00:00:00Z",
            "--min-severity", "high",
            "-o", str(output_file),
        ])

        self.assertEqual(exit_code, 0)
        with output_file.open("r", encoding="utf-8") as f:
            data = json.load(f)

        # All findings should be high severity
        for finding in data["findings"]:
            self.assertEqual(finding["severity"], "high")

    def test_text_format_output(self):
        """--format text should produce text output."""
        self.write("guide.md", "We currently use Python 3.10.")

        output_file = self.root / "output.txt"
        exit_code = main([
            str(self.root),
            "--format", "text",
            "--now", "2030-01-01T00:00:00Z",
            "-o", str(output_file),
        ])

        self.assertEqual(exit_code, 0)
        self.assertTrue(output_file.exists())
        content = output_file.read_text(encoding="utf-8")
        self.assertIn("currently", content)
        self.assertIn("guide.md", content)

    def test_html_format_output(self):
        """--format html should produce valid HTML."""
        self.write("guide.md", "We currently use Python 3.10.")

        output_file = self.root / "output.html"
        exit_code = main([
            str(self.root),
            "--format", "html",
            "--now", "2030-01-01T00:00:00Z",
            "-o", str(output_file),
        ])

        self.assertEqual(exit_code, 0)
        self.assertTrue(output_file.exists())
        content = output_file.read_text(encoding="utf-8")
        self.assertIn("<!DOCTYPE html>", content)
        self.assertIn("staleclaim Report", content)
        self.assertIn("currently", content)

    def test_no_color_flag(self):
        """--no-color should disable ANSI codes in text output."""
        self.write("guide.md", "We currently use Python 3.10.")

        output_file = self.root / "output.txt"
        exit_code = main([
            str(self.root),
            "--format", "text",
            "--now", "2030-01-01T00:00:00Z",
            "--no-color",
            "-o", str(output_file),
        ])

        self.assertEqual(exit_code, 0)
        content = output_file.read_text(encoding="utf-8")
        self.assertNotIn("\033[", content, "Should not contain ANSI escape codes")

    def test_ext_flag_adds_extensions(self):
        """--ext should add file extensions to scan."""
        self.write("doc.md", "We currently use Python.")
        self.write("doc.txt", "The latest version is 3.0.")
        self.write("doc.log", "The feature is in beta.")

        output_file = self.root / "output.json"
        exit_code = main([
            str(self.root),
            "--format", "json",
            "--now", "2030-01-01T00:00:00Z",
            "--ext", "md,log",
            "-o", str(output_file),
        ])

        self.assertEqual(exit_code, 0)
        with output_file.open("r", encoding="utf-8") as f:
            data = json.load(f)

        paths = {f["path"] for f in data["findings"]}
        self.assertIn("doc.md", paths)
        self.assertIn("doc.log", paths)
        self.assertNotIn("doc.txt", paths)

    def test_nonexistent_path_returns_error_code(self):
        """Non-existent path should return exit code 2."""
        exit_code = main([
            str(self.root / "does_not_exist"),
            "--format", "json",
        ])
        self.assertEqual(exit_code, 2)

    def test_default_path_is_current_directory(self):
        """Default path should be current directory when not specified."""
        # Create a file in the temp dir and run from there
        self.write("guide.md", "We currently use Python 3.10.")

        old_cwd = os.getcwd()
        try:
            os.chdir(self.root)
            output_file = self.root / "output.json"
            exit_code = main([
                "--format", "json",
                "--now", "2030-01-01T00:00:00Z",
                "-o", str(output_file),
            ])
            self.assertEqual(exit_code, 0)
            self.assertTrue(output_file.exists())
        finally:
            os.chdir(old_cwd)


if __name__ == "__main__":
    unittest.main()