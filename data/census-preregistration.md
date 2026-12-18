# Fine Print no-sale census — preregistration

Frozen: 2026-12-16T14:16:51Z, before any model or API call in this lane.
Local only; nothing public. The result is reported locally either way,
including informative failure. No surface, push, deploy, post, visibility or
Cloudflare change is authorized by this file.

Frozen inputs (SHA-256):
- `edges.txt` 732710b3a7714f6b1c7fa9e8290c5c61c9929a9094370bb9a3440f91aafabcf9
- `prompt_template.txt` 93a0b89da9441f028115a177a94a8937aa11c36e1f62ec7940453db71a5ce184
- This file's own hash is in `preregistration.md.sha256` (a file cannot
  contain its own hash).

## Question and why

Exhaustive, uncapped 95-row census of the no-sale pledge question from the
prior whole-corpus exceptions pass: which services make a forward-looking
pledge that they will not / never / shall not sell your personal data or
information? The prior pass published a capped cited set (limit 12, 5 cited
and raw-verified) with no absence claim, and the prior TF-IDF top-40 arm
scored 0/5 against that capped reference. This census asks the same sharp
question with a disposition for every company, so any absence wording rests
on a published 95-row table plus an audit, not on a shortlist.

Prior knowledge, disclosed: the edges were written knowing the prior
question wording, that 5 companies were cited, and that a prior pattern
search found 16 candidate sites. The candidate contexts and the cited
quotes were not inspected in this lane before freezing the edges. This is
therefore not a blind question; it is a pre-registered re-ask of a known
question with sharper, frozen edges. The model is not told the prior counts,
sites, or candidates.

## Labels and edges

Exactly three labels, defined in `edges.txt` (embedded verbatim in the
prompt): `pledges_not_to_sell` (forward-looking, broad, unqualified in its
own clause, general scope), `no_such_pledge_found` (data sale discussed, no
qualifying clause; reason codes distinguish qualified-forward,
narrow/statutory, present-tense, admits/reserves, opt-out, past-tense,
business-transfer-only, other), and `silent_on_data_sale` (no data-sale
statement at all; product/service sales and share/disclose language without
sale wording do not count). Key calls frozen in advance: "we never sell"
counts as forward-looking; plain present tense does not; consent/except/
as-described carve-outs in the pledge clause disqualify; statutory-definition,
jurisdiction, resident-class, single-data-type, single-product and
subsidiary-only pledges are narrow; CCPA-style opt-out and 12-month look-back
language is not a pledge; a qualifying pledge wins over contradictory
clauses elsewhere (consistency is not adjudicated here); personal data in a
merger/asset-sale clause is `no_such_pledge_found`, not silent.

## Method

- Corpus: the integrated snapshot, 95 sites / 174 documents / 10,372,522
  characters, assembled with the same `Corpus.assemble()` used by the prior
  ~2.2M-token whole-corpus passes. One SubQ Savant (`subq-savant-1.4`)
  request, whole corpus in one context, streamed, long timeout, via the
  registered connector (no key handled in this lane). Excluded-company
  absence is checked programmatically before the call without printing the
  names; no secrets or personal data are in the prompt.
- The prompt contains the question, the frozen edges, the 95 site slugs
  (so no company can be silently omitted), the output schema, and the whole
  corpus. Deterministic pattern candidates are NOT in the prompt. That is
  the cleaner proof: the model must find the clauses in the whole corpus,
  and candidates generated independently are used afterwards to audit it.
  The claim is therefore whole-corpus model recall plus a deterministic
  audit, not ledger adjudication.
- Candidates: every `sell|sells|selling|sold|sale|sales` word occurrence in
  all 174 documents, with company, document, character offset, line number
  and surrounding context, tagged for data-nearby and forward-negation
  patterns, saved to `candidates.json` independently of the model output.
- Savant slot: re-check the lane ledger and running processes immediately
  before the call; serialize behind any million-token pass; record slot
  start/end as appended ledger lines only. On failure/timeout: record the
  exact error, note that the connector has no state/balance endpoint to
  check whether the request completed, and retry at most twice, only if the
  failure looks transient. Never fabricate a result; a parseable answer is
  never re-run for a prettier one.

## Verification and audit (deterministic, after the pass)

- Rows: exactly 95, unique, matching the corpus site index.
- Quotes: every non-null quote checked as a raw character-for-character
  substring of the cited document (the prior passes' gate). Verified,
  dropped/unverified and missing counts reported by label. An unverified
  quote does not get quietly repaired; the row is flagged.
- Candidate audit: every apparent contradiction between a model row and the
  deterministic candidates is listed and adjudicated transparently under
  the frozen edges — forward-negation data-sale candidates in companies not
  labelled `pledges_not_to_sell`, data-sale candidates in companies labelled
  silent, and the qualifying quotes of pledge rows re-read against the
  edges. Model rows are never silently fixed: `census.json` keeps the model
  label and, where the audit disagrees, a separately labelled audit
  correction with its clause. Counts are reported both ways if they differ.
- The audit is agent adjudication of pattern candidates, not human
  adjudication and not proof that no clause phrased without sell/sale words
  exists. That limit is stated in any claim.

## Retrieval comparison

The prior 0/5 was a TF-IDF top-40 model arm scored against a capped
5-company reference. Here the same TF-IDF code, query, chunking and k=40 are
re-run deterministically (retrieval ceiling only, no second model call) and
scored against the census pledge rows: how many pledge companies and how
many pledge quotes were even in the retrieved chunks. The prior model arm is
not re-run, and the report says so. No "survives tuning" claim; only the
structural statement that a top-k retriever cannot certify what is absent
from its chunks, plus the measured ceiling for this one retriever.

## What counts as failure

Informative failure, reported as such, includes any of: the call fails after
bounded retries; the answer is unparseable; rows are not 95 unique corpus
sites; any pledge row's quote fails the raw-substring gate; the candidate
audit finds a qualifying pledge the model missed, a pledge row whose clause
does not meet the frozen edges, or a silent row contradicted by data-sale
language. If the audit corrects rows, the honest product is "model census
plus deterministic audit, N corrections", never "the model got all 95".
There is no pre-set pass threshold and no target count of pledges; a small
or large pledge count is a result, not a failure.

## Cost

Prompt/completion tokens and wall clock from the API usage, with a
list-price estimate at $0.10/1M input and $0.50/1M output (connector doc,
read 2026-12-11); a free window may make the actual charge differ.
