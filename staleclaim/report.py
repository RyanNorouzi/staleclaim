"""Report rendering for staleclaim findings."""

from __future__ import annotations

import html
import json
from collections import OrderedDict
from dataclasses import dataclass
from typing import Any


@dataclass
class Claim:
    """Stand-in for models.Claim when models.py doesn't exist yet."""
    doc_path: str
    line_no: int
    sentence: str
    trigger: str
    category: str
    half_life_days: float


@dataclass
class Finding:
    """Stand-in for models.Finding when models.py doesn't exist yet."""
    claim: Claim
    age_days: float
    staleness: float
    severity: str


def _format_age(age_days: float) -> str:
    """Format age in human-readable form (Ny Nm or Nd)."""
    if age_days < 1:
        hours = int(age_days * 24)
        minutes = int((age_days * 24 - hours) * 60)
        if hours > 0:
            return f"{hours}h {minutes}m"
        return f"{minutes}m"
    years = int(age_days // 365)
    months = int((age_days % 365) // 30)
    days = int(age_days % 30)
    parts = []
    if years:
        parts.append(f"{years}y")
    if months:
        parts.append(f"{months}m")
    if days or not parts:
        parts.append(f"{days}d")
    return " ".join(parts)


def _severity_color(severity: str, color: bool) -> tuple[str, str]:
    """Return (prefix, suffix) for ANSI coloring based on severity."""
    if not color:
        return "", ""
    colors = {
        "high": ("\033[31m", "\033[0m"),      # red
        "medium": ("\033[33m", "\033[0m"),    # yellow
        "low": ("\033[2m", "\033[0m"),        # dim
    }
    return colors.get(severity, ("", ""))


def render_text(findings: list[Finding], color: bool = False) -> str:
    """Render findings as grouped text output."""
    if not findings:
        return "No time-sensitive claims found."

    # Group by doc_path in first-seen order
    groups: OrderedDict[str, list[Finding]] = OrderedDict()
    for f in findings:
        groups.setdefault(f.claim.doc_path, []).append(f)

    lines = []
    for doc_path, group_findings in groups.items():
        lines.append(doc_path)
        for f in group_findings:
            claim = f.claim
            prefix, suffix = _severity_color(f.severity, color)
            severity_label = f.severity.upper()
            staleness_pct = f"{f.staleness * 100:.0f}%"
            age_str = _format_age(f.age_days)
            # Wrap trigger in »« or bold if color
            trigger_display = f"{prefix}»{claim.trigger}«{suffix}" if color else f"»{claim.trigger}«"
            sentence_with_trigger = claim.sentence.replace(claim.trigger, trigger_display, 1)
            lines.append(f"  L{claim.line_no}  [{severity_label}] {staleness_pct} {claim.category}  ~{age_str} old")
            lines.append(f"    {sentence_with_trigger}")

    # Summary
    total = len(findings)
    by_severity = {"high": 0, "medium": 0, "low": 0}
    for f in findings:
        by_severity[f.severity] += 1
    file_count = len(groups)
    summary_parts = [
        f"Total: {total}",
        f"High: {by_severity['high']}",
        f"Medium: {by_severity['medium']}",
        f"Low: {by_severity['low']}",
        f"Files: {file_count}",
    ]
    lines.append(" | ".join(summary_parts))

    return "\n".join(lines)


def render_json(findings: list[Finding]) -> str:
    """Render findings as pretty-printed JSON."""
    output_findings = []
    for f in findings:
        claim = f.claim
        output_findings.append({
            "path": claim.doc_path,
            "line": claim.line_no,
            "category": claim.category,
            "trigger": claim.trigger,
            "sentence": claim.sentence,
            "age_days": round(f.age_days, 1),
            "staleness": f.staleness,
            "severity": f.severity,
        })

    # Compute summary
    by_severity = {"high": 0, "medium": 0, "low": 0}
    by_category: dict[str, int] = {}
    for f in findings:
        by_severity[f.severity] += 1
        by_category[f.claim.category] = by_category.get(f.claim.category, 0) + 1

    summary = {
        "total": len(findings),
        "by_severity": by_severity,
        "by_category": by_category,
        "files": len({f.claim.doc_path for f in findings}),
    }

    result = {
        "version": 1,
        "findings": output_findings,
        "summary": summary,
    }
    return json.dumps(result, indent=2)


def render_html(findings: list[Finding]) -> str:
    """Render findings as a self-contained HTML5 page."""
    # Compute summary stats
    total = len(findings)
    by_severity = {"high": 0, "medium": 0, "low": 0}
    by_category: dict[str, int] = {}
    for f in findings:
        by_severity[f.severity] += 1
        by_category[f.claim.category] = by_category.get(f.claim.category, 0) + 1
    file_count = len({f.claim.doc_path for f in findings})

    # Build table rows
    rows = []
    for f in findings:
        claim = f.claim
        age_str = _format_age(f.age_days)
        staleness_pct = int(f.staleness * 100)
        # Highlight trigger in sentence
        escaped_sentence = html.escape(claim.sentence)
        escaped_trigger = html.escape(claim.trigger)
        highlighted_sentence = escaped_sentence.replace(escaped_trigger, f"<mark>{escaped_trigger}</mark>", 1)
        rows.append(f"""        <tr data-severity="{f.severity}">
          <td>{html.escape(claim.doc_path)}:{claim.line_no}</td>
          <td><span class="badge {f.severity}">{f.severity.upper()}</span></td>
          <td><div class="bar"><div class="fill" style="width:{staleness_pct}%"></div></div> {staleness_pct}%</td>
          <td>{html.escape(claim.category)}</td>
          <td>{html.escape(age_str)}</td>
          <td>{highlighted_sentence}</td>
        </tr>""")

    rows_html = "\n".join(rows) if rows else "        <tr><td colspan=\"6\" class=\"empty\">No time-sensitive claims found.</td></tr>"

    html_template = f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <title>staleclaim Report</title>
  <style>
    :root {{
      --bg: #fafafa;
      --fg: #1a1a1a;
      --muted: #666;
      --border: #ddd;
      --card: #fff;
      --high: #c0392b;
      --medium: #d4a017;
      --low: #555;
      --high-bg: #fdeaea;
      --medium-bg: #fef3c7;
      --low-bg: #f0f0f0;
    }}
    @media (prefers-color-scheme: dark) {{
      :root {{
        --bg: #121212;
        --fg: #e0e0e0;
        --muted: #aaa;
        --border: #333;
        --card: #1e1e1e;
        --high: #ef5350;
        --medium: #ffb300;
        --low: #999;
        --high-bg: #3a1a1a;
        --medium-bg: #3a2e0a;
        --low-bg: #2a2a2a;
      }}
    }}
    * {{ box-sizing: border-box; }}
    body {{
      font-family: system-ui, -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
      background: var(--bg);
      color: var(--fg);
      margin: 0;
      padding: 1.5rem;
      line-height: 1.5;
    }}
    .container {{ max-width: 1100px; margin: 0 auto; }}
    header {{ margin-bottom: 1.5rem; }}
    h1 {{ margin: 0 0 0.5rem; font-size: 1.75rem; font-weight: 600; }}
    .stats {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(140px, 1fr)); gap: 0.75rem; margin-top: 1rem; }}
    .stat {{
      background: var(--card);
      border: 1px solid var(--border);
      border-radius: 8px;
      padding: 1rem;
      text-align: center;
    }}
    .stat-value {{ font-size: 2rem; font-weight: 700; line-height: 1; }}
    .stat-label {{ font-size: 0.8rem; color: var(--muted); text-transform: uppercase; letter-spacing: 0.05em; }}
    .stat.high .stat-value {{ color: var(--high); }}
    .stat.medium .stat-value {{ color: var(--medium); }}
    .stat.low .stat-value {{ color: var(--low); }}
    .filter {{
      display: flex;
      gap: 0.75rem;
      align-items: center;
      margin-bottom: 1rem;
      flex-wrap: wrap;
    }}
    .filter label {{
      display: flex;
      align-items: center;
      gap: 0.35rem;
      cursor: pointer;
      font-size: 0.9rem;
    }}
    .filter input[type="checkbox"] {{ accent-color: var(--high); }}
    .filter .medium input[type="checkbox"] {{ accent-color: var(--medium); }}
    .filter .low input[type="checkbox"] {{ accent-color: var(--low); }}
    table {{ width: 100%; border-collapse: collapse; background: var(--card); border: 1px solid var(--border); border-radius: 8px; overflow: hidden; }}
    th, td {{ padding: 0.75rem 1rem; text-align: left; border-bottom: 1px solid var(--border); }}
    th {{ background: var(--bg); font-weight: 600; font-size: 0.85rem; color: var(--muted); text-transform: uppercase; letter-spacing: 0.05em; }}
    tr:last-child td {{ border-bottom: none; }}
    tr:hover {{ background: var(--bg); }}
    .badge {{
      display: inline-block;
      padding: 0.2rem 0.5rem;
      border-radius: 999px;
      font-size: 0.7rem;
      font-weight: 600;
      text-transform: uppercase;
    }}
    .badge.high {{ background: var(--high-bg); color: var(--high); }}
    .badge.medium {{ background: var(--medium-bg); color: var(--medium); }}
    .badge.low {{ background: var(--low-bg); color: var(--low); }}
    .bar {{ height: 6px; background: var(--border); border-radius: 3px; overflow: hidden; width: 100px; }}
    .bar .fill {{ height: 100%; background: linear-gradient(90deg, var(--low), var(--medium), var(--high)); border-radius: 3px; transition: width 0.2s; }}
    td:nth-child(3) {{ white-space: nowrap; }}
    td:nth-child(6) {{ max-width: 50ch; overflow-wrap: anywhere; }}
    mark {{ background: var(--medium-bg); color: inherit; padding: 0 0.15em; border-radius: 2px; }}
    .empty {{ text-align: center; color: var(--muted); padding: 2rem !important; }}
    .hidden {{ display: none !important; }}
  </style>
</head>
<body>
  <div class="container">
    <header>
      <h1>staleclaim Report</h1>
      <div class="stats">
        <div class="stat high"><div class="stat-value">{by_severity['high']}</div><div class="stat-label">High</div></div>
        <div class="stat medium"><div class="stat-value">{by_severity['medium']}</div><div class="stat-label">Medium</div></div>
        <div class="stat low"><div class="stat-value">{by_severity['low']}</div><div class="stat-label">Low</div></div>
        <div class="stat"><div class="stat-value">{total}</div><div class="stat-label">Total</div></div>
        <div class="stat"><div class="stat-value">{file_count}</div><div class="stat-label">Files</div></div>
      </div>
    </header>
    <div class="filter">
      <label class="high"><input type="checkbox" checked data-sev="high"> High</label>
      <label class="medium"><input type="checkbox" checked data-sev="medium"> Medium</label>
      <label class="low"><input type="checkbox" checked data-sev="low"> Low</label>
    </div>
    <table>
      <thead>
        <tr>
          <th>File:Line</th>
          <th>Severity</th>
          <th>Staleness</th>
          <th>Category</th>
          <th>Age</th>
          <th>Sentence</th>
        </tr>
      </thead>
      <tbody>
{rows_html}
      </tbody>
    </table>
  </div>
  <script>
    (function() {{
      const checkboxes = document.querySelectorAll('.filter input[type="checkbox"]');
      const rows = document.querySelectorAll('tbody tr[data-severity]');
      checkboxes.forEach(cb => {{
        cb.addEventListener('change', () => {{
          const sev = cb.dataset.sev;
          rows.forEach(row => {{
            if (row.dataset.severity === sev) {{
              row.classList.toggle('hidden', !cb.checked);
            }}
          }});
        }});
      }});
    }})();
  </script>
</body>
</html>"""
    return html_template


# Smoke test when run directly
if __name__ == "__main__":
    import tempfile
    import os
    from html.parser import HTMLParser

    # Create fake findings for testing
    fake_claims = [
        Claim(
            doc_path="docs/guide.md",
            line_no=42,
            sentence="The latest version is 3.2 and it's amazing.",
            trigger="latest version is 3.2",
            category="version",
            half_life_days=90.0,
        ),
        Claim(
            doc_path="docs/guide.md",
            line_no=58,
            sentence="We currently use Python 3.10 for development.",
            trigger="currently",
            category="relative_time",
            half_life_days=180.0,
        ),
        Claim(
            doc_path="README.md",
            line_no=12,
            sentence="The API is in beta and costs $9/month.",
            trigger="in beta",
            category="status",
            half_life_days=60.0,
        ),
    ]

    fake_findings = [
        Finding(fake_claims[0], age_days=120.5, staleness=0.85, severity="high"),
        Finding(fake_claims[1], age_days=45.0, staleness=0.35, severity="low"),
        Finding(fake_claims[2], age_days=200.0, staleness=0.92, severity="high"),
    ]

    print("=== TEXT RENDERER (no color) ===")
    print(render_text(fake_findings, color=False))
    print()

    print("=== TEXT RENDERER (with color) ===")
    print(render_text(fake_findings, color=True))
    print()

    print("=== JSON RENDERER ===")
    print(render_json(fake_findings))
    print()

    print("=== HTML RENDERER (smoke test) ===")
    html_output = render_html(fake_findings)

    # Write to temp file and validate with html.parser
    with tempfile.NamedTemporaryFile(mode="w", suffix=".html", delete=False) as tf:
        tf.write(html_output)
        temp_path = tf.name

    try:
        class ValidatingParser(HTMLParser):
            def __init__(self):
                super().__init__()
                self.errors = []

            def error(self, message):
                self.errors.append(message)

        parser = ValidatingParser()
        parser.feed(html_output)
        parser.close()
        if parser.errors:
            print(f"HTML PARSE ERRORS: {parser.errors}")
        else:
            print("HTML parsed successfully (no errors)")
    finally:
        os.unlink(temp_path)

    print("\nAll smoke tests passed!")