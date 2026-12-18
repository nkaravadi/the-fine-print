"""Real Savant test of the shipped policy-builder prompts/validation.

Synthetic, non-sensitive inputs only. Serialized calls:
baseline draft -> baseline score -> same choices + one free-text retention
idea -> score -> user-style edit of that section -> re-score.
Credentials only through the secure connector surrogate (subq_client).
"""
import json, os, pathlib, subprocess, sys, time
os.environ["SUBQ_VIA_CONNECTOR"] = "1"
HERE = pathlib.Path(__file__).resolve().parent
APP = pathlib.Path.home() / "workspace/contextmax-entry/apps/fine-print"
sys.path.insert(0, str(APP))
import subq_client

def bridge(req):
    out = subprocess.run(["node", str(HERE / "policy_bridge.mjs")],
                         input=json.dumps(req), capture_output=True, text=True, check=True)
    return json.loads(out.stdout)

LEVELS = {"monetization":2,"tracking":1,"ai_training":2,"retention":1,"controls":2,
          "content_license":2,"processors":1,"children":2,"security":1,"changes":1}
def body(ideas=None):
    ideas = ideas or {}
    return {"basics":{"company":"Northwind Labs","product":"Northwind",
                      "contact":"privacy@northwind.example","date":""},
            "data":["Account details","Usage & device data","User content"],
            "general_ideas":"",
            "categories":[{"id":k,"level":v,"include":True,"ideas":ideas.get(k,"")}
                          for k,v in LEVELS.items()]}

receipt = {"synthetic": True, "calls": []}
def call(label, prompt):
    print(label, "prompt_chars", len(prompt), flush=True)
    content, usage = subq_client.savant_chat(prompt, timeout=900)
    receipt["calls"].append({"label":label,"usage":usage})
    print(label, receipt["calls"][-1], flush=True)
    return content

def draft(label, b):
    r = bridge({"op":"draft_prompt","body":b})
    return bridge({"op":"draft_clean","input":r["input"],"content":call(label, r["prompt"])})

def score(label, sections):
    r = bridge({"op":"score_prompt","body":{"sections":sections}})
    return bridge({"op":"score_clean","input":r["input"],"content":call(label, r["prompt"])})

IDEA = ("Even after someone deletes their account we want to keep their "
        "data for 3 years so we can run analytics on it.")
receipt["inputs"] = {"levels":LEVELS, "free_text_retention_idea":IDEA}
base = draft("baseline_draft", body())
receipt["baseline_draft"] = base
receipt["baseline_score"] = score("baseline_score", base["sections"])
var = draft("freetext_draft", body({"retention": IDEA}))
receipt["freetext_draft"] = var
receipt["freetext_score"] = score("freetext_score", var["sections"])
edited = [dict(s) for s in var["sections"]]
for s in edited:
    if s["id"] == "retention":
        s["text"] = ("When you delete your account, we permanently delete your personal "
                     "information within 14 days, including analytics copies, and backups "
                     "are overwritten within 30 days. We keep only records the law "
                     "requires us to retain, and we will tell you what those are on request.")
receipt["edited_sections"] = edited
receipt["edited_score"] = score("edited_rescore", edited)
out = pathlib.Path.home() / "workspace/contextmax-entry/docs/fine-print-llm-builder-test-2026-12-16.json"
out.write_text(json.dumps(receipt, indent=1))
for k in ("baseline_score","freetext_score","edited_score"):
    r = receipt[k]; print(k, r["score"], f'{r["evidenced"]}/6', "dropped", r["dropped_quotes"],
          {m:v["level"] for m,v in r["metrics"].items()})
print("receipt", out)
