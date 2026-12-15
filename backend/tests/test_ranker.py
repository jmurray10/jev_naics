"""Revision 2, phase 2: the ranker (jev_naics.agents.ranker; docs/CLASSICAL_AGENTS_PEAS.md). Pins the features'
definitions and ranges and the ranking's mechanics; the weights' quality is measured in CALIBRATION.md."""

from jev_naics.agents import ranker as K
from jev_naics.agents import retrieval as R

TRUCKING = "Long-distance trucking of general freight in full truckloads across state lines"


def retrieved(text: str) -> R.Retrieval:
    return R.retrieve(text, searcher=lambda t, k: [], search_k=10)


def test_every_candidate_gets_every_feature_in_range() -> None:
    feats = K.features(TRUCKING, retrieved(TRUCKING))
    assert feats
    for x in feats.values():
        assert set(x) == set(K.FEATURES)
        assert x["bias"] == 1.0
        assert -1.0 <= x["classifier"] <= 0.0
        assert all(0.0 <= x[f] <= 1.0 + 1e-9 for f in K.FEATURES if f not in ("classifier", "exclusion"))
        assert x["exclusion"] >= 0.0


def test_sibling_contrast_favours_the_sibling_whose_own_words_the_text_states() -> None:
    feats = K.features(TRUCKING, retrieved(TRUCKING))
    assert "484121" in feats and "484110" in feats  # long-distance truckload and local general freight
    assert feats["484121"]["sibling_contrast"] > feats["484110"]["sibling_contrast"]


def test_rank_orders_by_probability_and_keeps_the_closed_list() -> None:
    r = retrieved(TRUCKING)
    ranked = K.rank(TRUCKING, r)
    assert {x.code for x in ranked} == {c for c, _ in r.fused}
    assert [x.p for x in ranked] == sorted((x.p for x in ranked), reverse=True)
    assert all(0.0 < x.p < 1.0 for x in ranked)


def test_weights_decide_the_order() -> None:
    r = retrieved(TRUCKING)
    last = r.fused[-1][0]
    ranked = K.rank(TRUCKING, r, weights={"rr_fused": -5.0})
    assert ranked[0].code == last


def test_explain_names_the_largest_contributions() -> None:
    r = retrieved(TRUCKING)
    top = K.rank(TRUCKING, r, weights={"rr_fused": 2.0, "sibling_contrast": 1.0})[0]
    parts = K.explain(top, weights={"rr_fused": 2.0, "sibling_contrast": 1.0})
    assert {p["feature"] for p in parts[:2]} <= {"rr_fused", "sibling_contrast"}
    assert abs(parts[0]["contribution"]) >= abs(parts[-1]["contribution"])
