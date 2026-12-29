"""Find sentences in prose documents that are likely to go stale.

``detect(doc)`` turns a :class:`Document` into a list of :class:`Claim`.
The pipeline is:

1. Walk the document line by line and drop everything that is not prose:
   front matter, fenced and indented code, HTML comments, reference link
   definitions, horizontal rules and table separators.
2. For each prose line build two strings of identical length: ``disp``
   (what the reader sees, with Markdown links collapsed to their text) and
   ``mask`` (the same text with inline code spans and URLs blanked out).
   Rules only ever run against ``mask``, so a version number inside
   backticks or a word inside a URL can never trigger a claim, while the
   stored sentence still reads naturally.
3. Group lines into blocks (paragraphs, list items, headings, table cells),
   split blocks into sentences and remember the 1-based line each sentence
   starts on.
4. Run ``RULES`` over each sentence and keep at most one claim per
   (sentence, category), preferring the rule with the shortest half-life.

Precision matters more than recall: every rule is written to fire only on
phrasing that asserts something time-sensitive, and several rules carry a
``veto`` that rejects common non-claim uses of the same words.
"""

from __future__ import annotations

import bisect
import re
from dataclasses import dataclass
from typing import Callable, Iterator, Optional

from .models import Claim, Document

__all__ = ["Rule", "RULES", "CATEGORIES", "detect"]

CATEGORIES = ("relative_time", "version", "status", "superlative", "price", "forecast")

MAX_SENTENCE_CHARS = 300

_I = re.IGNORECASE


@dataclass(frozen=True)
class Rule:
    """One trigger pattern.

    ``veto`` receives the masked sentence and the match and returns True when
    the hit is a known false positive.
    """

    category: str
    half_life_days: float
    pattern: re.Pattern
    label: str
    veto: Optional[Callable[[str, re.Match], bool]] = None


# --------------------------------------------------------------------------
# Vetoes
# --------------------------------------------------------------------------

_IMPERATIVE_BEFORE = re.compile(
    r"\b(?:upgrade|update|install|download|get|use|pull|fetch|grab|switch|"
    r"migrate|move|try|check|ensure|make sure|always|stay on|keep)\b[\w\s'-]{0,25}$",
    _I,
)


def _veto_imperative_latest(sentence: str, m: re.Match) -> bool:
    """'Upgrade to the latest version' is advice, not a dated claim."""
    return bool(_IMPERATIVE_BEFORE.search(sentence[max(0, m.start() - 40):m.start()]))


_MONEY_CONTEXT = re.compile(
    r"\b(?:costs?|price[sd]?|pricing|pay|paid|plans?|fees?|charged?|billed|"
    r"month|monthly|year|yearly|annual|free|usd|subscription|tier|seat|license)\b",
    _I,
)


def _veto_bare_dollar_digit(sentence: str, m: re.Match) -> bool:
    """``$1`` in prose is usually a shell/regex positional, not a price."""
    if re.fullmatch(r"\$\s?\d", m.group(0)):
        return not _MONEY_CONTEXT.search(sentence)
    return False


def _veto_dollar_in_word(sentence: str, m: re.Match) -> bool:
    """Reject ``foo$1`` / ``\\$1`` style tokens, then apply the digit check."""
    if m.start() > 0 and (sentence[m.start() - 1].isalnum() or sentence[m.start() - 1] in "\\{$"):
        return True
    return _veto_bare_dollar_digit(sentence, m)


# --------------------------------------------------------------------------
# Rules
# --------------------------------------------------------------------------

_LANGS = (
    r"(?:python|cpython|pypy|node(?:\.?js)?|deno|java|jdk|openjdk|go|golang|ruby|"
    r"php|rust|\.net|dotnet|typescript|kotlin|swift|scala|perl|elixir|erlang|"
    r"django|flask|rails|react|vue|angular|postgres(?:ql)?|mysql|kubernetes|k8s)"
)
_MONTHS = (
    r"(?:jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|june?|july?|"
    r"aug(?:ust)?|sep(?:t(?:ember)?)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)"
)
# A future anchor that turns "will be added" into a forecast.
_FUTURE_ANCHOR = (
    r"(?=[^.;]*?\b(?:soon|shortly|eventually|in\s+the\s+(?:near\s+)?future|"
    r"(?:in|by|with|starting(?:\s+(?:in|with|from))?|from|as\s+of)\s+"
    r"(?:v(?:ersion)?\s?\d|\d+\.\d|the\s+(?:next|upcoming|coming|future)|"
    r"a\s+(?:future|later|subsequent|coming)|(?:early\s+|mid[- ]|late\s+)?(?:Q[1-4]|H[12]|20\d\d)|"
    + _MONTHS
    + r"\b|(?:the\s+)?(?:end|beginning|start)\s+of)))"
)


def _r(category: str, half_life: float, label: str, regex: str,
       veto: Optional[Callable[[str, re.Match], bool]] = None, flags: int = _I) -> Rule:
    return Rule(category, float(half_life), re.compile(regex, flags), label, veto)


RULES: list[Rule] = [
    # ---- relative_time -----------------------------------------------------
    _r("relative_time", 30, "this/next week", r"\b(?:this|next)\s+week\b"),
    _r("relative_time", 60, "right now", r"\bright\s+now\b"),
    _r("relative_time", 60, "this/next month", r"\b(?:this|next)\s+month\b"),
    _r("relative_time", 120, "currently",
       r"\bcurrently\b(?!\s+(?:selected|active|running|executing|logged|signed|open(?:ed)?|"
       r"focused|loaded|playing|checked|highlighted|displayed|visible|mounted|connected|"
       r"bound|authenticated|edited|viewed|processing|being\s+(?:edited|viewed|processed)|"
       r"in[- ]use)\b)"),
    _r("relative_time", 120, "at the moment / at present",
       r"\bat\s+(?:the|this)\s+moment\b(?!\s+(?:of|when|that\s+you)\b)|\bat\s+present\b"),
    _r("relative_time", 120, "these days / nowadays", r"\bthese\s+days\b|\bnowadays\b"),
    _r("relative_time", 120, "recently",
       r"(?<!most )(?<!least )\brecently\b(?!\s*[- ](?:used|opened|viewed|modified|accessed|"
       r"added|played|closed|edited|visited|changed)\b)"),
    _r("relative_time", 120, "as of today/now/writing",
       r"\bas\s+of\s+(?:today|now|right\s+now|(?:this|the\s+time\s+of)\s+writing|writing|yet)\b"),
    _r("relative_time", 120, "this/next quarter", r"\b(?:this|next)\s+quarter\b"),
    _r("relative_time", 120, "soon",
       r"(?<!as )(?<!coming )\bsoon\b(?!\s+(?:as|after|enough|thereafter|afterwards?)\b)"),
    _r("relative_time", 120, "in the last/past N units",
       r"\b(?:in|over|during)\s+the\s+(?:last|past)\s+(?:few\s+|couple\s+(?:of\s+)?|several\s+|\d+\s+)?"
       r"(?:days|weeks|months|years)\b"),
    _r("relative_time", 180, "this/next year", r"\b(?:this|next)\s+year\b"),

    # ---- version -----------------------------------------------------------
    _r("version", 180, "latest/newest/current version|release",
       r"(?<!your )\b(?:latest|newest|most\s+recent|current)\s+(?:stable\s+|major\s+|minor\s+|lts\s+)?"
       r"(?:version|release|build)s?\b",
       veto=_veto_imperative_latest),
    _r("version", 180, "X.Y is the latest",
       r"\bv?\d+\.\d+(?:\.\d+)?(?:[-+][\w.]+)?\s+is\s+(?:now\s+)?(?:the\s+)?"
       r"(?:latest|newest|current|most\s+recent)\b"),
    _r("version", 180, "latest is X.Y",
       r"\b(?:latest|newest|current)\s+(?:one\s+)?is\s+v?\d+\.\d+"),
    _r("version", 270, "supports/requires <runtime> N",
       r"\b(?:supports?|supported\s+on|requires?|compatible\s+with|tested\s+(?:on|with|against)|"
       r"works\s+(?:on|with)|targets?)\s+(?:only\s+)?" + _LANGS + r"\s*v?\d+(?:\.\d+)*\+?"),
    _r("version", 270, "<runtime> N+ / or later",
       r"(?<![\w.])" + _LANGS + r"\s*v?\d+(?:\.\d+)*\s*(?:\+|or\s+(?:later|newer|higher|above|greater))"),

    # ---- status ------------------------------------------------------------
    # Case-sensitive, and only as a marker ("TODO:", "(TODO)", sentence-initial),
    # so "our TODO list" and "a todo app" do not fire.
    _r("status", 60, "TODO:/FIXME:/TBD",
       r"(?:^|[(\[])\s*(?:TODO|FIXME|XXX)\b|\b(?:TODO|FIXME|XXX)\s*[:(]|\bTBD\b", flags=0),
    _r("status", 60, "coming soon", r"\bcoming\s+soon\b"),
    _r("status", 90, "in alpha/beta/preview",
       r"\b(?:is|are)\s+(?:currently\s+|still\s+|now\s+)?(?:in\s+)?"
       r"(?:(?:public|private|open|closed|technical|developer)\s+)?"
       r"(?:alpha|beta|preview|early\s+access|pre-?release)\b"
       r"|\bin\s+(?:(?:public|private|open|closed|technical|developer)\s+)?"
       r"(?:alpha|beta|preview|early\s+access)\b"),
    _r("status", 90, "not yet supported/available",
       r"\bnot\s+(?:yet|currently)\s+(?:\w+\s+)?(?:supported|available|implemented|possible|ready|"
       r"stable|released|done|finished|complete)\b"
       r"|\b(?:not|n't)\s+(?:\w+\s+)?(?:supported|available|implemented|released)\s+yet\b"),
    _r("status", 90, "work in progress / WIP",
       r"\bwork[- ]in[- ]progress\b|\bWIP\b"),
    _r("status", 90, "under development",
       r"\bunder\s+(?:active\s+|heavy\s+|early\s+)?(?:development|construction)\b"
       r"|\bnot\s+(?:yet\s+)?production[- ]ready\b|\bunreleased\b"),
    _r("status", 90, "still in/under/being/not",
       r"\bstill\s+(?:"
       r"(?:in|under)\s+(?:(?:an?|the)\s+)?(?:early\s+|active\s+|heavy\s+)?(?:alpha|beta|preview|"
       r"development|progress|testing|review|draft|incubation|the\s+works|experimental|flux|design)"
       r"|being\s+(?:actively\s+)?(?:developed|worked\s+on|built|written|tested|designed|finalized|"
       r"implemented|ported|migrated|reviewed|evaluated|discussed|documented)"
       r"|not\s+(?:yet\s+|fully\s+)?(?:supported|available|implemented|released|ready|stable|done|"
       r"finished|possible|merged|complete|documented)"
       r")\b"),
    _r("status", 120, "experimental",
       r"\bexperimental\b(?!\s+(?:design|data|results?|setup|groups?|conditions?|evidence|"
       r"stud(?:y|ies)|physics|psychology|music|procedures?|methods?|evaluation|"
       r"protocol|apparatus|subjects?|work)\b)"),
    _r("status", 180, "deprecated", r"\bdeprecated\b"),

    # ---- superlative -------------------------------------------------------
    _r("superlative", 365, "the fastest / most popular ...",
       r"\bthe\s+(?:world'?s\s+)?(?:fastest|most\s+(?:popular|widely[- ](?:used|adopted|deployed)|"
       r"used|advanced|complete|comprehensive|powerful|feature[- ]rich|starred|downloaded))\b"),
    _r("superlative", 365, "is the only",
       r"\b(?:is|are|remains?)\s+(?:still\s+)?the\s+(?:first\s+and\s+)?only\b"
       r"|\bthe\s+only\s+(?:[\w-]+\s+){0,3}?(?:that|which)\s+(?:supports?|offers?|provides?|"
       r"implements?|handles?|lets?|allows?)\b"),
    _r("superlative", 365, "state of the art / industry-leading / best-in-class",
       r"\bstate[- ]of[- ]the[- ]art\b|\bindustry[- ]leading\b|\bmarket[- ]leading\b|"
       r"\bbest[- ]in[- ]class\b|\bworld[- ]class\b|\bcutting[- ]edge\b|"
       r"\bun(?:matched|rivall?ed|paralleled)\b"),
    _r("superlative", 365, "faster than any",
       r"\b(?:faster|smaller|lighter|better|cheaper)\s+than\s+(?:any|all|every)\b"),

    # ---- price -------------------------------------------------------------
    _r("price", 150, "currency amount",
       r"[$€£¥]\s?\d[\d,]*(?:\.\d+)?(?:\s?[kKmM]\b)?"
       r"(?:\s?(?:/|per|a)\s?(?:mo|month|yr|year|user|seat|hour|hr|gb|tb|request|"
       r"call|node|instance|device|member|license)s?\b)?",
       veto=_veto_dollar_in_word),
    _r("price", 150, "N USD/EUR/dollars",
       r"\b\d[\d,]*(?:\.\d+)?\s?(?:USD|EUR|GBP|dollars|euros|pounds\s+sterling)\b"),
    _r("price", 150, "costs $",
       r"\bcosts?\s+(?:only\s+|just\s+|about\s+|around\s+|roughly\s+)?[$€£]\s?\d[\d,]*(?:\.\d+)?"
       r"(?:\s?(?:/|per|a)\s?(?:mo|month|yr|year|user|seat|hour|hr|gb|tb|request)s?\b)?"),
    _r("price", 240, "free tier/plan/trial",
       r"\bfree\s+(?:tier|plan|trial)s?\b"),

    # ---- forecast ----------------------------------------------------------
    _r("forecast", 60, "we plan to / we will add",
       r"\bwe\s+(?:plan|intend|hope|aim|expect)\s+to\b"
       r"|\bwe(?:'re|\s+are)\s+(?:planning|working|hoping|aiming|looking)\s+(?:to|on|into)\b"
       r"|\bwe(?:'ll|\s+will)\s+(?:soon\s+|eventually\s+|be\s+)?(?:add(?:ing)?|releas(?:e|ing)|"
       r"ship(?:ping)?|support(?:ing)?|introduc(?:e|ing)|publish(?:ing)?|launch(?:ing)?|"
       r"deprecat(?:e|ing)|remov(?:e|ing)|drop(?:ping)?)\b"),
    _r("forecast", 60, "will be released/launched",
       r"\bwill\s+(?:soon\s+|eventually\s+|shortly\s+)?be\s+(?:released|launched|shipped|"
       r"generally\s+available|open[- ]sourced)\b"),
    _r("forecast", 60, "will be added/removed + future anchor",
       r"\bwill\s+(?:soon\s+|eventually\s+|shortly\s+)?be\s+(?:available|added|supported|introduced|"
       r"deprecated|removed|dropped|published|implemented|replaced|retired|sunset)\b" + _FUTURE_ANCHOR),
    _r("forecast", 60, "by Q3 2025 / by end of 2025",
       r"\bby\s+(?:(?:the\s+)?(?:end|middle|beginning|start)\s+of\s+(?:Q[1-4]\s+|H[12]\s+)?|"
       r"Q[1-4]\s+|H[12]\s+|(?:early|mid|late)[- ]|" + _MONTHS + r"\s+)20\d\d\b"),
    _r("forecast", 60, "in/for Q3 2025",
       r"\b(?:in|for|during|targeting|planned\s+for|scheduled\s+for|expected\s+in)\s+"
       r"(?:early\s+|mid[- ]|late\s+)?(?:Q[1-4]|H[12])\s*'?(?:20)?\d\d\b"),
    _r("forecast", 60, "upcoming", r"\bupcoming\b"),
    _r("forecast", 60, "planned/scheduled for",
       r"\b(?:is|are)\s+(?:currently\s+)?(?:planned|scheduled|expected|slated|targeted)\s+(?:for|to)\b"),
    _r("forecast", 60, "in a future release",
       r"\bin\s+(?:a|an|the)\s+(?:future|upcoming|next|later|coming|subsequent)\s+"
       r"(?:major\s+|minor\s+)?(?:release|version|update|iteration|sprint)\b"),
    _r("forecast", 90, "roadmap", r"\broadmaps?\b"),
    _r("forecast", 90, "in the (near) future / will soon",
       r"\bin\s+the\s+(?:near|not[- ]too[- ]distant)\s+future\b|\bwill\s+(?:soon|eventually)\b"),
]


# --------------------------------------------------------------------------
# Markdown -> prose fragments
# --------------------------------------------------------------------------

_FRONT_MATTER = {"---": ("---", "..."), "+++": ("+++",)}
_FENCE_OPEN = re.compile(r"^\s*(`{3,}|~{3,})(.*)$")
_BLOCKQUOTE = re.compile(r"^\s{0,3}>\s?")
_HEADING = re.compile(r"^\s{0,3}#{1,6}(?:\s+|$)")
_HEADING_TAIL = re.compile(r"\s+#+\s*$")
_LIST_ITEM = re.compile(r"^\s*(?:[-*+]|\d{1,9}[.)])\s+(?:\[[ xX]\]\s+)?")
_HR = re.compile(r"^\s{0,3}(?:(?:-\s*){3,}|(?:\*\s*){3,}|(?:_\s*){3,}|=+)\s*$")
_REF_DEF = re.compile(r"^\s{0,3}\[[^\]^][^\]]*\]:\s*\S+")
_TABLE_SEP = re.compile(r"^\s*\|?\s*:?-{3,}:?\s*(?:\|\s*:?-{3,}:?\s*)*\|?\s*$")
_INDENTED = re.compile(r"^(?: {4}|\t)")

_CODE_SPAN = re.compile(r"(`+)(.+?)(?<!`)\1(?!`)")
_IMAGE = re.compile(r"!\[([^\]]*)\]\((?:[^()\s]|\([^)]*\))*(?:\s+\"[^\"]*\")?\)")
_LINK = re.compile(r"\[([^\]]*)\]\((?:[^()\s]|\([^)]*\))*(?:\s+\"[^\"]*\")?\)")
_REF_LINK = re.compile(r"\[([^\]]+)\]\[[^\]]*\]")
_AUTOLINK = re.compile(r"<((?:https?|ftp|mailto):[^>\s]+)>", _I)
_HTML_TAG = re.compile(r"</?[A-Za-z][\w:-]*(?:\s[^<>]*)?/?>")
_BOLD = re.compile(r"\*\*|__(?=\w)|(?<=\w)__")
_URLISH = re.compile(
    # Trailing sentence punctuation is not part of the URL.
    r"(?:\b(?:https?|ftp|file)://|\bwww\.)\S+?(?=[.,;:!?)\]\"']*(?:\s|$))"
    r"|[\w.+-]+@[\w-]+(?:\.[\w-]+)+",
    _I,
)


def _strip_comments(line: str, in_comment: bool) -> tuple[str, bool]:
    """Blank out ``<!-- ... -->`` spans; comments may span lines."""
    out = []
    i = 0
    while i < len(line):
        if in_comment:
            end = line.find("-->", i)
            if end == -1:
                return "".join(out), True
            i = end + 3
            in_comment = False
        else:
            start = line.find("<!--", i)
            if start == -1:
                out.append(line[i:])
                break
            out.append(line[i:start])
            out.append(" ")
            i = start + 4
            in_comment = True
    return "".join(out), in_comment


def _render(text: str) -> tuple[str, str]:
    """Return ``(disp, mask)`` of equal length for one line of inline Markdown."""
    disp_parts: list[str] = []
    mask_parts: list[str] = []

    def prose(seg: str) -> None:
        seg = _IMAGE.sub(lambda m: m.group(1), seg)
        seg = _LINK.sub(lambda m: m.group(1), seg)
        seg = _REF_LINK.sub(lambda m: m.group(1), seg)
        seg = _AUTOLINK.sub(lambda m: m.group(1), seg)
        seg = _HTML_TAG.sub(" ", seg)
        seg = _BOLD.sub("", seg)
        seg = seg.replace("&nbsp;", " ").replace("&amp;", "&")
        masked = _URLISH.sub(lambda m: " " * len(m.group(0)), seg)
        disp_parts.append(seg)
        mask_parts.append(masked)

    pos = 0
    for m in _CODE_SPAN.finditer(text):
        prose(text[pos:m.start()])
        code = m.group(0)
        disp_parts.append(code)
        mask_parts.append(" " * len(code))
        pos = m.end()
    prose(text[pos:])
    disp, mask = "".join(disp_parts), "".join(mask_parts)
    assert len(disp) == len(mask)
    return disp, mask


Fragment = tuple[int, str, str]  # (line_no, disp, mask)


def _blocks(lines: list[str]) -> Iterator[list[Fragment]]:
    """Yield blocks of prose fragments; sentences never cross a block."""
    block: list[Fragment] = []
    fence: Optional[tuple[str, int]] = None
    in_comment = False
    prev_blank = True
    prev_code = False
    list_ctx = False

    start = 0
    if lines and lines[0].strip() in _FRONT_MATTER:
        closers = _FRONT_MATTER[lines[0].strip()]
        for j in range(1, len(lines)):
            if lines[j].strip() in closers:
                start = j + 1
                break

    def flush() -> Iterator[list[Fragment]]:
        nonlocal block
        if block:
            yield block
        block = []

    for idx in range(start, len(lines)):
        line_no = idx + 1
        raw = lines[idx].rstrip("\r\n")

        if fence is not None:
            body = raw
            while _BLOCKQUOTE.match(body):
                body = _BLOCKQUOTE.sub("", body, count=1)
            stripped = body.strip()
            ch, n = fence
            if stripped and set(stripped) == {ch} and len(stripped) >= n:
                fence = None
                prev_blank, prev_code = True, False
            continue

        line, in_comment_after = _strip_comments(raw, in_comment)
        was_in_comment = in_comment
        in_comment = in_comment_after
        if was_in_comment and not line.strip():
            continue

        while _BLOCKQUOTE.match(line):
            line = _BLOCKQUOTE.sub("", line, count=1)

        fm = _FENCE_OPEN.match(line)
        if fm and not (fm.group(1)[0] == "`" and "`" in fm.group(2)):
            yield from flush()
            fence = (fm.group(1)[0], len(fm.group(1)))
            continue

        if not line.strip():
            yield from flush()
            prev_blank, prev_code = True, False
            continue

        is_list = bool(_LIST_ITEM.match(line))
        if _INDENTED.match(line) and not is_list and not list_ctx and (prev_blank or prev_code):
            yield from flush()
            prev_blank, prev_code = False, True
            continue

        prev_blank = prev_code = False

        if _REF_DEF.match(line) or _HR.match(line) or _TABLE_SEP.match(line):
            yield from flush()
            continue

        if _HEADING.match(line):
            yield from flush()
            text = _HEADING_TAIL.sub("", _HEADING.sub("", line, count=1))
            disp, mask = _render(text)
            if disp.strip():
                yield [(line_no, disp, mask)]
            list_ctx = False
            continue

        if line.lstrip().startswith("|"):
            yield from flush()
            for cell in line.strip().strip("|").split("|"):
                disp, mask = _render(cell)
                if disp.strip():
                    yield [(line_no, disp, mask)]
            continue

        if is_list:
            yield from flush()
            list_ctx = True
            line = _LIST_ITEM.sub("", line, count=1)
        elif not _INDENTED.match(line) and not block:
            # A fresh, unindented paragraph ends any list context.
            list_ctx = False

        disp, mask = _render(line.strip())
        if disp.strip():
            block.append((line_no, disp, mask))

    yield from flush()


# --------------------------------------------------------------------------
# Sentence splitting
# --------------------------------------------------------------------------

_SENT_END = re.compile(r"[.!?]+[\"')\]]*(?=\s)")
_ABBREV = {
    "e.g", "i.e", "vs", "etc", "cf", "approx", "mr", "mrs", "ms", "dr", "prof",
    "inc", "ltd", "co", "corp", "jr", "sr", "st", "fig", "no", "vol", "al",
    "resp", "min", "max", "est", "dept", "u.s", "a.m", "p.m", "ca",
}


def _is_boundary(mask: str, end_punct: int, after: int) -> bool:
    """Decide whether the punctuation ending at ``end_punct`` ends a sentence."""
    nxt = mask[after:].lstrip()
    if not nxt:
        return True
    if nxt[0].islower():
        return False
    if mask[end_punct] in "!?":
        return True
    # Word immediately before the period.
    word_m = re.search(r"([\w.]+)\.*$", mask[:end_punct + 1].rstrip(".") + ".")
    word = (word_m.group(1) if word_m else "").rstrip(".").lower()
    if word in _ABBREV:
        return False
    if len(word) == 1 and word.isalpha():  # initials: "J. Smith"
        return False
    return True


def _sentences(block: list[Fragment]) -> Iterator[tuple[int, str, str]]:
    disp = " ".join(f[1] for f in block)
    mask = " ".join(f[2] for f in block)
    starts: list[int] = []
    off = 0
    for f in block:
        starts.append(off)
        off += len(f[1]) + 1

    cuts = [0]
    for m in _SENT_END.finditer(mask):
        first_punct = m.start()
        if _is_boundary(mask, first_punct, m.end()):
            cuts.append(m.end())
    cuts.append(len(mask))

    for a, b in zip(cuts, cuts[1:]):
        seg_mask = mask[a:b]
        lead = len(seg_mask) - len(seg_mask.lstrip())
        s = a + lead
        if s >= b:
            continue
        line_no = block[bisect.bisect_right(starts, s) - 1][0]
        yield line_no, disp[s:b], mask[s:b]


# --------------------------------------------------------------------------
# Public API
# --------------------------------------------------------------------------

def _collapse(text: str) -> str:
    return " ".join(text.split())


def _trim(sentence: str, trig_start: int, trig_end: int) -> str:
    """Collapse whitespace and cap at MAX_SENTENCE_CHARS, keeping the trigger visible."""
    flat = _collapse(sentence)
    if len(flat) <= MAX_SENTENCE_CHARS:
        return flat
    # Map trigger position into the collapsed string approximately.
    prefix = _collapse(sentence[:trig_start])
    pos = len(prefix) + (1 if prefix else 0)
    trig_len = len(_collapse(sentence[trig_start:trig_end]))
    budget = MAX_SENTENCE_CHARS - 1  # room for one ellipsis
    if pos + trig_len <= budget:
        return flat[:budget].rstrip() + "…"
    budget -= 1  # two ellipses
    lo = max(0, pos - (budget - trig_len) // 2)
    hi = min(len(flat), lo + budget)
    lo = max(0, hi - budget)
    out = flat[lo:hi].strip()
    return ("…" if lo > 0 else "") + out + ("…" if hi < len(flat) else "")


def detect(doc: Document) -> list[Claim]:
    """Return likely-stale claims in ``doc`` ordered by (line_no, category)."""
    lines = doc.lines if doc.lines else doc.text.splitlines()
    claims: list[Claim] = []
    for block in _blocks(list(lines)):
        for line_no, disp, mask in _sentences(block):
            if not re.search(r"[A-Za-z]", mask):
                continue
            best: dict[str, tuple[float, re.Match]] = {}
            for rule in RULES:
                for m in rule.pattern.finditer(mask):
                    if rule.veto and rule.veto(mask, m):
                        continue
                    cur = best.get(rule.category)
                    if cur is None or rule.half_life_days < cur[0] or (
                        rule.half_life_days == cur[0] and m.start() < cur[1].start()
                    ):
                        best[rule.category] = (rule.half_life_days, m)
                    break  # first surviving match per rule is enough
            for category, (half_life, m) in best.items():
                claims.append(
                    Claim(
                        doc_path=doc.path,
                        line_no=line_no,
                        sentence=_trim(disp, m.start(), m.end()),
                        trigger=_collapse(disp[m.start():m.end()]),
                        category=category,
                        half_life_days=half_life,
                    )
                )
    claims.sort(key=lambda c: (c.line_no, c.category))
    return claims
