"""Tests for staleclaim.scanner module."""

import unittest
import tempfile
import os
import shutil
import sys
from pathlib import Path

# Add project root to path
PROJECT_ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

from staleclaim.scanner import scan
from staleclaim.models import Document


class TestScanner(unittest.TestCase):
    """Test the document scanner."""

    def setUp(self):
        self.tmpdir = tempfile.mkdtemp(prefix="staleclaim_test_")
        self.root = Path(self.tmpdir)

    def tearDown(self):
        shutil.rmtree(self.tmpdir, ignore_errors=True)

    def write(self, rel_path: str, content: str):
        """Helper to write a file under the temp root."""
        path = self.root / rel_path
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")

    def test_scans_md_txt_rst_by_default(self):
        """Scanner should include .md, .txt, .rst files by default."""
        self.write("a.md", "# Markdown")
        self.write("b.txt", "Plain text")
        self.write("c.rst", "Restructured text")
        self.write("d.py", "Python code")  # should be excluded

        docs = scan(str(self.root))
        paths = [d.path for d in docs]
        self.assertIn("a.md", paths)
        self.assertIn("b.txt", paths)
        self.assertIn("c.rst", paths)
        self.assertNotIn("d.py", paths)

    def test_extension_filtering_via_include(self):
        """Custom include tuple should filter extensions."""
        self.write("a.md", "Markdown")
        self.write("b.txt", "Text")
        self.write("c.log", "Log file")

        docs = scan(str(self.root), include=(".md", ".log"))
        paths = [d.path for d in docs]
        self.assertIn("a.md", paths)
        self.assertIn("c.log", paths)
        self.assertNotIn("b.txt", paths)

    def test_exclude_dirs_skips_directories(self):
        """Excluded directories should not be traversed."""
        self.write("root.md", "Root")
        self.write(".git/config", "Git config")
        self.write("node_modules/pkg/index.js", "JS")
        self.write(".venv/lib/site.py", "Python")
        self.write("venv/lib/site.py", "Python")
        self.write("__pycache__/mod.pyc", "Bytecode")
        self.write("dist/bundle.js", "Bundle")
        self.write("build/out.o", "Object")

        docs = scan(str(self.root))
        paths = [d.path for d in docs]
        self.assertIn("root.md", paths)
        self.assertNotIn(".git/config", paths)
        self.assertNotIn("node_modules/pkg/index.js", paths)
        self.assertNotIn(".venv/lib/site.py", paths)
        self.assertNotIn("venv/lib/site.py", paths)
        self.assertNotIn("__pycache__/mod.pyc", paths)
        self.assertNotIn("dist/bundle.js", paths)
        self.assertNotIn("build/out.o", paths)

    def test_relative_paths_use_forward_slashes(self):
        """Returned paths should be relative with forward slashes."""
        self.write("subdir/nested.md", "Nested")
        self.write("top.md", "Top")

        docs = scan(str(self.root))
        paths = [d.path for d in docs]
        for p in paths:
            self.assertNotIn("\\", p, f"Path {p!r} contains backslash")
        self.assertIn("subdir/nested.md", paths)
        self.assertIn("top.md", paths)

    def test_paths_sorted_for_deterministic_output(self):
        """Documents should be returned sorted by path."""
        self.write("zebra.md", "Z")
        self.write("alpha.md", "A")
        self.write("beta.md", "B")

        docs = scan(str(self.root))
        paths = [d.path for d in docs]
        self.assertEqual(paths, ["alpha.md", "beta.md", "zebra.md"])

    def test_document_contains_text_and_lines(self):
        """Each Document should have the full text and split lines."""
        content = "Line 1\nLine 2\nLine 3"
        self.write("test.md", content)

        docs = scan(str(self.root))
        self.assertEqual(len(docs), 1)
        doc = docs[0]
        self.assertEqual(doc.text, content)
        self.assertEqual(doc.lines, ["Line 1", "Line 2", "Line 3"])

    def test_document_has_written_at_timezone_aware(self):
        """Each Document should have a timezone-aware written_at."""
        self.write("test.md", "Content")

        docs = scan(str(self.root))
        self.assertEqual(len(docs), 1)
        written_at = docs[0].written_at
        self.assertIsNotNone(written_at.tzinfo)
        self.assertIsNotNone(written_at.tzinfo.utcoffset(written_at))

    def test_single_file_scan(self):
        """Scanning a single file path should work."""
        file_path = self.root / "single.md"
        file_path.write_text("# Single File\n\nContent here.", encoding="utf-8")

        docs = scan(str(file_path))
        self.assertEqual(len(docs), 1)
        self.assertEqual(docs[0].path, "single.md")
        self.assertIn("Single File", docs[0].text)

    @unittest.skipIf(sys.platform == "win32", "chmod not reliable on Windows")
    def test_skips_unreadable_files(self):
        """Files that cannot be read should be skipped silently."""
        self.write("good.md", "Good")
        # Create a file and remove read permissions (Unix-like)
        bad_path = self.root / "bad.md"
        bad_path.write_text("Bad", encoding="utf-8")
        try:
            bad_path.chmod(0o000)
        except (OSError, NotImplementedError):
            self.skipTest("chmod not supported")
        else:
            try:
                docs = scan(str(self.root))
                paths = [d.path for d in docs]
                self.assertIn("good.md", paths)
                self.assertNotIn("bad.md", paths)
            finally:
                bad_path.chmod(0o644)

    def test_empty_directory_returns_empty_list(self):
        """Empty directory should return empty list."""
        docs = scan(str(self.root))
        self.assertEqual(docs, [])

    def test_nested_subdirectories(self):
        """Files in nested subdirectories should be found."""
        self.write("level1/level2/level3/deep.md", "Deep")

        docs = scan(str(self.root))
        paths = [d.path for d in docs]
        self.assertIn("level1/level2/level3/deep.md", paths)


if __name__ == "__main__":
    unittest.main()