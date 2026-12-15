"""Run all (js/runs.js): every run on one description, side by side, and a badge that says whether Jev was used. The
badge reads the response's own `calls` and `model`, so it shows what happened, not what the button promised. Run
through node, like labels.js."""

import json
import shutil
import subprocess
from pathlib import Path

import pytest

WEB = Path(__file__).resolve().parents[1]
pytestmark = pytest.mark.skipif(shutil.which("node") is None, reason="node is not installed")


def call(name, *args):
    module = (WEB / "js" / "runs.js").resolve().as_uri()
    code = (f"import * as m from {json.dumps(module)};\n"
            f"const v = m.{name}; console.log(JSON.stringify(typeof v === 'function' ? v(...{json.dumps(list(args))}) : v));")
    out = subprocess.run(["node", "--input-type=module", "-e", code], capture_output=True, text=True, encoding="utf-8")
    assert out.returncode == 0, out.stderr
    return json.loads(out.stdout)


def test_the_runs_are_three_with_jev_and_three_without() -> None:
    runs = call("RUNS")
    assert [(r["mode"], r["jev"]) for r in runs] == [
        ("hybrid", True), ("search", True), ("full", True),
        ("classical", False), ("classical_tree", False), ("classical_search", False)]
    assert all(call("isClassical", r["mode"]) == (not r["jev"]) for r in runs)


def test_the_badge_reports_what_the_response_says_happened() -> None:
    assert call("jevBadge", {"calls": 5, "model": "jev-1.13.0"}) == {"kind": "jev", "text": "Jev: 5 calls"}
    assert call("jevBadge", {"calls": 1, "model": "jev-1.13.0"}) == {"kind": "jev", "text": "Jev: 1 call"}
    assert call("jevBadge", {"calls": 0, "model": None}) == {"kind": "off", "text": "No model: 0 calls"}
    # A reply that names a model counts as Jev used even with no calls counted (fail toward "used").
    assert call("jevBadge", {"calls": 0, "model": "jev"})["kind"] == "jev"


def test_the_summary_says_how_many_agree_and_whether_a_model_was_needed() -> None:
    rows = [
        {"mode": "hybrid", "jev": True, "result": {"gate": "auto_act", "code": "541940", "calls": 1, "model": "jev"}},
        {"mode": "search", "jev": True, "result": {"gate": "auto_act", "code": "541940", "calls": 1, "model": "jev"}},
        {"mode": "full", "jev": True, "result": {"gate": "auto_act", "code": "812910", "calls": 5, "model": "jev"}},
        {"mode": "classical", "jev": False, "result": {"gate": "auto_act", "code": "541940", "calls": 0, "model": None}},
        {"mode": "classical_tree", "jev": False, "result": {"gate": "hold", "code": None, "calls": 0, "model": None}},
        {"mode": "classical_search", "jev": False, "error": "needs a TypeSafe key"},
    ]
    s = call("runSummary", rows)
    assert s == "3 of 6 runs agree on 541940 (1 without a model) · 1 other code · 1 held · 1 could not run"
    assert call("runSummary", [rows[4]]) == "No run coded it · 1 held"
