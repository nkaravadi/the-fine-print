// Mocked tests for worker.js -- no network, no real codes/keys, no live
// model call. The Durable Object, its storage and alarm, KV and the model
// service are all in-memory mocks; an "alarm" is fired by hand, clearing
// the stored alarm first the way Cloudflare does when a handler starts.
// Run: node --test worker/worker.test.mjs   (from the app root)
import test from "node:test";
import assert from "node:assert";
import fs from "node:fs";
import worker, { LiveAskJobs } from "./worker.js";
import { busyDelayMs, retryAfterMs, BUSY_CAP_MS, BUSY_MAX_WAIT_MS,
         BUSY_MAX_RETRIES } from "./busy-backoff.js";

const CORPUS = 'Alpha terms. "we may sell your data" — éè unicode \\ backslash\nBeta privacy.';
const logs = [];
console.log = (...a) => { logs.push(a.join(" ")); };
let subq, bodies = [];
globalThis.fetch = async (url, opts) => {
  assert.match(String(url), /api\.subq\.ai/);
  bodies.push(opts.body);
  return subq(opts);
};
const sleep = ms => new Promise(r => setTimeout(r, ms));
const sse = chunks => new Response(chunks.join(""), { status: 200 });
const answerSSE = obj => sse([
  `data: ${JSON.stringify({ choices: [{ delta: { content: JSON.stringify(obj) } }] })}\n`,
  `data: ${JSON.stringify({ usage: { prompt_tokens: 123, completion_tokens: 45 }, choices: [] })}\n`,
  "data: [DONE]\n",
]);
const ok = (answer = "Yes.") => answerSSE({ answer, quotes: [
  { source: "Alpha", quote: '"we may sell your data"' },
  { source: "Fake", quote: "not in the corpus at all" }] });
const busy = (retryAfter) => new Response("busy", { status: 429,
  headers: retryAfter ? { "Retry-After": String(retryAfter) } : {} });

class Storage {
  constructor() { this.m = new Map(); this.alarmAt = null; }
  async get(k) { return this.m.has(k) ? structuredClone(this.m.get(k)) : undefined; }
  async put(k, v) { this.m.set(k, structuredClone(v)); }
  async delete(k) { return this.m.delete(k); }
  async list({ prefix = "" } = {}) {
    return new Map([...this.m].filter(([k]) => k.startsWith(prefix))
      .sort(([a], [b]) => a < b ? -1 : 1).map(([k, v]) => [k, structuredClone(v)]));
  }
  async getAlarm() { return this.alarmAt; }
  async setAlarm(t) { this.alarmAt = t; }
  async deleteAlarm() { this.alarmAt = null; }
}
function makeApp(over = {}) {
  bodies = [];
  const storage = new Storage(), kvMap = new Map();
  const kv = { m: kvMap,
    async get(k) { return kvMap.get(k) ?? null; },
    async put(k, v) { kvMap.set(k, v); },
    async list({ prefix = "" } = {}) {
      return { keys: [...kvMap.keys()].filter(k => k.startsWith(prefix)).map(name => ({ name })),
               list_complete: true }; } };
  const env = { APP_KIND: "fine-print", CORPUS_ASSET: "/corpus.txt", DAILY_CAP: "10",
    SUBQ_API_KEY: "test-key", JUDGE_CODE: "judge-test", TOOL_CODE: "tool-test",
    HEARTBEAT_MS: "10", RATE_KV: kv,
    ASSETS: { fetch: async () => new Response(CORPUS) }, ...over };
  let obj;
  env.LIVE_ASK_JOBS = { idFromName: n => n, get: () => obj };
  obj = new LiveAskJobs({ storage }, env);
  return { env, storage, kv, obj,
           async alarm() { storage.alarmAt = null; await obj.alarm(); } };
}
const req = (body, path = "/api/live-ask") => new Request("https://x.test" + path, {
  method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
const submit = (app, question, over = {}) =>
  worker.fetch(req({ code: "judge-test", question, ...over }), app.env);
const poll = (app, id) => worker.fetch(req({ job_id: id }, "/api/live-ask-status"), app.env);
const tweak = (app, id, fn) => { const j = app.storage.m.get(`job:${id}`); fn(j); };
const sentContent = i => JSON.parse(bodies[i]).messages[0].content;
// Nothing a reader sees may carry service codes or plumbing words.
const PLUMBING = /subq_|HTTP|\b(429|500|502|503|504)\b|endpoint|secret|JSON|corpus asset|Durable|KV\b/i;
const plain = s => assert.doesNotMatch(String(s), PLUMBING);

test("backoff: capped, jittered within bounds, Retry-After honoured, budget sane", () => {
  assert.equal(busyDelayMs({ attempt: 0, random: () => 0 }), 16000);       // 20s x 0.8
  assert.ok(busyDelayMs({ attempt: 0, random: () => 0.999999 }) <= 24000); // 20s x 1.2
  for (let n = 0; n < 12; n++) {
    const lo = busyDelayMs({ attempt: n, random: () => 0 });
    const hi = busyDelayMs({ attempt: n, random: () => 0.999999 });
    assert.ok(lo <= hi && hi <= BUSY_CAP_MS, `attempt ${n}: ${lo}..${hi} within cap`);
    assert.ok(lo >= Math.min(BUSY_CAP_MS, 20000 * 2 ** n) * 0.8 - 1);
  }
  assert.equal(busyDelayMs({ attempt: 9, random: () => 0.999999 }), BUSY_CAP_MS);
  // Retry-After is a floor, even past the per-wait cap, plus <5s spread.
  assert.equal(busyDelayMs({ attempt: 0, retryAfterMs: 120000, random: () => 0 }), 120000);
  assert.equal(busyDelayMs({ attempt: 0, retryAfterMs: 600000, random: () => 0 }), 600000);
  const spread = busyDelayMs({ attempt: 0, retryAfterMs: 120000, random: () => 0.999999 });
  assert.ok(spread >= 120000 && spread < 125000, `spread ${spread}`);
  assert.equal(retryAfterMs("120"), 120000);
  const now = Date.now();
  assert.ok(Math.abs(retryAfterMs(new Date(now + 90000).toUTCString(), now) - 90000) < 1000);
  assert.equal(retryAfterMs("soon"), null); assert.equal(retryAfterMs(null), null);
  // Worst-case jittered waits for every retry fit inside the total budget.
  let total = 0;
  for (let n = 0; n < BUSY_MAX_RETRIES; n++)
    total += busyDelayMs({ attempt: n, random: () => 0.999999 });
  assert.ok(total <= BUSY_MAX_WAIT_MS, `${total}ms of waits <= ${BUSY_MAX_WAIT_MS}ms budget`);
  assert.equal(BUSY_MAX_WAIT_MS, 30 * 60 * 1000); assert.equal(BUSY_MAX_RETRIES, 8);
});

test("submit, disconnect, poll later: answer saved, quotes checked, text cleared", async () => {
  const app = makeApp();
  subq = () => ok();
  const r = await submit(app, "SENTINELQ who sells data?");
  assert.equal(r.status, 202);
  const j = await r.json();
  assert.equal(j.status, "queued"); assert.equal(j.position, 1); assert.equal(j.ahead, 0);
  assert.match(j.job_id, /^[0-9a-f-]{36}$/);
  assert.equal(bodies.length, 0, "submitting runs no pass on the connection");
  assert.equal((await (await poll(app, j.job_id)).json()).status, "queued");
  await app.alarm(); // the browser is long gone by now; the job is not
  const d = await (await poll(app, j.job_id)).json();
  assert.equal(d.status, "done"); assert.equal(d.answer, "Yes.");
  assert.equal(d.quotes.length, 1); assert.equal(d.dropped, 1); // exact-quote gate intact
  assert.equal(d.usage.prompt_tokens, 123); assert.equal(d.cached, false);
  assert.ok(!("elapsed_seconds" in d) && !("pass_seconds" in d) && !("created_at_ms" in d) && !("next_try_at_ms" in d), "no clocks or durations in receipts");
  const stored = app.storage.m.get(`job:${j.job_id}`);
  assert.equal(stored.question, "", "question text cleared once finished");
  assert.ok(!("code" in stored), "no code stored on a job");
  assert.ok(!logs.join("\n").includes("SENTINELQ"), "question never logged");
  assert.ok(!logs.join("\n").includes("judge-test"), "code never logged");
});

test("question after corpus, and the long prefix is identical every pass", async () => {
  const app = makeApp();
  subq = () => ok();
  for (const q of ["first question?", "second, different question?"]) {
    await submit(app, q); await app.alarm();
  }
  const [a, b] = [sentContent(0), sentContent(1)];
  for (const [c, q] of [[a, "first question?"], [b, "second, different question?"]]) {
    assert.ok(c.indexOf(CORPUS) > 0 && c.indexOf(CORPUS) < c.indexOf(q), "corpus before question");
    assert.ok(c.endsWith(`Question: ${q}\n`));
    assert.equal(c.indexOf(q), c.lastIndexOf(q), "question only in the tail");
  }
  const cut = c => c.slice(0, c.indexOf("===== END OF CORPUS ====="));
  assert.equal(cut(a), cut(b), "instructions + corpus byte-identical");
  assert.equal(JSON.parse(bodies[0]).stream, true);
  assert.equal(JSON.parse(bodies[0]).max_tokens, 65536);
});

test("queue first: two jobs, one pass at a time, plain position while waiting", async () => {
  const app = makeApp();
  let active = 0, most = 0;
  subq = async (opts) => {
    active++; most = Math.max(most, active);
    await sleep(90); active--;
    return ok(opts.body.includes("question one") ? "One." : "Two.");
  };
  const j1 = await (await submit(app, "question one?")).json();
  const j2 = await (await submit(app, "question two?")).json();
  let d2 = await (await poll(app, j2.job_id)).json();
  assert.deepEqual([d2.status, d2.ahead, d2.position], ["queued", 1, 2]);
  app.storage.alarmAt = null;
  const running = app.obj.alarm();
  while (!active) await sleep(5);
  // Polling and submitting stay live mid-pass, and no second pass starts.
  assert.equal((await (await poll(app, j1.job_id)).json()).status, "running");
  d2 = await (await poll(app, j2.job_id)).json();
  assert.deepEqual([d2.status, d2.ahead, d2.position], ["queued", 1, 2]);
  assert.equal(bodies.length, 1);
  await running;
  assert.equal((await (await poll(app, j1.job_id)).json()).answer, "One.");
  assert.equal((await (await poll(app, j2.job_id)).json()).status, "queued");
  assert.ok(app.storage.alarmAt <= Date.now(), "next job re-alarmed, not run in the same alarm");
  await app.alarm();
  assert.equal((await (await poll(app, j2.job_id)).json()).answer, "Two.");
  assert.equal(most, 1, "never two whole-corpus passes at once");
});

test("busy anyway: job stays saved, Retry-After honoured, then succeeds", async () => {
  const app = makeApp();
  let n = 0;
  subq = () => (++n === 1 ? busy(120) : ok("After the wait."));
  const j = await (await submit(app, "busy question?")).json();
  const t0 = Date.now();
  await app.alarm();
  const d = await (await poll(app, j.job_id)).json();
  assert.equal(d.status, "running"); assert.equal(d.waiting_for_capacity, true);
  assert.ok(!("next_try_at_ms" in d), "retry estimate stays inside the object");
  const retryAt = app.storage.alarmAt;
  assert.ok(retryAt >= t0 + 120000 && retryAt < t0 + 126000,
            "retry no earlier than Retry-After, as a later alarm, not a sleep");
  await app.alarm(); // an early alarm must not retry early
  assert.equal(bodies.length, 1);
  assert.equal(app.storage.alarmAt, retryAt);
  tweak(app, j.job_id, x => { x.nextAttemptAt = Date.now() - 1; }); // time passes
  await app.alarm();
  assert.equal((await (await poll(app, j.job_id)).json()).answer, "After the wait.");
  assert.equal(bodies.length, 2);
});

test("busy past the total wait: plain try-later, daily cap not burned", async () => {
  const app = makeApp({ DAILY_CAP: "1", BUSY_RETRY_BASE_MS: "60000", BUSY_MAX_WAIT_MS: "1000" });
  subq = () => busy();
  const j = await (await submit(app, "never gets in?")).json();
  await app.alarm();
  const d = await (await poll(app, j.job_id)).json();
  assert.equal(d.status, "failed"); plain(d.error);
  assert.match(d.error, /try again later/i); assert.match(d.error, /not used one of today's/);
  subq = () => ok("Now it works.");
  const j2 = await submit(app, "a later question?");
  assert.equal(j2.status, 202, "the busy job released the only daily place");
  await app.alarm();
  assert.equal((await (await poll(app, (await j2.clone().json()).job_id)).json()).status, "done");
  const capped = await submit(app, "one too many?");
  assert.equal(capped.status, 429); plain((await capped.json()).error);
});

test("busy retries are bounded in count too", async () => {
  const app = makeApp({ BUSY_RETRY_BASE_MS: "10", BUSY_RETRY_CAP_MS: "10",
                        BUSY_MAX_WAIT_MS: "3600000" });
  subq = () => busy();
  const j = await (await submit(app, "always busy?")).json();
  for (let i = 0; i < BUSY_MAX_RETRIES + 1; i++) {
    tweak(app, j.job_id, x => { if (x.nextAttemptAt) x.nextAttemptAt = Date.now() - 1; });
    await app.alarm();
  }
  assert.equal(bodies.length, BUSY_MAX_RETRIES + 1, "first try plus bounded retries");
  const d = await (await poll(app, j.job_id)).json();
  assert.equal(d.status, "failed"); plain(d.error);
});

test("a failed pass releases the cap, but repeated passes still hit a ceiling", async () => {
  const app = makeApp({ DAILY_CAP: "1" });
  subq = () => new Response("no", { status: 503 });
  for (let i = 0; i < 3; i++) {
    const r = await submit(app, "same unlucky question?");
    assert.equal(r.status, 202, `attempt ${i + 1} accepted`);
    const j = await r.json(); await app.alarm();
    const d = await (await poll(app, j.job_id)).json();
    assert.equal(d.status, "failed"); plain(d.error);
  }
  assert.equal((await submit(app, "same unlucky question?")).status, 429,
               "three passes that reached the model is the ceiling for a cap of one");
});

test("waiting and running questions count toward the cap", async () => {
  const app = makeApp({ DAILY_CAP: "2" });
  subq = () => ok();
  assert.equal((await submit(app, "one?")).status, 202);
  assert.equal((await submit(app, "two?")).status, 202);
  assert.equal((await submit(app, "three?")).status, 429);
  assert.equal((await submit(app, "other code?", { code: "tool-test" })).status, 202,
               "caps are per code label");
});

test("saved answer: exact question again costs no pass and no cap", async () => {
  const app = makeApp({ DAILY_CAP: "1" });
  subq = () => ok("Saved.");
  const j = await (await submit(app, "Who sells data?")).json();
  await app.alarm();
  assert.equal((await (await poll(app, j.job_id)).json()).answer, "Saved.");
  const keys = [...app.kv.m.keys()].filter(k => k.startsWith("answer:"));
  assert.equal(keys.length, 1);
  assert.match(keys[0], /^answer:fine-print:[0-9a-f]{64}$/, "hash key, no question text");
  subq = () => { throw new Error("must not be called"); };
  const again = await (await submit(app, "  who   SELLS data ")).json();
  assert.deepEqual([again.status, again.cached, again.answer], ["done", true, "Saved."]);
  assert.equal(bodies.length, 1, "no second pass, even with the daily cap used");
  app.kv.m.delete(keys[0]); // saved answer not yet visible in KV
  const lag = await (await submit(app, "Who sells data?")).json();
  assert.deepEqual([lag.status, lag.cached], ["done", true], "recent job covers KV lag");
});

test("same question already in line is joined, not duplicated", async () => {
  const app = makeApp();
  subq = () => ok();
  const a = await (await submit(app, "joined question?")).json();
  const b = await (await submit(app, "Joined   question", { code: "tool-test" })).json();
  assert.equal(b.job_id, a.job_id); assert.equal(b.already_asked, true);
  await app.alarm(); await app.alarm();
  assert.equal(bodies.length, 1);
});

test("auth, missing pieces, dead job ids: plain, and no pass runs", async () => {
  const app = makeApp();
  subq = () => { throw new Error("must not be called"); };
  const bad = await submit(app, "q?", { code: "wrong-code" });
  assert.equal(bad.status, 401); plain((await bad.json()).error);
  assert.equal(app.storage.m.size, 0, "no job saved for a bad code");
  assert.equal((await submit(app, "   ")).status, 400);
  const gone = await poll(app, "123e4567-e89b-42d3-a456-426614174000");
  assert.equal(gone.status, 404); plain((await gone.json()).error);
  assert.equal((await poll(app, "not-an-id")).status, 404);
  assert.equal((await worker.fetch(new Request("https://x.test/api/live-ask",
    { method: "POST", body: "{" }), app.env)).status, 400);
  const off = makeApp(); off.env.LIVE_ASK_JOBS = null;
  const r = await submit(off, "q?");
  assert.equal(r.status, 503); plain((await r.json()).error);
  assert.equal((await submit(makeApp({ SUBQ_API_KEY: "" }), "q?")).status, 503);
});

test("documents missing, timeout, unusable answer: plain job failures", async () => {
  let assets = async () => new Response("x", { status: 404 });
  const app = makeApp({ DAILY_CAP: "1", ASSETS: { fetch: (...a) => assets(...a) } });
  subq = () => ok();
  let j = await (await submit(app, "no documents?")).json();
  await app.alarm();
  let d = await (await poll(app, j.job_id)).json();
  assert.equal(d.status, "failed"); plain(d.error); assert.match(d.error, /documents/);
  assets = async () => new Response(CORPUS);
  assert.equal((await submit(app, "no documents?")).status, 202, "cap was not burned");

  for (const [name, handler] of [
    ["timeout", () => { const e = new Error("t"); e.name = "TimeoutError"; throw e; }],
    ["unusable", () => sse([`data: ${JSON.stringify({ choices: [{ delta: { content: "prose, no structure" } }] })}\n`, "data: [DONE]\n"])],
    ["empty", () => sse(["data: [DONE]\n"])],
    ["network", () => { throw new TypeError("fetch failed"); }],
  ]) {
    const a2 = makeApp(); subq = handler;
    j = await (await submit(a2, `${name} question?`)).json();
    await a2.alarm();
    d = await (await poll(a2, j.job_id)).json();
    assert.equal(d.status, "failed", name); plain(d.error);
  }
});

test("an alarm that died mid-pass is retried; finished jobs expire", async () => {
  const app = makeApp();
  subq = () => ok("Recovered.");
  const j = await (await submit(app, "interrupted?")).json();
  tweak(app, j.job_id, x => { x.status = "running"; x.attemptStartedAt = Date.now(); });
  await app.alarm();
  assert.equal((await (await poll(app, j.job_id)).json()).answer, "Recovered.");
  tweak(app, j.job_id, x => { x.finishedAt = Date.now() - 49 * 60 * 60 * 1000; });
  assert.equal((await poll(app, j.job_id)).status, 404);
  assert.ok(!app.storage.m.has(`job:${j.job_id}`), "expired job cleaned up");
});

test("law kind works through the same queue, town in the tail", async () => {
  const app = makeApp({ APP_KIND: "law", CORPUS_ASSET: "/corpus.json" });
  subq = () => answerSSE({ answer: "Town says no.", quotes: [{ source: "Beta", quote: "Beta privacy." }] });
  const j = await (await submit(app, "hens?", { code: "tool-test", town: "Edison" })).json();
  await app.alarm();
  assert.equal((await (await poll(app, j.job_id)).json()).quotes.length, 1);
  const c = sentContent(0);
  assert.match(c, /NJ town-audit/);
  assert.ok(c.endsWith("Question: hens?\nTown: Edison\n"));
});

test("real Fine Print corpus: gunzip + body build in the alarm, measured", async (t) => {
  const gzPath = new URL("../site/corpus.txt.gz", import.meta.url);
  if (!fs.existsSync(gzPath)) return t.skip("corpus asset not present");
  const gz = fs.readFileSync(gzPath);
  const app = makeApp({ CORPUS_ASSET: "/corpus.txt.gz",
                        ASSETS: { fetch: async () => new Response(gz) } });
  subq = () => answerSSE({ answer: "ok", quotes: [] });
  const j = await (await submit(app, "measured question?")).json();
  const t0 = Date.now();
  await app.alarm();
  assert.equal((await (await poll(app, j.job_id)).json()).answer, "ok");
  assert.ok(bodies[0].length > 10_000_000, `body ${bodies[0].length} chars`);
  assert.ok(bodies[0].indexOf("END OF CORPUS") > 10_000_000, "question tail after the corpus");
  t.diagnostic(`real corpus: body=${bodies[0].length} chars alarm=${Date.now() - t0}ms ` +
    `heapUsed=${Math.round(process.memoryUsage().heapUsed / 1048576)}MB`);
});
