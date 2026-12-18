"""Question-answering engine: one Savant pass over the whole corpus,
quote verification, then Snap decisions per finding."""
from __future__ import annotations

import json
import re

from corpus import Corpus
from quote_verification import verify_findings, verification_summary
import subq_client

PRESET_QUESTIONS = [
    "Who can sell my location data?",
    "Who can change the rules without telling me?",
    "Who forces arbitration?",
    "Weirdest clause you found",
    "Who keeps my data after I delete my account?",
]

CATEGORIES = {
    "data_sale": "Selling or sharing user data with third parties",
    "arbitration": "Forced arbitration or class-action waiver",
    "auto_renew": "Auto-renewal, billing or cancellation trap",
    "content_license": "License to user content",
    "other": None,
}
RISK_LEVELS = ["Harmless", "Mild", "Moderate", "Serious", "Severe"]


def build_prompt(corpus: Corpus, question: str) -> str:
    return f"""You are the reading engine for "The Fine Print". Below is the complete corpus: the Terms of Service and Privacy Policies of {len(corpus.sites)} websites ({len(corpus.documents)} documents), each section labeled [[site:doc:section]]. You have read all of it in this single request. Answer the user's question using ONLY this corpus.

Rules:
- Compare across sites; name the worst and the best behavior you find.
- Every finding must cite the exact section label it came from and include a SHORT EXACT QUOTE copied character-for-character from that section (under 240 characters). Quotes will be machine-verified against the source text; a paraphrase presented as a quote will be discarded.
- If the corpus does not answer part of the question, say so in the verdict instead of guessing.
- "plain" is a one-sentence plain-English translation of what the quote means for the user.
- severity: "high", "med", or "low" from the user's point of view.

Return ONLY a JSON object, no markdown fences:
{{"title": "one-sentence headline answer",
  "verdict": "2-3 sentence synthesis across the corpus",
  "findings": [{{"site": "slug", "doc": "tos|privacy", "section": "section-label",
                 "quote": "exact quote", "plain": "plain English", "severity": "high|med|low"}}]}}
Return 4-8 findings, worst first.

QUESTION: {question}

CORPUS:
{corpus.assemble()}
"""


def parse_answer(raw: str) -> dict:
    text = raw.strip()
    text = re.sub(r"^```(?:json)?\s*|\s*```$", "", text)
    start, end = text.find("{"), text.rfind("}")
    if start == -1 or end == -1:
        raise ValueError("Savant answer contained no JSON object")
    data = json.loads(text[start:end + 1])
    findings = []
    for f in data.get("findings", []):
        if not isinstance(f, dict) or not f.get("quote"):
            continue
        findings.append({
            "site": str(f.get("site", "")).strip().lower(),
            "doc": str(f.get("doc", "")).strip().lower(),
            "section": str(f.get("section", "")).strip(),
            "quote": str(f["quote"]).strip(),
            "plain": str(f.get("plain", "")).strip(),
            "severity": f.get("severity") if f.get("severity") in ("high", "med", "low") else "med",
        })
    return {
        "title": str(data.get("title", "")).strip(),
        "verdict": str(data.get("verdict", "")).strip(),
        "findings": findings,
    }


def snap_for_finding(finding: dict) -> dict | None:
    """Snap category + risk decision for one finding."""
    state = f"Clause from {finding['site']} {finding['doc']}: \"{finding['quote']}\"\nPlain English: {finding['plain']}"
    try:
        answers = subq_client.snap_decide(state, {
            "category": {
                "type": "choice",
                "instructions": "Which category best describes this clause?",
                "criteria": CATEGORIES,
            },
            "risk": {
                "type": "score",
                "instructions": "How risky is this clause for the user?",
                "criteria": RISK_LEVELS,
            },
        })
    except subq_client.SubQError:
        return None
    cat = answers.get("category", {})
    risk = answers.get("risk", {})
    return {
        "category": cat.get("choice"),
        "category_probabilities": cat.get("probabilities", {}),
        "category_confidence": cat.get("confidence"),
        "risk_score": risk.get("score"),
        "risk_probabilities": risk.get("probabilities", {}),
        "risk_confidence": risk.get("confidence"),
    }


def answer_question(corpus: Corpus, question: str) -> dict:
    """Live pipeline: Savant (one pass) -> verify quotes -> Snap per finding."""
    raw, usage = subq_client.savant_chat(build_prompt(corpus, question))
    answer = parse_answer(raw)
    findings = verify_findings(answer["findings"], corpus.text_map())
    summary = verification_summary(findings)
    kept = []
    for f in findings:
        if not f["verification"]["verified"]:
            continue  # unverified quotes never reach the user
        f["snap"] = snap_for_finding(f)
        kept.append(f)
    answer["findings"] = kept
    answer["verification"] = summary
    answer["usage"] = usage
    answer["corpus"] = corpus.stats()
    answer["mode"] = "live"
    return answer
