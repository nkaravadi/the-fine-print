"""The Fine Print — FastAPI backend.

Modes:
- Live: SUBQ_API_KEY set -> /api/ask runs one Savant pass over the whole
  corpus, verifies every quote, and attaches Snap decisions.
- Demo: no key -> preset questions are served from demo_cache.json
  (real answers precomputed against the corpus; see scripts/precompute.py).
  Site Snap scores come from sites_cache.json when present.
"""
from __future__ import annotations

import json
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from corpus import Corpus
from engine import PRESET_QUESTIONS, answer_question
import subq_client

APP_DIR = Path(__file__).resolve().parent
app = FastAPI(title="The Fine Print")
corpus = Corpus()


def _load_json(name: str) -> dict:
    path = APP_DIR / name
    if path.exists():
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except ValueError:
            return {}
    return {}


class AskRequest(BaseModel):
    question: str


@app.get("/api/meta")
def meta():
    demo = _load_json("demo_cache.json")
    return {
        "corpus": corpus.stats(),
        "live": subq_client.live_available(),
        "demo_questions": sorted(demo.get("answers", {}).keys()),
        "demo_generated": demo.get("generated"),
        "demo_corpus": demo.get("corpus"),
        "presets": PRESET_QUESTIONS,
        "models": {"savant": subq_client.SAVANT_MODEL, "snap": subq_client.SNAP_MODEL},
    }


@app.get("/api/sites")
def sites():
    cache = _load_json("sites_cache.json")
    scored = cache.get("sites", {})
    out = []
    for slug in corpus.sites:
        docs = [d for d in corpus.documents if d.site == slug]
        entry = {
            "id": slug,
            "name": scored.get(slug, {}).get("name") or slug.replace("-", " ").title(),
            "docs": [{"doc": d.doc, "source_url": d.source_url,
                      "fetched": d.fetched, "chars": d.chars} for d in docs],
            "snap": scored.get(slug, {}).get("snap"),
            "score": scored.get(slug, {}).get("score"),
            "flags": scored.get(slug, {}).get("flags", []),
        }
        out.append(entry)
    out.sort(key=lambda e: (e["score"] is None, -(e["score"] or 0)))
    return {"sites": out, "scored_at": cache.get("generated"),
            "scored_corpus_docs": cache.get("corpus_documents")}


@app.get("/api/contradictions")
def contradictions():
    """Precomputed Policy Self-Contradiction pass (scripts/contradictions.py).

    One whole-corpus Savant pass; both quotes substring-verified or the
    pair was dropped; Snap triaged each survivor.
    """
    return _load_json("contradictions.json")


@app.get("/api/audit")
def audit():
    """Dropped-quote audit + Snap calibration + recorded transcript
    (scripts/audit.py recomputes it from the committed artifacts)."""
    return _load_json("audit.json")


@app.get("/api/judge-query")
def judge_query():
    """Recorded novel free-text query (scripts/judge_query.py).

    One real Savant pass on a question that was never a preset, saved as
    returned with raw output and verification. A recording, not live typing.
    """
    path = APP_DIR / "docs" / "judge-query-evidence.json"
    if path.exists():
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except ValueError:
            return {}
    return {}


@app.post("/api/ask")
def ask(req: AskRequest):
    question = req.question.strip()
    if not question:
        raise HTTPException(400, "question is empty")
    demo = _load_json("demo_cache.json")
    cached = demo.get("answers", {}).get(question)
    if cached and question in PRESET_QUESTIONS:
        # Presets are served from the precomputed real answers so the demo
        # is identical for every judge; free-text goes live.
        return {**cached, "mode": "precomputed"}
    if subq_client.live_available():
        try:
            return answer_question(corpus, question)
        except subq_client.SubQError as e:
            raise HTTPException(502, f"SubQ API error: {e}") from e
        except ValueError as e:
            raise HTTPException(502, f"could not parse Savant answer: {e}") from e
    if cached:
        return {**cached, "mode": "precomputed"}
    raise HTTPException(
        503,
        "New questions need SUBQ_API_KEY. Without it, the prepared "
        "questions and their recorded answers are available.",
    )


# Single site source: the same site/ tree the Cloudflare Worker serves
# (wrangler.toml [assets]). API routes above win; this mount is last.
# Note: /api/live-ask and the policy builder's /api/policy-draft +
# /api/policy-score are Worker-only (access code, capped); locally they
# report that honestly and the precomputed page + offline draft work.
app.mount("/", StaticFiles(directory=APP_DIR / "site", html=True), name="site")

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="127.0.0.1", port=8000)
