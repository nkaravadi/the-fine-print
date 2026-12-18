# Drafted by SubQ Savant (subq-savant-1.4) from a written spec on 2026-12-12,
# then reviewed, tested and kept with minor edits by the author.
# See docs/savant-build-log.md for what was kept/changed.
"""Quote verification for The Fine Print.

The module is intentionally dependency-free: it uses only the Python standard
library so it can be dropped into a request handler or a batch verifier.
"""

from __future__ import annotations

import re
import unicodedata
from typing import Any

_CHAR_TRANSLATION = str.maketrans(
    {
        "\u2018": "'",
        "\u2019": "'",
        "\u201a": "'",
        "\u201b": "'",
        "\u201c": '"',
        "\u201d": '"',
        "\u201e": '"',
        "\u201f": '"',
        "\u2032": "'",
        "\u2033": '"',
        "\u2010": "-",
        "\u2011": "-",
        "\u2012": "-",
        "\u2013": "-",
        "\u2014": "-",
        "\u2015": "-",
        "\u2212": "-",
        "\u2026": "...",
    }
)

_OUTER_QUOTE_PAIRS = {
    '"': '"',
    "'": "'",
    "\u201c": "\u201d",
    "\u2018": "\u2019",
    "\u00ab": "\u00bb",
    "\u2039": "\u203a",
    "\u300c": "\u300d",
    "\u300e": "\u300f",
}

_MIN_NORMALIZED_QUOTE_LEN = 20
_MIN_ELLIPSIS_FRAGMENT_LEN = 12
_ELLIPSIS_RE = re.compile(r"\.\.\.|\u2026")


def normalize(text: str) -> str:
    """Return the canonical comparison form of *text*.

    The transformation is NFKC, straightening smart quotes, converting dashes
    and ellipses, collapsing all whitespace runs to one space, stripping, and
    finally casefolding.
    """

    if not text:
        return ""
    value = unicodedata.normalize("NFKC", text)
    value = value.translate(_CHAR_TRANSLATION)
    value = " ".join(value.split())
    return value.casefold()


def _normalize_with_mapping(text: str) -> tuple[str, list[tuple[int, int]] | None]:
    """Normalize *text* and map normalized characters back to source spans.

    The mapping is returned only when a character-by-character pass agrees
    exactly with :func:`normalize`.  Otherwise ``None`` signals that callers
    should fall back to a simpler result.
    """

    if not text:
        return "", []

    pieces: list[tuple[str, int, int]] = []
    for index, char in enumerate(text):
        transformed = unicodedata.normalize("NFKC", char).translate(_CHAR_TRANSLATION)
        for out_char in transformed:
            pieces.append((out_char, index, index + 1))

    collapsed: list[tuple[str, int, int]] = []
    for char, start, end in pieces:
        if char.isspace():
            if collapsed and collapsed[-1][0] == " ":
                _, previous_start, _ = collapsed[-1]
                collapsed[-1] = (" ", previous_start, end)
            else:
                collapsed.append((" ", start, end))
        else:
            collapsed.append((char, start, end))

    while collapsed and collapsed[0][0] == " ":
        collapsed.pop(0)
    while collapsed and collapsed[-1][0] == " ":
        collapsed.pop()

    folded: list[tuple[str, int, int]] = []
    for char, start, end in collapsed:
        for out_char in char.casefold():
            folded.append((out_char, start, end))

    result = "".join(char for char, _, _ in folded)
    if result != normalize(text):
        return result, None
    return result, [(start, end) for _, start, end in folded]


def _strip_outer_quotes(quote: str) -> str:
    """Remove one layer of matching outer quotation marks, if present."""

    value = quote.strip()
    if len(value) >= 2:
        first, last = value[0], value[-1]
        if _OUTER_QUOTE_PAIRS.get(first) == last:
            value = value[1:-1].strip()
    return value


def _none_result() -> dict[str, Any]:
    """Return the standard negative verification result."""

    return {"verified": False, "match_type": "none", "matched_text": None}


def _locate_normalized_span(
    quote: str,
    source_text: str,
    normalized_quote: str,
    normalized_source: str,
    normalized_index: int,
) -> str:
    """Best-effort mapping from a normalized match back to source text."""

    mapped_source, mapping = _normalize_with_mapping(source_text)
    if mapping is None or mapped_source != normalized_source:
        return quote

    end_index = normalized_index + len(normalized_quote) - 1
    if normalized_index < 0 or end_index >= len(mapping):
        return quote

    start = mapping[normalized_index][0]
    end = mapping[end_index][1]
    if 0 <= start < end <= len(source_text):
        return source_text[start:end]
    return quote


def _verify_ellipsis(quote: str, normalized_source: str) -> bool:
    """Check ellipsis-separated fragments for length and in-order presence."""

    cursor = 0
    checked = 0
    for fragment in _ELLIPSIS_RE.split(quote):
        normalized_fragment = normalize(fragment)
        if not normalized_fragment:
            continue
        if len(normalized_fragment) < _MIN_ELLIPSIS_FRAGMENT_LEN:
            return False
        found_at = normalized_source.find(normalized_fragment, cursor)
        if found_at < 0:
            return False
        cursor = found_at + len(normalized_fragment)
        checked += 1
    return checked > 0


def verify_quote(quote: str | None, source_text: str | None) -> dict[str, Any]:
    """Verify *quote* against *source_text*.

    Returns a dictionary with ``verified``, ``match_type``, and
    ``matched_text``.  Match types are ``exact``, ``normalized``, ``ellipsis``,
    or ``none``.  Quotes whose normalized form is shorter than 20 characters
    are rejected as too generic.
    """

    if not quote or not source_text:
        return _none_result()

    cleaned = _strip_outer_quotes(quote)
    if not cleaned:
        return _none_result()

    normalized_quote = normalize(cleaned)
    if len(normalized_quote) < _MIN_NORMALIZED_QUOTE_LEN:
        return _none_result()

    exact_index = source_text.find(cleaned)
    if exact_index >= 0:
        return {
            "verified": True,
            "match_type": "exact",
            "matched_text": source_text[exact_index : exact_index + len(cleaned)],
        }

    normalized_source = normalize(source_text)
    if not normalized_source:
        return _none_result()

    normalized_index = normalized_source.find(normalized_quote)
    if normalized_index >= 0:
        return {
            "verified": True,
            "match_type": "normalized",
            "matched_text": _locate_normalized_span(
                cleaned,
                source_text,
                normalized_quote,
                normalized_source,
                normalized_index,
            ),
        }

    if "..." in cleaned or "\u2026" in cleaned:
        if _verify_ellipsis(cleaned, normalized_source):
            return {
                "verified": True,
                "match_type": "ellipsis",
                "matched_text": None,
            }

    return _none_result()


def verify_findings(
    findings: list[dict[str, Any]], corpus: dict[str, str]
) -> list[dict[str, Any]]:
    """Attach a verification result to every finding and return the list.

    A finding whose ``site:doc`` key is absent from *corpus* receives the
    ``missing_source`` match type.  Findings are never dropped here.
    """

    for finding in findings:
        site = finding.get("site")
        document = finding.get("doc")
        key = f"{site}:{document}"
        if key not in corpus:
            finding["verification"] = {
                "verified": False,
                "match_type": "missing_source",
                "matched_text": None,
            }
        else:
            finding["verification"] = verify_quote(
                finding.get("quote"), corpus[key]
            )
    return findings


def verification_summary(findings: list[dict[str, Any]]) -> dict[str, Any]:
    """Summarize the verification results attached to *findings*."""

    by_match_type: dict[str, int] = {}
    verified = 0

    for finding in findings:
        verification = finding.get("verification")
        if isinstance(verification, dict):
            match_type = str(verification.get("match_type", "none"))
            is_verified = bool(verification.get("verified", False))
        else:
            match_type = "none"
            is_verified = False

        if is_verified:
            verified += 1
        by_match_type[match_type] = by_match_type.get(match_type, 0) + 1

    total = len(findings)
    return {
        "total": total,
        "verified": verified,
        "dropped": total - verified,
        "by_match_type": by_match_type,
    }


if __name__ == "__main__":
    source = "The Company may collect your email address. We will not sell it."

    result = verify_quote("The Company may collect your email address.", source)
    assert result["verified"] is True
    assert result["match_type"] == "exact"
    assert result["matched_text"] == "The Company may collect your email address."

    quoted_result = verify_quote(
        '"The Company may collect your email address."', source
    )
    assert quoted_result["verified"] is True
    assert quoted_result["match_type"] == "exact"

    smart_source = "We don\u2019t share your data\u00a0with third parties without consent."
    result = verify_quote(
        "We don't share your data with third parties", smart_source
    )
    assert result["verified"] is True
    assert result["match_type"] == "normalized"

    result = verify_quote(
        "We don't   share your data with third parties", smart_source
    )
    assert result["verified"] is True
    assert result["match_type"] == "normalized"

    ellipsis_source = (
        "You are responsible for maintaining the confidentiality of your account "
        "credentials and for all activities that occur under your account."
    )

    result = verify_quote(
        "You are responsible for maintaining...for all activities that occur",
        ellipsis_source,
    )
    assert result["verified"] is True
    assert result["match_type"] == "ellipsis"
    assert result["matched_text"] is None

    result = verify_quote(
        "for all activities that occur...You are responsible for maintaining",
        ellipsis_source,
    )
    assert result["verified"] is False
    assert result["match_type"] == "none"

    result = verify_quote(
        "You are responsible for maintaining confidential cookies and tracking.",
        ellipsis_source,
    )
    assert result["verified"] is False

    result = verify_quote("You are", ellipsis_source)
    assert result["verified"] is False

    findings = [
        {
            "site": "example",
            "doc": "terms",
            "quote": "The Company may collect your email address.",
        },
        {
            "site": "example",
            "doc": "privacy",
            "quote": "This document is missing.",
        },
    ]
    corpus = {"example:terms": source}

    verified_findings = verify_findings(findings, corpus)
    assert verified_findings is findings
    assert findings[0]["verification"]["verified"] is True
    assert findings[1]["verification"]["match_type"] == "missing_source"

    summary = verification_summary(findings)
    assert summary["total"] == 2
    assert summary["verified"] == 1
    assert summary["dropped"] == 1
    assert summary["by_match_type"] == {"exact": 1, "missing_source": 1}