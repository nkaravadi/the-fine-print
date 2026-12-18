#!/usr/bin/env python3
"""Run ONE free-text (non-preset) question through the real pipeline and
save the full transcript as evidence.

Uses exactly the same components as live mode in engine.answer_question
(build_prompt -> one streamed Savant pass over the whole corpus ->
parse_answer -> quote verification -> Snap per kept finding), but keeps
what answer_question discards: the raw model output and the dropped,
unverified findings. Nothing is cherry-picked or re-run to get a better
answer; whatever the single pass returns is what gets saved.

Usage:
    SUBQ_API_KEY=... python scripts/judge_query.py "your question" \
        [--out docs/judge-query-evidence.json]
"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

APP_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(APP_DIR))

from corpus import Corpus  # noqa: E402
from engine import PRESET_QUESTIONS, build_prompt, parse_answer, snap_for_finding  # noqa: E402
from quote_verification import verification_summary, verify_findings  # noqa: E402
import subq_client  # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("question")
    ap.add_argument("--out", default=str(APP_DIR / "docs" / "judge-query-evidence.json"))
    args = ap.parse_args()
    question = args.question.strip()
    if question in PRESET_QUESTIONS:
        print("Refusing: that is a preset question, not a novel one.")
        return 2
    if not subq_client.live_available():
        print("No SUBQ_API_KEY (or SUBQ_VIA_CONNECTOR=1); cannot run live.")
        return 1

    corpus = Corpus()
    stats = corpus.stats()
    stats.pop("corpus_dir", None)  # local path is not evidence
    prompt = build_prompt(corpus, question)
    print(f"corpus={stats} prompt_chars={len(prompt)}", flush=True)
    print(f"question={question!r}", flush=True)

    started = datetime.now(timezone.utc)
    raw, usage = subq_client.savant_chat(prompt)  # ONE serialized pass
    print(f"savant done: usage={usage}", flush=True)

    answer = parse_answer(raw)
    text_map = corpus.text_map()
    findings = verify_findings(answer["findings"], text_map)
    for f in findings:
        source = text_map.get(f"{f['site']}:{f['doc']}", "")
        # Independent strict check, separate from the pipeline gate:
        # is the proposed quote a raw, character-for-character substring?
        f["raw_exact_substring"] = bool(source) and f["quote"] in source
        matched = f["verification"].get("matched_text")
        f["matched_text_in_source"] = bool(matched) and matched in source
    summary = verification_summary(findings)
    kept = [f for f in findings if f["verification"]["verified"]]
    dropped = [f for f in findings if not f["verification"]["verified"]]
    for f in kept:  # Snap, exactly as live mode does, kept findings only
        f["snap"] = snap_for_finding(f)

    evidence = {
        "kind": "recorded novel free-text query (not a preset, not live typing)",
        "question": question,
        "preset_questions_at_run_time": PRESET_QUESTIONS,
        "run_at_utc": started.isoformat(),
        "models": {"savant": subq_client.SAVANT_MODEL, "snap": subq_client.SNAP_MODEL},
        "corpus": stats,
        "prompt_chars": len(prompt),
        "usage": usage,
        "raw_savant_answer": raw,
        "title": answer["title"],
        "verdict": answer["verdict"],
        "verification": summary,
        "raw_exact_substring_count": sum(f["raw_exact_substring"] for f in findings),
        "kept_findings": kept,
        "dropped_unverified_findings": dropped,
        "passes": 1,
        "note": ("Single pass, saved as returned. Unverified findings are "
                 "recorded here for audit and are never displayed in the app."),
    }
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(evidence, indent=1, ensure_ascii=False), encoding="utf-8")
    print(f"wrote {out} verification={summary} "
          f"raw_exact={evidence['raw_exact_substring_count']}/{len(findings)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
