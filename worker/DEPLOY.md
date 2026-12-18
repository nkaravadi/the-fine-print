# Judge live mode deploy

Script + assets + KV + Durable Object + vars deploy together via Wrangler — a
dashboard zip upload is assets-only and cannot add the Worker script. Route
used here: Cloudflare Workers Builds (existing Worker → Settings → Builds →
Connect this repo, production branch main, deploy command
`npx wrangler deploy`), or locally `npx wrangler deploy` with CLI auth.

## Live Ask is a queue (2026-12-16)

The first design held one browser connection open for the whole pass. A
desktop run finished (2,053,520 prompt tokens, 8/8 quotes), phone
browsers dropped the connection, and overlapping passes
hit the model service's organisation-wide limit on concurrent large inputs.
Now `POST /api/live-ask` only checks the code and saves a job, and
`POST /api/live-ask-status` polls it by an unguessable job id (sent in the
body, never a URL, never logged; the code is not stored on a job, so a
reloaded page can resume without it). The page keeps the job id on the
device and resumes after a reload, backgrounding or a locked phone.

One Durable Object (`LiveAskJobs`, one instance per app) owns the queue:
only its alarm handler calls the model, Cloudflare runs one alarm at a time
per object, and each alarm makes exactly one attempt before re-alarming, so
this Worker never runs two whole-corpus passes at once and no combination
of queue and waiting can overrun the alarm's wall time (the model call has
its own bounded timeout). If the service is busy anyway — other apps share
the organisation limit — the job stays saved and retries with capped
exponential backoff and jitter, `Retry-After` honoured as a floor and a
bounded number of retries, then a plain try-later message
(`worker/busy-backoff.js`). Waiting readers see their stage, their position
and why they are waiting.
No reader-facing message carries a status code or service plumbing.

Caps are counted inside the single object, so they are exact: DAILY_CAP=10
finished answers per code label per day (UTC), with waiting/running
questions counting toward it. A job that fails, or waits out the busy
budget, releases its place — a busy service or a dropped connection never
burns a reader's day. Passes that actually reached the model are also
counted with a ceiling of three times the cap, so repeated failures cannot
become an open tap. 30 invalid codes/IP/day, as before.

The question goes after the corpus, so instructions + corpus are a
byte-identical prefix on every pass. A finished answer is saved in KV for
30 days under a SHA-256 hash of the normalised question (no question text
in the key; the value is the answer and its verified quotes), and the same
question in line or recently finished is joined rather than duplicated, so
an exact repeat costs no pass and no cap. Finished jobs are kept 48 hours,
then cleaned up; question text is cleared from a job when it finishes.

The policy builder still answers on the connection that asked (short
prompts, heartbeat, its own cap) and is not in the Ask queue, so a builder
call can still meet a busy service while a whole-corpus pass runs. It backs
off with the same capped, jittered delays for four retries, then says so
plainly. Its daily cap is still counted when a call starts.

Known limits, plainly: a queue means a second reader waits for the first
pass; a pass that does not finish inside its bounded timeout is stopped and
must be asked again; one Durable
Object is one location, which is right for this volume and would be a
bottleneck at real scale; prompt caching depends on the provider — the
stable prefix enables it, nothing here proves a cache hit or
discount; KV saved answers are eventually consistent, covered for 48 hours
by the finished job in the object. If the corpus is ever rebuilt, set a
new `CORPUS_VERSION` var in wrangler.toml so saved answers do not outlive
the documents they were checked against.

## Deploy steps

No new Cloudflare resource to create by hand: RATE_KV already exists, and
the `[[migrations]]` block in wrangler.toml creates the SQLite Durable
Object class on the first deploy that carries it. Do not renumber or remove
that migration afterwards.

1. Rebuild the site: `python3 scripts/build_site.py`
2. Run the mocked tests (no network, no real codes):
   `node --test worker/worker.test.mjs worker/policy.test.mjs worker/client.test.mjs`
3. Confirm the three secrets below exist on the production Worker as
   **Secrets**, not plain text variables. Nothing else to set: vars,
   bindings, routes and the migration are all in wrangler.toml, which
   Wrangler treats as the source of truth (`keep_vars = true` preserves
   dashboard variables; secrets are preserved regardless).
4. Deploy the whole tree in one go — `npx wrangler deploy`, or push to the
   branch Workers Builds deploys. Worker, site and wrangler.toml must land
   together: the page polls `/api/live-ask-status`, which needs both the
   new Worker and its `run_worker_first` entry.
5. Smoke-check without spending a pass: the page loads, and
   `POST /api/live-ask-status` with a made-up UUID returns a plain
   "could not find that question" message. Then, only with the owner's
   go-ahead, one real question with the owner code — the saved-answer store
   starts empty, so the first question always runs a real pass (~$0.21 at
   the measured size); asking it again should return as already
   answered, and locking the phone mid-pass should resume on return.

Secrets (Cloudflare dashboard, Worker → Settings → Variables and Secrets;
never in this repo): SUBQ_API_KEY, JUDGE_CODE (judges), TOOL_CODE
(owner/admin + stats).

Duration/CPU: waiting on fetch() is not CPU time, but Workers Free allows
10 ms CPU per invocation; decompressing and serializing a whole-corpus
prompt is far more than that for Fine Print, so live mode needs Workers
Paid (30 s CPU default). The model call is streamed (a non-streamed
whole-corpus request gets its connection closed by the gateway).

## Usage tracking
Terminal live-ask jobs, saved-answer hits, cap and auth refusals log
{ts, app, label: judge|tool|unknown, kind, ok, reason?, busy_retries?,
prompt_tokens, completion_tokens, est_cost_usd, quotes_verified/dropped} —
never the code value, question text, job id, or IP. Internal reasons stay
in this log; readers see plain English only. Durable: KV keys
`usage:<app>:<label>:<ts>:<rand>` (90-day TTL) when RATE_KV is bound. Admin
stats (TOOL code only): POST /api/live-stats with `{"code": "<TOOL_CODE>"}`
— returns by_code aggregates, judge_tried flag, and 50 most recent entries.
