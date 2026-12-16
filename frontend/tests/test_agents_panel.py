"""The classical agents panel (js/agents.js): each agent's PEAS spec, from GET /v1/agents, as a card. Pure, run
through node like the other page helpers."""

import json
import shutil
import subprocess
from pathlib import Path

import pytest

WEB = Path(__file__).resolve().parents[1]
pytestmark = pytest.mark.skipif(shutil.which("node") is None, reason="node is not installed")

TREE = {"name": "tree_walk", "goal": "Reach the industry by the most probable path.", "architecture": "goal-based",
        "algorithm": "uniform-cost search (best-first on path cost; AIMA 3.4.2)",
        "performance": {"metrics": ["the goal it reaches is the gold industry", "nodes expanded"]},
        "environment": {"type": "fully observable, deterministic", "source": "the NAICS 2022 tree"},
        "sensors": [{"name": "read_description"}], "actuators": [{"name": "propose"}, {"name": "hold"}],
        "thresholds": ["CLASSICAL_TREE_ACT_PROBABILITY"],
        "problem": {"states": "NAICS nodes", "actions": "descend to a child", "goal_test": "the node is an industry"},
        "parts": None, "model": None}


def call(name, *args):
    module = (WEB / "js" / "agents.js").resolve().as_uri()
    code = (f"import * as m from {json.dumps(module)};\n"
            f"console.log(JSON.stringify(m.{name}(...{json.dumps(list(args))})));")
    out = subprocess.run(["node", "--input-type=module", "-e", code], capture_output=True, text=True, encoding="utf-8")
    assert out.returncode == 0, out.stderr
    return json.loads(out.stdout)


def test_an_agent_card_shows_its_peas_spec() -> None:
    card = call("agentCard", TREE)
    assert card["title"] == "Tree-walk agent" and card["badge"] == "goal-based"
    rows = dict(card["rows"])
    assert rows["Goal"] == TREE["goal"] and rows["Algorithm"].startswith("uniform-cost search")
    assert rows["Performance"] == "the goal it reaches is the gold industry · nodes expanded"
    assert rows["Environment"] == "fully observable, deterministic"
    assert rows["Sensors"] == "read_description" and rows["Actuators"] == "propose · hold"
    assert rows["Search problem"] == "states: NAICS nodes · actions: descend to a child · goal test: the node is an industry"


def test_every_agent_has_a_readable_name() -> None:
    for name, title in (("panel", "Panel"), ("search", "Search agent"), ("index", "Index agent"),
                        ("tree_walk", "Tree-walk agent"), ("assist", "Assist agent"), ("learning", "Learning agent")):
        assert call("agentTitle", name) == title


def test_the_agents_are_grouped_into_the_panel_and_the_flow() -> None:
    specs = [{"name": "panel", "group": "panel"}, {"name": "ranker", "group": "flow"},
             {"name": "coder", "group": "flow"}, {"name": "learning"}]
    groups = call("agentGroups", specs)
    assert [g["key"] for g in groups] == ["panel", "flow"]
    assert [s["name"] for s in groups[0]["specs"]] == ["panel", "learning"]
    assert [s["name"] for s in groups[1]["specs"]] == ["ranker", "coder"]
    assert call("agentTitle", "vector_retriever") == "Vector retriever"


def test_an_agent_card_explains_its_architecture() -> None:
    rows = dict(call("agentCard", TREE)["rows"])
    assert rows["Architecture"].startswith("Goal-based: searches for a sequence of actions")
