# staleclaim

Documentation rots silently. `staleclaim` tells you which sentences are probably lying now.

It scans prose documentation (`.md`, `.txt`, `.rst`) for time-sensitive claims — phrases like "currently", "the latest version is 3.2", "next quarter", "is in beta", "the fastest", "$9/month", "we plan to" — and ranks them by how likely they are to be outdated.

## Install

```bash
pip install -e .
```

Requires Python 3.10+. No third-party dependencies — only the standard library.

## Usage

```bash
# Scan current directory, show colored text output
staleclaim

# Scan a specific path
staleclaim docs/

# JSON output for CI / programmatic use
staleclaim --format json --now 2030-01-01T00:00:00Z -o report.json

# HTML report (self-contained, open in browser)
staleclaim --format html -o report.html

# Only show medium and high severity
staleclaim --min-severity medium

# Fail CI if any high-severity findings
staleclaim --fail-on high

# Custom file extensions
staleclaim --ext md,txt,rst,adoc
```

### CI Example

```yaml
# .github/workflows/docs-freshness.yml
name: Check documentation freshness
on: [push, pull_request]
jobs:
  staleclaim:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - uses: actions/setup-python@v5
        with:
          python-version: '3.11'
      - run: pip install -e .
      - run: staleclaim --fail-on high
```

## How It Works

### Half-Life Model

Each claim category has a **half-life** (in days). Staleness grows as:

```
staleness = 1 - 0.5 ** (age_days / half_life_days)
```

| Category         | Triggers (examples)                              | Half-life | Rationale                          |
|------------------|--------------------------------------------------|-----------|------------------------------------|
| `relative_time`  | currently, now, today, at the moment             | 120 days  | "Currently" ages fast              |
| `version`        | latest version is X, version X.Y, vX.Y           | 180 days  | Versions change regularly          |
| `status`         | in beta, in alpha, experimental, deprecated      | 90 days   | Status changes quickly             |
| `superlative`    | fastest, best, most robust, cheapest             | 365 days  | Marketing claims age slowly        |
| `price`          | $9/month, $49/mo, $299/year                      | 150 days  | Pricing updates periodically       |
| `forecast`       | plan to, will, coming soon, next quarter         | 60 days   | Plans change rapidly               |

**Severity thresholds:**
- **High** (≥ 0.6): age ≥ ~1.32 × half-life
- **Medium** (≥ 0.25): age ≥ 1 × half-life
- **Low** (< 0.25): age < half-life

### Age Determination

1. **Git commit date** — Uses `git log -1 --format=%cI -- <file>` for the last commit timestamp (author date, UTC).
2. **File mtime fallback** — If not in a git repo or git fails, falls back to the file's modification time (`st_mtime`, UTC).

Both produce timezone-aware UTC datetimes.

### What Gets Flagged (and What Doesn't)

**Flagged:** Natural-language claims in prose paragraphs.

**Ignored (by design):**
- Fenced code blocks (``` ``` ```)
- Inline code spans (` `code` `)
- URLs (even if they contain "latest", "v2.1", etc.)

## Limitations

- **Heuristic, not semantic** — Uses regex patterns, not NLP. False positives/negatives occur.
- **English only** — Patterns are English-specific.
- **Sentence splitting** — Uses a simple regex; complex punctuation may split incorrectly.
- **Git history required for accuracy** — Without git, file mtime may not reflect when the *content* was written (e.g., after `git checkout` or `cp`).
- **No VCS besides git** — Only git is supported for commit dates.
- **Single-file half-lives** — All claims in a category share the same half-life; context-specific tuning isn't supported.
- **No incremental mode** — Re-scans entire tree each run.

## License

MIT