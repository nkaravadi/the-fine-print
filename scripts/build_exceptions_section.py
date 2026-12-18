#!/usr/bin/env python3
"""Inject exceptions + RAG-ablation + personal-report sections into both HTML files.

Data is embedded trimmed (verified findings + numbers only; full evidence in
exceptions.json / rag_ablation.json). Idempotent: replaces the marked block.
Personal report is local-only JS over existing verified data: no accounts,
no tracking, no network beyond the page's own cached API routes.
"""
import json
import re
from pathlib import Path

APP = Path(__file__).resolve().parent.parent
exc = json.loads((APP / "exceptions.json").read_text(encoding="utf-8"))
abl = json.loads((APP / "rag_ablation.json").read_text(encoding="utf-8")) if (APP / "rag_ablation.json").exists() else None

EXC = {
    "usage": exc["usage"], "totals": exc["totals"], "run": (exc.get("run_at_utc") or "")[:10],
    "answers": [{k: a[k] for k in ("id", "title", "question", "model_synthesis",
                                    "published_claim", "proposed", "findings")}
                | {"candidates": a["deterministic_cross_check"]["candidate_count"],
                   "not_cited": len(a["deterministic_cross_check"]["pattern_candidates_not_cited"])}
                for a in exc["answers"]],
}
ABL = None
if abl and "totals" in abl:
    ABL = {"totals": abl["totals"], "methodology": abl["methodology"],
           "results": [{k: r[k] for k in ("id", "title", "retrieval_ceiling", "vs_whole_corpus")}
                       | {"verified": r["model"]["verified"], "dropped": r["model"]["unsupported_dropped"],
                          "claimed_total": r["model"]["claimed_total_sites"],
                          "claimed_exhaustive": r["model"]["claimed_exhaustive"]}
                       for r in abl["results"]]}

BLOCK = """<!-- BEGIN exceptions-ablation-report (scripts/build_exceptions_section.py) -->
<style>
.exc-grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(320px,100%),1fr));gap:14px}
.exc-card,.rep-card{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:16px;box-shadow:var(--shadow)}
.exc-card blockquote,.rep-card blockquote{font-size:13.5px;line-height:1.45;margin:4px 0}
.exc-find{border-top:1px solid var(--line);padding:8px 0}
.pick-grid{display:flex;flex-wrap:wrap;gap:6px;margin:12px 0}
.pick{border:1px solid var(--line2);background:var(--card);border-radius:999px;padding:6px 12px;cursor:pointer;font-size:13px;color:var(--ink)}
.pick[aria-pressed="true"]{background:var(--accent);color:#fff}
.pick:focus-visible,.rep-btn:focus-visible{outline:3px solid var(--accent);outline-offset:2px}
.rep-btn{border:1px solid var(--line2);background:var(--card);border-radius:8px;padding:9px 14px;cursor:pointer;font-weight:700;color:var(--ink);margin:6px 6px 6px 0}
.abl-wrap,#auditBody,#calibrationTable{overflow-x:auto;max-width:100%}.abl-wrap table{min-width:560px}
@media print{body *{visibility:hidden}#personalReportCard,#personalReportCard *{visibility:visible}
#personalReportCard{position:absolute;left:0;top:0;width:100%}}
</style>
<section class="section" id="exceptions">
  <div class="section-head"><h2 class="serif">The exceptions — the question retrieval can't certify.</h2>
  <p id="excIntro"></p></div>
  <div class="exc-grid" id="excGrid"></div>
</section>
<section class="section" id="ragAblation">
  <div class="section-head"><h2 class="serif">We ran the RAG version too. Here is what it missed.</h2>
  <p id="ablIntro"></p></div>
  <div class="abl-wrap" id="ablBody"></div>
</section>
<section class="section" id="personalReport">
  <div class="section-head"><h2 class="serif">Your fine print report.</h2>
  <p>Pick the services you actually use. Built in your browser from the verified data on this
  page — no account, no tracking, nothing leaves this tab. Scores are Snap model judgments;
  the quotes are the evidence. Not legal advice.</p></div>
  <label class="mono" for="pickSearch">Filter services</label>
  <input id="pickSearch" type="search" placeholder="Type to filter…" style="display:block;width:min(320px,100%);padding:9px;margin:6px 0;border:1px solid var(--line2);border-radius:8px">
  <div class="pick-grid" id="pickGrid" aria-label="Services you use"></div>
  <div id="personalReportCard" aria-live="polite"></div>
</section>
<script>
(function(){
"use strict";
const EXC=__EXC__, ABL=__ABL__;
const e=s=>String(s??"").replace(/[&<>"']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
const $=s=>document.querySelector(s);
let SITES=[],CONTRA=[],PRESET=[];
const nameOf=id=>(SITES.find(s=>s.id===id)||{}).name||id;
const srcOf=f=>{const s=SITES.find(x=>x.id===f.site);const d=s&&(s.docs||[]).find(d=>d.doc===f.doc);return d&&d.source_url;};
function renderExc(){
  const u=EXC.usage||{};
  $("#excIntro").innerHTML=`One additional Savant pass over all 174 documents (${Number(u.prompt_tokens||0).toLocaleString()} prompt tokens, ${e(EXC.run)}), six exception questions: who promises advance notice, a deletion timeline, never to sell, an arbitration opt-out, data export — and the most extreme clauses anywhere. <b>${EXC.totals.verified_displayed}/${EXC.totals.proposed} proposed quotes were raw character-for-character substrings</b> of the cited document; ${EXC.totals.dropped} dropped. Every absence claim was cross-checked by a deterministic pattern search over all documents, and because patterns miss paraphrases, <b>no “only” claim is published</b> — these are cited-and-verified, with the pattern-candidate count shown. Separate from the canonical preset counts (36/37 verified, 35 displayed, 7 contradictions). Full evidence: <span class="mono">exceptions.json</span>.`;
  $("#excGrid").innerHTML=EXC.answers.map(a=>`<article class="exc-card"><h3 class="serif">${e(a.title)}</h3>
    <p class="cite mono">${a.findings.length} cited+verified · ${a.candidates} pattern candidates corpus-wide · ${a.not_cited} candidates not cited</p>
    <p class="plain"><b>Model synthesis:</b> ${e(a.model_synthesis)}</p>
    ${a.findings.map(f=>`<div class="exc-find"><b>${e(nameOf(f.site))}</b> <span class="cite mono">${e(f.doc)} · ✓ raw exact</span>
      <blockquote>“${e(f.quote)}”</blockquote><p class="plain">${e(f.plain)}</p>
      ${srcOf(f)?`<a class="src" href="${e(srcOf(f))}" target="_blank" rel="noopener">source ↗</a>`:""}</div>`).join("")}
    <p class="note">${e(a.published_claim)}</p></article>`).join("");
}
function renderAbl(){
  if(!ABL){$("#ablIntro").textContent="Ablation evidence pending — see rag_ablation.json in the repo.";return;}
  const m=ABL.methodology,t=ABL.totals;
  $("#ablIntro").innerHTML=`Same six questions, same model, same quote gate — but the model saw only the top ${m.k_per_question} TF-IDF chunks (${m.chunk_chars} chars, ${m.overlap_chars} overlap, ${Number(m.total_chunks).toLocaleString()} chunks total, ~60k chars per question: generous, not a strawman). Service recall vs the whole-corpus cited set: <b>${e(t.service_recall)}</b>. Quote recall: <b>${e(t.quote_recall)}</b>. Reference quotes even present in the retrieved chunks: <b>${e(t.reference_quotes_verbatim_in_chunks)}</b>. Retrieval also produced ${t.extra_verified} extra verified findings (counted as extra, not errors — the reference is a capped cited set, not a census) and ${t.retrieval_unsupported_dropped} unsupported quotes the gate dropped.`;
  $("#ablBody").innerHTML=`<table class="audit-table"><thead><tr><th>Question</th><th>Ref sites in chunks</th><th>Ref quotes in chunks</th><th>Service recall</th><th>Quote recall</th><th>Extra verified</th><th>Unsupported</th></tr></thead><tbody>
   ${ABL.results.map(r=>`<tr><td>${e(r.title)}</td><td>${r.retrieval_ceiling.reference_sites_in_chunks}/${r.retrieval_ceiling.reference_sites}</td><td>${r.retrieval_ceiling.reference_quotes_verbatim_in_chunks}/${r.retrieval_ceiling.reference_sites}</td><td>${e(r.vs_whole_corpus.service_recall)}</td><td>${e(r.vs_whole_corpus.quote_recall)}</td><td>${r.vs_whole_corpus.extra_verified_sites_not_in_reference.length}</td><td>${r.dropped}</td></tr>`).join("")}
   </tbody></table><p class="note">${e(m.caveats)} Method, queries, chunks and raw outputs: <span class="mono">rag_ablation.json</span> · <span class="mono">scripts/rag_ablation.py</span>.</p>`;
}
const picked=new Set();
const ACTIONS={sells:"Turn off ad personalisation / “do not sell or share” in privacy settings, and revoke location permission unless the app needs it.",
 arbitration:"Check for an arbitration opt-out window (often 30 days from accepting new terms) and calendar it.",
 autorenew:"Check the renewal date and cancellation path now, before the next charge.",
 license:"Assume anything you upload can be reused under their content license; keep originals you care about elsewhere."};
function renderPicks(){
  const q=($("#pickSearch").value||"").toLowerCase();
  $("#pickGrid").innerHTML=SITES.filter(s=>!q||s.name.toLowerCase().includes(q))
    .map(s=>`<button type="button" class="pick" data-id="${e(s.id)}" aria-pressed="${picked.has(s.id)}">${e(s.name)}${s.score!=null?" · "+s.score:""}</button>`).join("");
  $("#pickGrid").querySelectorAll(".pick").forEach(b=>b.onclick=()=>{
    picked.has(b.dataset.id)?picked.delete(b.dataset.id):picked.add(b.dataset.id);renderPicks();renderReport();});
}
function reportData(){
  const mine=SITES.filter(s=>picked.has(s.id)).sort((a,b)=>(b.score||0)-(a.score||0));
  const clauses=PRESET.filter(f=>picked.has(f.site));
  const exc=EXC.answers.flatMap(a=>a.findings.filter(f=>picked.has(f.site)).map(f=>({...f,cat:a.title,catId:a.id})));
  const contra=CONTRA.filter(c=>picked.has(c.site));
  return {mine,clauses,exc,contra};
}
function summaryText(d){
  if(!d.mine.length)return "";
  const avg=Math.round(d.mine.reduce((x,s)=>x+(s.score||0),0)/d.mine.length);
  return `My fine print report (thefineprint.app): ${d.mine.length} services, average Snap fine-print risk ${avg}/100. Worst: ${d.mine[0].name} (${d.mine[0].score}). ${d.clauses.length} verified preset clauses, ${d.exc.length} verified exception/extreme clauses, ${d.contra.length} self-contradictions in services I use. Every quote substring-verified against the source policy.`;
}
function renderReport(){
  const d=reportData(),box=$("#personalReportCard");
  if(!d.mine.length){box.innerHTML=`<p class="plain">Pick at least one service above — try the ones on your home screen.</p>`;return;}
  const avg=Math.round(d.mine.reduce((x,s)=>x+(s.score||0),0)/d.mine.length);
  const flags=[...new Set(d.mine.flatMap(s=>s.flags||[]))];
  box.innerHTML=`<article class="rep-card"><h3 class="serif">Your fine print: ${d.mine.length} service${d.mine.length>1?"s":""}, average risk ${avg}/100</h3>
   <p class="plain"><b>Worst:</b> ${e(d.mine[0].name)} (${d.mine[0].score}) · <b>Best:</b> ${e(d.mine[d.mine.length-1].name)} (${d.mine[d.mine.length-1].score})</p>
   <p class="plain">${d.mine.map(s=>`${e(s.name)} <b>${s.score??"—"}</b>${(s.flags||[]).length?" ("+e(s.flags.join(", "))+")":""}`).join(" · ")}</p>
   ${d.clauses.length?`<h4>Verified clauses from the preset questions</h4>${d.clauses.map(f=>`<div class="exc-find"><b>${e(nameOf(f.site))}</b> <span class="cite mono">${e(f.question)} · ${e(f.severity||"")}</span><blockquote>“${e(f.quote)}”</blockquote><p class="plain">${e(f.plain)}</p></div>`).join("")}`:`<p class="note">None of your services were cited in the five preset answers — that is a capped sample, not a clean bill of health.</p>`}
   ${d.exc.length?`<h4>Exceptions &amp; extremes in your services</h4>${d.exc.map(f=>`<div class="exc-find"><b>${e(nameOf(f.site))}</b> <span class="cite mono">${e(f.cat)}</span><blockquote>“${e(f.quote)}”</blockquote><p class="plain">${e(f.plain)}</p></div>`).join("")}`:""}
   ${d.contra.length?`<h4>They contradict themselves</h4>${d.contra.map(c=>`<div class="exc-find"><b>${e(nameOf(c.site))}</b> <span class="cite mono">${e(c.topic||"")}</span><blockquote>“${e(c.a.quote)}”</blockquote><blockquote>“${e(c.b.quote)}”</blockquote><p class="plain">${e(c.why||"")}</p>${c.decision_brief?`<p class="plain"><b>Do now:</b> ${e((c.decision_brief.do_now||[]).join(" "))}</p>`:""}</div>`).join("")}`:""}
   <h4>Next actions</h4><ul>${flags.filter(f=>ACTIONS[f]).map(f=>`<li>${e(ACTIONS[f])}</li>`).join("")||"<li>Re-read the linked source policies before renewing anything.</li>"}</ul>
   <p class="note">Author guidance, not legal advice. Policies are snapshots; check the linked source for the current version.</p>
   <button type="button" class="rep-btn" id="repCopy">Copy share summary</button>
   <button type="button" class="rep-btn" id="repShare">Share…</button>
   <button type="button" class="rep-btn" id="repPrint">Print / save card</button>
   <span class="note" id="repMsg" role="status"></span></article>`;
  const txt=summaryText(d);
  $("#repCopy").onclick=async()=>{try{await navigator.clipboard.writeText(txt);$("#repMsg").textContent="Copied.";}catch(_){$("#repMsg").textContent=txt;}};
  $("#repShare").onclick=async()=>{if(navigator.share){try{await navigator.share({title:"My fine print report",text:txt,url:"https://thefineprint.app/#personalReport"});}catch(_){}}
    else{try{await navigator.clipboard.writeText(txt);$("#repMsg").textContent="Share sheet unavailable — summary copied.";}catch(_){$("#repMsg").textContent=txt;}}};
  $("#repPrint").onclick=()=>window.print();
}
async function init(){
  try{SITES=(await (await fetch("/api/sites")).json()).sites||[];}catch(_){}
  try{CONTRA=(await (await fetch("/api/contradictions")).json()).contradictions||[];}catch(_){}
  try{const meta=await (await fetch("/api/meta")).json();
    for(const q of (meta.presets||[])){try{const a=await (await fetch("/api/ask",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({question:q})})).json();
      PRESET.push(...(a.findings||[]).map(f=>({...f,question:q})));}catch(_){}}}catch(_){}
  renderExc();renderAbl();renderPicks();renderReport();
  $("#pickSearch").addEventListener("input",renderPicks);
}
if(document.readyState==="loading")document.addEventListener("DOMContentLoaded",init);else init();
})();
</script>
<!-- END exceptions-ablation-report -->
"""

block = BLOCK.replace("__EXC__", json.dumps(EXC, ensure_ascii=False).replace("</", "<\\/")) \
             .replace("__ABL__", json.dumps(ABL, ensure_ascii=False).replace("</", "<\\/"))

for rel in ("site/index.html", "static/index.html"):
    p = APP / rel
    html = p.read_text(encoding="utf-8")
    html = re.sub(r"<!-- BEGIN exceptions-ablation-report.*?<!-- END exceptions-ablation-report -->\n?",
                  "", html, flags=re.S)
    anchor = '  <section class="section" id="calibration">'
    assert anchor in html, rel
    html = html.replace(anchor, block + "\n" + anchor, 1)
    p.write_text(html, encoding="utf-8")
    print("injected", rel, len(block))
