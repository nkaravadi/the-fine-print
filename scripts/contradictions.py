#!/usr/bin/env python3
"""Policy Self-Contradiction mode: one whole-corpus Savant pass.

Finds same-company contradictory statements across a company's own
documents (ToS vs Privacy, or within one document). Every quote is
substring-verified against the source document; a contradiction is
published only if BOTH quotes verify. Snap then triages each surviving
pair for genuine conflict vs. mere scope difference.

Usage: SUBQ_VIA_CONNECTOR=1 python3 scripts/contradictions.py
Writes contradictions.json next to demo_cache.json.
"""
from __future__ import annotations

import json
import re
import sys
from datetime import date
from pathlib import Path

APP_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(APP_DIR))

from corpus import Corpus            # noqa: E402
from quote_verification import verify_quote  # noqa: E402
import subq_client                   # noqa: E402


# Hand-authored decision briefs (author guidance, NOT model output and not
# legal advice): what to assume, do now, and ask, per published pair.
# Keyed by site slug; applied on regeneration and to the committed JSON.
DECISION_BRIEFS = {
 "bumble": {"assume": "Assume the vendor-processing statement is the operative one: message content can be processed by an outside moderation provider acting for Bumble, whatever the headline promise suggests.",
   "do_now": ["Write messages as if a moderator (human or vendor system) may read reported or flagged threads.", "Screenshot both clauses with the date before relying on either in a dispute."],
   "ask_company": "Which vendors process message content, for what purposes, and how is that reconciled with \u201cwill not share\u2026with any third party\u201d?",
   "watch_out": "Deleting the app does not retract content already processed for moderation."},
 "hinge": {"assume": "Assume identity checks do happen when you opt into ID verification; the \u201cno checks\u201d line is not a guarantee about other users either.",
   "do_now": ["Treat a \u201cverified\u201d badge as ID-checked, and its absence as unchecked \u2014 do not rely on the terms\u2019 denial.", "Only upload ID if the badge is worth handing a dating app a government document."],
   "ask_company": "Who stores the ID image, for how long, and is it used for anything beyond the verification check?",
   "watch_out": "The denial also means Hinge is telling you it does not vet the people you meet."},
 "atandt": {"assume": "Assume automated account/service contact is hard to stop, but promotional contact has an unsubscribe route \u2014 the two clauses split by message type, badly.",
   "do_now": ["Use the unsubscribe option inside each promotional message and keep the confirmation.", "If promotional contact continues, log dates/times; that record is what a regulator or support escalation needs."],
   "ask_company": "Which of my consents are revocable, which are not, and where is that distinction stated?",
   "watch_out": "Do not assume unsubscribing from promotions stops account or collections contact."},
 "google": {"assume": "Assume the CCPA sentence is a legal-definition claim, not a plain-English one: partners can still collect browser/device data for ads on Google properties.",
   "do_now": ["Review Google ad-personalization and third-party cookie settings rather than relying on \u201cwe do not share.\u201d", "Use browser tracking protections if partner collection is the thing you object to."],
   "ask_company": "Which partner collection counts as \u201csharing\u201d under CCPA, and which does not, and why?",
   "watch_out": "A \u201cno sale/share\u201d headline can coexist with extensive ad-tech data flows."},
 "temu": {"assume": "Assume a supervised teen account still generates collectable data; the privacy policy\u2019s under-18 line does not clearly cover the parent-account route the terms allow.",
   "do_now": ["Keep teen use on the parent account the terms describe, with the parent\u2019s payment method and supervision.", "Avoid putting the teen\u2019s own email/phone on the account until Temu clarifies."],
   "ask_company": "What personal information is collected about a 13\u201317-year-old using a parent\u2019s account, and how is it deleted?",
   "watch_out": "If the teen created their own account, the terms and the privacy policy point in opposite directions \u2014 close it and use the parent route."},
 "t-mobile": {"assume": "Assume cancellation alone does not end every consent; withdrawal is a separate act you have to perform.",
   "do_now": ["Withdraw consent through the privacy tools before or alongside cancelling, and save the confirmation screen.", "After cancellation, check for continued marketing/contact and cite your withdrawal date."],
   "ask_company": "Which consents survive cancellation, for how long, and what is the exact withdrawal path for a former customer?",
   "watch_out": "\u201cWithdraw at any time\u201d is only useful if the tools still work after the account closes."},
 "best-buy": {"assume": "Assume terms can change silently, while material privacy changes get notice \u2014 and that Best Buy decides which bucket a change falls in. Snap rates this pair borderline (see band), so treat it as a scope split, not a proven contradiction.",
   "do_now": ["For a large purchase, save a dated copy of the terms that applied at checkout.", "Keep the account email current; email is one of the two promised notice routes for privacy changes."],
   "ask_company": "What counts as a \u201cmaterial\u201d privacy change, and are terms changes ever announced?",
   "watch_out": "Continued use after a silent change is typically treated as acceptance."},
}

def confidence_band(prob):
    """Ordinal reading of a Snap probability. NOT a calibrated frequency:
    no labeled ground-truth set exists, so bands say how to weight the
    judgment, not how often Snap is right at that value."""
    if prob is None: return None
    if prob >= 0.90: return "strong"
    if prob >= 0.75: return "likely"
    if prob >= 0.55: return "leaning"
    if prob >= 0.50: return "borderline"
    return "rejected"

def attach_briefs(published):
    for item in published:
        brief = DECISION_BRIEFS.get(item.get("site"))
        if brief: item["decision_brief"] = brief
        snap = item.get("snap") or {}
        snap["confidence_band"] = confidence_band(
            snap.get("genuine_conflict_probability"))
        item["snap"] = snap
    return published


def build_prompt(corpus: Corpus) -> str:
    return f"""You are the reading engine for "The Fine Print". Below is the complete corpus: the Terms of Service and Privacy Policies of {len(corpus.sites)} websites ({len(corpus.documents)} documents), each section labeled [[site:doc:section]]. You have read all of it in this single request.

TASK: Find places where a company CONTRADICTS ITSELF — two statements by the SAME company (its ToS vs its Privacy Policy, or two sections of one document) that cannot both be straightforwardly true for the same user, on topics like data sale/sharing, retention/deletion, consent/opt-out, tracking, content license/ownership, arbitration, cancellation/refunds, or account termination.

Rules:
- SAME company only. Never pair statements from different companies.
- Genuine tension only. Exclude pairs that merely cover different scopes, regions, products, or user types where both can be true — UNLESS the documents present them as applying to the same user without that qualification, in which case explain that in "why".
- Each side needs a SHORT EXACT QUOTE copied character-for-character from the cited section (40-240 characters). Quotes will be machine-verified against the source text; a paraphrase presented as a quote will be discarded, and the whole contradiction with it.
- "why" is one plain-English sentence: what a user reading both would be confused or misled about.
- Prefer the clearest, most user-relevant contradictions. Quality over quantity: 8-16 contradictions, strongest first. If you find fewer genuine ones, return fewer — do not pad with scope differences.
- severity: "high", "med", or "low" from the user's point of view.

Return ONLY a JSON object, no markdown fences:
{{"title": "one-sentence headline",
  "verdict": "2-3 sentence synthesis",
  "contradictions": [{{"site": "slug", "topic": "short topic",
    "a": {{"doc": "tos|privacy", "section": "section-label", "quote": "exact quote", "plain": "what this side promises"}},
    "b": {{"doc": "tos|privacy", "section": "section-label", "quote": "exact quote", "plain": "what this side says instead"}},
    "why": "one sentence", "severity": "high|med|low"}}]}}

CORPUS:
{corpus.assemble()}
"""


def parse(raw: str) -> dict:
    text = re.sub(r"^```(?:json)?\s*|\s*```$", "", raw.strip())
    start, end = text.find("{"), text.rfind("}")
    if start == -1 or end == -1:
        raise ValueError("Savant answer contained no JSON object")
    return json.loads(text[start:end + 1])


def snap_triage(item: dict) -> dict | None:
    state = (
        f"Company: {item['site']}. Topic: {item['topic']}.\n"
        f"Statement A ({item['a']['doc']}): \"{item['a']['quote']}\"\n"
        f"Statement B ({item['b']['doc']}): \"{item['b']['quote']}\"\n"
        f"Claimed tension: {item['why']}"
    )
    try:
        answers = subq_client.snap_decide(state, {
            "genuine_conflict": {
                "type": "noul",
                "instructions": "Do statements A and B genuinely conflict for the same user, rather than merely covering different scopes, regions, products, or user types where both can be true?",
                "criteria": {"true": "Genuine conflict or misleading tension for the same user",
                             "false": "Both can straightforwardly be true; scope difference only"},
            },
            "severity": {
                "type": "score",
                "instructions": "How much could this contradiction mislead or harm a user?",
                "criteria": ["trivial wording difference", "minor confusion",
                             "material confusion about rights or data",
                             "serious: user would act differently if they knew"],
            },
        })
    except subq_client.SubQError:
        return None
    g = answers.get("genuine_conflict", {})
    s = answers.get("severity", {})
    return {
        "genuine_conflict_probability": g.get("probability", g.get("noul")),
        "severity_score": s.get("score"),
        "severity_confidence": s.get("confidence"),
    }


def main() -> int:
    corpus = Corpus()
    print(f"corpus: {len(corpus.sites)} sites, {len(corpus.documents)} docs, "
          f"{corpus.total_chars:,} chars", flush=True)
    prompt = build_prompt(corpus)
    raw, usage = subq_client.savant_chat(prompt)
    print(f"savant pass: usage={usage}", flush=True)
    (APP_DIR / "contradictions_raw.json").write_text(raw, encoding="utf-8")
    data = parse(raw)
    text_map = corpus.text_map()
    url_map = {d.key: d.source_url for d in corpus.documents}

    kept, dropped = [], []
    for item in data.get("contradictions", []):
        site = str(item.get("site", "")).strip().lower()
        ok = True
        for side in ("a", "b"):
            part = item.get(side) or {}
            doc = str(part.get("doc", "")).strip().lower()
            part["doc"] = doc
            part["source_url"] = url_map.get(f"{site}:{doc}")
            v = verify_quote(part.get("quote"), text_map.get(f"{site}:{doc}"))
            part["verification"] = {"verified": v["verified"],
                                    "match_type": v["match_type"]}
            if v["verified"] and v.get("matched_text"):
                part["quote"] = v["matched_text"].strip()
            ok = ok and v["verified"]
        item["site"] = site
        (kept if ok else dropped).append(item)
        print(f"{'KEEP' if ok else 'DROP'} {site} {item.get('topic')} "
              f"a={item['a']['verification']} b={item['b']['verification']}",
              flush=True)

    for item in kept:
        item["snap"] = snap_triage(item)
        print(f"snap {item['site']}: {item['snap']}", flush=True)

    # Snap triage gate: publish only pairs Snap rates more likely genuine
    # conflict than scope difference. Rejected pairs are recorded, not shown.
    published, snap_rejected = [], []
    for item in kept:
        prob = (item.get("snap") or {}).get("genuine_conflict_probability")
        if prob is not None and prob < 0.5:
            snap_rejected.append({"site": item["site"], "topic": item.get("topic"),
                                  "genuine_conflict_probability": prob})
        else:
            published.append(item)
    published.sort(key=lambda i: -(i.get("snap") or {}).get(
        "genuine_conflict_probability", 0))
    attach_briefs(published)

    out = {
        "generated": date.today().isoformat(),
        "title": data.get("title", ""),
        "verdict": data.get("verdict", ""),
        "method": ("One whole-corpus Savant pass over "
                   f"{len(corpus.documents)} documents / {len(corpus.sites)} sites; "
                   "both quotes substring-verified against source; "
                   "unverified pairs dropped; Snap triage per pair."),
        "usage": usage,
        "proposed": len(kept) + len(dropped),
        "verified": len(kept),
        "published": len(published),
        "dropped_unverified": [
            {"site": d["site"], "topic": d.get("topic")} for d in dropped],
        "snap_rejected": snap_rejected,
        "contradictions": published,
    }
    (APP_DIR / "contradictions.json").write_text(
        json.dumps(out, indent=1, ensure_ascii=False), encoding="utf-8")
    print(f"wrote contradictions.json: {len(published)} published, "
          f"{len(snap_rejected)} snap-rejected, {len(dropped)} unverified-dropped")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
