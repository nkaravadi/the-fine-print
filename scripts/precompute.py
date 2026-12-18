#!/usr/bin/env python3
"""Precompute demo data with real SubQ calls.

1. sites_cache.json — one Snap decision request per site (state = its
   documents, truncated to fit Snap's 384K window): four noul gates
   (data sale / arbitration / auto-renew / content license), a category
   choice, and a risk score. The 0-100 site score is derived from the
   Snap outputs in code, not invented.
2. demo_cache.json — real Savant answers to the preset questions, run
   through the same verify-quotes pipeline as live mode.

Run again whenever the corpus grows. Needs SUBQ_API_KEY (or the dev-only
SUBQ_VIA_CONNECTOR=1 fallback). Usage:
    python scripts/precompute.py [--sites-only] [--answers-only]
"""
from __future__ import annotations

import json
import sys
import time
from datetime import date
from pathlib import Path

APP_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(APP_DIR))

from corpus import Corpus          # noqa: E402
from engine import CATEGORIES, PRESET_QUESTIONS, RISK_LEVELS, answer_question  # noqa: E402
import subq_client                 # noqa: E402

SNAP_STATE_CHAR_CAP = 240_000  # ~60K tokens, well inside Snap's 384K window

NOULS = {
    "data_sale": "Do these documents allow the company to sell or share user personal data with third parties for advertising or marketing?",
    "arbitration": "Do these documents force binding arbitration or waive class actions / jury trial?",
    "auto_renew": "Do these documents include auto-renewal, automatic billing, or hard-to-cancel subscription terms?",
    "content_license": "Do these documents claim a broad, perpetual, or irrevocable license to user content?",
}
FLAG_OF = {"data_sale": "sells", "arbitration": "arbitration",
           "auto_renew": "autorenew", "content_license": "license"}


def score_site(corpus: Corpus, slug: str) -> dict:
    docs = [d for d in corpus.documents if d.site == slug]
    state = "\n\n".join(f"[{d.site}:{d.doc}]\n{d.text}" for d in docs)
    truncated = len(state) > SNAP_STATE_CHAR_CAP
    state = state[:SNAP_STATE_CHAR_CAP]
    questions = {
        key: {"type": "noul", "instructions": text,
              "criteria": {"true": "Yes, the documents say so",
                           "false": "No, or the documents say the opposite"}}
        for key, text in NOULS.items()
    }
    questions["dominant_category"] = {
        "type": "choice",
        "instructions": "Which risk category is most prominent in these documents?",
        "criteria": CATEGORIES,
    }
    questions["risk"] = {
        "type": "score",
        "instructions": "Overall, how risky are these terms for an ordinary user?",
        "criteria": RISK_LEVELS,
    }
    answers = subq_client.snap_decide(state, questions)
    nouls = {k: answers.get(k, {}).get("noul") for k in NOULS}
    risk = answers.get("risk", {}).get("score")
    # 0-100 score derived from Snap outputs: half risk level, half gates.
    gate_mean = sum(v for v in nouls.values() if v is not None) / max(1, len(nouls))
    score = round(50 * (risk / 4 if risk is not None else 0.5) + 50 * gate_mean)
    return {
        "name": slug.replace("-", " ").title(),
        "score": score,
        "flags": [FLAG_OF[k] for k, v in nouls.items() if v is not None and v >= 0.5],
        "snap": {
            "nouls": nouls,
            "dominant_category": answers.get("dominant_category", {}).get("choice"),
            "category_probabilities": answers.get("dominant_category", {}).get("probabilities", {}),
            "risk_score": risk,
            "risk_confidence": answers.get("risk", {}).get("confidence"),
            "state_truncated": truncated,
        },
    }


def with_retry(label, fn, attempts=3):
    """Retry transient SubQ failures (incl. 429 concurrency limits from
    parallel million-token passes) with backoff; re-raise after last try."""
    for i in range(attempts):
        try:
            return fn()
        except Exception as e:
            if i == attempts - 1:
                raise
            wait = 60 * (i + 1)
            print(f"  {label} failed ({e}); retrying in {wait}s", flush=True)
            time.sleep(wait)


def load_existing(name: str, key: str) -> dict:
    """Existing cache entries, so a failed regen never loses prior data:
    new results overwrite per site/question, the rest are kept."""
    path = APP_DIR / name
    if path.exists():
        try:
            return json.loads(path.read_text(encoding="utf-8")).get(key, {})
        except (ValueError, OSError):
            pass
    return {}


def main() -> int:
    corpus = Corpus()
    print(f"corpus: {corpus.stats()}")
    if not subq_client.live_available():
        print("No SUBQ_API_KEY (or SUBQ_VIA_CONNECTOR=1); cannot precompute.")
        return 1
    today = date.today().isoformat()

    if "--answers-only" not in sys.argv:
        sites = load_existing("sites_cache.json", "sites")
        for slug in corpus.sites:
            print(f"Snap scoring {slug} ...", flush=True)
            sites[slug] = with_retry(slug, lambda s=slug: score_site(corpus, s))
            print(f"  score={sites[slug]['score']} flags={sites[slug]['flags']}")
            # Checkpoint after each site: a crash keeps completed scores.
            (APP_DIR / "sites_cache.json").write_text(json.dumps({
                "generated": today,
                "corpus_documents": len(corpus.documents),
                "sites": sites,
            }, indent=1), encoding="utf-8")
        print("wrote sites_cache.json")

    if "--sites-only" not in sys.argv:
        answers = load_existing("demo_cache.json", "answers")
        for q in PRESET_QUESTIONS:
            cached = answers.get(q, {})
            if cached.get("corpus", {}).get("documents") == len(corpus.documents):
                print(f"Skipping (already regenerated vs current corpus): {q}")
                continue
            print(f"Savant answering: {q} ...", flush=True)
            ans = with_retry(q, lambda q=q: answer_question(corpus, q))
            ans.pop("mode", None)
            answers[q] = ans
            v = ans["verification"]
            print(f"  findings kept={len(ans['findings'])} "
                  f"verified={v['verified']}/{v['total']} usage={ans.get('usage')}")
            # Checkpoint after each pass:
            # never lose a completed one to a later failure.
            (APP_DIR / "demo_cache.json").write_text(json.dumps({
                "generated": today,
                "corpus": corpus.stats(),
                "answers": answers,
            }, indent=1), encoding="utf-8")
        print("wrote demo_cache.json")
    return 0


if __name__ == "__main__":
    sys.exit(main())
