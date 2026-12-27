"""Small, dependency-free text / identifier helpers."""
from __future__ import annotations

import html
import re
import unicodedata
from urllib.parse import unquote, urlparse

_WS_RE = re.compile(r"\s+")
_TAG_RE = re.compile(r"<[^>]+>")
_BLOCK_BREAK_RE = re.compile(
    r"(?i)<br\s*/?>|</\s*(?:jats:)?(?:p|div|li|tr|h[1-6])\s*>"
)
_CJK_RE = re.compile(r"[\u3400-\u4dbf\u4e00-\u9fff\u3000-\u303f\uff00-\uffef]")

MAX_ABSTRACT_CHARS = 8000


def norm_ws(value) -> str:
    """Collapse every run of whitespace into one space and strip."""
    if not value:
        return ""
    return _WS_RE.sub(" ", str(value)).strip()


def clean_markup(value) -> str:
    """Turn JATS/HTML-ish metadata into readable plain text.

    Crossref abstracts often arrive as JATS XML.  Titles occasionally contain
    inline tags too.  Block boundaries become newlines, everything else is
    flattened to normal spaces.
    """
    if not value:
        return ""
    text = html.unescape(str(value))
    text = _BLOCK_BREAK_RE.sub("\n", text)
    text = _TAG_RE.sub("", text)
    text = html.unescape(text).replace("\xa0", " ")
    lines = []
    for raw_line in text.splitlines():
        line = _WS_RE.sub(" ", raw_line).strip()
        if line:
            lines.append(line)
    return "\n".join(lines).strip()


def clean_abstract(value) -> str:
    text = clean_markup(value)
    if len(text) > MAX_ABSTRACT_CHARS:
        text = text[:MAX_ABSTRACT_CHARS].rstrip() + " …"
    return text


def reconstruct_abstract(inverted) -> str:
    """Rebuild plain text from OpenAlex's abstract_inverted_index."""
    if not isinstance(inverted, dict) or not inverted:
        return ""
    positions: dict[int, str] = {}
    for word, pos_list in inverted.items():
        if not isinstance(pos_list, (list, tuple)):
            continue
        for pos in pos_list:
            if isinstance(pos, int):
                positions[pos] = str(word)
    if not positions:
        return ""
    lo, hi = min(positions), max(positions)
    # Guard against a hostile / corrupted index claiming enormous positions.
    if hi - lo > 20000:
        return ""
    joined = " ".join(positions.get(i, "") for i in range(lo, hi + 1))
    return _WS_RE.sub(" ", joined).strip()


def normalize_doi(value) -> str:
    """Return a bare DOI (10.xxxx/...) or an empty string."""
    if not value:
        return ""
    s = html.unescape(str(value)).strip()
    s = re.sub(r"(?i)^(?:https?://(?:dx\.)?doi\.org/|doi:\s*)", "", s).strip()
    s = s.strip().rstrip(".,;")
    if not s or any(ch.isspace() for ch in s):
        return ""
    if not s.lower().startswith("10."):
        return ""
    return s


def doi_link(doi) -> str:
    d = normalize_doi(doi)
    return f"https://doi.org/{d}" if d else ""


def arxiv_id_from_doi(doi) -> str:
    m = re.match(r"(?i)^10\.48550/arxiv\.(.+)$", normalize_doi(doi))
    return m.group(1) if m else ""


def is_arxiv_doi(doi) -> bool:
    """True for arXiv's DataCite DOI (10.48550/arXiv.xxxx), not a journal DOI."""
    return bool(arxiv_id_from_doi(doi))


def formal_doi(doi) -> str:
    """Return a publisher/journal DOI; arXiv DataCite DOIs do not count as formal."""
    d = normalize_doi(doi)
    if not d or is_arxiv_doi(d):
        return ""
    return d


def formal_doi_link(doi) -> str:
    """Official DOI resolver link for a publisher/journal DOI, else ''."""
    return doi_link(formal_doi(doi))


def arxiv_abs_url(paper) -> str:
    """The arXiv abstract page for a Paper (uses arxiv_id, then arxiv DOI)."""
    aid = str(getattr(paper, "arxiv_id", "") or "").strip()
    aid = re.sub(r"(?i)^arxiv:\s*", "", aid).strip()
    if not aid:
        aid = arxiv_id_from_doi(getattr(paper, "doi", ""))
    return f"https://arxiv.org/abs/{aid}" if aid else ""


_SCIENGINE_CODE_RE = re.compile(r"^[A-Z][A-Z0-9_]{1,24}$")


def sciengine_landing_url(resource_url, venue_short, doi="") -> str:
    """Repair the known broken SciEngine generic ``/doi/`` landing link.

    SciEngine's DOI redirect (e.g. ...2026Z104098) lands on
    ``www.sciengine.com/doi/<doi>`` — a path that the site renders as missing.
    The actual article page is ``/<journal-code>/doi/<doi>``.  Crossref gives
    the short journal code (``short-container-title``, e.g. ``BCAS_CH``) and a
    resource URL that preserves the DOI's original case.  Only trust this
    repair when the resource host is SciEngine, the path is the generic
    ``/doi/`` one, the DOI suffix agrees, and the short code looks like an
    uppercase journal code (so ordinary journal abbreviations are ignored).
    """
    if not resource_url or not venue_short or not doi:
        return ""
    short = str(venue_short).strip()
    if not _SCIENGINE_CODE_RE.fullmatch(short):
        return ""
    try:
        parsed = urlparse(str(resource_url).strip())
    except Exception:
        return ""
    host = (parsed.hostname or "").lower()
    if host not in ("sciengine.com", "www.sciengine.com"):
        return ""
    m = re.match(r"^/doi/(.+)$", parsed.path or "")
    if not m:
        return ""
    suffix = unquote(m.group(1)).strip("/")
    if suffix.casefold() != str(doi).strip().casefold():
        return ""
    return f"https://www.sciengine.com/{short}/doi/{suffix}"


def preferred_article_url(paper) -> str:
    """Link used by the '原文' button.

    A real publisher DOI (https://doi.org/<formal DOI>) wins over the
    source-supplied URL.  If Crossref let us derive a known-better publisher
    landing page (currently the SciEngine journal-code repair, v1.6), that
    repaired link is used instead of the DOI redirect; the DOI link still
    remains the fallback.  arXiv's DataCite DOI is deliberately NOT treated as
    a formal/publisher DOI; for arXiv-only records the ordinary arXiv landing
    page is kept as the fallback.
    """
    repaired = str(getattr(paper, "landing_url", "") or "").strip()
    link = formal_doi_link(getattr(paper, "doi", ""))
    if link:
        return repaired or link
    return repaired or str(getattr(paper, "url", "") or "").strip()


def title_key(title) -> str:
    """Loose, punctuation-insensitive key used only for de-duplication."""
    text = unicodedata.normalize("NFKC", title or "").casefold()
    return re.sub(r"[^\w\u4e00-\u9fff]+", "", text)


def normalize_url(url) -> str:
    s = (url or "").strip()
    if not s:
        return ""
    if s.startswith("//"):
        return "https:" + s
    return s


def make_date(year, month=None, day=None) -> str:
    """Build YYYY[-MM[-DD]] while tolerating junk components."""
    try:
        y = int(year)
    except (TypeError, ValueError):
        return ""
    if not (1000 <= y <= 3000):
        return ""
    out = f"{y:04d}"
    try:
        if month not in (None, "", 0, "0"):
            mm = int(month)
            if 1 <= mm <= 12:
                out += f"-{mm:02d}"
                if day not in (None, "", 0, "0"):
                    dd = int(day)
                    if 1 <= dd <= 31:
                        out += f"-{dd:02d}"
    except (TypeError, ValueError):
        pass
    return out


def date_sort_key(date) -> str:
    """Comparable string for YYYY / YYYY-MM / YYYY-MM-DD (unknown -> zeros)."""
    m = re.match(r"\s*(\d{4})(?:-(\d{1,2}))?(?:-(\d{1,2}))?", str(date or ""))
    if not m:
        return "0000-00-00"
    y = int(m.group(1))
    mo = int(m.group(2) or 0)
    d = int(m.group(3) or 0)
    return f"{y:04d}-{mo:02d}-{d:02d}"


def year_from_date(date) -> int | None:
    m = re.match(r"\s*(\d{4})", str(date or ""))
    return int(m.group(1)) if m else None


def safe_int(value) -> int | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def clip(text, limit: int = 400) -> str:
    s = norm_ws(text)
    if len(s) <= limit:
        return s
    return s[: max(0, limit - 1)].rstrip() + "…"


def dedupe(items):
    seen = set()
    out = []
    for item in items:
        if item and item not in seen:
            seen.add(item)
            out.append(item)
    return out


def has_cjk(text) -> bool:
    return bool(_CJK_RE.search(text or ""))


_ANONYMOUS_NAMES = {
    "anonymous",
    "anon",
    "anonymous author",
    "unknown",
    "unknown author",
    "n/a",
}


def is_anonymous_author(name) -> bool:
    """True for placeholder author names some indexes use when a name is missing."""
    n = norm_ws(name).casefold().strip(" .")
    return (not n) or n in _ANONYMOUS_NAMES or n.startswith("anonymous")


def split_name(name: str) -> dict | None:
    """Split a display name into Zotero creator fields.

    - "Given Family" -> firstName + lastName
    - "Family, Given" -> lastName + firstName
    - CJK names and single-word names -> single-field {"name": ...}
    """
    name = norm_ws(name)
    if not name:
        return None
    if "," in name:
        last, _, first = name.partition(",")
        last, first = last.strip(), first.strip()
        if last:
            if first:
                return {"creatorType": "author", "firstName": first, "lastName": last}
            return {"creatorType": "author", "name": last}
    if " " not in name or has_cjk(name):
        return {"creatorType": "author", "name": name}
    parts = name.split()
    return {
        "creatorType": "author",
        "firstName": " ".join(parts[:-1]),
        "lastName": parts[-1],
    }
