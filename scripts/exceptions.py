#!/usr/bin/env python3
"""Whole-corpus EXCEPTIONS pass: corpus-wide negative/exception questions.

One streamed Savant request carrying the entire corpus asks which services
are the exceptions (advance-notice promises, deletion timelines, no-sale
pledges, arbitration opt-outs, data export) plus the most extreme clauses.
These are the questions retrieval structurally cannot certify: answering
"who are the exceptions?" requires having seen everyone who is NOT one.

Gates, in code, after the model returns:
- A finding is displayed ONLY if its quote is a raw, character-for-character
  substring of the cited document (stricter than the app's normalized gate).
- Every absence/"only" claim is cross-checked by a deterministic keyword /
  pattern search over ALL documents. Patterns can miss paraphrases, so
  absence is never claimed as proven: published wording is downgraded to
  "cited and verified in this pass", with the pattern-candidate count shown
  next to it so a reader can see how much the pattern search found that the
  model did not cite (and vice versa).

Usage: SUBQ_API_KEY=... python scripts/exceptions.py [--out exceptions.json]
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from datetime import datetime, timezone
from pathlib import Path

APP_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(APP_DIR))

from corpus import Corpus  # noqa: E402
import subq_client  # noqa: E402

QUESTIONS = [
    {
        "id": "advance_notice",
        "title": "Promises real advance notice before changing the rules",
        "question": ("Which services explicitly promise a specific minimum number of days "
                     "of advance/prior notice before material changes to their terms or "
                     "privacy policy take effect? Exclude vague 'we may notify you' / "
                     "'we will post changes' language and price/billing-only notices."),
        "limit": 12,
        "patterns": [r"advance notice",
                     r"\d+\s*(?:calendar\s*)?days?\s*(?:'|’)?\s*(?:prior|advance|notice|before)",
                     r"(?:at least|minimum of|no less than)\s+\d+\s*(?:calendar\s*)?days"],
        "retrieval_query": "material changes terms advance notice at least days prior before effective notify",
    },
    {
        "id": "deletion_timeline",
        "title": "Commits to a deletion timeline",
        "question": ("Which services commit to deleting or completing deletion of your "
                     "data within a stated number of days/months after account deletion or "
                     "a deletion request? Exclude merely responding to a request within a "
                     "statutory period, and exclude backup-retention-only statements unless "
                     "they state the deletion timeline itself."),
        "limit": 12,
        "patterns": [r"(?:delet\w+|eras\w+)[^.]{0,160}within\s+\d+\s*(?:days|months)",
                     r"within\s+\d+\s*(?:days|months)[^.]{0,160}(?:delet|eras)"],
        "retrieval_query": "delete account data deleted within days deletion request erase permanently",
    },
    {
        "id": "no_sale_pledge",
        "title": "Pledges never / will not sell your data",
        "question": ("Which services make a forward-looking pledge that they will not / "
                     "never / shall not sell your personal data or information? Exclude "
                     "present-tense 'we do not sell' statements and narrow carve-outs that "
                     "only cover one data type unless the pledge itself is explicit."),
        "limit": 12,
        "patterns": [r"(?:never|will not|won't|shall not|do not and will not)\s+sell"],
        "retrieval_query": "never sell will not sell personal data information third parties pledge",
    },
    {
        "id": "arbitration_opt_out",
        "title": "Lets you opt out of forced arbitration",
        "question": ("Which services give users a right to opt out of, or reject, binding "
                     "arbitration (usually within a deadline after accepting the terms)? "
                     "Cite the opt-out right itself, ideally with its deadline."),
        "limit": 12,
        "patterns": [r"opt[- ]?out of[^.]{0,60}arbitration",
                     r"arbitration[^.]{0,120}opt[- ]?out",
                     r"reject[^.]{0,40}arbitration"],
        "retrieval_query": "opt out arbitration agreement reject binding arbitration days written notice",
    },
    {
        "id": "data_export",
        "title": "Lets you download / export your data",
        "question": ("Which services explicitly let you download or export a copy of your "
                     "data, or promise it in a structured / machine-readable / portable "
                     "format? Exclude generic access-request rights with no download, "
                     "export, or portability commitment."),
        "limit": 12,
        "patterns": [r"(?:download|export)[^.]{0,80}(?:your (?:personal )?(?:data|information)|a copy)",
                     r"machine[- ]readable", r"data portability", r"portable format"],
        "retrieval_query": "download copy your data export portable machine-readable structured format portability",
    },
    {
        "id": "most_extreme",
        "title": "The most extreme clauses in the whole corpus",
        "question": ("Across the entire corpus, what are the most extreme or unusual "
                     "user-unfavorable clauses — perpetual/irrevocable rights, termination "
                     "or forfeiture at sole discretion, sweeping waivers, surprising "
                     "collection? Rank by how much a reasonable user would object if they "
                     "had read it. One finding per site."),
        "limit": 8,
        "patterns": [r"perpetual", r"irrevocable", r"sole discretion",
                     r"without (?:prior )?notice", r"\bwaive\b"],
        "retrieval_query": "perpetual irrevocable sole discretion without notice terminate waive forfeit",
    },
]


def pattern_candidates(corpus: Corpus, patterns: list[str]) -> dict:
    """Deterministic cross-check: which sites match ANY pattern, all docs."""
    compiled = [re.compile(p, re.I | re.S) for p in patterns]
    sites: dict[str, list[str]] = {}
    for doc in corpus.documents:
        for i, rx in enumerate(compiled):
            if rx.search(doc.text):
                sites.setdefault(doc.site, []).append(f"{doc.doc}:pattern{i}")
    return {"patterns": patterns, "candidate_sites": sorted(sites),
            "candidate_count": len(sites),
            "note": ("Keyword/pattern candidates over all documents. Patterns "
                     "over-match (scope, negation, boilerplate) and under-match "
                     "(paraphrase), so they can challenge an 'only' claim but "
                     "can never prove absence.")}


def build_prompt(corpus: Corpus) -> str:
    qs = "\n".join(f"{i+1}. id={q['id']} (up to {q['limit']} findings): {q['question']}"
                   for i, q in enumerate(QUESTIONS))
    return f"""You are the reading engine for "The Fine Print". Below is the complete corpus: the Terms of Service and Privacy Policies of {len(corpus.sites)} websites ({len(corpus.documents)} documents), each section labeled [[site:doc:section]]. You have read all of it in this single request.

Answer SIX corpus-wide exception questions. These ask who the EXCEPTIONS are, so scan every service, not just famous ones; a service qualifies only if its own document text says so.

{qs}

Rules:
- For questions 1-5 be as exhaustive as the limit allows: if more services qualify than the limit, return the clearest/strongest ones and say so in "model_claimed_total_sites" (your estimate of how many of the {len(corpus.sites)} sites qualify in total) and "exhaustive": false. If you believe your list is complete, "exhaustive": true.
- One finding per site per question.
- Every finding: exact section label, and a SHORT EXACT QUOTE copied character-for-character from that document (under 220 characters, no ellipsis, no rewording, preserve punctuation). Quotes are machine-checked as raw substrings; anything that does not match character-for-character is discarded.
- "plain": one sentence, plain English, including the number of days / deadline where there is one.
- "synthesis": 1-2 sentences on how rare this is across the corpus and what most services do instead. Do not use the word "only" unless you set exhaustive true.

Return ONLY a JSON object, no markdown fences:
{{"answers": [{{"id": "question id", "synthesis": "...", "model_claimed_total_sites": 0, "exhaustive": false,
  "findings": [{{"site": "slug", "doc": "tos|privacy", "section": "section-label", "quote": "exact quote", "plain": "plain English"}}]}}]}}

CORPUS:
{corpus.assemble()}
"""


def parse(raw: str) -> list[dict]:
    text = re.sub(r"^```(?:json)?\s*|\s*```$", "", raw.strip())
    start, end = text.find("{"), text.rfind("}")
    data = json.loads(text[start:end + 1])
    return data.get("answers", [])


def gate(corpus: Corpus, answers: list[dict]) -> list[dict]:
    text_map = corpus.text_map()
    by_id = {a.get("id"): a for a in answers if isinstance(a, dict)}
    out = []
    for q in QUESTIONS:
        a = by_id.get(q["id"], {})
        kept, dropped, seen = [], [], set()
        for f in a.get("findings", []) or []:
            if not isinstance(f, dict):
                continue
            f = {"site": str(f.get("site", "")).strip().lower(),
                 "doc": str(f.get("doc", "")).strip().lower(),
                 "section": str(f.get("section", "")).strip(),
                 "quote": str(f.get("quote", "")).strip(),
                 "plain": str(f.get("plain", "")).strip()}
            source = text_map.get(f"{f['site']}:{f['doc']}", "")
            f["raw_exact_substring"] = bool(source) and len(f["quote"]) >= 20 and f["quote"] in source
            if f["raw_exact_substring"] and f["site"] not in seen:
                seen.add(f["site"]); kept.append(f)
            else:
                f["drop_reason"] = ("duplicate site" if f["raw_exact_substring"]
                                    else "quote is not a raw exact substring of the cited document")
                dropped.append(f)
        cross = pattern_candidates(corpus, q["patterns"])
        cited = sorted(seen)
        cross["cited_verified_sites"] = cited
        cross["pattern_candidates_not_cited"] = sorted(set(cross["candidate_sites"]) - set(cited))
        cross["cited_not_matching_patterns"] = sorted(set(cited) - set(cross["candidate_sites"]))
        out.append({
            "id": q["id"], "title": q["title"], "question": q["question"],
            "limit": q["limit"],
            "model_synthesis": str(a.get("synthesis", "")).strip(),
            "model_claimed_total_sites": a.get("model_claimed_total_sites"),
            "model_claimed_exhaustive": bool(a.get("exhaustive")),
            "published_claim": (f"{len(kept)} services cited and raw-substring-verified in this "
                                f"pass (limit {q['limit']}); a deterministic pattern search over "
                                f"all {len(corpus.documents)} documents found "
                                f"{cross['candidate_count']} candidate sites. Absence is NOT "
                                f"proven — this is 'cited and verified', never 'the only ones'."),
            "findings": kept, "dropped": dropped,
            "proposed": len(kept) + len(dropped),
            "deterministic_cross_check": cross,
        })
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=str(APP_DIR / "exceptions.json"))
    ap.add_argument("--raw-in", help="re-gate a saved raw answer instead of calling the model")
    args = ap.parse_args()
    corpus = Corpus()
    stats = corpus.stats(); stats.pop("corpus_dir", None)
    if args.raw_in:
        prev = json.loads(Path(args.raw_in).read_text(encoding="utf-8"))
        raw, usage = prev["raw_savant_answer"], prev.get("usage", {})
        started = prev.get("run_at_utc"); prompt_chars = prev.get("prompt_chars")
    else:
        if not subq_client.live_available():
            print("No SUBQ_API_KEY (or SUBQ_VIA_CONNECTOR=1); cannot run live."); return 1
        prompt = build_prompt(corpus); prompt_chars = len(prompt)
        print(f"corpus={stats} prompt_chars={prompt_chars}", flush=True)
        started = datetime.now(timezone.utc).isoformat()
        raw, usage = subq_client.savant_chat(prompt)  # ONE whole-corpus pass
        print(f"savant done: usage={usage}", flush=True)
        # Save raw immediately so a parse/gate bug never costs another pass.
        Path(args.out + ".raw.json").write_text(json.dumps(
            {"raw_savant_answer": raw, "usage": usage,
             "run_at_utc": started, "prompt_chars": prompt_chars}, indent=1), encoding="utf-8")
    answers = gate(corpus, parse(raw))
    evidence = {
        "kind": "whole-corpus exceptions pass (one Savant request, six exception questions)",
        "run_at_utc": started,
        "models": {"savant": subq_client.SAVANT_MODEL},
        "corpus": stats, "prompt_chars": prompt_chars, "usage": usage, "passes": 1,
        "gate": "displayed only if quote is a raw character-for-character substring of the cited document",
        "absence_policy": ("No 'only' claim is published. Pattern search can challenge but not "
                           "prove absence; wording is 'cited and verified in this pass'."),
        "totals": {"proposed": sum(a["proposed"] for a in answers),
                   "verified_displayed": sum(len(a["findings"]) for a in answers),
                   "dropped": sum(len(a["dropped"]) for a in answers)},
        "separate_from_canonical": ("Canonical preset counts (36/37 verified, 35 displayed, "
                                    "7 contradictions) are a different, earlier set of passes."),
        "answers": answers, "raw_savant_answer": raw,
    }
    Path(args.out).write_text(json.dumps(evidence, indent=1, ensure_ascii=False), encoding="utf-8")
    print("totals", evidence["totals"])
    for a in answers:
        print(a["id"], f"kept={len(a['findings'])}/{a['proposed']}",
              "sites=", [f["site"] for f in a["findings"]],
              "pattern_candidates=", a["deterministic_cross_check"]["candidate_count"],
              "claimed_total=", a["model_claimed_total_sites"], "exhaustive=", a["model_claimed_exhaustive"])
    return 0


if __name__ == "__main__":
    sys.exit(main())
