"""Proxy calibration must stay honest and reproducible from artifacts."""
import importlib.util
import json
from pathlib import Path

APP = Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location("audit", APP / "scripts" / "audit.py")
audit = importlib.util.module_from_spec(spec)
spec.loader.exec_module(audit)


def _pc():
    load = lambda n: json.loads((APP / n).read_text(encoding="utf-8"))
    return audit.proxy_calibration(load("demo_cache.json"),
                                   load("sites_cache.json"),
                                   load("contradictions.json"))


def test_proxy_is_disclosed_not_ground_truth():
    pc = _pc()
    assert pc["is_ground_truth"] is False
    assert "PROXY" in pc["disclosure"]
    # Contradiction accuracy must never be claimed from Snap's own gate.
    assert pc["contradictions"]["accuracy"] is None
    assert pc["contradictions"]["n_verified_pairs"] == 11


def test_risk_proxy_counts_reproduce():
    rv = _pc()["risk_vs_savant_severity"]
    assert rv["n"] == 35 == len(rv["items"])
    assert rv["exact_agree"] == 18
    assert rv["within_one_agree"] == 33
    assert rv["exact_agree_thirds_mapping"] == 18
    assert sum(r["n"] for r in rv["by_risk_confidence_band"]) == 35
    assert sum(sum(c.values()) for c in
               rv["confusion_proxy_rows_snap_cols"].values()) == 35
    for item in rv["items"]:
        assert item["proxy_label"] in ("low", "med", "high")
        assert item["proxy_source"]


def test_gate_and_category_proxy_counts():
    pc = _pc()
    gates = pc["site_gates_vs_verified_evidence"]
    assert gates["n"] == 12 and gates["agree"] == 12
    assert all(i["confidence_band"] == "strong" for i in gates["items"])
    assert pc["category_vs_question_topic"]["agree"] == 35
