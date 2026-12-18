import json,pathlib,sys
sys.path.insert(0,str(pathlib.Path.home()/'workspace/contextmax-entry/fine-print-integrated/scripts'))
# reuse functions by importing would rerun test; instead exec only header
src=(pathlib.Path.home()/'workspace/contextmax-entry/fine-print-integrated/scripts/policy_real_test.py').read_text()
head=src.split('IDEA =')[0]
g={'__file__':str(pathlib.Path.home()/'workspace/contextmax-entry/fine-print-integrated/scripts/policy_real_test.py')}; exec(head,g)
IDEA=("Even after someone deletes their account we want to keep their "
      "data for 3 years so we can run analytics on it.")
var=g['draft']("freetext_draft_v2", g['body']({"retention": IDEA}))
g['receipt']["freetext_draft_v2"]=var
g['receipt']["freetext_score_v2"]=g['score']("freetext_score_v2", var["sections"])
out=pathlib.Path.home()/'workspace/contextmax-entry/docs/fine-print-llm-builder-test2-2026-12-16.json'
out.write_text(json.dumps(g['receipt'],indent=1))
r=g['receipt']["freetext_score_v2"]; print(r["score"],r["evidenced"],r["dropped_quotes"],{m:v["level"] for m,v in r["metrics"].items()})
print([s for s in var['sections'] if s['id']=='retention'][0]['text'])
print(var['conflicts'],var['ideas_handling'])
