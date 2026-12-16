"""Revision 2, phase 3: the coder and the orchestrator (jev_naics.agents.coder, jev_naics.agents.pipeline;
docs/CLASSICAL_AGENTS_PEAS.md). The flow is a comparison run (expert="flow", mode classical_flow); revision 1's panel
stays Jev off's decider until the flow holds the dev sets' must-hold cases."""

import math

import pytest
from jev_naics.agents import coder as D
from jev_naics.agents import pipeline as F
from jev_naics.agents import ranker as K
from jev_naics.agents import retrieval as R
from jev_naics.agents.peas import load_classical_agent
from jev_naics.classical import classify_classical
from jev_naics.db import Hit
from jev_naics.search_data import load_search_data

VET = "Veterinary clinic: we examine, vaccinate, and perform surgery on dogs and cats"


def vet_search(text, k):
    return [Hit("541940", "Veterinary Services", 0.9, ""), Hit("812910", "Pet Care (except Veterinary) Services",
                                                                0.4, "")]


def test_the_pipeline_config_names_each_node_and_every_agent_has_a_peas_config() -> None:
    nodes = F.load_pipeline()
    assert [n.name for n in nodes] == ["reader", "retrieve", "fusion", "ranker", "coder"]
    assert [n.kind for n in nodes] == ["sensor", "parallel", "component", "agent", "agent"]
    for n in nodes:
        for agent in n.agents:
            assert load_classical_agent(agent, check_paths=True).name == agent
    assert F.retrievers(nodes[1]) == R.FUSED


def test_a_pipeline_config_that_is_not_the_flow_is_refused(tmp_path) -> None:
    bad = tmp_path / "pipeline.yaml"
    bad.write_text("system: {pattern: routing, nodes: []}\n")
    with pytest.raises(F.FlowError):
        F.load_pipeline(bad)


def test_the_checks_between_nodes_refuse_what_the_next_node_may_not_take() -> None:
    data = load_search_data()
    with pytest.raises(F.FlowError):
        F.check_retrieval(R.Retrieval("t", {"search": [("999999", 1.0)]}, []), ("search",), data)
    with pytest.raises(F.FlowError):
        F.check_retrieval(R.Retrieval("t", {"search": [("541940", math.nan)]}, []), ("search",), data)
    with pytest.raises(F.FlowError):
        F.check_fusion(R.Retrieval("t", {"search": [("541940", 1.0)]}, [("812910", 0.1)]), data)
    r = R.Retrieval("t", {"search": [("541940", 1.0)]}, [("541940", 0.1)])
    with pytest.raises(F.FlowError):
        F.check_ranked([K.Ranked("541940", 1.5, {})], r)
    with pytest.raises(F.FlowError):
        F.check_decision(D.Decision("812910", True, 0.9, 0.5, {}, {}), [K.Ranked("541940", 0.5, {})])


def test_the_coder_acts_at_the_bar_and_holds_under_it() -> None:
    r = R.retrieve(VET, searcher=vet_search, search_k=10)
    ranked = K.rank(VET, r)
    words = ["dog", "cat", "surgery", "veterinary"]
    x = D.confidence_features(ranked, words)
    assert set(x) == set(D.CONFIDENCE_FEATURES)
    p = D.probability(x)
    assert D.decide(ranked, words, bar=p).act
    held = D.decide(ranked, words, bar=min(0.99, p + 0.05))
    assert not held.act and held.code == ranked[0].code and held.shortlist[0]["code"] == ranked[0].code
    assert held.expected_utility["act"] < held.expected_utility["hold"]


def test_the_coder_fails_closed_on_a_probability_that_is_not_a_number(monkeypatch) -> None:
    r = R.retrieve(VET, searcher=vet_search, search_k=10)
    monkeypatch.setattr(D, "probability", lambda x, weights=None: math.nan)
    d = D.decide(K.rank(VET, r), ["dog"], bar=0.0)
    assert not d.act and d.probability == 0.0
    assert not D.decide([], ["dog"]).act


def test_the_flow_reports_each_node() -> None:
    r = classify_classical(VET, searcher=vet_search, expert="flow")
    c = r.classical
    assert c["agent"] == {"name": "coder", "architecture": "utility"}
    assert [s["node"] for s in c["flow"]["trace"]] == ["reader", "retrieve", "fusion", "ranker", "coder"]
    assert c["flow"]["ranked"][0]["code"] == c["decision"]["candidate"]
    assert r.calls == 0 and r.model is None
    if r.gate == "hold":
        assert r.hold_reason == "low_probability" and c["decision"]["candidate"] in r.reason


def test_a_search_failure_holds_closed() -> None:
    def broken(text, k):
        raise RuntimeError("down")

    r = classify_classical(VET, searcher=broken, expert="flow")
    assert r.gate == "hold" and r.hold_reason == "service_error"


def test_vague_text_holds_before_the_ranker() -> None:
    r = classify_classical("We help.", searcher=lambda t, k: [Hit("541611", "Consulting", 0.1, "")], expert="flow")
    assert r.hold_reason in ("too_vague", "no_match")
    assert [s["node"] for s in r.classical["flow"]["trace"]][-1] in ("fusion", "retrieve")


def test_the_panel_is_still_jev_offs_default() -> None:
    for r in (classify_classical(VET, searcher=vet_search), classify_classical(VET, searcher=vet_search,
                                                                              expert="panel")):
        assert r.classical["agent"]["name"] == "panel" and "flow" not in r.classical



def test_the_problem_generator_picks_the_cases_nearest_the_bar_across_sectors() -> None:
    from jev_naics.agents.learning import cases_to_label

    cases = [{"id": "a", "code": "484121", "p": 0.51}, {"id": "b", "code": "484122", "p": 0.49},
             {"id": "c", "code": "541940", "p": 0.60}, {"id": "d", "code": "541211", "p": 0.95},
             {"id": "e", "code": "484110", "p": float("nan")}, {"id": "f", "code": None, "p": 0.5}]
    batch = cases_to_label(cases, bar=0.5, n=3)
    assert [c["id"] for c in batch] == ["a", "c", "b"]  # nearest first, then round robin over sectors 48 and 54
    assert cases_to_label(cases, bar=0.5, n=3) == batch  # deterministic
    assert {c["id"] for c in cases_to_label(cases, bar=0.5, n=10)} == {"a", "b", "c", "d"}  # no NaN, no pick: skipped


def test_without_the_vectors_the_flow_holds_closed(monkeypatch) -> None:
    from jev_naics import vectors

    def missing():
        raise vectors.VectorsUnavailable("no vectors")

    monkeypatch.setattr(vectors, "load_embedder", missing)
    vectors.industry_matrix.cache_clear()
    r = classify_classical(VET, searcher=vet_search, expert="flow")
    assert r.gate == "hold" and r.hold_reason == "service_error" and "dense" in r.reason


def test_the_dense_retriever_ranks_every_industry_by_cosine() -> None:
    ranked = R.dense_retriever(VET, depth=1012)
    assert len(ranked) > 10 and all(0 < s <= 1 + 1e-6 for _, s in ranked)
    assert [s for _, s in ranked] == sorted((s for _, s in ranked), reverse=True)
    assert set(c for c, _ in ranked) <= set(load_search_data().industries)
