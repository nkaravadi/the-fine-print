// Code-gated live mode: whole-corpus Ask, policy builder, usage stats.
// Behaviour is driven by env (APP_KIND, CORPUS_ASSET, DAILY_CAP).
// Secrets (never in repo, set only in Cloudflare): SUBQ_API_KEY,
// JUDGE_CODE (judges), TOOL_CODE (owner/admin). KV binding RATE_KV:
// usage log, invalid-code and policy caps, saved answers.
//
// Live Ask is submit-and-poll, because the previous design held one
// browser connection open for the whole pass: phone browsers dropped it
// and lost the pass, and two passes
// started together hit the model service's organisation-wide limit on
// concurrent large inputs. Now:
//
//   POST /api/live-ask         checks the code, saves a job, returns its id
//   POST /api/live-ask-status  polls that job by its unguessable id
//
// One Durable Object (LiveAskJobs) owns the queue, so this Worker runs
// exactly one whole-corpus pass at a time and every other question waits
// in line with a visible position. Only the object's alarm handler calls
// the model, one attempt per alarm, and Cloudflare runs one alarm at a
// time per object. If the service is still busy (other apps share the
// organisation limit), the job stays saved and is retried with capped,
// jittered backoff -- see busy-backoff.js -- rather than failing the
// reader. Disconnecting, backgrounding or reloading loses nothing: the
// job and its finished answer live in the object, not the connection.
//
// Daily cap, counted inside the single object so it is exact: finished
// answers plus questions currently waiting or running. A job that fails
// or waits out the busy budget releases its place, so neither a busy
// service nor a dropped connection burns a reader's day. To keep that
// from becoming an open tap, passes that actually reached the model are
// also counted, with a ceiling of three times the daily cap.
//
// Saved answers: a finished answer is kept in KV under a SHA-256 hash of
// the normalised question (the key holds no question text; the value is
// the answer and its verified quotes), so asking the exact same question
// again costs no pass and no cap. The same question already in line or
// recently finished in the object is joined, not duplicated.
//
// The question goes after the corpus, so instructions + corpus are a
// stable prefix on every pass and only the tail changes.
//
// Nothing here logs a code value, question text or IP address. A job
// holds its question only until it finishes, then the text is cleared.
import { cleanDraftInput, draftPrompt, cleanDraftOutput,
         cleanScoreInput, scorePrompt, cleanScoreOutput, parseStructured as parseAnswer } from "./policy.js";
import { busyDelayMs, retryAfterMs, BUSY_BASE_MS, BUSY_CAP_MS,
         BUSY_MAX_WAIT_MS, BUSY_MAX_RETRIES } from "./busy-backoff.js";

const mem = new Map();
const memLog = [];
const FAIL_CAP = 30; // invalid unlock codes per IP per day
const PROMPT_VERSION = "live-ask-v2-question-last"; // in the saved-answer hash
const PASS_TIMEOUT_MS = 12 * 60 * 1000; // one attempt; the alarm allows 15 min
const JOB_KEEP_MS = 48 * 60 * 60 * 1000; // finished jobs, then cleaned up
const ANSWER_TTL_S = 30 * 24 * 60 * 60; // saved answers in KV
const SPENT_MULTIPLE = 3; // passes that reached the model, per daily cap

// Every message a reader can see. Internal reasons (status codes, service
// names for failures) go to the usage log only, never to the page.
const PLAIN = {
  off: "Live questions are not switched on right now. Please try again later.",
  builderOff: "The policy builder is not switched on right now. Please try again later.",
  unreadable: "That request could not be read. Please try again.",
  badCode: "That access code was not accepted. Check it and try again.",
  tooManyCodes: "Too many incorrect codes today. Please try again tomorrow.",
  noQuestion: "Enter a question first.",
  cap: cap => `All ${cap} of today's live questions have been used or are already in line. Please try again tomorrow.`,
  builderCap: "Today's policy-builder uses have all been used. Please try again tomorrow.",
  jobGone: "We could not find that question any more. Please ask it again.",
  notCharged: " It has not used one of today's live questions.",
  corpus: "The documents could not be loaded, so this question could not be answered. Please try again later.",
  timeout: "This question did not finish and was stopped. Please ask it again.",
  busy: "The service stayed busy with other large requests, so this question could not be answered this time. Please try again later.",
  unchecked: "The answer came back in a form we could not check, so we are not showing it. Please ask again.",
  failed: "This question could not be completed. Please try again.",
  builderBusy: "The service is busy with another large request. Please try again later.",
  builderTimeout: "That did not finish and was stopped. Please try again.",
  builderFailed: "The policy builder could not finish that. Please try again.",
  builderUnchecked: "The result came back in a form we could not use. Please try again.",
  unexpected: "Something went wrong. Please try again.",
};

const json = (o, s = 200) => new Response(JSON.stringify(o), {
  status: s,
  headers: { "Content-Type": "application/json", "Cache-Control": "no-store" },
});
const appOf = env => env.APP_KIND || "fine-print";
const str = v => (typeof v === "string" ? v : "");
const num = v => (Number.isFinite(v) && v > 0 ? Math.floor(v) : 0);
const sleep = ms => new Promise(r => setTimeout(r, ms));
const costOf = u => u ? +(((num(u.prompt_tokens)) * 0.10 + (num(u.completion_tokens)) * 0.50) / 1e6).toFixed(6) : null;

function dailyCap(env) {
  const n = parseInt(env.DAILY_CAP, 10);
  return Number.isFinite(n) && n > 0 && n <= 100 ? n : 10;
}
// Backoff settings; the env overrides exist for tests and are clamped so a
// stray variable cannot turn the queue into a hammer or a standstill.
function busyConfig(env) {
  const pick = (v, d, lo, hi) => {
    const n = parseInt(v, 10);
    return Number.isFinite(n) ? Math.min(hi, Math.max(lo, n)) : d;
  };
  return { baseMs: pick(env.BUSY_RETRY_BASE_MS, BUSY_BASE_MS, 10, 120000),
           capMs: pick(env.BUSY_RETRY_CAP_MS, BUSY_CAP_MS, 10, 600000),
           maxWaitMs: pick(env.BUSY_MAX_WAIT_MS, BUSY_MAX_WAIT_MS, 100, 2 * 60 * 60 * 1000),
           maxRetries: BUSY_MAX_RETRIES };
}
const dayOf = (ms = Date.now()) => new Date(ms).toISOString().slice(0, 10);
const dayKey = key => `${key}:${dayOf()}`;
async function peek(env, key) {
  const k = dayKey(key);
  if (env.RATE_KV) { const n = parseInt(await env.RATE_KV.get(k), 10); return Number.isFinite(n) ? n : 0; }
  return mem.get(k) || 0;
}
async function bump(env, key, cap) {
  const k = dayKey(key), n = await peek(env, key);
  if (n >= cap) return false;
  if (env.RATE_KV) await env.RATE_KV.put(k, String(n + 1), { expirationTtl: 172800 });
  else mem.set(k, n + 1);
  return true;
}
// Log one attempt. Never logs the code value, the question text, or the IP.
async function logUsage(env, entry) {
  const e = { ts: new Date().toISOString(), app: appOf(env), ...entry };
  console.log("live-usage", JSON.stringify(e));
  memLog.push(e); if (memLog.length > 200) memLog.shift();
  if (env.RATE_KV) {
    const k = `usage:${e.app}:${e.label}:${e.ts}:${Math.random().toString(36).slice(2, 8)}`;
    try { await env.RATE_KV.put(k, JSON.stringify(e), { expirationTtl: 7776000 }); } catch {}
  }
  return e;
}
// Length is the only thing a timing observer can learn; contents are
// compared in full.
function sameCode(a, b) {
  if (!a || !b || a.length !== b.length) return false;
  let d = 0;
  for (let i = 0; i < a.length; i++) d |= a.charCodeAt(i) ^ b.charCodeAt(i);
  return d === 0;
}
function labelFor(env, code) {
  const c = str(code).trim(); if (!c) return null;
  if (sameCode(c, str(env.TOOL_CODE))) return "tool";
  if (sameCode(c, str(env.JUDGE_CODE))) return "judge";
  return null;
}
async function readBody(req, max = 4096) {
  const t = await req.text();
  if (t.length > max) return null;
  try { const b = JSON.parse(t); return b && typeof b === "object" ? b : null; } catch { return null; }
}
// Brute-force guard on the unlock code, shared by every gated endpoint.
async function auth(env, req, code) {
  const ip = req.headers.get("CF-Connecting-IP") || "unknown";
  if (await peek(env, `fail:${ip}`) >= FAIL_CAP) return { error: PLAIN.tooManyCodes, status: 429 };
  const label = labelFor(env, code);
  if (!label) { await bump(env, `fail:${ip}`, FAIL_CAP + 1); return { error: PLAIN.badCode, status: 401 }; }
  return { label };
}
async function stats(env) {
  let entries = memLog.slice(), source = "in-memory (per isolate; bind RATE_KV for durable log)";
  if (env.RATE_KV) {
    entries = []; source = "KV";
    let cursor;
    do {
      const page = await env.RATE_KV.list({ prefix: `usage:${appOf(env)}:`, cursor, limit: 1000 });
      for (const k of page.keys) { const v = await env.RATE_KV.get(k.name); if (v) try { entries.push(JSON.parse(v)); } catch {} }
      cursor = page.list_complete ? null : page.cursor;
    } while (cursor && entries.length < 5000);
    entries.sort((a, b) => a.ts < b.ts ? -1 : 1);
  }
  const agg = {};
  for (const e of entries) {
    const a = agg[e.label] ||= { attempts: 0, success: 0, fail: 0, prompt_tokens: 0, completion_tokens: 0, est_cost_usd: 0, first: null, last: null };
    a.attempts++; e.ok ? a.success++ : a.fail++;
    a.prompt_tokens += e.prompt_tokens || 0; a.completion_tokens += e.completion_tokens || 0;
    a.est_cost_usd = +(a.est_cost_usd + (e.est_cost_usd || 0)).toFixed(6);
    a.first ||= e.ts; a.last = e.ts;
  }
  return { app: appOf(env), source, total: entries.length, by_code: agg,
           judge_tried: !!(agg.judge && agg.judge.attempts),
           recent: entries.slice(-50).reverse() };
}
async function loadCorpus(env, origin) {
  const asset = env.CORPUS_ASSET || "/corpus.txt.gz";
  const res = /^https:\/\//.test(asset) ? await fetch(asset)
    : await env.ASSETS.fetch(new URL(asset, origin));
  if (!res.ok || !res.body) throw new Error("corpus_missing");
  return asset.endsWith(".gz")
    ? await new Response(res.body.pipeThrough(new DecompressionStream("gzip"))).text()
    : await res.text();
}
// One Savant pass, streamed. This matters: a
// non-streamed whole-corpus request gets its connection closed by the SubQ gateway
// before the answer arrives (observed 2026-12-12; see subq_client.py).
// Streaming keeps bytes flowing. Reasoning tokens count against the
// completion budget and a whole-corpus pass has used >31K, so the budget
// matches subq_client.py rather than a small chat default.
async function savant(env, { prefix, corpus = "", suffix = "",
                             maxTokens = 65536, timeoutMs = PASS_TIMEOUT_MS }) {
  // Build the JSON body without first materialising prefix+corpus+suffix
  // as another ~10M-char string (corpus and body are already two):
  // escaping is per-character, so splicing the three JSON string literals
  // at their quotes is exact. Memory matters here -- 128 MB per isolate,
  // and the corpus string is two-byte (non-Latin-1).
  const jsonContent = JSON.stringify(prefix).slice(0, -1)
    + JSON.stringify(corpus).slice(1, -1) + JSON.stringify(suffix).slice(1);
  const body = `{"model":"subq-savant-1.4","stream":true,"stream_options":{"include_usage":true},"max_tokens":${maxTokens},"messages":[{"role":"user","content":${jsonContent}}]}`;
  const r = await fetch("https://api.subq.ai/v1/chat/completions", {
    method: "POST",
    headers: { "Content-Type": "application/json", "Authorization": `Bearer ${env.SUBQ_API_KEY}` },
    body,
    signal: AbortSignal.timeout(timeoutMs),
  });
  if (!r.ok || !r.body) {
    const e = new Error(`subq_${r.status}`);
    e.status = r.status;
    e.retryAfterMs = retryAfterMs(r.headers.get("Retry-After"));
    try { if (r.body) await r.body.cancel(); } catch {}
    throw e;
  }
  const reader = r.body.getReader(), dec = new TextDecoder();
  let buf = "", content = "", usage = null;
  for (;;) {
    const { done, value } = await reader.read();
    if (done) break;
    buf += dec.decode(value, { stream: true });
    let i;
    while ((i = buf.indexOf("\n")) >= 0) {
      const line = buf.slice(0, i).trim(); buf = buf.slice(i + 1);
      if (!line.startsWith("data:")) continue;
      const data = line.slice(5).trim();
      if (data === "[DONE]") continue;
      let chunk; try { chunk = JSON.parse(data); } catch { continue; }
      if (chunk.usage) usage = chunk.usage;
      for (const c of chunk.choices || []) content += (c.delta && c.delta.content) || "";
    }
  }
  if (!content) throw new Error("subq_empty");
  return { content, usage };
}
// Internal log reason for a model failure; readers only ever see PLAIN.
const reasonOf = e => e && e.status ? `subq_${e.status}`
  : (e && e.name === "TimeoutError" ? "subq_timeout"
  : (e && /^subq_\w+$/.test(e.message || "") ? e.message : "subq_error"));

// ---- Saved answers ---------------------------------------------------------
// Conservative normalisation: case, spacing and trailing punctuation do
// not make a new question; anything else does.
const normalise = s => str(s).normalize("NFKC").toLowerCase()
  .replace(/\s+/g, " ").trim().replace(/[?!.]+$/, "").trim();
async function questionHash(env, question, town) {
  const material = [PROMPT_VERSION, appOf(env), str(env.CORPUS_VERSION),
                    normalise(town), normalise(question)].join("\n");
  const digest = await crypto.subtle.digest("SHA-256", new TextEncoder().encode(material));
  return [...new Uint8Array(digest)].map(b => b.toString(16).padStart(2, "0")).join("");
}
const answerKey = (env, hash) => `answer:${appOf(env)}:${hash}`;
async function readSavedAnswer(env, hash) {
  if (!env.RATE_KV) return null;
  try {
    const v = JSON.parse(await env.RATE_KV.get(answerKey(env, hash)) || "null");
    if (v) delete v.pass_seconds; // receipts carry tokens and quotes, not durations
    return v && typeof v.answer === "string" && Array.isArray(v.quotes) ? v : null;
  } catch { return null; }
}
async function saveAnswer(env, hash, result) {
  if (!env.RATE_KV) return;
  // Value is the answer and its verified quotes; the key is a hash, so no
  // question text is stored in KV.
  try { await env.RATE_KV.put(answerKey(env, hash), JSON.stringify(result),
                              { expirationTtl: ANSWER_TTL_S }); } catch {}
}

// ---- One whole-corpus pass -------------------------------------------------
// Returns an outcome, never throws for an expected failure:
//   {type:"done", result, log}  {type:"busy", retryAfterMs, at}
//   {type:"failed", error, reason, spent, log?}
// "spent" means the pass reached the model, for the abuse ceiling.
async function runLivePass(env, job) {
  let corpus;
  try { corpus = await loadCorpus(env, job.origin); }
  catch { return { type: "failed", reason: "corpus_missing", spent: false,
                   error: PLAIN.corpus + PLAIN.notCharged }; }
  const sys = appOf(env) === "law"
    ? "You answer ONLY from the NJ town-audit evidence corpus below: the published, quote-verified findings and town stances for the towns audited so far. It is not the full ordinance text and not every NJ town; if the corpus does not cover the question at the end, say so plainly. Cite exact quotes. Information only, not legal advice."
    : "You answer ONLY from the policy corpus below (174 terms/privacy documents, 95 sites). If the corpus does not cover the question at the end, say so plainly. Cite exact quotes with site name.";
  // Instructions and corpus first, question last: the long prefix is then
  // byte-identical on every pass, which is what any prompt cache needs.
  const prefix = `${sys}\nThe question is at the very end, after the corpus.\nReturn ONLY JSON {"answer":"plain english","quotes":[{"source":"site/town","quote":"exact substring of corpus"}]}. At most 8 quotes. Quotes MUST be exact substrings of the corpus, copied character for character; unverified quotes are dropped server-side.\n===== CORPUS =====\n`;
  const suffix = `\n===== END OF CORPUS =====\nQuestion: ${job.question}${job.town ? `\nTown: ${job.town}` : ""}\n`;
  let content, usage;
  try { ({ content, usage } = await savant(env, { prefix, corpus, suffix })); }
  catch (e) {
    if (e && e.status === 429) return { type: "busy", retryAfterMs: e.retryAfterMs, at: Date.now() };
    const reason = reasonOf(e);
    return { type: "failed", reason, spent: true,
             error: (reason === "subq_timeout" ? PLAIN.timeout : PLAIN.failed) + PLAIN.notCharged };
  }
  const parsed = parseAnswer(content);
  const usageLog = { prompt_tokens: num(usage && usage.prompt_tokens),
                     completion_tokens: num(usage && usage.completion_tokens),
                     est_cost_usd: costOf(usage) };
  if (!parsed || !str(parsed.answer))
    return { type: "failed", reason: "non_json", spent: true, log: usageLog,
             error: PLAIN.unchecked + PLAIN.notCharged };
  const proposed = Array.isArray(parsed.quotes) ? parsed.quotes.slice(0, 12) : [];
  const seen = new Set(), verified = [];
  for (const x of proposed) {
    const quote = str(x && x.quote);
    if (!quote || quote.length > 3000 || seen.has(quote) || !corpus.includes(quote)) continue;
    seen.add(quote);
    verified.push({ source: str(x.source).slice(0, 120), quote, verified: true });
  }
  // Show at most the eight asked for, which also keeps a finished job
  // comfortably inside Durable Object storage; dropped counts only the
  // quotes that failed the exact check.
  const quotes = verified.slice(0, 8);
  const dropped = proposed.length - verified.length;
  return { type: "done",
    log: { quotes_verified: quotes.length, quotes_dropped: dropped, ...usageLog },
    result: { mode: `live-${job.label}`, answer: str(parsed.answer).slice(0, 8000),
      quotes, dropped,
      usage: usage ? { prompt_tokens: num(usage.prompt_tokens),
                       completion_tokens: num(usage.completion_tokens) } : null,
      est_cost_usd: costOf(usage), cap_per_day: job.cap } };
}

// ---- The queue: one Durable Object per app ---------------------------------
// Polling needs only the job id, deliberately. The id is a random UUID --
// unguessable, never logged, sent in a request body rather than a URL --
// and it unlocks nothing but that one job's state. Requiring the code
// again would be marginally stricter and would break the point of the
// design: after a reload or a locked phone the code field is empty, and
// the reader should still get the answer they already asked for. The code
// itself is never stored on a job; only its label (judge/tool) is.
function jobView(job, jobs) {
  // Stages and position only: no clocks, elapsed times or retry estimates
  // leave the object.
  const base = { status: job.status, job_id: job.id };
  if (job.status === "done") {
    const { pass_seconds, ...result } = job.result || {};
    return { ...base, cached: false, ...result };
  }
  if (job.status === "failed") return { ...base, error: job.error };
  const ahead = job.status === "running" ? 0
    : jobs.filter(j => j.id !== job.id && (j.status === "running"
        || (j.status === "queued" && j.seq < job.seq))).length;
  return { ...base, ahead, position: ahead + 1,
           waiting_for_capacity: !!job.waitingForCapacity };
}

export class LiveAskJobs {
  constructor(ctx, env) { this.ctx = ctx; this.env = env; this.chain = Promise.resolve(); }
  // Storage operations already exclude other events in a Durable Object,
  // but a critical section here spans several reads and writes, so hold an
  // explicit lock for the short bookkeeping parts. It is never held across
  // a model pass: polling and submitting stay live while a pass runs.
  lock(fn) {
    const run = this.chain.then(fn, fn);
    this.chain = run.then(() => {}, () => {});
    return run;
  }
  async jobs() {
    const m = await this.ctx.storage.list({ prefix: "job:" });
    return [...m.values()].sort((a, b) => a.seq - b.seq);
  }
  save(job) { return this.ctx.storage.put(`job:${job.id}`, job); }
  async cleanup(jobs, now) {
    const kept = [];
    for (const j of jobs) {
      if ((j.status === "done" || j.status === "failed") && j.finishedAt + JOB_KEEP_MS <= now)
        await this.ctx.storage.delete(`job:${j.id}`);
      else kept.push(j);
    }
    const cutoff = dayOf(now - 4 * 86400000);
    for (const k of (await this.ctx.storage.list({ prefix: "cap:" })).keys())
      if (k.slice(4, 14) < cutoff) await this.ctx.storage.delete(k);
    return kept;
  }
  // Point the single alarm at the next thing that needs doing: a due pass
  // now, a busy-waiting job at its retry time, or cleanup of the oldest
  // finished job. Called after every state change, so a stray alarm set
  // while a pass was running is always overwritten with the right one.
  async reschedule(jobs, now = Date.now()) {
    const running = jobs.find(j => j.status === "running");
    if (running)
      return this.ctx.storage.setAlarm(
        running.nextAttemptAt && running.nextAttemptAt > now ? running.nextAttemptAt : now);
    if (jobs.some(j => j.status === "queued")) return this.ctx.storage.setAlarm(now);
    if (jobs.length)
      return this.ctx.storage.setAlarm(Math.min(...jobs.map(j => j.finishedAt + JOB_KEEP_MS)));
    return this.ctx.storage.deleteAlarm();
  }
  async counts(day, label) {
    return (await this.ctx.storage.get(`cap:${day}:${label}`)) || { success: 0, spent: 0 };
  }
  async finish(job, outcome, now) {
    job.status = outcome.type === "done" ? "done" : "failed";
    job.finishedAt = now;
    job.attemptStartedAt = null; job.nextAttemptAt = null; job.waitingForCapacity = false;
    if (outcome.type === "done") job.result = outcome.result; else job.error = outcome.error;
    job.question = ""; job.town = ""; // text is not kept past the pass
    if (outcome.type === "done" || outcome.spent) {
      const c = await this.counts(job.day, job.label);
      if (outcome.type === "done") c.success++;
      c.spent++;
      await this.ctx.storage.put(`cap:${job.day}:${job.label}`, c);
    }
    await this.save(job);
    return { label: job.label, kind: "live-ask", ok: outcome.type === "done",
             busy_retries: job.busyRetries,
             ...(outcome.reason ? { reason: outcome.reason } : {}), ...(outcome.log || {}) };
  }

  async fetch(req) {
    const path = new URL(req.url).pathname;
    const body = await req.json().catch(() => null);
    if (!body) return json({ error: PLAIN.unreadable }, 400);
    return path === "/submit" ? this.lock(() => this.submit(body))
                              : this.lock(() => this.status(body));
  }
  async submit({ label, question, town, qhash, origin, cap }) {
    const now = Date.now();
    const jobs = await this.cleanup(await this.jobs(), now);
    const same = jobs.filter(j => j.qhash === qhash);
    const inFlight = same.find(j => j.status === "queued" || j.status === "running");
    if (inFlight) return json({ ...jobView(inFlight, jobs), already_asked: true }, 202);
    // Recently finished here, which also covers the gap before a KV
    // saved answer is visible everywhere.
    const done = same.find(j => j.status === "done");
    if (done) return json({ ...jobView(done, jobs), cached: true });
    const day = dayOf(now), c = await this.counts(day, label);
    const pending = jobs.filter(j => j.label === label
      && (j.status === "queued" || j.status === "running")).length;
    if (c.success + pending >= cap || c.spent + pending >= cap * SPENT_MULTIPLE) {
      await logUsage(this.env, { label, kind: "live-ask", ok: false, reason: "daily_cap" });
      return json({ error: PLAIN.cap(cap) }, 429);
    }
    const seq = ((await this.ctx.storage.get("seq")) || 0) + 1;
    await this.ctx.storage.put("seq", seq);
    const job = { id: crypto.randomUUID(), seq, status: "queued", label, day, cap,
      question, town, qhash, origin, createdAt: now, busyRetries: 0, busySince: null,
      nextAttemptAt: null, attemptStartedAt: null, waitingForCapacity: false,
      interrupted: 0, finishedAt: null };
    await this.save(job);
    jobs.push(job);
    await this.reschedule(jobs, now);
    return json(jobView(job, jobs), 202);
  }
  async status({ job_id }) {
    const now = Date.now();
    const jobs = await this.cleanup(await this.jobs(), now);
    const job = jobs.find(j => j.id === job_id);
    if (!job) return json({ error: PLAIN.jobGone }, 404);
    // Self-healing: pending work with no alarm set gets one. While a pass
    // is running the alarm reads as unset, so this may set one for now; it
    // cannot run alongside the current alarm, and the finishing pass
    // reschedules over it.
    if (jobs.some(j => j.status === "queued" || j.status === "running")
        && (await this.ctx.storage.getAlarm()) == null)
      await this.reschedule(jobs, now);
    return json(jobView(job, jobs));
  }

  // One attempt per alarm, then re-alarm. A busy wait is a later alarm,
  // never a sleep inside
  // this one -- so no combination of queue and backoff can overrun it.
  async alarm() {
    const picked = await this.lock(async () => {
      const now = Date.now();
      const jobs = await this.cleanup(await this.jobs(), now);
      let job = jobs.find(j => j.status === "running");
      if (job && job.nextAttemptAt && job.nextAttemptAt > now) {
        await this.ctx.storage.setAlarm(job.nextAttemptAt); return {};
      }
      if (job && job.attemptStartedAt) {
        // A previous alarm died mid-pass (only one alarm runs at a time, so
        // this cannot be a live attempt). Retry a little -- if the old pass
        // is somehow still running at the service, busy backoff absorbs it.
        if (++job.interrupted > 2) {
          const log = await this.finish(job, { type: "failed", reason: "interrupted",
            spent: true, error: PLAIN.failed + PLAIN.notCharged }, now);
          await this.reschedule(jobs, now);
          return { log };
        }
      }
      job ||= jobs.find(j => j.status === "queued");
      if (!job) { await this.reschedule(jobs, now); return {}; }
      job.status = "running"; job.attemptStartedAt = now;
      job.nextAttemptAt = null; job.waitingForCapacity = false;
      job.startedAt ||= now;
      await this.save(job);
      return { job: { ...job } };
    });
    if (picked.log) await logUsage(this.env, picked.log);
    if (!picked.job) return;
    const job = picked.job;
    let outcome;
    try { outcome = await runLivePass(this.env, job); }
    catch { outcome = { type: "failed", reason: "unexpected", spent: true,
                        error: PLAIN.failed + PLAIN.notCharged }; }
    if (outcome.type === "done") await saveAnswer(this.env, job.qhash, outcome.result);
    const log = await this.lock(async () => {
      const now = Date.now();
      const jobs = await this.jobs();
      const current = jobs.find(j => j.id === job.id);
      if (!current || current.status !== "running") return null;
      let entry = null;
      if (outcome.type === "busy") {
        const cfg = busyConfig(this.env);
        current.busySince ||= outcome.at || now;
        const delay = busyDelayMs({ attempt: current.busyRetries,
                                    retryAfterMs: outcome.retryAfterMs, ...cfg });
        if (current.busyRetries >= cfg.maxRetries
            || now + delay > current.busySince + cfg.maxWaitMs) {
          entry = await this.finish(current, { type: "failed", reason: "busy_exhausted",
            spent: false, error: PLAIN.busy + PLAIN.notCharged }, now);
        } else {
          current.busyRetries++;
          current.nextAttemptAt = now + delay;
          current.waitingForCapacity = true;
          current.attemptStartedAt = null;
          await this.save(current);
        }
      } else entry = await this.finish(current, outcome, now);
      await this.reschedule(jobs, now);
      return entry;
    });
    if (log) await logUsage(this.env, log);
  }
}

// The policy builder still answers
// on the connection that asked (short prompts, with a cancel button).
// Start the response immediately and heartbeat
// whitespace until the result is ready, so no layer drops a silent
// connection. Leading whitespace is valid JSON. Trade-off, stated plainly:
// failures after streaming starts arrive as 200 {"error": ...}, which the
// UI already handles. 1 KB per beat, not 1 byte, so no layer holds the
// chunk back waiting to fill a buffer.
function heartbeatJson(env, work) {
  const ms = Math.min(30000, Math.max(10, parseInt(env.HEARTBEAT_MS, 10) || 10000));
  const { readable, writable } = new TransformStream();
  const w = writable.getWriter(), enc = new TextEncoder();
  const beat = enc.encode(" ".repeat(1024));
  (async () => {
    let timer;
    try {
      await w.write(beat);
      timer = setInterval(() => { w.write(beat).catch(() => {}); }, ms);
      let out;
      try { out = await work(); }
      catch { out = { error: PLAIN.unexpected }; }
      clearInterval(timer);
      await w.write(enc.encode(JSON.stringify(out)));
    } catch { /* client went away; nothing useful left to do */ }
    finally { clearInterval(timer); try { await w.close(); } catch {} }
  })();
  return new Response(readable, { status: 200, headers: {
    "Content-Type": "application/json", "Cache-Control": "no-store",
    "Content-Encoding": "identity" } });
}

// Policy builder: Savant drafts from choices + the user's own words, the
// user reviews/edits, and only an explicit score call scores that reviewed
// text. Same unlock codes as live Ask; a separate small daily cap because
// these are short prompts, not whole-corpus passes, with a bounded timeout
// and heartbeat. These calls are not in the Ask queue, so one can still
// meet a busy service while a whole-corpus pass runs; it backs off and
// retries a few times on its own connection rather than failing at once.
// Draft and free-text are never logged or stored: logUsage gets counts and
// token usage only.
function policyCap(env) {
  const n = parseInt(env.POLICY_DAILY_CAP, 10);
  return Number.isFinite(n) && n > 0 && n <= 40 ? n : 20;
}
async function savantRetryingBusy(env, opts, retries = 4) {
  const cfg = busyConfig(env);
  for (let i = 0; ; i++) {
    try { return await savant(env, opts); }
    catch (e) {
      if (!e || e.status !== 429 || i >= retries) throw e;
      await sleep(busyDelayMs({ attempt: i, retryAfterMs: e.retryAfterMs, ...cfg }));
    }
  }
}
async function policyEndpoint(env, req, kind) {
  if (!env.SUBQ_API_KEY || (!env.JUDGE_CODE && !env.TOOL_CODE))
    return json({ error: PLAIN.builderOff }, 503);
  const body = await readBody(req, kind === "draft" ? 16384 : 65536);
  if (!body) return json({ error: PLAIN.unreadable }, 400);
  const a = await auth(env, req, body.code);
  if (a.error) {
    await logUsage(env, { label: "unknown", ok: false, kind: "policy-" + kind,
      reason: a.status === 429 ? "fail_cap" : "invalid_code" });
    return json({ error: a.error }, a.status);
  }
  let input;
  try { input = kind === "draft" ? cleanDraftInput(body) : cleanScoreInput(body); }
  catch (e) { return json({ error: e.message }, 400); }
  const cap = policyCap(env), label = a.label;
  if (!await bump(env, `policy:${label}`, cap)) {
    await logUsage(env, { label, ok: false, kind: "policy-" + kind, reason: "daily_cap" });
    return json({ error: PLAIN.builderCap }, 429);
  }
  const prompt = kind === "draft" ? draftPrompt(input) : scorePrompt(input);
  return heartbeatJson(env, async () => {
    let content, usage;
    try {
      ({ content, usage } = await savantRetryingBusy(env,
        { prefix: prompt, maxTokens: 32768, timeoutMs: 12 * 60 * 1000 }));
    } catch (e) {
      const reason = reasonOf(e);
      await logUsage(env, { label, ok: false, kind: "policy-" + kind, reason });
      return { error: e && e.status === 429 ? PLAIN.builderBusy
                    : reason === "subq_timeout" ? PLAIN.builderTimeout
                    : PLAIN.builderFailed };
    }
    let out;
    try {
      const parsed = parseAnswer(content);
      out = kind === "draft" ? cleanDraftOutput(parsed, input) : cleanScoreOutput(parsed, input);
    } catch {
      await logUsage(env, { label, ok: false, kind: "policy-" + kind, reason: "bad_structure",
        prompt_tokens: num(usage && usage.prompt_tokens),
        completion_tokens: num(usage && usage.completion_tokens), est_cost_usd: costOf(usage) });
      return { error: PLAIN.builderUnchecked };
    }
    await logUsage(env, { label, ok: true, kind: "policy-" + kind,
      sections: kind === "draft" ? out.sections.length : input.sections.length,
      prompt_tokens: num(usage && usage.prompt_tokens),
      completion_tokens: num(usage && usage.completion_tokens), est_cost_usd: costOf(usage) });
    return { ...out, model: "subq-savant-1.4", cap_per_day: cap,
      usage: usage ? { prompt_tokens: num(usage.prompt_tokens),
                       completion_tokens: num(usage.completion_tokens) } : null };
  });
}

function jobsObject(env) {
  return env.LIVE_ASK_JOBS
    ? env.LIVE_ASK_JOBS.get(env.LIVE_ASK_JOBS.idFromName(appOf(env))) : null;
}
const toJobs = (stub, path, body) => stub.fetch(new Request(`https://live-ask${path}`, {
  method: "POST", headers: { "Content-Type": "application/json" },
  body: JSON.stringify(body) }));

export default { async fetch(req, env) {
  const url = new URL(req.url);
  if (!["/api/live-ask", "/api/live-ask-status", "/api/live-stats",
         "/api/policy-draft", "/api/policy-score"].includes(url.pathname)) {
    return env.ASSETS ? env.ASSETS.fetch(req) : json({ error: "That page was not found." }, 404);
  }
  if (req.method !== "POST") return json({ error: "Please use the form on the page." }, 405);
  if (url.pathname === "/api/policy-draft") return policyEndpoint(env, req, "draft");
  if (url.pathname === "/api/policy-score") return policyEndpoint(env, req, "score");

  if (url.pathname === "/api/live-stats") {
    if (!env.TOOL_CODE) return json({ error: "Usage is not available right now." }, 503);
    const body = await readBody(req);
    if (!body) return json({ error: PLAIN.unreadable }, 400);
    const a = await auth(env, req, body.code);
    if (a.error) return json({ error: a.status === 429 ? a.error : "That code cannot see usage." }, a.status);
    if (a.label !== "tool") return json({ error: "That code cannot see usage." }, 401);
    return json(await stats(env));
  }

  if (url.pathname === "/api/live-ask-status") {
    const stub = jobsObject(env);
    if (!stub) return json({ error: PLAIN.off }, 503);
    const body = await readBody(req);
    const id = str(body && body.job_id);
    if (!/^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i.test(id))
      return json({ error: PLAIN.jobGone }, 404);
    return toJobs(stub, "/status", { job_id: id });
  }

  if (!env.SUBQ_API_KEY || (!env.JUDGE_CODE && !env.TOOL_CODE) || !jobsObject(env))
    return json({ error: PLAIN.off }, 503);
  const body = await readBody(req);
  if (!body) return json({ error: PLAIN.unreadable }, 400);
  // Open to every reader (owner decision, 2026-12-19): with no code the
  // question runs under the "public" label, still bounded by DAILY_CAP.
  // A supplied code keeps the judge/tool labels and the brute-force guard.
  let label = "public";
  if (str(body.code).trim()) {
    const a = await auth(env, req, body.code);
    if (a.error) {
      await logUsage(env, { label: "unknown", kind: "live-ask", ok: false,
                            reason: a.status === 429 ? "fail_cap" : "invalid_code" });
      return json({ error: a.error }, a.status);
    }
    label = a.label;
  }
  const question = str(body.question).trim().slice(0, 500);
  const town = str(body.town).trim().slice(0, 80);
  if (!question) { await logUsage(env, { label, kind: "live-ask", ok: false, reason: "no_question" });
    return json({ error: PLAIN.noQuestion }, 400); }
  const qhash = await questionHash(env, question, town);
  const saved = await readSavedAnswer(env, qhash);
  if (saved) {
    await logUsage(env, { label, kind: "live-ask-cache", ok: true,
                          quotes_verified: saved.quotes.length });
    return json({ status: "done", cached: true, ...saved });
  }
  return toJobs(jobsObject(env), "/submit",
    { label, question, town, qhash, origin: url.origin, cap: dailyCap(env) });
}};
