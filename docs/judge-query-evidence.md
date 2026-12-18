# One new free-text question, recorded

A fair question is: *show me a question I type, not a preset.* This file records one such answer: on 2026-12-13 we wrote one new free-text question that had never been a preset, ran it **once** through the identical live pipeline (`engine.build_prompt` -> one streamed Savant pass over the whole corpus -> `parse_answer` -> quote verification -> Snap per kept finding, via `scripts/judge_query.py`), and saved whatever came back. No re-runs to get a better answer, no edited quotes. The machine-readable transcript, including the raw model output, is `docs/judge-query-evidence.json`.

## The question

> I upload original photos, writing, and voice recordings. Across all these services, who can use what I upload to train AI models, who explicitly promises not to, and where can I opt out?

**Why it is novel and hard.** The five presets at run time were: "Who can sell my location data?"; "Who can change the rules without telling me?"; "Who forces arbitration?"; "Weirdest clause you found"; "Who keeps my data after I delete my account?". None touches AI training. The new question is compound and corpus-wide: it asks for three different things at once (who reserves training rights over uploads, who *explicitly* promises not to, and where an opt-out exists), across photos, writing and voice, where the relevant clause may sit in a Terms content license for one site and a Privacy Policy AI section for another. The middle part is the hard one for retrieval: distinguishing an explicit no-training promise from mere silence requires having seen the documents that say nothing, not just the chunks that match "train".

## Run record

- Run at (UTC): `2026-12-13T06:12:17.639450+00:00`; passes: **1** (serialized)
- Corpus: **174 documents / 95 sites**, 10,372,522 characters; prompt 10,801,932 characters
- Models: `subq-savant-1.4` (one pass), `subq-snap-1.3` (per kept finding)
- API-reported usage: **2,199,057 prompt tokens**, 13,221 completion tokens (12,434 reasoning), 0 cached
- Verification: **8/8 verified, 0 dropped**; match types {'exact': 8}; independent strict check: **8/8 proposed quotes are raw character-for-character substrings** of their cited source document

Note on token count: the preset passes reported ~2.28M prompt tokens against the corpus as it stood when they were generated; this pass reports 2,199,057 against the current 174-document corpus. Both numbers are API-reported for their own run; neither is estimated.

## Answer as returned

**Most services reserve broad AI-training rights over uploads, a few offer account-setting opt-outs, and Apple and iRobot explicitly say they do not train on your data.**

The corpus is dominated by broad content licenses that expressly include AI or machine-learning training, often with no user-facing opt-out in the quoted clause. Where opt-outs exist, they are typically buried in account settings or data controls, as with Anthropic and Grammarly. The clearest counterexamples are Apple and iRobot, which state that private personal data is not used to train their AI models.

## Verification table

| # | Source | Severity (Savant) | Quote check | Raw exact substring | Snap category | Snap risk (0-4) |
|---|---|---|---|---|---|---|
| 1 | github:tos | high | exact | yes | content_license | 2.43 |
| 2 | dropbox:privacy | high | exact | yes | other | 2.41 |
| 3 | reddit:tos | high | exact | yes | content_license | 2.18 |
| 4 | x:tos | high | exact | yes | content_license | 2.36 |
| 5 | anthropic:privacy | high | exact | yes | other | 2.26 |
| 6 | grammarly:privacy | high | exact | yes | other | 2.10 |
| 7 | apple:privacy | low | exact | yes | other | 0.31 |
| 8 | irobot:privacy | low | exact | yes | other | 0.15 |

Dropped unverified quotes: **none** in this pass (0 of 8). The runner saves dropped findings in the JSON when they occur; the app never displays them.

## Kept findings (verified quotes, verbatim)

### 1. github - tos (`github:tos:4-license-grant-to-us`)

> "including by training AI Features, and for the purpose of training, developing, and improving artificial intelligence and machine learning models and technologies of our Affiliates."

Content you upload can be used to train GitHub's AI features and its affiliates' AI and machine-learning models.

### 2. dropbox - privacy (`dropbox:privacy:2-what-are-dropbox-s-lawful-bases-for-processing`)

> "These models may be trained on your documents and metadata, and power features within Dropbox such as improved search relevance, auto-sorting and organization features, and document summaries."

Dropbox says its models may be trained on your documents and metadata, so your writing can feed its AI features.

### 3. reddit - tos (`reddit:tos:5-your-content`)

> "For example, this license includes the right to use Your Content to train AI and machine learning models, as further described in our Public Content Policy."

Reddit's license over your posts expressly includes training AI and machine-learning models.

### 4. x - tos (`x:tos:3-content-on-the-services-2`)

> "for use with and training of our machine learning and artificial intelligence models, whether generative or another type"

X's content license expressly covers training its machine-learning and AI models.

### 5. anthropic - privacy (`anthropic:privacy:2-uses-of-personal-data-permitted-under-applicab`)

> "We may use your Inputs and Outputs to train and improve Anthropic AI models, unless you opt out through your account settings."

Anthropic may train on your uploads unless you opt out in account settings.

### 6. grammarly - privacy (`grammarly:privacy:how-we-use-information-we-collect-2`)

> "We also use information we collect to train our AI models. You can decide whether Superhuman can use your user content to train our AI models by adjusting the available training control(s) in your account settings."

Superhuman trains AI models on collected information, but you can opt out of user-content training in account settings.

### 7. apple - privacy (`apple:privacy:personal-data-apple-receives-from-other-sources`)

> "Your private personal data is not used to train our foundational AI models."

Apple says private personal data is not used to train its foundational AI models.

### 8. irobot - privacy (`irobot:privacy:artificial-intelligence`)

> "We do not use your personal data to train AI models."

iRobot says it does not train AI models on your personal data.

## Author caveats (read before quoting the headline)

- **"Most services" is Savant's synthesis, not a count.** The engine prompt asks for 4-8 findings, worst first, so this is a ranked sample of 8 cited clauses, not a census of 95 sites. We did not count how many sites reserve training rights, and this file does not claim a number.
- **Scope lives in the surrounding text.** Apple's promise covers *private* personal data and *foundational* models (the same paragraph describes Applebot crawling public web data); Anthropic's opt-out has safety-review exceptions in the next sentence; GitHub's license ends when content is removed unless forked. The quotes are exact; the plain-English lines are one-sentence translations, and the source documents in `corpus/fineprint/` are the authority.
- **One pass, one question.** This proves the free-text pipeline works end to end on a question written after the presets were frozen. It is not a benchmark, and a different question could return unverified quotes - which the quote check would drop and the transcript would show.
- Snap categories/risk are model judgments (note Dropbox and Anthropic land in "other" rather than "content_license"); the verified quote is the evidence.

## Asking a new question

Locally, with `SUBQ_API_KEY` set, `POST /api/ask` in `app.py` sends any non-preset question through `engine.answer_question` - the same components this transcript used (this run authenticated through the author's connector rather than a raw key; the code path after authentication is identical). Reproduce with your own key:

```bash
SUBQ_API_KEY=... python scripts/judge_query.py "your own question here"
```

On the site, the Ask page takes a new question with an access code. A question asked there on Dec 16, 2026 read all 174 documents in one 2,053,520-token context and returned 8 exact-checked quotes, 0 dropped. The answer in this file is the earlier recording.

## Raw Savant answer (unedited)

```json
{"title":"Most services reserve broad AI-training rights over uploads, a few offer account-setting opt-outs, and Apple and iRobot explicitly say they do not train on your data.","verdict":"The corpus is dominated by broad content licenses that expressly include AI or machine-learning training, often with no user-facing opt-out in the quoted clause. Where opt-outs exist, they are typically buried in account settings or data controls, as with Anthropic and Grammarly. The clearest counterexamples are Apple and iRobot, which state that private personal data is not used to train their AI models.","findings":[{"site":"github","doc":"tos","section":"github:tos:4-license-grant-to-us","quote":"including by training AI Features, and for the purpose of training, developing, and improving artificial intelligence and machine learning models and technologies of our Affiliates.","plain":"Content you upload can be used to train GitHub's AI features and its affiliates' AI and machine-learning models.","severity":"high"},{"site":"dropbox","doc":"privacy","section":"dropbox:privacy:2-what-are-dropbox-s-lawful-bases-for-processing","quote":"These models may be trained on your documents and metadata, and power features within Dropbox such as improved search relevance, auto-sorting and organization features, and document summaries.","plain":"Dropbox says its models may be trained on your documents and metadata, so your writing can feed its AI features.","severity":"high"},{"site":"reddit","doc":"tos","section":"reddit:tos:5-your-content","quote":"For example, this license includes the right to use Your Content to train AI and machine learning models, as further described in our Public Content Policy.","plain":"Reddit's license over your posts expressly includes training AI and machine-learning models.","severity":"high"},{"site":"x","doc":"tos","section":"x:tos:3-content-on-the-services-2","quote":"for use with and training of our machine learning and artificial intelligence models, whether generative or another type","plain":"X's content license expressly covers training its machine-learning and AI models.","severity":"high"},{"site":"anthropic","doc":"privacy","section":"anthropic:privacy:2-uses-of-personal-data-permitted-under-applicab","quote":"We may use your Inputs and Outputs to train and improve Anthropic AI models, unless you opt out through your account settings.","plain":"Anthropic may train on your uploads unless you opt out in account settings.","severity":"high"},{"site":"grammarly","doc":"privacy","section":"grammarly:privacy:how-we-use-information-we-collect-2","quote":"We also use information we collect to train our AI models. You can decide whether Superhuman can use your user content to train our AI models by adjusting the available training control(s) in your account settings.","plain":"Superhuman trains AI models on collected information, but you can opt out of user-content training in account settings.","severity":"high"},{"site":"apple","doc":"privacy","section":"apple:privacy:personal-data-apple-receives-from-other-sources","quote":"Your private personal data is not used to train our foundational AI models.","plain":"Apple says private personal data is not used to train its foundational AI models.","severity":"low"},{"site":"irobot","doc":"privacy","section":"irobot:privacy:artificial-intelligence","quote":"We do not use your personal data to train AI models.","plain":"iRobot says it does not train AI models on your personal data.","severity":"low"}]}
```
