import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from quote_verification import (  # noqa: E402
    normalize, verify_findings, verify_quote, verification_summary,
)

SRC = ("We don’t share your data\u00a0with third parties without consent. "
       "You are responsible for maintaining the confidentiality of your "
       "account credentials and for all activities under your account.")


def test_normalize():
    assert normalize("  “Hello”—  WORLD… ") == '"hello"- world...'
    assert normalize("") == ""


def test_exact():
    r = verify_quote("You are responsible for maintaining", SRC)
    assert r["verified"] and r["match_type"] == "exact"


def test_normalized_smart_quotes_and_case():
    r = verify_quote("we don't share your data with third parties", SRC)
    assert r["verified"] and r["match_type"] == "normalized"
    assert "don’t" in r["matched_text"]  # mapped back to original text


def test_ellipsis_in_order():
    r = verify_quote("You are responsible for maintaining...all activities under", SRC)
    assert r["verified"] and r["match_type"] == "ellipsis"


def test_ellipsis_out_of_order_fails():
    r = verify_quote("all activities under your account...You are responsible", SRC)
    assert not r["verified"]


def test_fabricated_fails():
    r = verify_quote("We sell your data to the highest bidder daily.", SRC)
    assert not r["verified"] and r["match_type"] == "none"


def test_too_short_fails():
    assert not verify_quote("We don’t share", SRC)["verified"]


def test_outer_quotes_stripped():
    r = verify_quote("“You are responsible for maintaining”", SRC)
    assert r["verified"]


def test_none_and_empty():
    assert not verify_quote(None, SRC)["verified"]
    assert not verify_quote("anything at all here ok", "")["verified"]


def test_findings_and_summary():
    findings = [
        {"site": "a", "doc": "tos", "quote": "You are responsible for maintaining"},
        {"site": "b", "doc": "tos", "quote": "totally made up quote here ok"},
        {"site": "c", "doc": "privacy", "quote": "missing source quote here ok"},
    ]
    out = verify_findings(findings, {"a:tos": SRC, "b:tos": SRC})
    s = verification_summary(out)
    assert s == {"total": 3, "verified": 1, "dropped": 2,
                 "by_match_type": {"exact": 1, "none": 1, "missing_source": 1}}
