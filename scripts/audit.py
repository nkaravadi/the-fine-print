#!/usr/bin/env python3
"""Dropped-quote audit appendix + recorded answers.

Recomputes every number from the committed artifacts (demo_cache.json,
sites_cache.json, contradictions.json, corpus/) so the appendix can be
checked, not trusted. Writes audit.json (served at /api/audit, baked into
the site), docs/audit-appendix.md, docs/demo-transcript.md.

Rules enforced here:
- The transcript is RECORDED, not live: each preset answer was produced by
  a live Savant pass at generation time and is replayed from cache. This file makes no new
  model call.
- Dropped/unverified quotes are counted and located, never re-shown: the
  dropped quote text itself is not stored in demo_cache.json, so it cannot
  be (and is not) reproduced here.
- Snap probabilities are reported with their empirical distribution and an
  explicit not-calibrated disclosure; no ground-truth labels exist.
- Proxy calibration labels are derived mechanically from existing verified
  artifacts only (Savant severity on quote-verified findings; verified-quote
  evidence for site gates). They are a ground-truth PROXY, not ground
  truth: agreement with the proxy is reported as agreement, never as
  accuracy against reality. Contradiction pairs get NO accuracy number:
  the only stored label for them is Snap's own gate outcome, so scoring
  Snap against it would be a tautology.
"""
from __future__ import annotations

import json
import math
import statistics
import sys
from pathlib import Path

APP_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(APP_DIR))
from quote_verification import verify_quote  # noqa: E402


def load(name):
    return json.loads((APP_DIR / name).read_text(encoding="utf-8"))


def band(prob):
    if prob is None:
        return None
    for lo, name in [(0.90, "strong"), (0.75, "likely"),
                     (0.55, "leaning"), (0.50, "borderline")]:
        if prob >= lo:
            return name
    return "rejected"


BAND_ORDER = ["strong", "likely", "leaning", "borderline", "below_0.50"]
BAND_RANGE = {"strong": ">=0.90", "likely": "0.75-0.90",
              "leaning": "0.55-0.75", "borderline": "0.50-0.55",
              "below_0.50": "<0.50"}


def conf_band(prob):
    """Same thresholds as band(), for Snap-reported confidences (which are
    not probabilities of being right); <0.50 is 'below_0.50', not a gate."""
    b = band(prob)
    return "below_0.50" if b == "rejected" else b


def wilson(k, n, z=1.96):
    if not n:
        return None
    p = k / n
    den = 1 + z * z / n
    centre = (p + z * z / (2 * n)) / den
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / den
    return [round(max(0.0, centre - half), 3), round(min(1.0, centre + half), 3)]


def _ranks(xs):
    order = sorted(range(len(xs)), key=lambda i: xs[i])
    ranks = [0.0] * len(xs)
    i = 0
    while i < len(xs):
        j = i
        while j + 1 < len(xs) and xs[order[j + 1]] == xs[order[i]]:
            j += 1
        for k in range(i, j + 1):
            ranks[order[k]] = (i + j) / 2 + 1
        i = j + 1
    return ranks


def spearman(a, b):
    ra, rb = _ranks(a), _ranks(b)
    ma, mb = statistics.mean(ra), statistics.mean(rb)
    num = sum((x - ma) * (y - mb) for x, y in zip(ra, rb))
    den = math.sqrt(sum((x - ma) ** 2 for x in ra) *
                    sum((y - mb) ** 2 for y in rb))
    return round(num / den, 3) if den else None


def band_rows(items, band_key, agree_key):
    rows = []
    for name in BAND_ORDER:
        sub = [i for i in items if i[band_key] == name]
        agree = sum(bool(i[agree_key]) for i in sub)
        rows.append({"band": name, "range": BAND_RANGE[name], "n": len(sub),
                     "agree": agree,
                     "rate": round(agree / len(sub), 3) if sub else None,
                     "wilson95": wilson(agree, len(sub))})
    return rows


def proxy_calibration(demo, sites, contra):
    """Snap band agreement against mechanically derived proxy labels.

    Primary set (n=35): every displayed demo finding. Its quote substring-
    verified against the corpus, and Savant assigned severity high/med/low
    in the same pass. Snap scored risk from the quote + plain-English line
    only (engine.snap_for_finding) -- it never saw the severity label, so
    severity is an independent-ish proxy, but it is still another model's
    judgment on the same clause, not human ground truth.
    Risk band mapping (declared, not tuned): Snap risk_score is on a 0-4
    Harmless..Severe scale; rounding to the nearest level gives low <1.5,
    med 1.5-2.5, high >=2.5. A thirds mapping is reported as sensitivity.
    """
    findings = [(q, f) for q, a in demo["answers"].items()
                for f in a.get("findings", [])
                if (f.get("verification") or {}).get("verified")
                and f.get("snap") and f.get("severity") in ("low", "med", "high")]
    ordinal = {"low": 0, "med": 1, "high": 2}

    def risk_band(score):
        return "low" if score < 1.5 else "med" if score < 2.5 else "high"

    def risk_band_thirds(score):
        return "low" if score < 4 / 3 else "med" if score < 8 / 3 else "high"

    topic = {"Who can sell my location data?": "data_sale",
             "Who forces arbitration?": "arbitration"}
    risk_items = []
    for q, f in findings:
        snap = f["snap"]
        rb = risk_band(snap["risk_score"])
        expected_cat = topic.get(q, "other")
        risk_items.append({
            "question": q, "site": f["site"],
            "proxy_label": f["severity"],
            "proxy_source": "Savant severity on quote-verified finding",
            "snap_risk_score": round(snap["risk_score"], 3),
            "snap_risk_band": rb,
            "agree_exact": rb == f["severity"],
            "agree_within_one": abs(ordinal[rb] - ordinal[f["severity"]]) <= 1,
            "risk_confidence": round(snap["risk_confidence"], 3),
            "risk_confidence_band": conf_band(snap["risk_confidence"]),
            "snap_category": snap["category"],
            "proxy_category": expected_cat,
            "category_agree": snap["category"] == expected_cat,
            "category_confidence": round(snap["category_confidence"], 3),
            "category_confidence_band": conf_band(snap["category_confidence"]),
        })
    n = len(risk_items)
    exact = sum(i["agree_exact"] for i in risk_items)
    within = sum(i["agree_within_one"] for i in risk_items)
    exact_thirds = sum(risk_band_thirds(f["snap"]["risk_score"]) == f["severity"]
                       for _, f in findings)
    confusion = {sev: {b: sum(1 for i in risk_items
                               if i["proxy_label"] == sev
                               and i["snap_risk_band"] == b)
                       for b in ("low", "med", "high")}
                 for sev in ("low", "med", "high")}
    hi_conf = [i for i in risk_items if i["risk_confidence"] >= 0.55]
    lo_conf = [i for i in risk_items if i["risk_confidence"] < 0.55]

    # Site gates vs verified-quote evidence (n=12): findings from the two
    # practice questions. Proxy rule, mechanical: severity med/high on a
    # verified quote evidencing the practice => gate should say yes;
    # severity low is the best-behavior finding (verified quote evidencing
    # absence, e.g. never-sell / court-not-arbitration) => gate should say
    # no. These are selected extremes, so this tests only the strong band.
    gate_items = []
    for q, gate in (("Who can sell my location data?", "data_sale"),
                    ("Who forces arbitration?", "arbitration")):
        for qq, f in findings:
            if qq != q:
                continue
            p = sites["sites"][f["site"]]["snap"]["nouls"][gate]
            proxy_yes = f["severity"] != "low"
            gate_items.append({
                "site": f["site"], "gate": gate, "proxy_yes": proxy_yes,
                "proxy_source": ("verified-quote finding severity "
                                 f"'{f['severity']}' on '{q}'"),
                "snap_probability": round(p, 4),
                "snap_yes": p >= 0.5,
                "agree": (p >= 0.5) == proxy_yes,
                "confidence": round(max(p, 1 - p), 4),
                "confidence_band": conf_band(max(p, 1 - p)),
            })

    contra_items = (
        [{"site": c["site"], "topic": c["topic"],
          "genuine_conflict_probability":
              round(c["snap"]["genuine_conflict_probability"], 3),
          "band": band(c["snap"]["genuine_conflict_probability"]),
          "published": True} for c in contra["contradictions"]] +
        [{"site": r["site"], "topic": r["topic"],
          "genuine_conflict_probability":
              round(r["genuine_conflict_probability"], 3),
          "band": band(r["genuine_conflict_probability"]),
          "published": False} for r in contra.get("snap_rejected", [])])

    return {
        "is_ground_truth": False,
        "disclosure": (
            "PROXY labels, not ground truth. No human-labeled set exists. "
            "Labels below are derived mechanically from existing verified "
            "artifacts (Savant severity on quote-verified findings; "
            "verified-quote evidence for site gates), so every rate is "
            "agreement with that proxy -- cross-model agreement, not "
            "accuracy against reality. Small n: Wilson 95% intervals are "
            "wide and shown. Contradiction pairs have no independent "
            "stored label, so no contradiction accuracy is claimed."),
        "risk_vs_savant_severity": {
            "n": n,
            "label_source": ("Savant severity (high/med/low) assigned in the "
                             "same pass as the quote-verified finding; Snap "
                             "saw only quote + plain-English line, not the "
                             "severity label"),
            "band_mapping": "Snap risk_score 0-4 rounded: low <1.5, med 1.5-2.5, high >=2.5",
            "exact_agree": exact, "exact_rate": round(exact / n, 3),
            "exact_wilson95": wilson(exact, n),
            "within_one_agree": within, "within_one_rate": round(within / n, 3),
            "within_one_wilson95": wilson(within, n),
            "exact_agree_thirds_mapping": exact_thirds,
            "confusion_proxy_rows_snap_cols": confusion,
            "mean_snap_risk_by_proxy": {
                sev: round(statistics.mean(
                    i["snap_risk_score"] for i in risk_items
                    if i["proxy_label"] == sev), 2)
                for sev in ("low", "med", "high")},
            "spearman_proxy_vs_snap_risk": spearman(
                [ordinal[i["proxy_label"]] for i in risk_items],
                [i["snap_risk_score"] for i in risk_items]),
            "by_risk_confidence_band": band_rows(
                risk_items, "risk_confidence_band", "agree_exact"),
            "confidence_split": {
                "risk_confidence_gte_0.55": {
                    "n": len(hi_conf),
                    "agree": sum(i["agree_exact"] for i in hi_conf),
                    "wilson95": wilson(sum(i["agree_exact"] for i in hi_conf),
                                       len(hi_conf))},
                "risk_confidence_lt_0.55": {
                    "n": len(lo_conf),
                    "agree": sum(i["agree_exact"] for i in lo_conf),
                    "wilson95": wilson(sum(i["agree_exact"] for i in lo_conf),
                                       len(lo_conf))}},
            "items": risk_items,
        },
        "category_vs_question_topic": {
            "n": n,
            "label_source": ("question topic (data_sale / arbitration / "
                             "other); weak test -- topic is usually obvious "
                             "from the clause Snap saw and 'other' is a "
                             "catch-all, so treat as a ceiling check"),
            "agree": sum(i["category_agree"] for i in risk_items),
            "wilson95": wilson(sum(i["category_agree"] for i in risk_items), n),
            "by_category_confidence_band": band_rows(
                risk_items, "category_confidence_band", "category_agree"),
        },
        "site_gates_vs_verified_evidence": {
            "n": len(gate_items),
            "label_source": ("verified-quote findings on the data-sale and "
                             "arbitration questions: med/high severity => "
                             "practice present, low (best-behavior) => absent"),
            "agree": sum(i["agree"] for i in gate_items),
            "wilson95": wilson(sum(i["agree"] for i in gate_items),
                               len(gate_items)),
            "by_confidence_band": band_rows(
                gate_items, "confidence_band", "agree"),
            "caveat": ("selected extremes only (worst/best findings); all "
                       "12 land in the strong band, so this says nothing "
                       "about borderline gates"),
            "items": gate_items,
        },
        "contradictions": {
            "n_verified_pairs": len(contra_items),
            "accuracy": None,
            "why_no_accuracy": (
                "The only stored label for a pair is Snap's own publish/"
                "reject gate outcome; scoring Snap against it would report "
                "a tautological 11/11. Both quotes verifying proves the "
                "evidence exists, not that the conflict is genuine. Band "
                "distribution is reported instead."),
            "items": contra_items,
        },
    }


def main() -> int:
    demo, sites, contra = (load("demo_cache.json"), load("sites_cache.json"),
                           load("contradictions.json"))
    docs_dir = APP_DIR / "corpus" / "fineprint" / "docs"

    # --- preset answers: proposed -> verified -> displayed, re-verified now
    per_q, transcript = [], []
    for q, a in demo["answers"].items():
        v = a["verification"]
        shown = a.get("findings", [])
        reverified = 0
        for f in shown:
            txt = (docs_dir / f"{f['site']}-{f['doc']}.txt").read_text(
                encoding="utf-8", errors="ignore")
            reverified += bool(verify_quote(f["quote"], txt)["verified"])
        per_q.append({
            "question": q, "proposed": v["total"], "verified": v["verified"],
            "dropped_unverified": v["dropped"], "by_match_type": v["by_match_type"],
            "displayed": len(shown),
            "verified_but_withdrawn": v["verified"] - len(shown),
            "displayed_reverified_today": reverified,
        })
        transcript.append({
            "question": q,
            "mode": "recorded-precomputed",
            "mode_note": ("Produced by a live Savant pass at generation time; "
                          "replayed from demo_cache.json. Not a live run."),
            "generated": demo.get("generated"),
            "prompt_tokens": (a.get("usage") or {}).get("prompt_tokens"),
            "title": a.get("title"), "verdict": a.get("verdict"),
            "quotes_proposed": v["total"], "quotes_verified": v["verified"],
            "quotes_dropped_unverified": v["dropped"],
            "findings_displayed": len(shown),
            "cited_sites": sorted({f["site"] for f in shown}),
        })
    totals = {k: sum(r[k] for r in per_q) for k in
              ("proposed", "verified", "dropped_unverified", "displayed",
               "verified_but_withdrawn", "displayed_reverified_today")}

    # --- contradictions funnel
    contra_audit = {
        "proposed_pairs": contra["proposed"],
        "pairs_both_quotes_verified": contra["verified"],
        "dropped_unverified_pairs": contra.get("dropped_unverified", []),
        "snap_rejected_pairs": [
            {**r, "confidence_band": band(r["genuine_conflict_probability"])}
            for r in contra.get("snap_rejected", [])],
        "published_pairs": contra["published"],
        "published_bands": [
            {"site": c["site"], "topic": c["topic"],
             "genuine_conflict_probability":
                 c["snap"]["genuine_conflict_probability"],
             "confidence_band": band(c["snap"]["genuine_conflict_probability"]),
             "severity_confidence": c["snap"].get("severity_confidence")}
            for c in contra["contradictions"]],
        "snap_gate": "publish only if P(genuine conflict) >= 0.50",
    }

    # --- Snap calibration disclosure (empirical distribution, no labels)
    nouls = [p for s in sites["sites"].values()
             for p in (s.get("snap") or {}).get("nouls", {}).values()]
    confs = [(s.get("snap") or {}).get("risk_confidence")
             for s in sites["sites"].values()]
    confs = [c for c in confs if c is not None]
    calibration = {
        "calibrated": False,
        "disclosure": (
            "Snap probabilities are model judgments, NOT calibrated "
            "frequencies: there is no human-labeled ground-truth set, so "
            "P=0.90 does not mean Snap is right 90% of the time at that "
            "value. Read bands ordinally (strong > likely > leaning > "
            "borderline). Proxy-label agreement (below) is cross-model "
            "agreement, not accuracy. The verified quote is the "
            "evidence; the meter is a triage signal."),
        "proxy_calibration": proxy_calibration(demo, sites, contra),
        "bands": {"strong": ">=0.90", "likely": "0.75-0.90",
                  "leaning": "0.55-0.75", "borderline": "0.50-0.55",
                  "rejected": "<0.50 (contradiction gate)"},
        "site_gates": {
            "noul_probabilities": len(nouls),
            "polarized_below_0.05_or_above_0.95":
                sum(p < 0.05 or p > 0.95 for p in nouls),
            "mid_range_0.20_to_0.80": sum(0.20 <= p <= 0.80 for p in nouls),
        },
        "site_risk_confidence": {
            "sites": len(confs), "median": round(statistics.median(confs), 3),
            "zero_confidence_sites": sorted(
                k for k, s in sites["sites"].items()
                if (s.get("snap") or {}).get("risk_confidence") == 0),
            "scored_on_truncated_text_sites": sorted(
                k for k, s in sites["sites"].items()
                if (s.get("snap") or {}).get("state_truncated")),
        },
    }

    audit = {
        "generated_from": ["demo_cache.json", "sites_cache.json",
                           "contradictions.json", "corpus/fineprint/docs"],
        "preset_answers": {"per_question": per_q, "totals": totals,
                           "note": ("verified_but_withdrawn: a verified "
                                    "citation removed after precompute when "
                                    "its site was removed from the corpus at "
                                    "author request (unnamed). The dropped "
                                    "unverified quote's text is not stored "
                                    "anywhere and is never shown.")},
        "contradictions": contra_audit,
        "snap_calibration": calibration,
        "transcript": transcript,
        "transcript_note": ("Five prepared questions, answered by Savant "
                            f"passes on {demo.get('generated')} and saved "
                            "with their token counts."),
    }
    (APP_DIR / "audit.json").write_text(
        json.dumps(audit, indent=1, ensure_ascii=False), encoding="utf-8")

    t = totals
    md = [f"""# Dropped-quote audit appendix

Generated by `scripts/audit.py` from the committed artifacts — rerun it and
the numbers below either reproduce or the appendix is wrong.

## Preset answers (5 questions)

| Question | Proposed | Verified | Dropped unverified | Displayed | Re-verified today |
|---|---:|---:|---:|---:|---:|
"""]
    for r in per_q:
        md.append(f"| {r['question']} | {r['proposed']} | {r['verified']} | "
                  f"{r['dropped_unverified']} | {r['displayed']} | "
                  f"{r['displayed_reverified_today']} |\n")
    md.append(f"""
**Totals: {t['proposed']} proposed → {t['verified']} verified → {t['displayed']} displayed.**
{t['dropped_unverified']} quote failed substring verification (in the arbitration
answer) and was discarded before display; its text is not stored in
`demo_cache.json`, so it cannot be reproduced here — that is deliberate.
{t['verified_but_withdrawn']} verified citation was withdrawn after precompute when
its site was removed from the corpus at author request (unnamed), which is why
displayed ({t['displayed']}) is one less than verified ({t['verified']}). Every displayed
quote was re-checked against the committed corpus by this script:
{t['displayed_reverified_today']}/{t['displayed']} still verify.

## Contradiction funnel

{contra_audit['proposed_pairs']} pairs proposed by one Savant pass →
{contra_audit['pairs_both_quotes_verified']} with both quotes verified →
**{contra_audit['published_pairs']} published** after the Snap gate
(P(genuine conflict) ≥ 0.50).

Dropped unverified (never shown): """ +
        ", ".join(f"{d['site']} ({d['topic']})"
                  for d in contra_audit["dropped_unverified_pairs"]) + """
Snap-rejected as scope differences (recorded, not published): """ +
        ", ".join(f"{d['site']} ({d['topic']}, "
                  f"P={d['genuine_conflict_probability']:.2f})"
                  for d in contra_audit["snap_rejected_pairs"]) + f"""

## Snap calibration disclosure

{calibration['disclosure']}

Bands: """ + ", ".join(f"{k} {v}" for k, v in calibration["bands"].items()) + f"""
Site gates: {calibration['site_gates']['noul_probabilities']} noul probabilities,
{calibration['site_gates']['polarized_below_0.05_or_above_0.95']} polarized
(<0.05 or >0.95), only {calibration['site_gates']['mid_range_0.20_to_0.80']} in the
0.20–0.80 mid-range — Snap mostly answers in near-certainties, which is exactly
why the bands must be read ordinally. Site risk-confidence median
{calibration['site_risk_confidence']['median']}; zero-confidence sites:
{', '.join(calibration['site_risk_confidence']['zero_confidence_sites'])}
(dial indicative only, flagged in UI); scored on truncated text:
{', '.join(calibration['site_risk_confidence']['scored_on_truncated_text_sites'])}
(flagged in UI).
""")
    pc = calibration["proxy_calibration"]
    rv = pc["risk_vs_savant_severity"]
    cat = pc["category_vs_question_topic"]
    gates = pc["site_gates_vs_verified_evidence"]
    contra_pc = pc["contradictions"]

    def pct(k, n):
        return f"{k}/{n} ({100 * k / n:.0f}%)" if n else "—"

    def ci(w):
        return f"[{w[0]:.2f}, {w[1]:.2f}]" if w else "—"

    def band_table(rows):
        out = ["| Snap confidence band | n | Agree with proxy | Rate | Wilson 95% |",
               "|---|---:|---:|---:|---|"]
        for r in rows:
            rate = f"{r['rate']:.2f}" if r["rate"] is not None else "—"
            out.append(f"| {r['band']} ({r['range']}) | {r['n']} | "
                       f"{r['agree']} | {rate} | {ci(r['wilson95'])} |")
        return "\n".join(out)

    conf = rv["confusion_proxy_rows_snap_cols"]
    split = rv["confidence_split"]
    md.append(f"""
## Proxy calibration: Snap bands vs mechanically derived labels

{pc['disclosure']}

### Risk band vs Savant severity (n={rv['n']} quote-verified findings)

Label source: {rv['label_source']}. Band mapping: {rv['band_mapping']}
(a thirds mapping of the 0–4 scale gives the same exact count,
{rv['exact_agree_thirds_mapping']}/{rv['n']}, so the headline is not a
threshold artifact).

- **Exact band agreement: {pct(rv['exact_agree'], rv['n'])}, Wilson 95% {ci(rv['exact_wilson95'])}**
- Within one band: {pct(rv['within_one_agree'], rv['n'])}, Wilson 95% {ci(rv['within_one_wilson95'])}
- Spearman correlation, proxy severity vs Snap risk score: {rv['spearman_proxy_vs_snap_risk']}
- Mean Snap risk score by proxy label: low {rv['mean_snap_risk_by_proxy']['low']},
  med {rv['mean_snap_risk_by_proxy']['med']}, high {rv['mean_snap_risk_by_proxy']['high']}
  (Snap separates low from the rest, but barely separates med from high —
  it rates Savant's "high" clauses systematically lower: only
  {conf['high']['high']} of {sum(conf['high'].values())} land in Snap's high band.)

| Proxy (Savant) \\ Snap band | low | med | high |
|---|---:|---:|---:|
| low | {conf['low']['low']} | {conf['low']['med']} | {conf['low']['high']} |
| med | {conf['med']['low']} | {conf['med']['med']} | {conf['med']['high']} |
| high | {conf['high']['low']} | {conf['high']['med']} | {conf['high']['high']} |

Exact agreement by Snap risk-confidence band (confidence is Snap-reported,
not a probability of being right; bands reuse the probability thresholds
for comparability):

{band_table(rv['by_risk_confidence_band'])}

The confidence signal does sort: risk-confidence ≥0.55 agrees exactly
{pct(split['risk_confidence_gte_0.55']['agree'], split['risk_confidence_gte_0.55']['n'])}
(Wilson 95% {ci(split['risk_confidence_gte_0.55']['wilson95'])}) vs
{pct(split['risk_confidence_lt_0.55']['agree'], split['risk_confidence_lt_0.55']['n'])}
below 0.55 (Wilson 95% {ci(split['risk_confidence_lt_0.55']['wilson95'])}).
That is the honest calibration statement this data supports: **trust the
meter more when its confidence is leaning-or-better; below that, read the
quote, not the dial.** (The strong band alone is n=2 and non-monotonic
against likely — too small to read.) It does not support "P=0.90 means
90% right."

### Category vs question topic (n={cat['n']})

{pct(cat['agree'], cat['n'])} agree, Wilson 95% {ci(cat['wilson95'])}.
Label source: {cat['label_source']}.

{band_table(cat['by_category_confidence_band'])}

### Site gates vs verified-quote evidence (n={gates['n']})

{pct(gates['agree'], gates['n'])} agree, Wilson 95% {ci(gates['wilson95'])}.
Label source: {gates['label_source']}. Caveat: {gates['caveat']}.

{band_table(gates['by_confidence_band'])}

### Contradictions (n={contra_pc['n_verified_pairs']} verified pairs): no accuracy claimed

{contra_pc['why_no_accuracy']} Band distribution of the verified pairs:
""" + ", ".join(
        f"{name} {sum(1 for i in contra_pc['items'] if i['band'] == name)}"
        for name in ("strong", "likely", "leaning", "borderline", "rejected"))
        + " (rejected = below the 0.50 publish gate).\n")
    (APP_DIR / "docs" / "audit-appendix.md").write_text("".join(md), encoding="utf-8")

    tr = [f"""# Recorded answers

{audit['transcript_note']}

Each entry below was a real live Savant pass over the whole corpus when
generated; the page shows the recorded answer. Prompt tokens are the
API-reported usage stored in `demo_cache.json`.
"""]
    for i, e in enumerate(transcript, 1):
        tr.append(f"""
## {i}. {e['question']}

- Mode: **{e['mode']}** — {e['mode_note']}
- Generated: {e['generated']} · prompt tokens (one request): {e['prompt_tokens']:,}
- Quotes: {e['quotes_verified']}/{e['quotes_proposed']} verified, {e['quotes_dropped_unverified']} dropped unverified, {e['findings_displayed']} findings displayed
- Cited sites: {', '.join(e['cited_sites'])}

**{e['title']}**

{e['verdict']}
""")
    (APP_DIR / "docs" / "demo-transcript.md").write_text("".join(tr), encoding="utf-8")
    print(f"audit.json + docs written: totals={totals}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
