// Mocked tests for the live Ask client script (the TAIL string in
// scripts/build_site.py) -- a fake page, fake storage, fake network, no
// real codes. Run: node --test worker/client.test.mjs
import test from "node:test";
import assert from "node:assert";
import vm from "node:vm";
import { execFileSync } from "node:child_process";

const tail = JSON.parse(execFileSync("python3", ["-c", `
import ast, json, pathlib
tree = ast.parse(pathlib.Path("scripts/build_site.py").read_text())
print(json.dumps(next(ast.literal_eval(n.value) for n in tree.body
  if isinstance(n, ast.Assign) and getattr(n.targets[0], "id", "") == "TAIL")))
`], { cwd: new URL("..", import.meta.url), encoding: "utf8" }));
const script = tail.replace(/^<script>\n/, "").replace(/<\/script>\n?$/, "");
const sleep = ms => new Promise(r => setTimeout(r, ms));
const PLUMBING = /subq_|HTTP|\b(429|500|502|503|504)\b|endpoint|Failed to fetch|server-side/i;

// replies: one entry per fetch, an object to return as JSON, an Error to
// throw, or null for a reply that is not JSON at all.
function page(replies, saved = null) {
  const els = {};
  for (const id of ["live-q", "live-code", "live-go", "live-out", "live-ask"])
    els[id] = { value: "", innerHTML: "", textContent: "", disabled: false, open: false };
  const store = new Map(saved ? [["fine-print-live-question-v1", JSON.stringify(saved)]] : []);
  const calls = [], timers = [];
  const ctx = {
    console, AbortController, Date, JSON, Math, Number, String,
    document: { hidden: false, getElementById: id => els[id] || null,
                addEventListener: () => {} },
    localStorage: { getItem: k => store.get(k) ?? null,
                    setItem: (k, v) => store.set(k, v),
                    removeItem: k => store.delete(k) },
    navigator: {}, location: { protocol: "https:" },
    setTimeout: (fn, ms) => { timers.push({ fn, ms }); return timers.length; },
    clearTimeout: () => {}, setInterval: () => 1, clearInterval: () => {},
    fetch: async (path, opts) => {
      calls.push({ path, body: JSON.parse(opts.body) });
      const r = replies.shift();
      if (r instanceof Error) throw r;
      return { json: async () => { if (r === null) throw new Error("not json"); return r; } };
    },
  };
  vm.createContext(ctx);
  vm.runInContext(script, ctx);
  return { ctx, els, store, calls, timers,
           out: () => els["live-out"].innerHTML };
}
const ID = "123e4567-e89b-42d3-a456-426614174000";

test("submit saves the job, shows the line, poll delivers the answer", async () => {
  const p = page([
    { status: "queued", job_id: ID, ahead: 2, position: 3 },
    { status: "running", job_id: ID, ahead: 0, waiting_for_capacity: false },
    { status: "done", job_id: ID, cached: false, answer: "Alpha may sell it.",
      quotes: [{ source: "Alpha", quote: "we may sell your data" }], dropped: 1,
      usage: { prompt_tokens: 2053520 } },
  ]);
  p.els["live-q"].value = "Who sells data?";
  p.els["live-code"].value = "dummy-code";
  await p.ctx.runLiveAsk();
  assert.match(p.out(), /2 questions are ahead of yours/);
  assert.match(p.out(), /lock your phone/);
  const saved = JSON.parse(p.store.get("fine-print-live-question-v1"));
  assert.equal(saved.id, ID);
  assert.ok(!JSON.stringify(saved).includes("dummy-code"), "code never stored");
  assert.equal(p.els["live-go"].disabled, true);
  await p.ctx.livePoll();
  assert.match(p.out(), /Reading all 174 documents now/);
  await p.ctx.livePoll();
  assert.match(p.out(), /Alpha may sell it/);
  assert.match(p.out(), /1 quotes checked word for word · 1 dropped/);
  assert.match(p.out(), /2,053,520 tokens in one pass/);
  assert.doesNotMatch(p.out(), /seconds|minutes|so far|reading</);
  assert.equal(p.store.size, 0, "finished job forgotten on this device");
  assert.equal(p.els["live-go"].disabled, false);
  assert.doesNotMatch(p.out(), PLUMBING);
});

test("reload resumes the saved question without the code", async () => {
  const p = page(
    [{ status: "running", job_id: ID, ahead: 0, waiting_for_capacity: true }],
    { id: ID, question: "Who sells data?", createdAt: Date.now() - 60000 });
  await sleep(20); // the resume poll runs on load
  assert.equal(p.els["live-ask"].open, true);
  assert.equal(p.els["live-q"].value, "Who sells data?");
  assert.equal(p.calls[0].path, "/api/live-ask-status");
  assert.deepEqual(Object.keys(p.calls[0].body), ["job_id"], "polling sends no code");
  assert.match(p.out(), /Another large request is finishing first/);
  assert.match(p.out(), /will start on its own/);
  assert.doesNotMatch(p.out(), /minutes|seconds|so far/);
  assert.doesNotMatch(p.out(), PLUMBING);
});

test("a lost connection keeps the job and keeps checking", async () => {
  const p = page([new Error("Failed to fetch"), null,
                  { status: "failed", job_id: ID,
                    error: "The service stayed busy with other large requests, so this question could not be answered this time. Please try again later." }],
    { id: ID, question: "q?", createdAt: Date.now() });
  await sleep(20);
  assert.match(p.out(), /Connection lost — your question is still saved/);
  assert.doesNotMatch(p.out(), PLUMBING);
  assert.equal(p.store.size, 1, "job kept through the outage");
  await p.ctx.livePoll(); // a reply that is not JSON: still not a failure
  assert.equal(p.store.size, 1);
  await p.ctx.livePoll();
  assert.match(p.out(), /stayed busy/);
  assert.equal(p.store.size, 0);
  assert.equal(p.els["live-go"].disabled, false);
});

test("saved answer and plain failures on submit", async () => {
  let p = page([{ status: "done", cached: true, answer: "Already known.",
                  quotes: [], dropped: 0, usage: { prompt_tokens: 10 } }]);
  p.els["live-q"].value = "q?"; p.els["live-code"].value = "dummy";
  await p.ctx.runLiveAsk();
  assert.match(p.out(), /exact question was already answered/);
  assert.match(p.out(), /Already known/);
  for (const reply of [{ error: "That access code was not accepted. Check it and try again." },
                       null, new Error("Failed to fetch")]) {
    p = page([reply]);
    p.els["live-q"].value = "q?"; p.els["live-code"].value = "dummy";
    await p.ctx.runLiveAsk();
    assert.match(p.out(), /did not finish/);
    assert.doesNotMatch(p.out(), PLUMBING);
    assert.equal(p.els["live-go"].disabled, false);
  }
  p = page([]);
  await p.ctx.runLiveAsk();
  assert.match(p.out(), /Enter a question and the access code first/);
});
