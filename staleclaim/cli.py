"""Command-line interface for staleclaim."""

import argparse
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

from . import __version__
from .scanner import scan
from .detector import detect
from .scoring import score, rank, filter_min
from .report import render_text, render_json, render_html


def parse_args(argv: Optional[list[str]] = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog='staleclaim',
        description='Scan prose docs for time-sensitive claims and rank staleness likelihood.',
    )
    parser.add_argument(
        'path',
        nargs='?',
        default='.',
        help='Root path to scan (default: current directory)',
    )
    parser.add_argument(
        '--format',
        choices=('text', 'json', 'html'),
        default='text',
        help='Output format (default: text)',
    )
    parser.add_argument(
        '-o', '--output',
        type=Path,
        help='Write output to file instead of stdout (UTF-8)',
    )
    parser.add_argument(
        '--min-severity',
        choices=('low', 'medium', 'high'),
        default='low',
        help='Minimum severity to include in output (default: low)',
    )
    parser.add_argument(
        '--now',
        type=str,
        help='Override current time as ISO8601 (naive treated as UTC) for reproducible runs',
    )
    parser.add_argument(
        '--ext',
        type=str,
        help='Comma-separated list of file extensions to include (adds leading dot if missing)',
    )
    parser.add_argument(
        '--fail-on',
        choices=('low', 'medium', 'high', 'never'),
        default='never',
        help='Exit with code 1 if any finding meets or exceeds this severity (after min-severity filter)',
    )
    parser.add_argument(
        '--no-color',
        action='store_true',
        help='Disable colored output for text format',
    )
    parser.add_argument(
        '--version',
        action='version',
        version=f'%(prog)s {__version__}',
    )
    return parser.parse_args(argv)


def parse_now(value: Optional[str]) -> datetime:
    if value is None:
        return datetime.now(timezone.utc)
    dt = datetime.fromisoformat(value)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def parse_ext(value: Optional[str]) -> tuple[str, ...]:
    if value is None:
        return ('.md', '.txt', '.rst')
    exts = [e.strip() for e in value.split(',') if e.strip()]
    return tuple(e if e.startswith('.') else f'.{e}' for e in exts)


def severity_order(severity: str) -> int:
    return {'low': 0, 'medium': 1, 'high': 2}[severity]


def main(argv: Optional[list[str]] = None) -> int:
    args = parse_args(argv)

    root = Path(args.path)
    if not root.exists():
        print(f"Error: path does not exist: {root}", file=sys.stderr)
        return 2

    # Reconfigure stdout to UTF-8 on Windows
    if sys.platform == 'win32':
        sys.stdout.reconfigure(encoding='utf-8', errors='replace')
        if args.output is None:
            sys.stderr.reconfigure(encoding='utf-8', errors='replace')

    now = parse_now(args.now)
    include_exts = parse_ext(args.ext)

    # Scan documents
    documents = scan(str(root), include=include_exts)

    # Detect claims and score them
    findings = []
    for doc in documents:
        claims = detect(doc)
        for claim in claims:
            finding = score(claim, doc.written_at, now)
            findings.append(finding)

    # Filter by minimum severity
    findings = filter_min(findings, args.min_severity)

    # Rank findings
    findings = rank(findings)

    # Determine if we should use color
    use_color = (
        args.format == 'text'
        and not args.no_color
        and args.output is None
        and sys.stdout.isatty()
    )

    # Render output
    if args.format == 'text':
        output = render_text(findings, color=use_color)
    elif args.format == 'json':
        output = render_json(findings)
    else:  # html
        output = render_html(findings)

    # Write output
    if args.output:
        args.output.write_text(output, encoding='utf-8')
    else:
        print(output)

    # Check fail-on condition
    if args.fail_on != 'never':
        fail_threshold = severity_order(args.fail_on)
        if any(severity_order(f.severity) >= fail_threshold for f in findings):
            return 1

    return 0


if __name__ == '__main__':
    raise SystemExit(main())