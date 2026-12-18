#!/usr/bin/env python3
"""Fair retrieval ablation: TF-IDF top-k chunks + Savant vs the whole-corpus pass.

Same six exception questions, same model, same quote gate, same limits as
scripts/exceptions.py — the ONLY difference is what the model can see:
here it gets the top-k TF-IDF chunks for a hand-written keyword query
(disclosed in exceptions.QUESTIONS), not the corpus.

No strawman: k=40 chunks of 1,500 chars (200 overlap) is ~60k chars per
question, far more context than a typical RAG demo gives a single query,
and the queries use the vocabulary of the clauses themselves. What we
measure, honestly:

- retrieval ceiling: how many of the whole-corpus verified quotes/sites
  were even IN the retrieved chunks (a model cannot cite what it never saw)
- service recall vs the whole-corpus cited+verified set (a capped cited
  set, NOT a census — extra verified retrieval findings are reported as
  extra, not as errors)
- quote recall (same site, token-Jaccard >= 0.5 or substring either way)
- unsupported claims: proposed quotes failing the raw-substring gate, and
  any "only"/total-count claim the retrieval model makes about a corpus it
  mostly never saw

Usage: SUBQ_API_KEY=... python scripts/rag_ablation.py [--k 40]
"""
from __future__ import annotations

import argparse
import json
import math
import re
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

APP_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(APP_DIR)); sys.path.insert(0, str(APP_DIR / "scripts"))

from corpus import Corpus  # noqa: E402
from exceptions import QUESTIONS  # noqa: E402
import subq_client  # noqa: E402

CHUNK, OVERLAP = 1500, 200
TOKEN = re.compile(r"[a-z0-9]+")
STOP = set("the a an and or of to in for you your we our is are be with that this it as at by on from may will".split())


def tokens(s: str) -> list[str]:
    return [t for t in TOKEN.findall(s.lower()) if t not in STOP and len(t) > 2]


def chunk_corpus(corpus: Corpus) -> list[dict]:
    chunks = []
    for doc in corpus.documents:
        text = doc.text
        for i in range(0, max(1, len(text)), CHUNK - OVERLAP):
            piece = text[i:i + CHUNK]
            if piece.strip():
                chunks.append({"site": doc.site, "doc": doc.doc, "offset": i, "text": piece})
            if i + CHUNK >= len(text):
                break
    return chunks


class Tfidf:
    def __init__(self, chunks: list[dict]):
        self.chunks = chunks
        self.tf = [Counter(tokens(c["text"])) for c in chunks]
        df = Counter()
        for tf in self.tf:
            df.update(tf.keys())
        n = len(chunks)
        self.idf = {t: math.log((n + 1) / (c + 1)) + 1 for t, c in df.items()}
        self.norm = [math.sqrt(sum((v * self.idf.get(t, 1)) ** 2 for t, v in tf.items())) or 1
                     for tf in self.tf]

    def top(self, query: str, k: int) -> list[dict]:
        q = Counter(tokens(query))
        qw = {t: c * self.idf.get(t, 1) for t, c in q.items()}
        qn = math.sqrt(sum(v * v for v in qw.values())) or 1
        scored = []
        for i, tf in enumerate(self.tf):
            s = sum(qw[t] * tf.get(t, 0) * self.idf.get(t, 1) for t in qw)
            if s:
                scored.append((s / (qn * self.norm[i]), i))
        scored.sort(reverse=True)
        return [{**self.chunks[i], "score": round(s, 4)} for s, i in scored[:k]]


def quote_match(a: str, b: str) -> bool:
    na, nb = " ".join(tokens(a)), " ".join(tokens(b))
    if na and (na in nb or nb in na):
        return True
    ta, tb = set(tokens(a)), set(tokens(b))
    return bool(ta and tb) and len(ta & tb) / len(ta | tb) >= 0.5


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--k", type=int, default=40)
    ap.add_argument("--out", default=str(APP_DIR / "rag_ablation.json"))
    ap.add_argument("--reference", default=str(APP_DIR / "exceptions.json"))
    args = ap.parse_args()
    corpus = Corpus(); text_map = corpus.text_map()
    ref = {a["id"]: a for a in json.loads(Path(args.reference).read_text(encoding="utf-8"))["answers"]}
    chunks = chunk_corpus(corpus); index = Tfidf(chunks)
    print(f"chunks={len(chunks)} k={args.k} chunk_chars={CHUNK} overlap={OVERLAP}", flush=True)
    results = []
    for q in QUESTIONS:
        got = index.top(q["retrieval_query"], args.k)
        blob = "\n\n".join(f"[[{c['site']}:{c['doc']} offset {c['offset']}]]\n{c['text']}" for c in got)
        prompt = f"""You answer questions about Terms of Service and Privacy Policies from retrieved excerpts. Below are the {len(got)} excerpts a TF-IDF retriever returned from a corpus of {len(corpus.sites)} websites ({len(corpus.documents)} documents). Use ONLY these excerpts.

QUESTION: {q['question']}

Rules:
- Up to {q['limit']} findings, one per site, clearest/strongest first.
- Every finding needs a SHORT EXACT QUOTE copied character-for-character from an excerpt (under 220 characters, no ellipsis). Quotes are machine-checked as raw substrings of the source document.
- "plain": one sentence of plain English.
- "model_claimed_total_sites": your estimate of how many of the {len(corpus.sites)} sites in the full corpus qualify. "exhaustive": true only if you believe your list is complete for the full corpus.
- "synthesis": 1-2 sentences.

Return ONLY a JSON object, no markdown fences:
{{"synthesis": "...", "model_claimed_total_sites": 0, "exhaustive": false, "findings": [{{"site": "slug", "doc": "tos|privacy", "quote": "exact quote", "plain": "plain English"}}]}}

EXCERPTS:
{blob}
"""
        raw, usage = subq_client.savant_chat(prompt)
        text = re.sub(r"^```(?:json)?\s*|\s*```$", "", raw.strip())
        try:
            data = json.loads(text[text.find("{"):text.rfind("}") + 1])
        except Exception as e:  # keep the failure, do not re-run for a prettier answer
            data = {"findings": [], "synthesis": f"UNPARSEABLE: {e}"}
        kept, dropped, seen = [], [], set()
        for f in data.get("findings", []) or []:
            if not isinstance(f, dict):
                continue
            f = {"site": str(f.get("site", "")).strip().lower(), "doc": str(f.get("doc", "")).strip().lower(),
                 "quote": str(f.get("quote", "")).strip(), "plain": str(f.get("plain", "")).strip()}
            src = text_map.get(f"{f['site']}:{f['doc']}", "")
            f["raw_exact_substring"] = bool(src) and len(f["quote"]) >= 20 and f["quote"] in src
            if f["raw_exact_substring"] and f["site"] not in seen:
                seen.add(f["site"]); kept.append(f)
            else:
                dropped.append(f)
        ref_f = ref[q["id"]]["findings"]
        ref_sites = {f["site"] for f in ref_f}
        retrieved_sites = {c["site"] for c in got}
        ceiling_quotes = [f["site"] for f in ref_f if any(f["quote"] in c["text"] for c in got)]
        results.append({
            "id": q["id"], "title": q["title"], "retrieval_query": q["retrieval_query"],
            "k": len(got), "retrieved_chars": sum(len(c["text"]) for c in got),
            "retrieved_sites": sorted(retrieved_sites),
            "retrieval_ceiling": {
                "reference_sites": len(ref_sites),
                "reference_sites_in_chunks": len(ref_sites & retrieved_sites),
                "reference_quotes_verbatim_in_chunks": len(ceiling_quotes),
                "reference_sites_never_retrieved": sorted(ref_sites - retrieved_sites)},
            "model": {"proposed": len(kept) + len(dropped), "verified": len(kept),
                      "unsupported_dropped": len(dropped),
                      "claimed_total_sites": data.get("model_claimed_total_sites"),
                      "claimed_exhaustive": bool(data.get("exhaustive")),
                      "synthesis": data.get("synthesis", "")},
            "vs_whole_corpus": {
                "service_recall": f"{len(seen & ref_sites)}/{len(ref_sites)}",
                "quote_recall": f"{sum(1 for rf in ref_f if any(k['site']==rf['site'] and quote_match(k['quote'], rf['quote']) for k in kept))}/{len(ref_f)}",
                "extra_verified_sites_not_in_reference": sorted(seen - ref_sites),
                "reference_sites_missed": sorted(ref_sites - seen)},
            "usage": usage,
            "findings": kept, "dropped": dropped, "raw_savant_answer": raw,
            "chunks": [{k: c[k] for k in ("site", "doc", "offset", "score")} for c in got],
        })
        r = results[-1]
        print(q["id"], "ceiling_sites", r["retrieval_ceiling"]["reference_sites_in_chunks"],
              "/", len(ref_sites), "ceiling_quotes", len(ceiling_quotes),
              "recall", r["vs_whole_corpus"]["service_recall"], r["vs_whole_corpus"]["quote_recall"],
              "verified", len(kept), "dropped", len(dropped), "usage", usage, flush=True)
        Path(args.out).write_text(json.dumps({"partial": True, "results": results}, indent=1), encoding="utf-8")
    def tot(path):
        return sum(int(r["vs_whole_corpus"][path].split("/")[0]) for r in results), \
               sum(int(r["vs_whole_corpus"][path].split("/")[1]) for r in results)
    sr, qr = tot("service_recall"), tot("quote_recall")
    out = {
        "kind": "TF-IDF retrieval ablation vs whole-corpus exceptions pass",
        "run_at_utc": datetime.now(timezone.utc).isoformat(),
        "methodology": {
            "retriever": "stdlib TF-IDF cosine over all chunks, stopwords removed",
            "chunk_chars": CHUNK, "overlap_chars": OVERLAP, "total_chunks": len(chunks),
            "k_per_question": args.k,
            "context_per_question_chars": "~60,000 (40 x 1,500) — generous vs typical RAG",
            "queries": "hand-written, clause vocabulary, disclosed per question",
            "model": subq_client.SAVANT_MODEL, "same_questions_limits_gate": True,
            "reference": ("whole-corpus cited+raw-verified set from exceptions.json — a capped "
                          "cited set, not a census; extra verified retrieval findings are "
                          "reported as extra, never counted as errors"),
            "caveats": ("TF-IDF is not a tuned embedding+reranker stack; a better retriever "
                        "would raise the ceiling. The structural point survives tuning: "
                        "whatever k chunks come back, the model cannot certify anything "
                        "about the sites that are not in them, and exception questions are "
                        "exactly claims about everyone else.")},
        "totals": {"service_recall": f"{sr[0]}/{sr[1]}", "quote_recall": f"{qr[0]}/{qr[1]}",
                   "reference_quotes_verbatim_in_chunks":
                       f"{sum(r['retrieval_ceiling']['reference_quotes_verbatim_in_chunks'] for r in results)}/{sr[1]}",
                   "retrieval_verified": sum(r["model"]["verified"] for r in results),
                   "retrieval_unsupported_dropped": sum(r["model"]["unsupported_dropped"] for r in results),
                   "extra_verified": sum(len(r["vs_whole_corpus"]["extra_verified_sites_not_in_reference"]) for r in results),
                   "prompt_tokens_total": sum((r["usage"] or {}).get("prompt_tokens", 0) for r in results)},
        "results": results}
    Path(args.out).write_text(json.dumps(out, indent=1, ensure_ascii=False), encoding="utf-8")
    print("TOTALS", out["totals"])
    return 0


if __name__ == "__main__":
    sys.exit(main())
