# How The Fine Print fits together

One page, one set of data, and two ways to serve it.

- `source/template.html` is the page: the 95-row census, rankings and
  comparison, contradiction pairs, recorded questions, the proof section,
  and the policy builder. `scripts/build_site.py` fills in the JSON data,
  adds the page metadata and the Ask panel, and writes `site/index.html`.
  See `REPRODUCIBILITY.md` for the build and its count checks.
- The Cloudflare Worker (`worker/worker.js`, `worker/policy.js`) serves the
  site and the access-code routes: a new whole-corpus question, and policy
  drafting and scoring. Quotes are checked word for word before they are
  shown or counted; quotes that fail are dropped.
- `app.py` serves the same `site/` tree locally with FastAPI. The Worker
  routes are not part of a local static run; the census, rankings, recorded
  answers and standard-clause draft all work without them.
- `site/sw.js` caches the page and its art and always bypasses `/api/`.
- Screenshots in `docs/images/` are retaken from the built page with
  `source/shots.sh`.

## The numbers the build checks

95 companies and 174 documents, snapshot Dec 12, 2026. Census: 8 pledges,
76 with no such pledge, 11 silent, from one 2,200,526-token
[SubQ Savant](https://subq.ai) context, with 2 rows corrected by a follow-up
check and 5 quotes dropped. Comparison: 473 scored metrics, 93 unknown,
4 not applicable, 479 quotes verified, 3 dropped, 94 companies scored.
Contradictions: 13 proposed, 11 with both quotes exact, 7 published.
Prepared questions: 36 of 37 quotes verified, 35 displayed.

A new question asked on the site on Dec 16, 2026 read all 174 documents in
one 2,053,520-token context and returned 8 exact-checked quotes, 0 dropped.
The builder drafts from your choices and your own words, shows the full
draft for review and editing, and scores only the version you approve.

## Tests

```bash
python3 scripts/build_site.py
python3 -m pytest -q tests/
node --test worker/worker.test.mjs worker/policy.test.mjs
```

The build fails if any printed count disagrees with the data. Worker tests
use mocked model responses and make no network calls.
