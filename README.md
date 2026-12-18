<p align="center"><img src="docs/images/logo.svg" width="110" alt="The Fine Print — a coral asterisk peeking over highlighted tiny print"></p>

# You agreed to WHAT?

**One company's privacy policy, in its own words:**

> "We will not share the content of User messages or information we derive from them with any third party."

**Elsewhere in the same policy:**

> "Cinder is a content moderation and community management platform… It processes user-generated data, such as reports, messages, and media."

Both quotes are exact, checked character-for-character against the policy snapshot. A third party processes the messages the policy says it will not share with any third party. Keyword search finds each sentence on its own. It takes reading the whole policy to put them side by side.

👉 **[thefineprint.app](https://thefineprint.app)** · **174 Terms & Privacy documents · 95 companies · snapshot Dec 12, 2026** · Built with [Subquadratic](https://subq.ai) Savant + Snap

## The problem

Every service you use has a Terms page and a Privacy Policy, and almost nobody reads them — including, usually, the people who would be harmed by what's inside. The risks are rarely in one bad sentence. They are in:

- **Contradictions** — a promise in one section, quietly undone in another.
- **Exceptions** — the one company out of 95 whose wording differs from everyone else's.
- **Absences** — what a policy never says at all: no deletion promise, no no-sale pledge.

All three are whole-corpus questions. You cannot answer "who is the exception?" or "who never pledges this?" by reading the top few search results — the answer depends on every document you did *not* fetch, too.

## Why one huge context

[SubQ Savant](https://subq.ai) reads **all 174 documents, section-labelled, in a single context of roughly 2.2 million tokens** (2,199,211–2,200,526 prompt tokens on the census, exceptions and contradiction passes, inside Savant's 4M-token context). No chunking, no embedding index, no top-k retrieval deciding in advance which companies the answer is allowed to mention.

That is what makes the three question types above askable at all:

- A **contradiction** needs both passages in view at the same time.
- An **exception** is only an exception against the other 94 companies.
- A **census** row for a company is only meaningful if that company's documents were in the same pass as everyone else's.

One limit, stated plainly: holding everything in one context lets the model *consider* every document. It does not prove an absence, and it does not guarantee the model noticed everything. That is why every claim below is tied to an exact quote that deterministic code re-checked against the snapshot — and why findings are published as "the wording says this," never as proof of what a company does.

## What you can do with it

![The Fine Print home](docs/images/home-desktop.png)

- **The census** — one question asked of all 174 documents at once: *who pledges, in forward-looking words, never to sell your personal data?* **8 pledge · 76 no pledge · 11 silent**, all 95 rows published with their quotes.
- **Contradictions** — **7 published pairs**, each inside one company, each shown as the two exact passages side by side.
- **Rankings** — score and compare the companies across six metrics, with the quote behind every score one tap away.
- **Ask** — put a new question to the whole corpus and get an answer whose quotes are exact-checked before you see them.
- **Build yours** — draft your own policy, review and edit it, then have it scored by the same rubric — every point backed by an exact quote from your draft.

![Rankings across the 95-company corpus, with tap-a-row receipts](docs/images/see-95.png)

![The policy builder — pick a stance and add your own words](docs/images/builder-step.png)

## The headline results

| Result | Number | What backs it |
|---|---:|---|
| Documents / companies | **174 / 95** | Committed snapshot, Dec 12, 2026 |
| Prepared-question quotes | **36/37 verified, 35 displayed** | Exact check against the snapshot; the unverified one was dropped, not displayed |
| Contradiction pairs published | **7** | 13 proposed → 11 with both quotes exact → 7 after review |
| Census | **8 / 76 / 11** | One 2,200,526-token context; deterministic audit of all sell/sale occurrences |
| Live Ask receipt | **2,053,520 tokens, 8 quotes verified, 0 dropped** | One question, all 174 documents, one context |
| Builder worked example | **69/100** | A reviewed Savant draft, scored only on the text its author approved |

### The census, briefly

- **The 8 pledges:** BBC, Facebook, Fitbit, Instagram, Nintendo, PlayStation, Signal, Wikipedia. Facebook and Instagram share identical wording — two sites, not independent corroboration.
- A deterministic audit of every sell/sale occurrence corrected 2 rows (Wikipedia, Bank of America); 5 no-pledge quotes failed verification and were dropped.
- A pledge phrased without the words sell/sale could be missed by that audit, and the follow-up check was not a human audit. These are Dec 12 snapshot words — not behaviour, not legal effect. Full 95-row table: [thefineprint.app](https://thefineprint.app); data and corrections: `data/census.json`.

### They seem to contradict themselves

**13 proposed → 11 with both quotes exact → 7 published.** The Bumble pair at the top is the strongest. Two pairs were dropped because a quote failed verification; four more were rejected at review despite exact quotes — because *whether two passages genuinely conflict is a judgment, not a string match* (see Verification, below). One published pair is labelled borderline — judge it yourself from the quotes. Full accounting: `docs/audit-appendix.md`.

### Ask a new question

Prepared answers come from real Savant passes — no account, no code. A new question of your own needs an access code: Savant reads all 174 documents in one context, and you get the answer with its receipt (quotes verified / dropped). The Live Ask receipt in the table above is one such answer.

### Build yours

With an access code, Savant drafts a policy from your choices and your own words, flagging assumptions, conflicts and missing facts instead of inventing practices. Nothing is scored until you review, edit, and press **"Score my draft"** — and then only the text you approved is scored, every point backed by an exact quote from your draft. The builder scores your draft itself; it does not check it against all 174 documents. Not legal advice.

## How it works

```mermaid
flowchart LR
    A["174 documents<br/>95 companies"] --> B["Whole-context classification<br/>SubQ Savant, one context<br/>~2.2M tokens each"]
    A --> H["Comparison extraction<br/>eight serialized Savant batches"]
    B --> C{"Deterministic verification<br/>exact-substring quote check"}
    H --> C
    C -- "verified" --> D["Critic pass — SubQ Snap<br/>risk scoring + conflict triage"]
    C -- "failed" --> E["Dropped.<br/>Counted, never evidence."]
    D --> F["Rankings · Contradiction pairs<br/>Exceptions · Ask receipts"]
    G["Policy builder<br/>human-in-the-loop gate:<br/>draft → review/edit → score on request"] --> C
```

- **Whole-context classification — [Savant](https://subq.ai) proposes.** Corpus-wide questions — census, exceptions, contradiction pairs, preset and novel questions — are classified in one context per question, every document in view at once. The 95-company comparison is per-company extraction: eight serialized batches, not one pass.
- **Critic pass — [Snap](https://subq.ai) triages.** Structured risk scores on answers, and genuine-conflict vs scope-difference triage for contradiction pairs: the proposer/critic split keeps the finding and the judgment about it in separate passes.
- **Deterministic verification — code, not a model.** Every quote behind a finding must exact-substring verify against the snapshot (see Verification, below); failures are dropped and counted.
- **Human-in-the-loop gate — the builder.** Savant proposes a draft; you review and edit it; scoring runs only when you press "Score my draft," and only on the text you approved. Any later edit marks the score stale.

## Verification: two different kinds of claim

This project makes two kinds of claim, and they are checked two different ways:

1. **"These are the exact words."** — checked by code, not by a model. Every quote used as evidence must substring-verify against the cited source document (`quote_verification.py`; the exceptions pass required raw character-for-character matches). A quote that fails is dropped and counted, never displayed as evidence. This part is literal and provable.
2. **"These two passages conflict" / "this company scores 69."** — a semantic judgment by a model. [Snap](https://subq.ai) probabilities are model judgments, not calibrated frequencies, and classifications were reviewed for rubric mismatches, not human-adjudicated. The verified quote is the evidence; the score or conflict label is triage to help you read it.

Holding the whole corpus in one context does not change this split: it widens what the model can consider, it does not certify completeness, and it never turns a judgment into a fact.

![The proof panel — exceptions, the retrieval test both ways, and the recorded novel question](docs/images/proof-panel.png)

### The retrieval comparison, with its caveat

Same six exception questions, same model, same exact-quote check — only the context changed: whole corpus vs TF-IDF top-40 chunks. Against the whole-corpus run's 60 cited-and-verified findings (a capped cited set, not the census), retrieval scored **25/60 on service recall and 18/60 on quote recall**; for the census, the same top-40 chunks contained **0 of the 8** pledge companies.

Read that fairly: TF-IDF is a simple keyword retriever, **not a tuned embedding + reranker stack**, and a better retriever would likely find more. Retrieval also produced verified findings of its own outside the reference set. The narrower claim the numbers support is this: a search that returns only a few chunks cannot show what the documents outside those chunks say — or never say. Full method, both directions: `rag_ablation.json`, `exceptions.json`, and the proof panel on the site.

## Technical detail

The README keeps the story; the accounting lives in the repo:

- **Every count, including what was dropped and why:** [`docs/audit-appendix.md`](docs/audit-appendix.md)
- **The recorded novel question, with its evidence:** [`docs/judge-query-evidence.md`](docs/judge-query-evidence.md)
- **Build record for the verification code:** [`docs/savant-build-log.md`](docs/savant-build-log.md)
- **Census rules, pre-registered and hashed before the pass:** [`data/census-preregistration.md`](data/census-preregistration.md)
- **Rebuilding the site from this tree:** [`REPRODUCIBILITY.md`](REPRODUCIBILITY.md)
- **Per-pass token counts** for every recorded run are in the audit appendix and the data files above. (List-price cost per whole-corpus question is on the order of a few dimes at SubQ's published rates.)

## Run it

```bash
python3 scripts/build_site.py # rebuild from this tree alone; see REPRODUCIBILITY.md
./run.sh                      # site + FastAPI API, recorded verified answers, no key — http://127.0.0.1:8000
python3 -m http.server 8000 -d site   # static site only, no backend
SUBQ_API_KEY=... ./run.sh     # your own key from https://subq.ai — ask new questions locally
python scripts/precompute.py  # regenerate preset caches (needs key)
```

- One site source: FastAPI and the Cloudflare Worker both serve `site/`.
- The access-code `/api/live-ask`, `/api/policy-draft` and `/api/policy-score` routes are Worker-only; in a local static run the prepared results and the standard-clause draft still work.
- Corpus snapshot is committed at `corpus/fineprint/` (174 documents, `index.json` provenance + logged gaps); override with `FINEPRINT_CORPUS=/path`.
- Tests: `pip install -r requirements-dev.txt && pytest`.

## Scope and coverage

- **Policy language, not behavior.** A beautiful promise can still be broken in practice. We rate what they wrote.
- **Dated snapshots (Dec 12, 2026).** Sites change terms without telling anyone — one of the findings here. Citations link to the live source.
- **Some sites block automated access.** 16 companies have a single document; 93 of the 570 metric cells are unknown and stay unknown.
- **Classifications are model-proposed**, quote-auditable and reviewed for rubric mismatches, not human-adjudicated. One quote per metric. Unknowns excluded from averages can flatter thin coverage — hence the rankings' default filter (at least 4 of 6 metrics evidenced).
- Scores are model judgments, **not legal advice**. Quotes are short excerpts for commentary, each linked to its source. **Corrections:** open a repository issue, citing the company, clause and snapshot date.

---

<p align="center"><b>The asterisk is the product.</b><br>
Built on <a href="https://subq.ai">Subquadratic</a> Savant + Snap · <a href="https://thefineprint.app">thefineprint.app</a></p>

<p align="center">MIT (<a href="LICENSE">LICENSE</a>) · <a href="SUPPORT.md">SUPPORT</a> · Questions and bugs: <a href="https://github.com/nkaravadi/the-fine-print/issues">GitHub issues</a></p>
