"""Revision 2, phase 1: the retrievers and fusion (jev_naics.agents.retrieval; docs/CLASSICAL_AGENTS_PEAS.md). Shadow
only, so these pin what each retriever returns, not a decision."""

import math

import pytest
from jev_naics.agents import retrieval as R
from jev_naics.classical import tree_vote
from jev_naics.db import Hit
from jev_naics.tree import load_tree


def test_reciprocal_rank_fusion_sums_one_over_c_plus_rank() -> None:
    lists = {"a": [("x", 9.0), ("y", 1.0)], "b": [("y", 0.5), ("z", 0.1)]}
    fused = dict(R.reciprocal_rank_fusion(lists, c=10, k=10))
    assert fused["y"] == pytest.approx(1 / 12 + 1 / 11)
    assert fused["x"] == pytest.approx(1 / 11)
    assert fused["z"] == pytest.approx(1 / 12)
    assert [c for c, _ in R.reciprocal_rank_fusion(lists, c=10, k=2)] == ["y", "x"]


def test_fusion_ties_are_broken_by_code_so_the_order_is_deterministic() -> None:
    lists = {"a": [("b", 1.0)], "b": [("a", 1.0)]}
    assert [c for c, _ in R.reciprocal_rank_fusion(lists, c=60, k=5)] == ["a", "b"]


def test_the_classifier_is_a_distribution_over_every_industry() -> None:
    scores = R.classifier_scores("veterinary clinic: we treat dogs and cats and perform animal surgery")
    assert len(scores) == len(load_tree().leaves())
    assert sum(scores.values()) == pytest.approx(1.0)
    assert "541940" in [c for c, _ in R.classifier_retriever("veterinary clinic: we treat dogs and cats", depth=5)]


def test_the_classifier_proposes_nothing_without_a_census_word() -> None:
    assert R.classifier_scores("zzqx blorf") == {}
    assert R.classifier_retriever("zzqx blorf") == []


def test_the_index_retriever_ranks_a_stated_index_entry_first() -> None:
    ranked = R.index_retriever("Animal hospitals")
    assert ranked[0][0] == "541940"
    assert all(s > 0 for _, s in ranked)
    assert [s for _, s in ranked] == sorted((s for _, s in ranked), reverse=True)


def test_the_beam_returns_industries_by_path_probability_within_its_width() -> None:
    tree = load_tree()
    text = "Long-distance trucking of general freight in full truckloads across states"
    ranked = R.hierarchy_retriever(text, width=8)
    assert 0 < len(ranked) <= 8 * 5
    assert all(tree.is_leaf(c) for c, _ in ranked)
    probs = [p for _, p in ranked]
    assert probs == sorted(probs, reverse=True) and all(0 < p <= 1 for p in probs)


def test_a_beam_wide_enough_to_keep_every_node_finds_uniform_cost_searchs_industry() -> None:
    text = "We repair and maintain commercial refrigeration equipment"
    exhaustive = R.hierarchy_retriever(text, width=10_000)
    assert exhaustive[0][0] == tree_vote(text).code
    assert exhaustive[0][1] == pytest.approx(tree_vote(text).probability)


def test_the_vector_retriever_scores_every_industry_by_cosine() -> None:
    ranked = R.vector_retriever("Animal hospitals and veterinary clinics treating dogs and cats", depth=1012)
    assert ranked[0][0] == "541940"
    assert all(0 < s <= 1 + 1e-9 for _, s in ranked)
    assert [s for _, s in ranked] == sorted((s for _, s in ranked), reverse=True)
    assert R.vector_retriever("zzqx blorf") == []


def test_search_keeps_only_real_industries_with_finite_scores() -> None:
    hits = [Hit("541940", "Vets", 0.9, ""), Hit("999999", "Not an industry", 0.8, ""),
            Hit("541940", "Vets", 0.5, ""), Hit("812910", "Pet care", math.nan, "")]
    assert R.search_retriever("x", lambda text, k: hits, 10) == [("541940", 0.9)]


def test_a_search_failure_is_recorded_and_the_other_retrievers_still_propose() -> None:
    def broken(text, k):
        raise RuntimeError("down")

    r = R.retrieve("Animal hospitals and veterinary clinics", searcher=broken, search_k=10)
    assert r.errors == {"search": "RuntimeError"} and "search" not in r.lists
    assert r.fused and r.rank("fused", "541940") is not None
    assert set(r.lists) == set(R.FUSED) - {"search"}


def test_the_closed_list_holds_only_real_industries() -> None:
    leaves = set(load_tree().leaves())
    r = R.retrieve("Bakery making bread and cakes for retail sale", searcher=lambda t, k: [], search_k=10)
    assert r.fused and {c for c, _ in r.fused} <= leaves
    assert len(r.fused) <= R.RETRIEVAL_FUSED_K
