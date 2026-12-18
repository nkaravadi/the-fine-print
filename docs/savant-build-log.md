# Savant build log — The Fine Print

How SubQ Savant was used to build this app, recorded.

## Pass 1 — quote-verification module (2026-12-12)

**Prompt:** a written spec (~800 tokens) describing the app context and the
exact public API required: `normalize`, `verify_quote` (exact / normalized /
ellipsis match types, 20-char floor, outer-quote stripping),
`verify_findings`, `verification_summary`, stdlib only, plus a `__main__`
self-test covering eight named cases. No existing code was pasted; the
module was greenfield.

**Model:** `subq-savant-1.4` via `POST /v1/chat/completions`.
Usage reported by the API: 808 prompt tokens, 28,169 completion tokens
(25,417 of them reasoning). The page keeps prepared answers ready.

**What came back:** an 11.1 KB module implementing the full spec, including
two things beyond the spec that were genuinely good:
- a normalized→original index mapping, so a normalized match returns the
  *original* source slice (smart quotes and all) as `matched_text`;
- a broad character-translation table (prime marks, guillemets, minus sign)
  and outer-quote handling for several quote styles.

**Review:** read line by line. Logic matched the spec, including the
ellipsis in-order check and the too-short rejection. No correctness bugs
found. Performance: `_normalize_with_mapping` is a per-character pass over
the source document, fine for per-finding verification.

**Kept / changed:** kept essentially verbatim. Changes were only a
provenance comment header. The module's own self-test passes, and a
separate pytest suite (`tests/test_quote_verification.py`, 10 tests,
written by the author) covers it against realistic cases, including a
fabricated quote that must fail and a real quote with mangled
case/whitespace that must pass with the original text recovered.

## Everything else

The rest of the app — corpus loading/section labeling (`corpus.py`), the
SubQ client (`subq_client.py`), the answering engine (`engine.py`), the
FastAPI backend (`app.py`), the frontend , and the precompute script — was written by the author (with an AI
coding assistant), not by Savant. Savant's build contribution is the
quote-verification module above; Savant's runtime contribution is reading
the whole corpus in one pass per question.

## Precompute regen vs full corpus (2026-12-12 evening ET)

Prepared answers + Snap site scores regenerated during Savant's free window,
via `scripts/precompute.py` (streaming, serialized passes). Counts below
are the canonical current counts after the site removal noted at the end
of this section (174 documents / 95 sites). Per-question API-reported usage:

| Question | Prompt tokens | Completion | Quotes verified |
|---|---:|---:|---:|
| Who can sell my location data? | 2,284,945 | 31,195 | 8/8 |
| Who can change the rules without telling me? | 2,284,947 | 7,631 | 7/7 |
| Who forces arbitration? | 2,284,942 | 10,831 | 5/6 (1 dropped) |
| Weirdest clause you found | 2,284,945 | 9,690 | 8/8 |
| Who keeps my data after I delete my account? | 2,284,948 | 5,921 | 8/8 |

Total **36/37 quotes verified**, all exact-substring matches; the one
unverified quote was dropped, not shown, and one verified citation was
later withdrawn with a removed site, leaving **35 displayed** (all 35
re-verify against the committed corpus). All 95 current sites are
Snap-scored (95/95; newly captured sites — Facebook, Instagram, WhatsApp,
PayPal, Coinbase, Best Buy, CVS, etc. — no longer show "Snap scoring
pending"). Worst scores: Bumble 86, Target/Tinder/Coinbase 84; best:
Signal 13. Eight sites' Snap state was truncated at the 240K-char cap
(airbnb, atandt, booking-com, coinbase, ebay, microsoft, paypal, venmo)
— flagged per-site in `sites_cache.json` as `state_truncated`.

Changes made for this run (author, not Savant): `max_tokens` raised to
65,536 after the first pass used 31,195 completion tokens (30,135 of
them reasoning — a 32K cap would have truncated later passes);
precompute now merges with existing caches, checkpoints after each
site/question, retries transient failures with backoff, and skips
questions already regenerated against the current corpus. One pass
("change the rules") was restarted mid-flight to apply the higher cap;
the completed first answer was kept via checkpoint, not re-asked.
Cache `generated` stamps read 2026-12-13 (UTC date on the build host;
evening of Dec 12 ET).

## 2026-12-12 evening — site removal
Two sites removed from the corpus, site grid and citations at author request. Canonical corpus now **174 documents / 95 scored sites / 10,372,522 chars**; prepared-answer counts **37 proposed → 36 verified → 35 displayed**; Snap **95/95**. Affected citations dropped/withdrawn; no replacement quotes fabricated.
