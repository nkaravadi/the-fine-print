# Rebuilding The Fine Print from a fresh clone

This tree holds everything the page build needs. Nothing in the build reads
outside it, calls a model, or touches the network.

## One build command

```bash
python3 scripts/build_site.py
```

That regenerates the SVG art (`source/make_art.py` → `site/assets/*.svg`),
embeds the JSON artifacts into `source/template.html`, adds the site chrome
(manifest/OG meta, the access-code Ask panel and its client script,
service-worker registration — the former `scripts/sync_site.py` step, which
is now a thin wrapper around this build), and writes `site/index.html`.

It fails loud (assertion, nothing written) unless every printed count
matches the artifacts. A clean run prints:

```
assertions OK: companies=95 documents=174 scored_metrics=473 unknown=93 not_applicable=4 companies_scored=94 quotes_verified=479 quotes_dropped=3 contradictions=7 ask_cards=6 missing_source_urls=0 census_rows=95 census_pledges=8 census_no_pledge=76 census_silent=11
```

It also re-checks the provenance behind the copy: eight comparison batches
(2,059,546 prompt tokens, 464 verified / 18 dropped quotes) plus the repair
pass, contradictions 13 → 11 → 7 at 2,199,211 prompt tokens, preset answers
2,284,942–2,284,948, the recorded novel question 2,199,057 with 8/8 exact,
exceptions 2,199,506 (61 proposed / 60 displayed / 1 dropped), and the
retrieval ablation totals (25/60, 18/60, 27/60, 50 verified, 25 extra,
top-40 of 8,042 chunks), and the census (2,200,526 tokens, model 7/76/12, audit-corrected 8/76/11, 5 dropped quotes, TF-IDF 0/8, 13-pair funnel 2 unverified + 4 Snap-rejected). If a future change intentionally moves a number,
update the artifact, the copy, and the assertion together.

Options: `--output PATH` writes the page elsewhere; `--no-corpus` skips the
one corpus check described next.

## Dependencies

- Build: Python 3.10+ standard library only (tested on 3.12.3). No packages.
- Python tests: `pytest` (`requirements-dev.txt`), or run the test functions
  directly — they take no fixtures.
- Worker mocked tests: Node with the built-in test runner (tested on
  v24.22.1). No packages, no network, mocked model.
- Serving locally (optional, not the build): `requirements.txt`
  (FastAPI + uvicorn) for `app.py`.
- Screenshots (optional, see below): headless Chrome/Chromium + Pillow.

## Tests

```bash
python3 -m pytest -q tests/          # 13 test functions
node --test worker/worker.test.mjs worker/policy.test.mjs   # 8 mocked tests
sha256sum -c MANIFEST.sha256         # build inputs + current output
```

Checked on 2026-12-16 in a fresh copy after deleting the built page and
SVGs: the count checks pass, and the Python and Worker tests pass.

## Full corpus texts: not needed to build

The build never reads full document texts. It needs only the corpus *index*
(`data/corpus-index.json`: slugs, source URLs, status) plus the precomputed
JSON artifacts, whose displayed quotes are short and source-linked. So the
build works in both modes, and this was tested: with `corpus/` and
`site/corpus.txt.gz` removed, `python3 scripts/build_site.py --no-corpus`
produces the same page, Python tests still pass, and
the Worker tests pass with the one real-corpus gunzip test skipping itself
("corpus asset not present"). If `corpus/fineprint/index.json` is present,
the default build asserts it matches `data/corpus-index.json` byte for byte.

The build inputs are the scripts, `source/`, the JSON data and evidence
files, the app, Worker and tests, `site/`, and `MANIFEST.sha256`. The full
third-party texts are `corpus/fineprint/docs/*.txt` (174 documents) and
`site/corpus.txt.gz` (the same texts packed for the Worker). Asking a new
question needs the corpus asset; without the texts you can still rebuild
the page and inspect every data file, but you cannot re-run quote checking
against the sources or re-run the model passes. Census raw model output and
the 1,751 candidate contexts are not included: `data/census.json` carries
every row, attempt, correction and dropped quote as short excerpts.

## Provenance of each build input

| Input | Where it came from | Generated / recorded |
|---|---|---|
| `source/template.html` | The page source in this tree | Page source, 2026-12-16 |
| `source/builder-categories.js` | The `const CATS=[...];` block (10 categories: monetization, tracking, ai_training, retention, controls, content_license, processors, children, security, changes). The Worker's own categories/rubric live in `worker/policy.js`, already in this tree. | 2026-12-16 |
| `source/make_art.py` | Writes `site/assets/` directly. Seeded, deterministic. | 2026-12-16 |
| `source/shots.sh` | Screenshot script: `CHROME` env var instead of a machine path, shoots `site/index.html`, output dir argument. | 2026-12-16 |
| `data/data_all.json` | Comparison data: 95 companies, sites/names/docs/categories, 9 batch records, rubric review. Eight serialized SubQ Savant batches, 2,059,546 prompt tokens, 464 quotes verified / 18 dropped; rubric review 33,851 prompt tokens, 6 demotions applied; one repair pass 142,273 prompt tokens, 15 of 18 exact-verified, 3 still dropped. Total 2,201,819 prompt tokens; 473 scored / 93 unknown / 4 not-applicable of 570. | Batches + review 2026-12-16; repair 2026-12-16 |
| `data/corpus-index.json` | Byte-identical copy of `corpus/fineprint/index.json` (220 index rows: 174 ok, 31 fetch_failed, 11 bot_walled_or_thin, 4 no_url_found), kept under `data/` so the build survives removing the full texts. | Index generated 2026-12-12 |
| `contradictions.json` | One whole-corpus Savant pass, 2,199,211 prompt tokens; 13 proposed → 11 both quotes verified → 7 published (4 Snap-rejected pairs are in the file). Script: `scripts/contradictions.py`. | 2026-12-13 |
| `demo_cache.json` | Five preset whole-corpus answers, 2,284,942–2,284,948 prompt tokens each. Script: `scripts/precompute.py`. | 2026-12-13 |
| `docs/judge-query-evidence.json` | Recorded novel question, one Savant pass 2,199,057 prompt tokens, 8/8 exact. Script: `scripts/judge_query.py`. | 2026-12-13 |
| `exceptions.json` | One whole-corpus Savant pass, 2,199,506 prompt tokens, 61 proposed / 60 displayed / 1 dropped. Copy on the page is checked against it; the JSON is not embedded. Script: `scripts/exceptions.py`. | 2026-12-13 |
| `data/census.json` + preregistration/edges | Exhaustive census: 95 rows, 2,200,526 prompt tokens, attempts, 2 audit corrections, 5 dropped quotes, TF-IDF chunks 0/8. Rules frozen/hashed before the call. Raw output and candidate contexts are not included, see above. | 2026-12-16 |
| `rag_ablation.json` | TF-IDF top-40 of 8,042 chunks, 75,571 prompt tokens total. Checked, not embedded. Script: `scripts/rag_ablation.py`. | 2026-12-13 |

`MANIFEST.sha256` hashes the build inputs above plus the current
`site/index.html` and SVGs. Regenerate it after any intentional input or
surface change:

```bash
sha256sum scripts/build_site.py scripts/sync_site.py source/template.html \
  source/builder-categories.js source/make_art.py source/shots.sh \
  data/data_all.json data/corpus-index.json data/census.json \
  data/census-preregistration.md data/census-preregistration.md.sha256 \
  data/census-edges.txt contradictions.json \
  demo_cache.json exceptions.json rag_ablation.json \
  docs/judge-query-evidence.json site/index.html site/assets/*.svg \
  > MANIFEST.sha256
```

## What is NOT reproducible from this tree

- **The model passes themselves.** The JSON artifacts are precomputed
  receipts. The pass scripts for contradictions, presets, exceptions,
  keyword-search comparison and the novel question are in `scripts/`, but re-running them
  needs the full corpus texts, a SubQ API key, real spend/time, and would
  not return identical model output. The comparison extraction/repair
  scripts and raw batch transcripts are not in this tree; `data/data_all.json` carries the batch
  usage/verification records, the rubric review, and every scored row.
- **The video.** The rendered story video, script and report live outside
  this tree; its build additionally needs a narration intermediate and an
  outside music-synthesis module, and screenshot crops must be rechecked if
  re-rendered.
- **Screenshots, byte for byte.** `source/shots.sh` retakes them from the
  built page, but browser build, fonts and rendering differ by machine.
  `site/og.png` and `docs/images/` are the frozen captures; `site/icon-*.png`,
  `manifest.webmanifest`, `_headers` and `sw.js` are checked-in static
  files, not build outputs.
- **Ask and the builder.** Access-code Worker routes; they need a
  deployment, private configuration (never in this repo), and the corpus
  asset. The tests use mocked model responses.
- **`scripts/policy_real_test.py` / `policy_real_test2.py`** record
  the worked builder example, not build inputs: they would need path edits plus a
  real model connection to re-run; the shipped builder code they drove is `worker/policy.js` via
  `scripts/policy_bridge.mjs`.
- **Corpus collection.** The fetch/crawl step that produced the 2026-12-12
  snapshot is not re-run here; `data/corpus-index.json` records source URLs,
  fetch dates and the gaps (bot-walled, failed, no URL).

## Editing the page from now on

Edit this tree:

- Page copy, design, client logic: `source/template.html`
  (placeholders `__DATA__`, `__CONTRA__`, `__ASKS__`, `__CATS__`,
  `__CENSUS__`, `__FUNNEL__`, `__CMP_*__` are filled by the build; keep them).
- Builder categories shown in the wizard: `source/builder-categories.js`.
  Worker-side categories/rubric/prompts: `worker/policy.js` — keep the two
  in agreement.
- Art: `source/make_art.py`. Site chrome (meta, Ask panel and script):
  the `META`/`PANEL`/`TAIL`/`ANCHOR` constants in `scripts/build_site.py`.
- Data: the JSON artifacts above; never hand-edit `site/index.html`.
- Then `python3 scripts/build_site.py`, run the tests, refresh
  `MANIFEST.sha256`, and retake screenshots only if the surface changed.

