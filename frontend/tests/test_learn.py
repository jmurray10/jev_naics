"""The Learn tab (js/learn.js; docs/specs/2026-12-15-learn-ui-design.md). Its lessons' numbers must be in the docs
they cite, its guided steps must be page examples, and the side-by-side lines are computed from the two responses."""

import json
import shutil
import subprocess
from pathlib import Path

import pytest

WEB = Path(__file__).resolve().parents[1]
ROOT = WEB.parent
pytestmark = pytest.mark.skipif(shutil.which("node") is None, reason="node is not installed")


def call(name, *args):
    module = (WEB / "js" / "learn.js").resolve().as_uri()
    target = f"m.{name}(...{json.dumps(list(args))})" if args else f"m.{name}"
    code = f"import * as m from {json.dumps(module)};\nconsole.log(JSON.stringify({target}));"
    out = subprocess.run(["node", "--input-type=module", "-e", code], capture_output=True, text=True, encoding="utf-8")
    assert out.returncode == 0, out.stderr
    return json.loads(out.stdout)


def test_every_lesson_number_is_in_the_doc_it_cites() -> None:
    for lesson in call("LESSONS"):
        text = (ROOT / lesson["source"]).read_text(encoding="utf-8")
        assert all(n in lesson["text"] and n in text for n in lesson["numbers"]), lesson["title"]


def test_every_guided_step_is_a_page_example() -> None:
    ids = {c["id"] for c in json.loads((ROOT / "backend" / "evals" / "full_naics.json").read_text(encoding="utf-8"))}
    steps = call("STEPS")
    assert len(steps) == 5 and all(s["id"] in ids and s["teaches"] for s in steps)


def test_the_agent_figure_covers_every_peas_part() -> None:
    assert [p["key"] for p in call("PARTS")] == ["performance", "environment", "sensors", "decide", "gates", "actuator"]


def test_architectures_group_the_real_agents() -> None:
    specs = [{"name": "panel", "architecture": "utility", "group": "panel", "goal": "g"},
             {"name": "coder", "architecture": "utility", "group": "flow", "goal": "g"},
             {"name": "tree_walk", "architecture": "goal-based", "goal": "g"}]
    groups = call("architectureGroups", specs)
    assert [g["arch"] for g in groups] == ["goal-based", "utility"]
    assert [a["title"] for a in groups[1]["agents"]] == ["Panel", "Coder"]
    assert groups[1]["note"].startswith("Utility-based")


def row(code, rank):
    return {"code": code, "search_rank": rank, "p": None}


JEV = {"gate": "auto_act", "code": "484121", "probability": 1.0, "hold_reason": None,
       "finalists": [row("484121", 1), row("484122", 2)]}
PANEL_HELD = {"gate": "hold", "code": None, "hold_reason": "misfit", "finalists": [row("484121", 1), row("484122", 2)],
              "classical": {"decision": {"candidate": "484121"}}}


def test_when_both_choose_the_code_and_only_jev_acts_the_line_names_the_models_judgment() -> None:
    got = call("compareRuns", JEV, PANEL_HELD, {"gold": "484121", "offLabel": "Jev off (the panel)"})
    lines = got["lines"]
    assert lines[0].startswith("The same agent on both sides")
    assert "Both decided over the same 2 candidates" in lines[1]
    assert "Both chose 484121. Jev off (the panel) held it (misfit); Jev coded it (P 1.00)" in lines[2]
    assert got["verdicts"] == {"on": "right", "off": "held · pick right"}


def test_agreement_and_holds_and_a_missing_key_are_each_said_plainly() -> None:
    both = call("compareRuns", JEV, {**JEV}, {})
    assert "Both coded 484121. Here the design alone was enough." in both["lines"]
    held = {"gate": "hold", "code": None, "hold_reason": "too_vague", "finalists": []}
    assert any(l.startswith("Both held") for l in call("compareRuns", held, held, {"mustHold": True})["lines"])
    nokey = call("compareRuns", {"error": "no recorded answer"}, PANEL_HELD, {})
    assert any("runs only where the API has a key" in l for l in nokey["lines"])
    assert not call("compareRuns", JEV, PANEL_HELD, {})["verdicts"]  # typed text: nothing about right or wrong
