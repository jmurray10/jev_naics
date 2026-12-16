"""The "how the agent decided" strip (js/flow.js): the PEAS loop as five boxes, filled only from the API's
response. The Decide box is the one slot that changes between Jev and Jev off; every other box is the same agent.
Run through node, like labels.js."""

import json
import shutil
import subprocess
from pathlib import Path

import pytest

WEB = Path(__file__).resolve().parents[1]
pytestmark = pytest.mark.skipif(shutil.which("node") is None, reason="node is not installed")

VOTES = {"search": "541940", "index": "541940", "tree": "541940"}


def flow(r, ctx):
    module = (WEB / "js" / "flow.js").resolve().as_uri()
    code = (f"import {{ agentFlow }} from {json.dumps(module)};\n"
            f"console.log(JSON.stringify(agentFlow({json.dumps(r)}, {json.dumps(ctx)})));")
    out = subprocess.run(["node", "--input-type=module", "-e", code], capture_output=True, text=True, encoding="utf-8")
    assert out.returncode == 0, out.stderr
    return json.loads(out.stdout)


def classical(outcome, votes=VOTES, words=("vet", "clinic", "dog", "cat")):
    return {"votes": votes, "specific_words": list(words), "outcome": outcome, "min_specific_words": 3,
            "tree_search": {"expanded": 12, "nodes": 2125, "levels": []}}


def gates(f):
    return [(g["label"].split(" (")[0], g["state"]) for g in f["boxes"][3]["gates"]]


def test_the_strip_is_the_peas_loop_with_only_decide_swappable() -> None:
    r = {"mode": "classical", "gate": "auto_act", "code": "541940", "title": "Veterinary Services", "calls": 0,
         "model": None, "hold_reason": None, "finalists": [{"code": "541940", "source": "search"}] * 3,
         "classical": classical("auto_act")}
    f = flow(r, {"surface": "classify", "words": 12})
    assert [b["key"] for b in f["boxes"]] == ["environment", "sensors", "decide", "gates", "actuator"]
    assert [b["swappable"] for b in f["boxes"]] == [False, False, True, False, False]
    decide = f["boxes"][2]
    assert "no model" in decide["title"] and decide["badge"] == "0 model calls"
    assert decide["lines"] == ["search → 541940", "index → 541940", "tree → 541940"]
    assert all(state == "pass" for _, state in gates(f))
    assert f["boxes"][4]["lines"][0] == "Act: 541940 Veterinary Services" and f["boxes"][4]["tone"] == "act"
    assert f["jev"] is False and "12 words" in " ".join(f["boxes"][0]["lines"])


def test_jev_off_shows_the_gate_that_held_and_marks_later_gates_not_reached() -> None:
    split = {"search": "812910", "index": "541940", "tree": "541940"}
    r = {"mode": "classical", "gate": "hold", "code": None, "title": None, "calls": 0, "hold_reason": "no_consensus",
         "finalists": [], "classical": classical("no_consensus", split)}
    g = gates(flow(r, {"surface": "classify", "words": 8}))
    assert g == [("Search ran", "pass"), ("Industries matched", "pass"), ("At least 3 specific Census words", "pass"),
                 ("All three experts agree", "fail"), ("It covers what the business does", "skip"),
                 ("No Census exclusion rules it out", "skip")]
    vague = flow({**r, "hold_reason": "too_vague", "classical": classical("too_vague", words=("commission",))},
                 {"surface": "classify", "words": 3})
    assert [s for _, s in gates(vague)] == ["pass", "pass", "fail", "skip", "skip", "skip"]
    assert vague["boxes"][3]["gates"][2]["label"].endswith("(1)")
    assert flow(r, {"surface": "classify"})["boxes"][4]["tone"] == "hold"


def test_a_theme_veto_marks_the_theme_gate_not_the_exclusion() -> None:
    c = {**classical("misfit"), "vetoed_by": "theme", "theme": {"text": "install hvac", "words": ["hvac", "install"],
                                                               "coverage": 0.0}}
    r = {"mode": "classical", "gate": "hold", "hold_reason": "misfit", "calls": 0, "finalists": [], "classical": c}
    g = gates(flow(r, {"surface": "classify"}))
    assert g[4] == ('It covers what the business does', "fail") and g[5][1] == "skip"
    assert flow(r, {"surface": "classify"})["boxes"][3]["gates"][4]["label"].endswith('("install hvac")')


def test_with_jev_the_decide_box_is_jev_and_a_hold_names_only_the_gate_that_fired() -> None:
    r = {"mode": "hybrid", "gate": "auto_act", "code": "541940", "title": "Veterinary Services", "probability": 0.97,
         "calls": 1, "model": "jev-1.13.0", "hold_reason": None, "finalists": [{"code": "541940", "source": "search"}]}
    f = flow(r, {"surface": "classify", "words": 12})
    decide = f["boxes"][2]
    assert decide["title"].startswith("Jev picks") and decide["badge"] == "1 Jev call" and f["jev"] is True
    assert "picked 541940 (97%)" in decide["lines"]
    assert all(s == "pass" for _, s in gates(f))
    held = flow({**r, "gate": "hold", "code": None, "hold_reason": "low_probability", "calls": 7},
                {"surface": "classify"})
    states = dict(gates(held))
    # Code does not report the order Jev's gates ran in, so a hold shows the one that fired and nothing else.
    assert list(states.values()).count("fail") == 1 and "pass" not in states.values()
    assert held["boxes"][2]["badge"] == "7 Jev calls"


def test_search_candidates_are_counted_by_their_search_rank() -> None:
    # Search and hybrid finalists carry search_rank and no source; a Jev off tree-only row has no rank.
    r = {"mode": "hybrid", "gate": "auto_act", "code": "541940", "title": "V", "probability": 1.0, "calls": 1,
         "hold_reason": None, "finalists": [{"code": str(i), "search_rank": i, "source": None} for i in range(1, 11)]}
    assert flow(r, {"surface": "classify"})["boxes"][1]["lines"][0] == "Postgres full-text search: 10 candidates"
    off = {"mode": "classical", "gate": "hold", "hold_reason": "no_consensus", "calls": 0, "classical": classical(
        "no_consensus"), "finalists": [{"code": "1", "search_rank": 1, "source": "search"},
                                       {"code": "2", "search_rank": None, "source": "tree"}]}
    assert flow(off, {"surface": "classify"})["boxes"][1]["lines"][0] == "Postgres full-text search: 1 candidate"


def test_the_tree_walk_sensor_is_the_tree_not_search() -> None:
    r = {"mode": "full", "gate": "auto_act", "code": "541940", "title": "V", "probability": 0.9, "calls": 5,
         "hold_reason": None, "finalists": []}
    lines = " ".join(flow(r, {"surface": "classify"})["boxes"][1]["lines"])
    assert "NAICS tree" in lines and "Postgres" not in lines


def test_live_assist_reads_the_status_onto_the_same_strip() -> None:
    r = {"status": "AMBIGUOUS", "calls": 0, "model": None, "naics": None,
         "picklist": {"id": "make_or_resell"}, "classical": classical("no_consensus",
                                                                       {"search": "337110", "index": "444180",
                                                                        "tree": "444180"})}
    f = flow(r, {"surface": "assist", "words": 14})
    assert f["boxes"][4]["lines"][0] == "Ask the pick-list question" and f["boxes"][2]["badge"] == "0 model calls"
    coded = flow({"status": "CODED", "naics": "811192", "naics_title": "Car Washes", "calls": 4, "model": "jev"},
                 {"surface": "assist"})
    assert coded["boxes"][2]["title"].startswith("Jev") and coded["boxes"][4]["lines"][0] == "Show code 811192 Car Washes"
    needs = flow({"status": "NEEDS_INFO", "calls": 1, "model": "jev", "tooltip_id": "states_activity"},
                 {"surface": "assist"})
    assert needs["boxes"][4]["lines"][0] == "Show one fixed tip" and ("Jev's completeness checks pass", "fail") in gates(needs)


def test_nothing_is_drawn_for_an_error_with_no_result() -> None:
    assert flow(None, {"surface": "assist"}) is None
    assert flow({"status": "ERROR", "calls": 0}, {"surface": "assist"})["boxes"][4]["lines"][0] == "Show nothing"


def test_a_reading_shows_as_a_sensor() -> None:
    c = {**classical("auto_act"), "readings": [{"typed": "vet", "read": ["veterinarians", "veterinary"],
                                                "overlap": 8.2, "runner_up": 1.2}]}
    r = {"mode": "classical", "gate": "auto_act", "code": "541940", "title": "V", "calls": 0, "hold_reason": None,
         "finalists": [], "classical": c}
    assert 'read "vet" as veterinarians, veterinary (Lesk)' in flow(r, {"surface": "classify"})["boxes"][1]["lines"]


def test_the_learned_check_shows_in_decide_and_in_the_vote_gate() -> None:
    c = {**classical("no_consensus", {"search": "812910", "index": "541940", "tree": "541940"}),
         "decision": {"candidate": "541940", "probability": 0.26, "bar": 0.65, "vetoed": None}}
    r = {"mode": "classical", "gate": "hold", "hold_reason": "no_consensus", "calls": 0, "finalists": [],
         "classical": c}
    f = flow(r, {"surface": "classify"})
    assert "learned P(right) 0.26 for 541940" in f["boxes"][2]["lines"] and f["boxes"][2]["badge"] == "0 model calls"
    gate = f["boxes"][3]["gates"][3]
    assert gate["label"] == "All three agree, or learned P(right) ≥ 0.65 (P 0.26)" and gate["state"] == "fail"


def test_a_single_expert_run_shows_that_expert_and_its_own_bar() -> None:
    c = {**classical("low_probability"), "single": {"expert": "tree", "candidate": "541940", "confidence": 0.11,
                                                    "bar": 0.25, "measure": "path probability"}}
    r = {"mode": "classical_tree", "gate": "hold", "hold_reason": "low_probability", "calls": 0, "finalists": [],
         "classical": c}
    f = flow(r, {"surface": "classify"})
    assert f["boxes"][2]["title"] == "Decide: the tree expert alone (no model)" and f["boxes"][2]["badge"] == "0 model calls"
    assert gates(f)[3] == ("The tree expert's path probability clears 0.25", "fail")


def test_the_decide_box_names_the_agent_and_its_expected_utility() -> None:
    c = {**classical("auto_act"), "agent": {"name": "panel", "architecture": "utility"},
         "decision": {"candidate": "541940", "probability": 0.82, "bar": 0.6, "vetoed": None,
                      "expected_utility": {"act": 0.55, "hold": 0.0, "u_wrong": -1.5}}}
    r = {"mode": "classical", "gate": "auto_act", "code": "541940", "title": "V", "calls": 0, "hold_reason": None,
         "finalists": [], "classical": c}
    decide = flow(r, {"surface": "classify"})["boxes"][2]
    assert decide["title"] == "Decide: the panel (utility, multi-agent; no model)"
    assert "EU(act) 0.55 vs EU(hold) 0.00" in decide["lines"]
    single = {**classical("low_probability"), "agent": {"name": "tree_walk", "architecture": "goal-based"},
              "single": {"expert": "tree", "candidate": "541940", "confidence": 0.11, "bar": 0.25,
                         "measure": "path probability"}}
    r2 = {**r, "mode": "classical_tree", "gate": "hold", "hold_reason": "low_probability", "classical": single}
    assert flow(r2, {"surface": "classify"})["boxes"][2]["title"] == "Decide: the tree-walk agent alone (goal-based; no model)"


FLOW = {"votes": {}, "specific_words": ["vet", "dog", "cat"], "outcome": "low_probability", "min_specific_words": 3,
        "agent": {"name": "coder", "architecture": "utility"},
        "decision": {"candidate": "541940", "probability": 0.42, "bar": 0.5, "features": {}, "vetoed": None,
                     "expected_utility": {"act": -0.16, "hold": 0.0, "u_wrong": -1.0}},
        "flow": {"trace": [{"node": "reader", "kind": "sensor", "agents": [], "ms": 0.0},
                           {"node": "retrieve", "kind": "parallel",
                            "agents": ["search_retriever", "index_retriever", "vector_retriever"], "ms": 21.5},
                           {"node": "fusion", "kind": "component", "agents": [], "ms": 0.1},
                           {"node": "ranker", "kind": "agent", "agents": ["ranker"], "ms": 9.0},
                           {"node": "coder", "kind": "agent", "agents": ["coder"], "ms": 0.4}],
                 "retrievers": {"search": [{"code": "541940", "score": 0.9}], "index": [], "vector": []},
                 "fused": ["541940", "812910"],
                 "ranked": [{"code": "541940", "title": "Veterinary Services", "p": 0.31,
                             "why": [{"feature": "rel_vector", "contribution": 0.99}]},
                            {"code": "812910", "title": "Pet Care (except Veterinary) Services", "p": 0.12,
                             "why": []}]}}


def test_the_flow_fills_the_decide_slot_with_the_ranker_and_the_coder() -> None:
    r = {"mode": "classical_flow", "gate": "hold", "code": None, "title": None, "calls": 0, "model": None,
         "hold_reason": "low_probability", "finalists": [], "classical": FLOW}
    f = flow(r, {"surface": "classify", "words": 9})
    decide = f["boxes"][2]
    assert decide["title"].startswith("Decide: the flow") and decide["badge"] == "0 model calls"
    assert decide["lines"][:2] == ["1. 541940 (P 31%)", "2. 812910 (P 12%)"]
    assert "coder P(right) 0.42 for 541940" in decide["lines"]
    assert gates(f) == [("Search ran", "pass"), ("Industries matched", "pass"),
                        ("At least 3 specific Census words", "pass"), ("The coder's P(right) ≥ 0.5", "fail")]
    assert "Vector retriever" in " ".join(f["boxes"][1]["lines"])


def test_the_flow_ranking_lists_the_nodes_and_the_ranked_candidates() -> None:
    module = (WEB / "js" / "flow.js").resolve().as_uri()
    code = (f"import {{ flowRanking }} from {json.dumps(module)};\n"
            f"console.log(JSON.stringify(flowRanking({json.dumps(FLOW)})));")
    out = subprocess.run(["node", "--input-type=module", "-e", code], capture_output=True, text=True, encoding="utf-8")
    got = json.loads(out.stdout)
    assert got["nodes"][1] == "retrieve (search_retriever, index_retriever, vector_retriever) · 21.5 ms"
    assert [x["code"] for x in got["ranked"]] == ["541940", "812910"] and got["ranked"][0]["kept"]
    assert got["ranked"][0]["why"] == "rel vector +0.99"


def explain(r, ctx):
    module = (WEB / "js" / "flow.js").resolve().as_uri()
    code = (f"import {{ agentFlow, explainFlow }} from {json.dumps(module)};\n"
            f"console.log(JSON.stringify(explainFlow(agentFlow({json.dumps(r)}, {json.dumps(ctx)}))));")
    out = subprocess.run(["node", "--input-type=module", "-e", code], capture_output=True, text=True, encoding="utf-8")
    assert out.returncode == 0, out.stderr
    return json.loads(out.stdout)


def test_explain_says_what_each_box_is_and_who_fills_the_slot() -> None:
    off = {"mode": "classical_flow", "gate": "hold", "code": None, "title": None, "calls": 0, "model": None,
           "hold_reason": "low_probability", "finalists": [], "classical": FLOW}
    notes = explain(off, {"surface": "classify"})
    assert [n["key"] for n in notes] == ["environment", "sensors", "decide", "gates", "actuator"]
    assert all(n["what"] and n["why"] for n in notes)
    assert "Classical agents fill it" in notes[2]["what"] and "swappable" in notes[2]["term"]
    assert "fail closed" in notes[3]["why"] and "hold" in notes[4]["why"]
    assert notes[3]["gates"][-1] == "a pick the decider is not sure enough of is held"
    on = {"mode": "search", "gate": "auto_act", "code": "541940", "title": "Veterinary Services", "calls": 1,
          "model": "jev", "hold_reason": None, "probability": 0.98, "finalists": [], "classical": None}
    assert explain(on, {"surface": "classify"})[2]["what"].startswith("Jev fills it")
