// Local test bridge: runs the exact Worker policy functions on stdin JSON,
// so a local real-model test (through the secure connector) tests shipped
// prompts and validation, not a copy. No network, no secrets.
import * as P from "../worker/policy.js";
let s = ""; process.stdin.on("data", d => s += d).on("end", () => {
  const r = JSON.parse(s); let out;
  if (r.op === "draft_prompt") { const input = P.cleanDraftInput(r.body); out = { input, prompt: P.draftPrompt(input) }; }
  else if (r.op === "draft_clean") out = P.cleanDraftOutput(P.parseStructured(r.content), r.input);
  else if (r.op === "score_prompt") { const input = P.cleanScoreInput(r.body); out = { input, prompt: P.scorePrompt(input) }; }
  else if (r.op === "score_clean") out = P.cleanScoreOutput(P.parseStructured(r.content), r.input);
  else throw new Error("unknown op");
  process.stdout.write(JSON.stringify(out));
});
