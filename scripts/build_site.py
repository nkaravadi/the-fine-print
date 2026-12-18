"""Rebuild site/index.html (and site/assets/*.svg) from this tree only.

Canonical build, vendored 2026-12-16 from fine-print-v2/build.py plus the
former scripts/sync_site.py chrome (manifest/OG meta, access-code live Ask
panel, its client script, service-worker registration). Inputs, all inside
this tree: source/template.html, source/builder-categories.js,
source/make_art.py, data/data_all.json, data/corpus-index.json, and the
precomputed artifacts contradictions.json, demo_cache.json,
exceptions.json, rag_ablation.json, docs/judge-query-evidence.json.

No model calls, no network, and no full corpus texts are read: the page is
built from JSON artifacts plus the corpus *index* (source URLs only), so
the build works whether or not corpus/ full texts and site/corpus.txt.gz
are present. If corpus/fineprint/index.json is present it must match
data/corpus-index.json byte for byte; pass --no-corpus to skip even that
check. See REPRODUCIBILITY.md.

Usage:  python3 scripts/build_site.py [--no-corpus] [--output PATH]
Standard library only. Fails loud (AssertionError) on any count mismatch.
"""
import argparse
import json
import pathlib
import re
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent

# --- Site chrome, verbatim from the former scripts/sync_site.py ---
META = '<link rel="manifest" href="manifest.webmanifest"><meta name="theme-color" content="#0B1026"><meta name="description" content="174 Terms and Privacy documents from 95 companies. Whole-corpus questions in one SubQ Savant context; quotes checked word for word."><meta property="og:title" content="The Fine Print — You agreed to WHAT?"><meta property="og:description" content="174 Terms and Privacy documents from 95 companies, read in one 2,200,526-token census: 8 pledges never to sell your data, 76 no such pledge, 11 silent. Ask a question of all 174 documents — every quote checked word for word."><meta property="og:type" content="website"><meta property="og:url" content="https://thefineprint.app/"><meta property="og:image" content="https://thefineprint.app/og.png"><meta name="twitter:card" content="summary_large_image">'
PANEL = '\n <details class="card" style="margin-top:20px" id="live-ask"><summary><b>Ask a new question</b> (access code required)</summary>\n <p class="mut">One <a class="subq" href="https://subq.ai" target="_blank" rel="noopener">SubQ Savant</a> request reads all 174 documents together. Every quote is checked word for word against the snapshot before it is shown; quotes that fail are dropped and counted.</p>\n <div class="field"><label for="live-q">Question</label><input id="live-q" type="text" maxlength="500" autocomplete="off" style="width:100%" placeholder="Who can terminate my account and forfeit paid balances or rewards?"></div>\n <div class="field"><label for="live-code">Access code</label><input id="live-code" type="password" autocomplete="off" style="width:100%;border:2px solid var(--line);border-radius:14px;padding:11px 13px;background:#fff"></div>\n <button class="btn bghost bsmall" type="button" id="live-go" onclick="runLiveAsk()">Ask Savant</button>\n <div id="live-out" aria-live="polite" style="margin-top:16px"></div></details>\n'
TAIL = r'''<script>
/* Live Ask client: submit and poll, never one long connection.
   POST /api/live-ask {code, question} saves a job and returns its id (or a
   saved answer to that exact question); POST /api/live-ask-status {job_id}
   reports queued / running / done / failed. The job id is kept on this
   device, so reloading, backgrounding or locking the phone resumes the
   same question. The access code is never stored. Panel contract:
   live-q, live-code, live-go, live-out, and runLiveAsk(). */
function escLive(s){return String(s??"").replace(/[&<>"']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]))}
const LIVE_KEY="fine-print-live-question-v1";
let liveJob=null,livePollTimer=null,livePolling=false;
function liveEl(id){return document.getElementById(id)}
function liveSave(){try{if(liveJob)localStorage.setItem(LIVE_KEY,JSON.stringify(liveJob));
  else localStorage.removeItem(LIVE_KEY)}catch(_){}}
function liveLoad(){try{const j=JSON.parse(localStorage.getItem(LIVE_KEY)||"null");
  if(j&&typeof j.id==="string"&&Date.now()-(j.createdAt||0)<48*60*60*1000)return j}catch(_){}
  return null}
function liveStop(){clearTimeout(livePollTimer);
  liveJob=null;liveSave();const b=liveEl("live-go");if(b)b.disabled=false}
function liveWaiting(d,note){
  let head,body;
  if(note==="offline"){head="Connection lost — your question is still saved.";
    body="We will keep checking for your answer."}
  else if(note==="resuming"){head="Picking up your saved question.";
    body="Checking where it has got to."}
  else if(d&&d.status==="queued"){
    head=d.ahead===0?"Your question is next."
      :d.ahead===1?"One question is ahead of yours."
      :d.ahead+" questions are ahead of yours.";
    body="One question is answered at a time, and each one reads all 174 documents."}
  else if(d&&d.waiting_for_capacity){head="Another large request is finishing first.";
    body="Yours is saved and will start on its own. You do not need to ask again."}
  else{head="Reading all 174 documents now.";body="Every quote is checked word for word before it is shown."}
  liveEl("live-out").innerHTML='<p role="status"><b>'+escLive(head)+'</b> '+escLive(body)+'</p>'
    +'<p class="mut">Your question is saved. You can leave this page or lock your phone — '
    +'when you come back, we will pick it up again.</p>';
}
function liveDone(d){
  liveStop();
  const quotes=d.quotes||[];
  liveEl("live-out").innerHTML=
    (d.cached?'<p class="mut"><b>This exact question was already answered,</b> so here is that checked answer — no new reading was needed.</p>':"")
    +'<p style="white-space:pre-wrap">'+escLive(d.answer||"")+'</p>'
    +'<p class="mut">✓ '+quotes.length+' quotes checked word for word · '+(d.dropped??0)+' dropped'
    +(d.usage&&d.usage.prompt_tokens?' · '+Number(d.usage.prompt_tokens).toLocaleString()+' tokens in one pass':"")
    +'</p>'
    +quotes.map(x=>'<blockquote>“'+escLive(x.quote)+'”<br><span class="mut">✓ checked · '
      +escLive(x.source||"")+'</span></blockquote>').join("");
}
function liveFail(m){
  liveStop();
  liveEl("live-out").innerHTML='<div role="alert"><b>That question did not finish.</b><p>'
    +escLive(m)+'</p></div>';
}
async function liveFetch(path,body){
  const stop=new AbortController(),timer=setTimeout(()=>stop.abort(),20000);
  try{
    const r=await fetch(path,{method:"POST",headers:{"Content-Type":"application/json"},
      body:JSON.stringify(body),signal:stop.signal});
    let d=null;try{d=await r.json()}catch(_){}
    return d;
  }finally{clearTimeout(timer)}
}
function liveSchedule(ms){clearTimeout(livePollTimer);livePollTimer=setTimeout(livePoll,ms)}
async function livePoll(){
  if(!liveJob||livePolling)return;
  livePolling=true;
  let d=null;
  try{d=await liveFetch("/api/live-ask-status",{job_id:liveJob.id})}
  catch(_){livePolling=false;if(liveJob){liveWaiting(null,"offline");liveSchedule(8000)}return}
  livePolling=false;
  if(!liveJob)return;
  if(!d){liveWaiting(null,"offline");liveSchedule(10000);return}
  if(d.status==="done"&&typeof d.answer==="string")return liveDone(d);
  if(d.status==="failed")return liveFail(d.error||"Please try again.");
  if(d.status==="queued"||d.status==="running"){
    liveWaiting(d);liveSchedule(5000);return}
  liveFail(d.error||"We could not find that question any more. Please ask it again.");
}
async function runLiveAsk(){
  const q=liveEl("live-q").value.trim(),code=liveEl("live-code").value;
  const out=liveEl("live-out"),btn=liveEl("live-go");
  if(!q||!code){out.innerHTML="<p><b>Enter a question and the access code first.</b></p>";return}
  btn.disabled=true;
  out.innerHTML='<p role="status"><b>Saving your question…</b></p>';
  let d=null;
  try{d=await liveFetch("/api/live-ask",{code,question:q})}
  catch(_){return liveFail("Your question could not be sent. Check your connection and try again.")}
  if(!d)return liveFail("Live questions are not available right now. Please try again later.");
  if(d.error)return liveFail(d.error);
  if(d.status==="done"&&typeof d.answer==="string")return liveDone(d);
  if(!d.job_id)return liveFail("Live questions are not available right now. Please try again later.");
  liveJob={id:d.job_id,question:q,createdAt:Date.now()};
  liveSave();liveWaiting(d);liveSchedule(3000);
}
document.addEventListener("visibilitychange",()=>{if(!document.hidden&&liveJob)livePoll()});
(function(){
  const j=liveLoad();if(!j)return;
  liveJob=j;
  const q=liveEl("live-q");if(q&&!q.value&&j.question)q.value=j.question;
  const panel=liveEl("live-ask");if(panel)panel.open=true;
  const btn=liveEl("live-go");if(btn)btn.disabled=true;
  liveWaiting(null,"resuming");livePoll();
})();
if("serviceWorker" in navigator && location.protocol.startsWith("http")) navigator.serviceWorker.register("sw.js").catch(()=>{});
</script>
'''
ASK_SLOT = "__ASK_PANEL__"


def load(rel):
    return json.loads((ROOT / rel).read_text(encoding="utf-8"))


def build(no_corpus=False):
    subprocess.run([sys.executable, str(ROOT / "source" / "make_art.py")], check=True)

    if not no_corpus:
        live_index = ROOT / "corpus" / "fineprint" / "index.json"
        if live_index.exists():
            assert live_index.read_bytes() == (ROOT / "data" / "corpus-index.json").read_bytes(), \
                "corpus/fineprint/index.json differs from data/corpus-index.json"

    data = load("data/data_all.json")
    # verify leaderboard provenance printed on the page
    assert len(data["batches"]) in (8, 9), len(data["batches"])
    _orig = data["batches"][:8]
    _repair = data["batches"][8] if len(data["batches"]) == 9 else None
    assert sum(b["usage"]["prompt_tokens"] for b in _orig) == 2059546
    assert sum(b["verification"]["verified"] for b in _orig) == 464
    assert sum(b["verification"]["dropped"] for b in _orig) == 18
    if _repair:
        assert "repair" in _repair.get("note", "") and \
            _repair["verification"]["verified"] + _repair["verification"]["dropped"] == 18
    _cmp_scored = sum(1 for m in data["sites"].values() for v in m.values() if v["level"] is not None)
    _cmp_unknown = sum(1 for m in data["sites"].values() for v in m.values()
                       if v["level"] is None and v.get("applicability") == "unknown")
    _cmp_na = sum(1 for m in data["sites"].values() for v in m.values()
                  if v["level"] is None and v.get("applicability") != "unknown")
    _cmp_companies = sum(1 for m in data["sites"].values()
                         if any(v["level"] is not None for v in m.values()))
    _rv = _repair["verification"]["verified"] if _repair else 0
    _rt = _repair["usage"]["prompt_tokens"] if _repair else 0
    assert _cmp_scored == 458 + _rv and _cmp_unknown == 108 - _rv, (_cmp_scored, _cmp_unknown, _rv)
    CMP = {"__CMP_SCORED__": str(_cmp_scored), "__CMP_COMPANIES__": str(_cmp_companies),
     "__CMP_PROVENANCE__": (f"Company scores were read in batches: {_cmp_scored} metrics from eight Savant batches plus a quote check ({2059546+_rt:,} prompt tokens in total). A checked quote means the exact words are in the policy; the label beside it is the model’s reading. Filling every unknown in the 86-company default view the worst or best way still leaves Signal first (81–94). Read the clauses first; the overall score is only a guide." if _repair else
       "458 metrics from eight Savant batches (2,059,546 prompt tokens in total)."),
     "__CMP_RECEIPTS__": (f"The leaderboard was read separately: {_cmp_scored} metrics from eight Savant batches (2,059,546 prompt tokens), plus a {_rt:,}-token check that confirmed {_rv} of the 18 quotes that first failed; {_cmp_unknown} unknown, 4 not applicable; {464+_rv} quotes checked word for word, {18-_rv} left out, and 6 labels changed to unknown after a second review." if _repair else
       "The leaderboard was read separately: 458 metrics from eight Savant batches (2,059,546 prompt tokens); 108 unknown, 4 not applicable; 464 quotes checked word for word, 18 left out, and 6 labels changed to unknown after a second review.")}
    data = {k: data[k] for k in ("sites", "names", "docs", "categories")}

    # source URLs from the corpus index (slug, doc_type) -> source_url
    idx = load("data/corpus-index.json")
    documents = sum(1 for d in idx["documents"] if d.get("status") == "ok")
    urls = {(d["slug"], d["doc_type"]): d["source_url"]
            for d in idx["documents"] if d.get("source_url")}

    def finding(f):
        return {"site": f["site"], "doc": f.get("doc"), "section": f.get("section"),
          "plain": f.get("plain"), "quote": f.get("quote"),
          "match": (f.get("verification") or {}).get("match_type"),
          "snap_risk": (f.get("snap") or {}).get("risk_score"),
          "source_url": urls.get((f["site"], f.get("doc")))}

    craw = load("contradictions.json")
    assert craw["usage"]["prompt_tokens"] == 2199211 and \
        (craw["proposed"], craw["verified"], craw["published"]) == (13, 11, 7)
    contra = []
    for c in craw["contradictions"]:
        item = {k: c[k] for k in ("site", "topic", "why")}
        item["snap_band"] = (c.get("snap") or {}).get("confidence_band")
        item["snap_p"] = (c.get("snap") or {}).get("genuine_conflict_probability")
        for x in ("a", "b"):
            item[x] = {k: c[x].get(k) for k in ("plain", "quote", "source_url", "doc", "section")}
        contra.append(item)

    funnel = {"dropped": craw["dropped_unverified"],
              "rejected": [{"site": x["site"], "topic": x["topic"], "band": "rejected",
                            "p": x["genuine_conflict_probability"]}
                           for x in craw["snap_rejected"]]}
    assert len(funnel["dropped"]) == 2 and len(funnel["rejected"]) == 4
    assert sum(1 for c in contra if c["snap_band"] == "borderline") == 1

    cen = load("data/census.json")
    assert cen["pass"]["usage"]["prompt_tokens"] == 2200526
    assert cen["pass"]["attempt"] == 3
    assert len(cen["attempts"]) == 2 and len(cen["rows"]) == 95
    assert cen["model_counts"] == {"silent_on_data_sale": 12, "no_such_pledge_found": 76,
                                   "pledges_not_to_sell": 7}
    assert cen["final_counts_model_plus_audit"] == {"silent_on_data_sale": 11,
        "no_such_pledge_found": 76, "pledges_not_to_sell": 8}
    assert sorted(cen["audit_corrections"]) == ["bank-of-america", "wikipedia"]
    assert cen["quotes"]["pledges_not_to_sell"]["verified_raw_exact"] == 7
    assert len(cen["quotes"]["no_such_pledge_found"]["unverified"]) == 5
    assert cen["retrieval_vs_corrected"]["pledge_sites_in_chunks"] == []
    assert len(cen["retrieval_vs_corrected"]["corrected_pledge_sites"]) == 8
    census = []
    for r in cen["rows"]:
        audit = "audit_label" in r
        census.append({"site": r["site"], "final": r["final_label"], "model": r["model_label"],
          "quote": r.get("audit_quote") if audit else r.get("quote"),
          "doc": r.get("audit_doc") if audit else r.get("doc"),
          "status": "verified" if audit else r["quote_status"],
          "audit": audit, "audit_note": r.get("audit_note")})
    assert len({r["site"] for r in census}) == 95

    demo = load("demo_cache.json")
    toks = [a["usage"]["prompt_tokens"] for a in demo["answers"].values()]
    assert (min(toks), max(toks)) == (2284942, 2284948), toks
    asks = []
    for q, a in demo["answers"].items():
        asks.append({"q": q, "title": a["title"], "verdict": a["verdict"],
          "tokens": a["usage"]["prompt_tokens"],
          "findings": [finding(f) for f in a["findings"]]})

    # recorded novel question (not a preset, not live)
    n = load("docs/judge-query-evidence.json")
    assert n["usage"]["prompt_tokens"] == 2199057 and \
        n["verification"] == {"total": 8, "verified": 8, "dropped": 0, "by_match_type": {"exact": 8}}
    asks.append({"q": n["question"], "title": n["title"], "verdict": n["verdict"],
      "tokens": n["usage"]["prompt_tokens"],
      "kind": "8/8 quotes exact",
      "findings": [finding(f) for f in n["kept_findings"]]})

    # verify exceptions + ablation numbers printed on the page (data itself is copy, checked here)
    e = load("exceptions.json")
    assert e["usage"]["prompt_tokens"] == 2199506 and \
        e["totals"] == {"proposed": 61, "verified_displayed": 60, "dropped": 1}
    r = load("rag_ablation.json")
    assert r["totals"] == {"service_recall": "25/60", "quote_recall": "18/60",
      "reference_quotes_verbatim_in_chunks": "27/60", "retrieval_verified": 50,
      "retrieval_unsupported_dropped": 0, "extra_verified": 25, "prompt_tokens_total": 75571}
    assert r["methodology"]["k_per_question"] == 40 and r["methodology"]["total_chunks"] == 8042

    cats_src = (ROOT / "source" / "builder-categories.js").read_text(encoding="utf-8")
    cats = re.search(r"const CATS=\[.*?\}\];", cats_src, re.S).group(0)
    html = (ROOT / "source" / "template.html").read_text(encoding="utf-8")
    for k, v in [("__DATA__", json.dumps(data, separators=(",", ":"))),
                ("__CONTRA__", json.dumps(contra, separators=(",", ":"))),
                ("__ASKS__", json.dumps(asks, separators=(",", ":"))),
                ("__CENSUS__", json.dumps(census, separators=(",", ":"))),
                ("__FUNNEL__", json.dumps(funnel, separators=(",", ":"))), ("__CATS__", cats)]:
        assert k in html, k
        html = html.replace(k, v)

    # sanity: preserved numbers, checked before anything is written
    scored = sum(1 for s in data["sites"].values() for v in s.values() if v["level"] is not None)
    assert scored == _cmp_scored, scored
    missing_urls = [(f["site"], f["doc"]) for a in asks for f in a["findings"] if not f["source_url"]]
    expected = {"companies": 95, "documents": 174, "scored_metrics": 473,
                "unknown": 93, "not_applicable": 4, "companies_scored": 94,
                "quotes_verified": 479, "quotes_dropped": 3,
                "contradictions": 7, "ask_cards": 6, "missing_source_urls": 0,
                "census_rows": 95, "census_pledges": 8, "census_no_pledge": 76, "census_silent": 11}
    actual = {"companies": len(data["names"]), "documents": documents,
              "scored_metrics": scored, "unknown": _cmp_unknown,
              "not_applicable": _cmp_na, "companies_scored": _cmp_companies,
              "quotes_verified": 464 + _rv, "quotes_dropped": 18 - _rv,
              "contradictions": len(contra), "ask_cards": len(asks),
              "missing_source_urls": len(missing_urls), "census_rows": len(census),
              "census_pledges": sum(r["final"] == "pledges_not_to_sell" for r in census),
              "census_no_pledge": sum(r["final"] == "no_such_pledge_found" for r in census),
              "census_silent": sum(r["final"] == "silent_on_data_sale" for r in census)}
    assert actual == expected, f"count mismatch: actual={actual} expected={expected} missing={missing_urls}"
    assert scored + _cmp_unknown + _cmp_na == 570
    for k, v in CMP.items():
        assert k in html, k
        html = html.replace(k, v)

    # site chrome (former sync_site.py step, same replacements, same order);
    # the live Ask panel now sits in its own Ask view at the ASK_SLOT marker
    assert "live-ask" not in html and ASK_SLOT in html
    html = html.replace("<style>", META + "<style>", 1)
    html = html.replace(ASK_SLOT, PANEL, 1)
    html = html.replace("</body></html>", TAIL + "</body></html>", 1)
    return html, actual


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--no-corpus", action="store_true",
                    help="skip the corpus-index byte check (build never reads full texts)")
    ap.add_argument("--output", default=str(ROOT / "site" / "index.html"),
                    help="where to write the built page (default site/index.html)")
    args = ap.parse_args()
    html, counts = build(no_corpus=args.no_corpus)
    out = pathlib.Path(args.output)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(html, encoding="utf-8")
    print("assertions OK:", " ".join(f"{k}={v}" for k, v in counts.items()))
    print(f"built {out} {len(html.encode('utf-8'))} bytes")


if __name__ == "__main__":
    main()
