from __future__ import annotations

import os
import subprocess
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterable

from .models import Document


def _is_git_worktree(root: Path) -> bool:
    """Check if root is inside a git work tree."""
    try:
        result = subprocess.run(
            ["git", "rev-parse", "--is-inside-work-tree"],
            cwd=root,
            capture_output=True,
            text=True,
            timeout=5,
        )
        return result.returncode == 0 and result.stdout.strip() == "true"
    except (subprocess.SubprocessError, FileNotFoundError, OSError):
        return False


def _git_commit_time(root: Path, file_path: Path) -> datetime | None:
    """Get the last commit time for a file from git, as UTC datetime."""
    try:
        rel_path = file_path.relative_to(root)
        result = subprocess.run(
            ["git", "log", "-1", "--format=%cI", "--", str(rel_path)],
            cwd=root,
            capture_output=True,
            text=True,
            timeout=5,
        )
        if result.returncode == 0 and result.stdout.strip():
            dt = datetime.fromisoformat(result.stdout.strip())
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)
            else:
                dt = dt.astimezone(timezone.utc)
            return dt
    except (subprocess.SubprocessError, FileNotFoundError, OSError, ValueError):
        pass
    return None


def _file_mtime_utc(file_path: Path) -> datetime:
    """Get file modification time as UTC datetime."""
    mtime = file_path.stat().st_mtime
    return datetime.fromtimestamp(mtime, tz=timezone.utc)


def scan(
    root: str,
    include: tuple[str, ...] = (".md", ".txt", ".rst"),
    exclude_dirs: tuple[str, ...] = (
        ".git",
        "node_modules",
        ".venv",
        "venv",
        "__pycache__",
        "dist",
        "build",
    ),
) -> list[Document]:
    """
    Scan a directory (or single file) for documents.

    Returns a list of Document objects sorted by path for deterministic output.
    """
    root_path = Path(root).resolve()

    # Determine if we're scanning a single file or a directory
    if root_path.is_file():
        files = [root_path]
        scan_root = root_path.parent
    else:
        scan_root = root_path
        files = []

        # Cache git availability check once per scan call
        git_available = _is_git_worktree(scan_root)

        for dirpath, dirnames, filenames in os.walk(scan_root):
            # Modify dirnames in-place to skip excluded directories
            dirnames[:] = [d for d in dirnames if d not in exclude_dirs]

            for filename in filenames:
                if any(filename.endswith(ext) for ext in include):
                    files.append(Path(dirpath) / filename)

    # Sort files by path for deterministic output
    files.sort(key=lambda p: str(p))

    documents: list[Document] = []

    for file_path in files:
        try:
            text = file_path.read_text(encoding="utf-8", errors="replace")
        except (OSError, UnicodeDecodeError):
            # If we can't read the file, skip it
            continue

        lines = text.splitlines()

        # Determine written_at
        if root_path.is_file():
            # For single file scan, check git from file's parent
            written_at = _git_commit_time(file_path.parent, file_path)
            if written_at is None:
                written_at = _file_mtime_utc(file_path)
        else:
            # For directory scan, use cached git availability
            if git_available:
                written_at = _git_commit_time(scan_root, file_path)
                if written_at is None:
                    written_at = _file_mtime_utc(file_path)
            else:
                written_at = _file_mtime_utc(file_path)

        # Get relative path with forward slashes
        if root_path.is_file():
            rel_path = file_path.name
        else:
            rel_path = str(file_path.relative_to(scan_root)).replace(os.sep, "/")

        documents.append(
            Document(
                path=rel_path,
                text=text,
                written_at=written_at,
                lines=lines,
            )
        )

    return documents