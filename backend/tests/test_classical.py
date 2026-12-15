"""Jev off (classical.py): three classical experts and a unanimous vote fill the action-selection slot,
no model. The PEAS agent around it is unchanged: a closed candidate set, gates that fail closed, and a
hold that code owns."""

import json
import math

import jev_naics
import pytest
from jev_naics import classical
from jev_naics.classical import (
    EXPERTS,
    classify_classical,
    index_vote,
    knowledge,
    tree_vote,
)
from jev_naics.db import Hit
from jev_naics.env import repo_root
from jev_naics.search_eval import SEARCH_CANDIDATES, saved_searcher
from jev_naics.tree import ROOT, load_tree

VET_TEXT = "Small-animal veterinary clinic offering exams, vaccinations, and surgery for dogs and cats."
CPA_TEXT = ("CPA firm that prepares audited financial statements, tax returns, and bookkeeping for closely held "
            "companies.")


def searcher(codes, ranks=None):
    def search(text, limit):
        return [Hit(code=c, title=f"title {c}", rank=(ranks[i] if ranks else 1.0 / (i + 1)), snippet="…")
                for i, c in enumerate(codes)][:limit]

    return search


def failing(exc):
    def search(text, limit):
        raise exc

    return search


def test_a_unanimous_vote_acts_with_no_model_and_no_invented_scores() -> None:
    r = classify_classical(VET_TEXT, searcher=searcher(["541940", "812910", "621999"]))
    assert (r.gate, r.code, r.hold_reason) == ("auto_act", "541940", None)
    assert r.classical["votes"] == {e: "541940" for e in EXPERTS}
    # No model: the only number is the learned check's P(right), computed by code from its features.
    assert (r.calls, r.model, r.fit_noul, r.underspecified_noul) == (0, None, None, None)
    assert 0 < r.probability < 1 and r.probability == r.classical["decision"]["probability"]
    assert r.path == ["54", "541", "5419", "54194", "541940"]
    assert "all chose 541940" in r.reason
    picked = next(f for f in r.finalists if f["code"] == "541940")
    assert picked["votes"] == ["search", "index", "tree"] and picked["p"] is None and picked["fit"] is None


def test_a_disagreement_holds_for_a_person() -> None:
    # Search ranks pet care first; the index and the tree still name the clinic.
    r = classify_classical(VET_TEXT, searcher=searcher(["812910", "541940", "621999"]))
    assert (r.gate, r.code, r.hold_reason, r.path) == ("hold", None, "no_consensus", [])
    assert r.classical["votes"]["search"] == "812910" and r.classical["votes"]["tree"] == "541940"
    assert "did not all agree" in r.reason and "under the bar" in r.reason


@pytest.mark.parametrize("text", ["Software", "Consulting", "We earn commissions.",
                                  "Professional services for businesses."])
def test_too_few_specific_words_holds_before_any_vote(text) -> None:
    r = classify_classical(text, searcher=searcher(["513210", "518210", "541511"]))
    assert (r.gate, r.hold_reason) == ("hold", "too_vague")


def test_no_search_result_holds_and_unknown_codes_never_reach_the_vote() -> None:
    assert classify_classical(VET_TEXT, searcher=searcher([])).hold_reason == "no_match"
    r = classify_classical(VET_TEXT, searcher=searcher(["999999", "54194"]))  # not industries: dropped
    assert (r.gate, r.hold_reason, r.finalists[:0]) == ("hold", "no_match", [])


def test_one_search_result_acts_only_if_the_learned_check_clears_its_bar() -> None:
    # The index has nothing to compare and abstains; search and the tree agree, so the learned check decides.
    r = classify_classical(VET_TEXT, searcher=searcher(["541940"]))
    d = r.classical["decision"]
    assert r.classical["votes"]["index"] is None and d["candidate"] == "541940"
    assert (r.gate == "auto_act") == (d["probability"] >= d["bar"])


@pytest.mark.parametrize("exc", [RuntimeError("down"), OSError("refused"), LookupError("no saved results")])
def test_a_failed_search_fails_closed(exc) -> None:
    r = classify_classical(VET_TEXT, searcher=failing(exc))
    assert (r.gate, r.code, r.hold_reason) == ("hold", None, "service_error")


@pytest.mark.parametrize("bad", [math.nan, math.inf, -math.inf])
def test_a_non_finite_search_score_fails_closed(bad) -> None:
    r = classify_classical(VET_TEXT, searcher=searcher(["541940", "812910"], ranks=[bad, 0.5]))
    assert (r.gate, r.hold_reason) == ("hold", "service_error")


def test_the_census_exclusion_veto_holds_a_unanimous_pick_the_census_rules_out() -> None:
    r = classify_classical(CPA_TEXT, searcher=saved_searcher())
    assert r.classical["votes"] == {e: "541213" for e in EXPERTS}
    assert (r.gate, r.code, r.hold_reason) == ("hold", None, "misfit")
    assert r.classical["exclusion"]["classified_in"] == "541219"


def test_index_vote_abstains_on_nothing_or_a_tie() -> None:
    assert index_vote({}) is None
    assert index_vote({"541940": 0.0, "812910": 0.0}) is None
    assert index_vote({"541940": 2.0, "812910": 2.0}) is None
    assert index_vote({"541940": 2.0, "812910": 1.0}) == "541940"


def _brute_force(text):
    """Every industry's path probability, edge by edge, with no search at all."""
    tree, k = load_tree(), knowledge()
    words = classical.tokens(text)
    query = classical._unit(__import__("collections").Counter(words), {w: 1.0 for w in words})
    cosine = lambda n: sum(q * k.vectors[n].get(w, 0.0) for w, q in query.items())  # noqa: E731
    probability = {ROOT: 1.0}
    out = {}
    stack = [ROOT]
    while stack:
        node = stack.pop()
        children = tree.children(node)
        if not children:
            out[node] = probability[node]
            continue
        logits = [cosine(c) / classical.CLASSICAL_TREE_TEMPERATURE for c in children]
        top = max(logits)
        z = sum(math.exp(x - top) for x in logits)
        for child, logit in zip(children, logits):
            probability[child] = probability[node] * math.exp(logit - top) / z
            stack.append(child)
    return out


@pytest.mark.parametrize("text", [VET_TEXT, CPA_TEXT, "Long-haul truckload freight trucking for shippers.",
                                  "Neighborhood dry cleaning and laundry drop-off."])
def test_the_tree_search_returns_the_most_probable_industry(text) -> None:
    every = _brute_force(text)
    vote = tree_vote(text)
    assert len(every) == 1012
    assert vote.code == max(every, key=every.get)
    assert vote.probability == pytest.approx(every[vote.code], rel=1e-9)
    assert vote.path[-1] == vote.code and vote.path == tuple(load_tree().path(vote.code))


def test_the_tree_abstains_when_no_word_is_census_text() -> None:
    assert tree_vote("zzqx blorf") is None


def test_the_library_classifies_with_jev_off_and_needs_no_key_or_decider(monkeypatch) -> None:
    monkeypatch.delenv("TYPESAFE_API_KEY", raising=False)
    monkeypatch.setattr(jev_naics, "decider_for", lambda *_: pytest.fail("Jev off must not build a decider"))
    r = jev_naics.classify(VET_TEXT, method="classical", searcher=searcher(["541940", "812910", "621999"]))
    assert (r.gate, r.code, r.calls) == ("auto_act", "541940", 0)


# ---- the dev eval, strict and offline (saved search results, no database, no key) ----------------------

def test_the_dev_eval_matches_its_calibration() -> None:
    from jev_naics.search_eval import ASSIST_CANDIDATES, classical_report

    E = repo_root() / "evals"
    reports = [classical_report(saved_searcher(), E / "full_naics.json"),
               classical_report(saved_searcher(), E / "messy_dev.json"),
               classical_report(saved_searcher(ASSIST_CANDIDATES), E / "assist_dev.json")]
    outcomes = {}
    for report in reports:
        for k, v in report["outcomes"].items():
            outcomes[k] = outcomes.get(k, 0) + v
    missed = [r["id"] for rep in reports for r in rep["cases"] if r["outcome"] == "missed_hold"]
    # CALIBRATION.md, "Jev off": no wrong code. Before the theme check one must-hold was coded (conf-sw); the
    # theme check holds it. The learned decision adds right codes where two experts agree and keeps 0 wrong (24 -> 30
    # right in round 2, 33 in round 3 with the spelling channel; "The learned decision", "Round 3").
    assert outcomes.get("wrong_act", 0) == 0
    assert missed == []
    assert outcomes == {"correct_act": 33, "expected_hold": 20, "unexpected_hold": 28}


def test_the_assist_search_results_are_the_saved_kind() -> None:
    from jev_naics.search_eval import ASSIST_CANDIDATES

    saved = json.loads(ASSIST_CANDIDATES.read_text(encoding="utf-8"))
    base = json.loads(SEARCH_CANDIDATES.read_text(encoding="utf-8"))
    assert {k: v for k, v in saved.items() if k != "results"} == {k: v for k, v in base.items() if k != "results"}
    assert len(saved["results"]) == 30


# ---- the API: mode "classical" ---------------------------------------------------------------------

class _NoJev:
    def judge(self, state, questions):
        raise AssertionError("Jev off must not call a decider")


@pytest.fixture
def api_client():
    from fastapi.testclient import TestClient
    from jev_naics.api.app import (
        app,
        get_full_decider,
        get_hybrid_decider,
        get_search_decider,
        get_searcher,
        get_spelling,
    )
    from test_api import _notes

    def use(codes):
        app.dependency_overrides[get_searcher] = lambda: searcher(codes)

    app.dependency_overrides[get_spelling] = lambda: _notes([])
    for dep in (get_full_decider, get_hybrid_decider, get_search_decider):
        app.dependency_overrides[dep] = lambda: _NoJev()
    use(["541940", "812910", "621999"])
    yield TestClient(app), use
    app.dependency_overrides.clear()


def test_the_api_classifies_with_jev_off(api_client) -> None:
    client, _use = api_client
    res = client.post("/v1/classify", json={"description": VET_TEXT, "mode": "classical"})
    assert res.status_code == 200, res.text
    body = res.json()
    assert (body["mode"], body["gate"], body["code"], body["calls"], body["model"]) == (
        "classical", "auto_act", "541940", 0, None)
    assert 0 < body["probability"] < 1 and body["fit_noul"] is None
    assert body["classical"]["decision"]["candidate"] == "541940"
    assert body["classical"]["votes"] == {"search": "541940", "index": "541940", "tree": "541940"}
    assert body["classical"]["tree_path"][-1] == "541940" and body["classical"]["specific_words"]
    assert body["finalists"][0]["votes"] == ["search", "index", "tree"]
    assert body["finalists"][0]["index_score"] > 0 and body["search_notes"] is not None


def test_the_api_reports_a_jev_off_hold(api_client) -> None:
    client, use = api_client
    use(["812910", "541940", "621999"])
    body = client.post("/v1/classify", json={"description": VET_TEXT, "mode": "classical"}).json()
    assert (body["gate"], body["code"], body["hold_reason"], body["path"]) == ("hold", None, "no_consensus", [])


def test_other_modes_report_no_classical_block(api_client) -> None:
    from jev_naics.api.app import app, get_hybrid_decider
    from test_search_pick import Jev

    client, _use = api_client
    app.dependency_overrides[get_hybrid_decider] = lambda: Jev()
    body = client.post("/v1/classify", json={"description": VET_TEXT, "mode": "hybrid"}).json()
    assert body["classical"] is None and body["code"] == "541940"


# ---- how the tree expert navigated: the uniform-cost search's own record, for the page -----------------

def test_the_tree_search_reports_each_level_it_navigated() -> None:
    vote = tree_vote(VET_TEXT)
    levels = vote.levels
    assert [lv["chosen"] for lv in levels] == list(vote.path)
    assert [lv["level"] for lv in levels] == list(range(1, len(vote.path) + 1))
    tree = load_tree()
    for lv in levels:
        at = lv["expanded"][0]
        assert at["node"] == (ROOT if lv["level"] == 1 else vote.path[lv["level"] - 2])
        assert lv["chosen"] in [o["code"] for o in at["top"]]
        assert sum(o["p"] for o in at["top"]) <= 1 + 1e-9
        assert all(a["p"] >= b["p"] for a, b in zip(at["top"], at["top"][1:]))
        assert len(at["top"]) == min(5, len(tree.children(at["node"])))
        assert len(lv["expanded"]) <= 3
    # The path's probability is the product of the chosen edges, each one the search's own number.
    assert levels[-1]["path_probability"] == pytest.approx(vote.probability, rel=1e-9)
    assert 0 < vote.expanded <= vote.nodes and vote.nodes > 1012


def test_the_classical_result_reports_its_tree_search_and_outcome() -> None:
    r = classify_classical(VET_TEXT, searcher=searcher(["541940", "812910", "621999"]))
    ts = r.classical["tree_search"]
    assert ts["levels"][-1]["chosen"] == "541940" and ts["expanded"] > 0 and ts["nodes"] > 1012
    assert (r.classical["outcome"], r.classical["min_specific_words"]) == ("auto_act", 3)
    held = classify_classical("We earn commissions.", searcher=searcher(["513210", "518210"]))
    assert held.classical["outcome"] == "too_vague"
    assert classify_classical(VET_TEXT, searcher=failing(RuntimeError("x"))).classical["outcome"] == "service_error"


def test_the_api_reports_how_the_tree_expert_navigated(api_client) -> None:
    client, _use = api_client
    c = client.post("/v1/classify", json={"description": VET_TEXT, "mode": "classical"}).json()["classical"]
    assert c["tree_search"]["levels"][-1]["chosen"] == "541940" and c["outcome"] == "auto_act"
    assert c["tree_search"]["levels"][0]["expanded"][0]["node"] == "root" and c["min_specific_words"] == 3


# ---- reading an abbreviation: prefix search over the Census vocabulary, Lesk picks the sense ----------------

def test_an_abbreviation_is_read_as_the_census_word_its_context_points_to() -> None:
    from jev_naics.classical import read_abbreviations

    [vet] = read_abbreviations("vet services for small animals")
    assert vet["typed"] == "vet" and "veterinary" in vet["read"] and "veterans" not in vet["read"]
    assert vet["overlap"] > vet["runner_up"]
    assert [r["read"] for r in read_abbreviations("pharma contract manufacturing")] == [["pharmaceutical"]]


@pytest.mark.parametrize("text", [
    "Help for vet transition to civilian jobs",  # no Census context for any sense: nothing guessed
    "Sit-down restaurant serving dinner",  # sit -> site adds one letter: an inflection, not an abbreviation
    "We install plumbing and maintain the app customers use to book us",  # app: apparatus vs applications, too close
])
def test_no_reading_without_a_clear_abbreviation_and_sense(text) -> None:
    from jev_naics.classical import read_abbreviations

    assert read_abbreviations(text) == []


def test_the_vet_example_codes_once_vet_is_read() -> None:
    text = "vet services for small animals"
    r = classify_classical(text, searcher=searcher(["541940", "311611", "112930"]))
    assert r.classical["readings"][0]["typed"] == "vet" and len(r.classical["specific_words"]) >= 3
    assert (r.gate, r.code) == ("auto_act", "541940")
    seen = []
    classify_classical(text, searcher=lambda t, k: seen.append(t) or [])
    assert seen == ["vet services for small animals veterinarians veterinary"]  # search reads it too


def test_the_expert_weights_are_learned_from_the_dev_evals() -> None:
    from jev_naics.questions import CLASSICAL_EXPERT_WEIGHTS
    from jev_naics.search_eval import (
        ASSIST_CANDIDATES,
        classical_report,
        learn_expert_weights,
    )

    E = repo_root() / "evals"
    reports = [classical_report(saved_searcher(), E / "full_naics.json"),
               classical_report(saved_searcher(), E / "messy_dev.json"),
               classical_report(saved_searcher(ASSIST_CANDIDATES), E / "assist_dev.json")]
    assert learn_expert_weights(*reports) == CLASSICAL_EXPERT_WEIGHTS
    assert max(CLASSICAL_EXPERT_WEIGHTS, key=CLASSICAL_EXPERT_WEIGHTS.get) == "search"


# ---- the theme check: semantic role labeling's split, a fit check the vote cannot give ----------------------

def test_the_theme_is_the_activity_before_its_beneficiary_location_or_manner() -> None:
    from jev_naics.classical import theme_words

    assert theme_words("install hvac for residential houses")[0] == "install hvac"
    assert theme_words("Automated drive-through car wash with vacuum bays")[0] == "Automated drive-through car wash"
    span, words = theme_words("vet services for small animals",
                              [{"typed": "vet", "read": ["veterinary"], "overlap": 1.0, "runner_up": 0.0}])
    assert span == "vet services" and "veterinary" in words


def test_a_unanimous_pick_that_covers_none_of_the_theme_holds_as_misfit() -> None:
    # All three experts read "residential houses" and outvote "hvac": rooming houses, unanimous and wrong.
    r = classify_classical("install hvac for residential houses", searcher=searcher(["721310", "531110", "238220"]))
    assert r.classical["votes"] == {e: "721310" for e in EXPERTS}
    assert (r.gate, r.code, r.hold_reason, r.classical["vetoed_by"]) == ("hold", None, "misfit", "theme")
    assert r.classical["theme"] == {"text": "install hvac", "words": ["hvac", "install"], "coverage": 0.0}
    assert "install hvac" in r.reason


def test_the_vet_example_covers_its_theme() -> None:
    r = classify_classical("vet services for small animals", searcher=searcher(["541940", "311611", "112930"]))
    assert (r.gate, r.code, r.classical["theme"]["coverage"]) == ("auto_act", "541940", 1.0)


@pytest.mark.parametrize("text, theme", [
    ("Giant Eagle Inc: Overview The company operates supermarkets and grocery stores under several banners.",
     "operates supermarkets and grocery stores"),
    ("manufactures, markets, and distributes packaged food products. The products are sold through supermarkets.",
     "manufactures, markets, and distributes packaged food products"),
    ("Acme is a leading provider of commercial roofing services across the Midwest.",
     "is a leading provider of commercial roofing services"),
    ("vet services for small animals", "vet services"),  # no predicate: the first role word ends the theme
])
def test_a_company_profiles_theme_is_found_after_its_activity_predicate(text, theme) -> None:
    from jev_naics.classical import theme_words

    assert theme_words(text)[0] == theme


def test_the_measured_negative_switches_stay_off() -> None:
    from jev_naics.questions import (
        CLASSICAL_HEAD_CHECK,
        CLASSICAL_SPLIT_VIEWS,
        CLASSICAL_THEME_PREDICATES,
    )

    assert (CLASSICAL_THEME_PREDICATES, CLASSICAL_SPLIT_VIEWS, CLASSICAL_HEAD_CHECK) == (1, 0, 0)


# ---- the learned decision: logistic regression on features code computes --------------------------------------

def test_the_learned_check_acts_on_two_agreeing_experts_only_above_its_bar() -> None:
    from jev_naics.classical import DECISION_FEATURES
    from jev_naics.questions import (
        CLASSICAL_ACT_PROBABILITY,
        CLASSICAL_DECISION_WEIGHTS,
    )

    assert set(CLASSICAL_DECISION_WEIGHTS) == set(DECISION_FEATURES)
    r = classify_classical(VET_TEXT, searcher=searcher(["812910", "541940", "621999"]))
    d = r.classical["decision"]
    assert d["candidate"] == "541940" and d["features"]["agree2"] == 1.0  # index and tree outvote search
    assert d["bar"] == CLASSICAL_ACT_PROBABILITY
    assert (r.gate == "auto_act") == (d["probability"] >= CLASSICAL_ACT_PROBABILITY)


def test_the_learned_check_never_overrides_a_fit_veto() -> None:
    r = classify_classical("install hvac for residential houses", searcher=searcher(["721310", "531110", "238220"]))
    assert (r.gate, r.hold_reason, r.classical["decision"]["vetoed"]) == ("hold", "misfit", "theme")


def test_the_learned_weights_reproduce_when_the_data_is_here() -> None:
    import importlib.util
    import sys

    root = repo_root().parent  # repo_root() is backend/; the experiments and .scratch sit beside it
    if not (root / ".scratch" / "exionaics" / "search-tune.json").is_file():
        pytest.skip("ExioNAICS is third-party and local only (.scratch/exionaics); see DATA.md")
    sys.path.insert(0, str(root / "experiments" / "classical"))
    spec = importlib.util.spec_from_file_location("learn", root / "experiments" / "classical" / "learn_decision.py")
    learn = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(learn)
    from jev_naics.questions import (
        CLASSICAL_DECISION_GOLD_WEIGHT,
        CLASSICAL_DECISION_L2,
        CLASSICAL_DECISION_WEIGHTS,
    )

    dev = learn.dev_rows()
    rows = dev + learn.exio_rows("tune")
    gold = [float(CLASSICAL_DECISION_GOLD_WEIGHT)] * len(dev) + [1.0] * (len(rows) - len(dev))
    w = learn.fit([x for x, _, _ in rows], [y for _, y, _ in rows], CLASSICAL_DECISION_L2, weights=gold)
    assert {f: round(v, 4) for f, v in zip(learn.DECISION_FEATURES, w)} == CLASSICAL_DECISION_WEIGHTS


# ---- round 3: the reading's guards and spelling channel, and the software signal ------------------------------

@pytest.mark.parametrize("text, typed, read", [
    ("vetrinary clinc for dogs and cats, vacinations and surgery", "vetrinary", "veterinary"),
    ("Family resturant", "resturant", "restaurants"),
    ("Plumbng and HVAC contracter installing boilers", "plumbng", "plumbing"),
])
def test_a_misspelling_is_read_as_the_census_word_by_edit_distance(text, typed, read) -> None:
    from jev_naics.classical import read_abbreviations

    r = next(x for x in read_abbreviations(text) if x["typed"] == typed)
    assert r["kind"] == "spelling" and read in r["read"]


@pytest.mark.parametrize("text", [
    "Founded in 1990, Acme has since grown to three plants.",  # "since", "three": English words, not typos
    "We run a wastewater treatment plant and sell tabletop games.",  # compounds of two dictionary words
    "A counter-service coffee shop selling espresso drinks.",  # 8 letters: one edit only, so not "express"
    "APX Group Holdings, Inc. provides security devices.",  # company boilerplate
    "Mack trucks and Ann Taylor stores were the clients.",  # names capitalized mid-sentence
])
def test_the_reading_leaves_english_words_compounds_boilerplate_and_names_alone(text) -> None:
    from jev_naics.classical import read_abbreviations

    assert read_abbreviations(text) == []


def test_an_english_word_is_read_as_an_abbreviation_only_with_strong_context() -> None:
    from jev_naics.classical import is_english, read_abbreviations

    assert is_english("vet") and is_english("character")
    assert [r["typed"] for r in read_abbreviations("vet services for small animals")] == ["vet"]
    # In a full company profile an incidental English word ("character") is not read: its sense is a small share.
    profile = ("Founded in 1950, our firm's character and craftsmanship define the custom kitchen cabinets, "
               "countertops and architectural millwork we design, fabricate and install for homeowners, "
               "contractors and builders.")
    assert [r["typed"] for r in read_abbreviations(profile)] == []


def test_edit_distance_is_levenshtein_with_an_early_stop() -> None:
    from jev_naics.classical import edit_distance

    assert edit_distance("clinc", "clinic", 2) == 1 and edit_distance("vetrinary", "veterinary", 2) == 1
    assert edit_distance("abc", "xyz", 1) == 2  # past the cap: cap + 1


def test_the_software_signal_is_reported_and_the_veto_stays_off() -> None:
    from jev_naics.questions import CLASSICAL_SOFTWARE_VETO

    text = "We develop practice-management software for veterinary clinics, with scheduling and records."
    d = classify_classical(text, searcher=searcher(["541940", "513210", "812910"])).classical["decision"]
    assert d["features"]["sw_cue"] == 1.0 and d["features"]["sw_mismatch"] == float(d["candidate"] != "513210")
    assert CLASSICAL_SOFTWARE_VETO == 0  # measured negative on dev and validation (CALIBRATION.md, "Round 3")


# ---- single-expert runs: one classical expert alone, its own measured bar ---------------------------------------

@pytest.mark.parametrize("method, expert", [("classical_tree", "tree"), ("classical_search", "search")])
def test_a_single_expert_run_acts_only_when_its_own_confidence_clears_its_bar(method, expert, monkeypatch) -> None:
    from jev_naics.questions import CLASSICAL_SEARCH_ACT_MARGIN, CLASSICAL_TREE_ACT_PROBABILITY

    monkeypatch.setattr(jev_naics, "decider_for", lambda *_: pytest.fail("a classical run must not build a decider"))
    r = jev_naics.classify(VET_TEXT, method=method, searcher=searcher(["541940", "812910", "621999"]))
    s = r.classical["single"]
    bar = CLASSICAL_TREE_ACT_PROBABILITY if expert == "tree" else CLASSICAL_SEARCH_ACT_MARGIN
    assert (s["expert"], s["bar"], r.calls, r.model) == (expert, bar, 0, None)
    assert s["candidate"] == r.classical["votes"][expert]
    assert (r.gate == "auto_act") == (s["confidence"] >= bar)
    if r.gate == "hold":
        assert r.hold_reason in ("low_probability", "misfit", "no_match")


def test_search_alone_acts_on_a_wide_margin_and_holds_on_a_narrow_one() -> None:
    wide = classify_classical(VET_TEXT, searcher=searcher(["541940", "812910"], ranks=[1.0, 0.2]), expert="search")
    narrow = classify_classical(VET_TEXT, searcher=searcher(["541940", "812910"], ranks=[1.0, 0.9]), expert="search")
    assert (wide.gate, wide.code) == ("auto_act", "541940") and wide.classical["single"]["confidence"] == 0.8
    assert (narrow.gate, narrow.hold_reason) == ("hold", "low_probability")


def test_a_single_expert_run_still_holds_on_the_theme_check() -> None:
    r = classify_classical("install hvac for residential houses",
                           searcher=searcher(["721310", "531110"], ranks=[1.0, 0.1]), expert="search")
    assert (r.gate, r.hold_reason, r.classical["vetoed_by"]) == ("hold", "misfit", "theme")


def test_the_api_runs_every_classical_mode_with_no_model(api_client) -> None:
    client, _use = api_client
    for mode in ("classical", "classical_tree", "classical_search"):
        body = client.post("/v1/classify", json={"description": VET_TEXT, "mode": mode}).json()
        assert (body["mode"], body["calls"], body["model"]) == (mode, 0, None), mode
        assert (body["classical"]["single"] is None) == (mode == "classical")
