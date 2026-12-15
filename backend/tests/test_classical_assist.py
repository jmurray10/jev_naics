"""Jev off on the Live assist tab (classical.assess_classical, POST /v1/classical/assist): the same meter,
tooltip, and pick-list as the assist, filled from the three classical experts' vote. No model, no call, no
probability: the status comes from the vote, the meter's partial level from the codes the experts named."""

import pytest
from jev_naics.assist import TOOLTIPS
from jev_naics.classical import EXPERTS, assess_classical, classical_assist
from jev_naics.full import FullResult
from jev_naics.search_eval import ASSIST_CANDIDATES, saved_searcher
from test_classical import VET_TEXT, failing, searcher


def held(reason, votes, rows=()):
    return FullResult(gate="hold", code=None, title=None, probability=None, path_score=None, path=[],
                      hold_reason=reason, reason="why", finalists=[dict(r) for r in rows], calls=0,
                      classical={"votes": votes, "specific_words": ["a", "b", "c"], "tree_path": [],
                                 "tree_probability": None, "exclusion": None})


def row(code, n, votes=()):
    return {"code": code, "title": f"t {code}", "p": None, "fit": None, "path_score": None, "search_rank": n,
            "search_score": 1.0, "source": "search", "index_score": 0.0, "votes": list(votes)}


def test_a_unanimous_vote_is_coded_with_no_call_and_no_score() -> None:
    r = assess_classical(VET_TEXT, searcher=searcher(["541940", "812910", "621999"]))
    assert (r.status, r.naics, r.level, r.naics_partial) == ("CODED", "541940", 6, "541940")
    assert (r.calls, r.model, r.checks, r.sector, r.tooltip_id, r.picklist) == (0, None, None, None, None, None)
    assert r.candidates[0]["code"] == "541940" and all(c["p"] is None for c in r.candidates)
    assert r.classical["votes"] == {e: "541940" for e in EXPERTS}


@pytest.mark.parametrize("text", ["We earn commissions.", "Professional services for businesses.", "Software"])
def test_too_few_specific_words_needs_info_and_never_shows_a_code(text) -> None:
    r = assess_classical(text, searcher=searcher(["513210", "518210", "541511"]))
    assert (r.status, r.naics, r.naics_partial, r.level, r.tooltip_id) == (
        "NEEDS_INFO", None, None, None, "states_activity")


def test_no_search_result_needs_info() -> None:
    r = assess_classical(VET_TEXT, searcher=searcher([]))
    assert (r.status, r.naics, r.tooltip_id) == ("NEEDS_INFO", None, "states_activity")


def test_a_failed_search_is_an_error_and_shows_nothing() -> None:
    r = assess_classical(VET_TEXT, searcher=failing(RuntimeError("down")))
    assert (r.status, r.naics, r.naics_partial, r.tooltip_id) == ("ERROR", None, None, None)


def test_disagreeing_experts_in_one_industry_group_place_it_at_that_group() -> None:
    votes = {"search": "541211", "index": "541213", "tree": "541219"}
    r = classical_assist(held("no_consensus", votes, [row("541211", 1, ["search"]), row("541213", 2, ["index"]),
                                                      row("541219", 3, ["tree"])]))
    assert (r.status, r.naics, r.naics_partial, r.level) == ("PARTIAL", None, "5412", 4)
    assert r.partial_title and r.tooltip_id == "states_activity"


def test_experts_that_do_not_share_a_sector_need_more_information() -> None:
    votes = {"search": "311811", "index": "561730", "tree": "541211"}
    r = classical_assist(held("no_consensus", votes, [row(c, n, [e]) for n, (e, c) in enumerate(votes.items(), 1)]))
    assert (r.status, r.naics, r.naics_partial, r.level, r.tooltip_id) == (
        "NEEDS_INFO", None, None, None, "states_activity")


def test_two_votes_in_one_sector_place_the_sector() -> None:
    votes = {"search": "541211", "index": None, "tree": "541940"}
    r = classical_assist(held("no_consensus", votes, [row("541211", 1, ["search"]), row("541940", 2, ["tree"])]))
    assert (r.status, r.naics_partial, r.level) == ("PARTIAL", "54", 2)


def test_one_vote_alone_places_nothing() -> None:
    r = classical_assist(held("no_consensus", {"search": "541940", "index": None, "tree": None}, [row("541940", 1)]))
    assert (r.status, r.naics_partial, r.level) == ("PARTIAL", None, None)


def test_experts_split_on_a_commonly_confused_pair_get_its_pick_list() -> None:
    votes = {"search": "541511", "index": "513210", "tree": "541511"}
    r = classical_assist(held("no_consensus", votes, [row("541511", 1, ["search", "tree"]),
                                                      row("513210", 2, ["index"])]))
    assert (r.status, r.naics, r.picklist["id"]) == ("AMBIGUOUS", None, "541511_513210")


def test_experts_split_between_making_and_reselling_get_the_trade_question() -> None:
    votes = {"search": "337110", "index": "423310", "tree": "337110"}
    r = classical_assist(held("no_consensus", votes, [row("337110", 1, ["search", "tree"]),
                                                      row("423310", 2, ["index"])]))
    assert (r.status, r.picklist["id"]) == ("AMBIGUOUS", "make_or_resell")
    assert {o["code"] for o in r.picklist["options"]} == {"337110", "423310"}


def test_a_census_veto_is_partial_with_no_code() -> None:
    r = classical_assist(held("misfit", {e: "541213" for e in EXPERTS}, [row("541213", 1, list(EXPERTS))]))
    assert (r.status, r.naics, r.naics_partial, r.tooltip_id) == ("PARTIAL", None, None, "states_activity")


def test_every_tooltip_is_fixed_copy() -> None:
    for text in ("We earn commissions.", VET_TEXT):
        r = assess_classical(text, searcher=searcher(["812910", "541940", "621999"]))
        assert r.tooltip_id is None or r.tooltip == TOOLTIPS[r.tooltip_id]


# ---- the assist dev set, strict and offline (saved search results) ------------------------------------

def test_the_assist_dev_set_matches_its_measurement() -> None:
    from jev_naics.search_eval import classical_assist_report

    report = classical_assist_report(saved_searcher(ASSIST_CANDIDATES))
    # CALIBRATION.md, "Jev off on Live assist": revenue and generic text never get a code.
    vague = {r["id"]: r for r in report["cases"] if r["kind"] in ("revenue", "generic")}
    assert [i for i, r in vague.items() if r["naics"] or r["status"] == "CODED"] == []
    # One revenue-only text lands in Finance at sector level: search and the index both named 522320.
    assert [i for i, r in vague.items() if r["status"] != "NEEDS_INFO"] == ["rev-transaction"]
    assert vague["rev-transaction"]["partial"] == "52"
    assert [r["id"] for r in report["cases"] if r["naics"] and r["status"] != "CODED"] == []
    assert report["wrong"] == []  # conf-sw: all three named insurance agencies; the theme check holds it
    cabinets = next(r for r in report["cases"] if r["id"] == "ok-cabinets")
    assert (cabinets["status"], cabinets["picklist"]) == ("AMBIGUOUS", "make_or_resell")
    dental = next(r for r in report["cases"] if r["id"] == "ok-dental")
    assert (dental["status"], dental["naics"]) == ("CODED", "621210")  # two experts agree; the learned check acts
    assert report["statuses"] == MEASURED


# Measured 2026-12-14 (CALIBRATION.md, "Jev off on Live assist"): expected status -> Jev off's status.
# With the reading and the experts' pick-list: ok-dental moved from PARTIAL to the pick-list, 621210 first. With
# the theme check, conf-sw is no longer coded: the theme pick-list offers Software Publishers. With the learned
# decision (round 2), ok-dental is coded 621210. Round 3: ok-hvac and ok-coffee coded right, and ok-saas gets the
# software-or-service question offering 513210: 9 of 11 clear cases coded right (Jev's assist: 8), the other two on
# a pick-list that offers the right code, 0 wrong.
MEASURED = {"NEEDS_INFO->NEEDS_INFO": 13, "NEEDS_INFO->PARTIAL": 1, "CODED->CODED": 9,
            "CODED->AMBIGUOUS": 2, "AMBIGUOUS_OR_PARTIAL->NEEDS_INFO": 2,
            "AMBIGUOUS_OR_PARTIAL->AMBIGUOUS": 1, "NEEDS_INFO_OR_PARTIAL->NEEDS_INFO": 1,
            "NEEDS_INFO_OR_PARTIAL->PARTIAL": 1}


# ---- the API --------------------------------------------------------------------------------------------

@pytest.fixture
def client():
    from fastapi.testclient import TestClient
    from jev_naics.api.app import app, get_assist_decider, get_searcher

    class NoJev:
        def judge(self, state, questions):
            raise AssertionError("Jev off must not call a decider")

    def use(codes):
        app.dependency_overrides[get_searcher] = lambda: searcher(codes)

    app.dependency_overrides[get_assist_decider] = lambda: NoJev()
    use(["541940", "812910", "621999"])
    yield TestClient(app), use
    app.dependency_overrides.clear()


def test_the_classical_assist_endpoint_codes_with_no_model(client) -> None:
    c, _use = client
    res = c.post("/v1/classical/assist", json={"description": VET_TEXT})
    assert res.status_code == 200, res.text
    body = res.json()
    assert (body["status"], body["naics"], body["level"], body["calls"], body["model"]) == (
        "CODED", "541940", 6, 0, None)
    assert body["checks"] is None and body["sector"] is None
    assert body["classical"]["votes"] == {e: "541940" for e in EXPERTS}
    assert body["candidates"][0]["votes"] == list(EXPERTS)


def test_the_classical_assist_endpoint_reports_a_disagreement(client) -> None:
    c, use = client
    use(["812910", "541940", "621999"])
    body = c.post("/v1/classical/assist", json={"description": VET_TEXT}).json()
    # Pet care (81) against the clinic (54): no shared sector, so the text needs more, and no code shows.
    assert (body["status"], body["naics"], body["tooltip_id"]) == ("NEEDS_INFO", None, "states_activity")
    assert body["classical"]["votes"]["search"] == "812910"


def test_the_classical_assist_endpoint_refuses_blank_text(client) -> None:
    c, _use = client
    assert c.post("/v1/classical/assist", json={"description": "  "}).status_code == 422


def test_two_agreeing_experts_among_near_neighbours_ask_the_broker_best_weighted_vote_first() -> None:
    from jev_naics.classical import EXPERTS_QUESTION

    votes = {"search": "621310", "index": "621111", "tree": "621310"}
    r = classical_assist(held("no_consensus", votes, [row("621310", 1, ["search", "tree"]),
                                                      row("621111", 2, ["index"])]))
    assert (r.status, r.naics, r.picklist["id"], r.picklist["question"]) == (
        "AMBIGUOUS", None, "experts", EXPERTS_QUESTION)
    assert [o["code"] for o in r.picklist["options"]] == ["621310", "621111"]
    assert r.picklist["options"][0]["label"] == "Offices of Chiropractors"  # the official title, nothing written


@pytest.mark.parametrize("votes", [
    {"search": "621310", "index": "621111", "tree": "621999"},  # no two agree: no majority
    {"search": "621310", "index": "541940", "tree": "621310"},  # not one subsector
])
def test_no_experts_pick_list_without_a_majority_of_near_neighbours(votes) -> None:
    rows = [row(c, n, [e]) for n, (e, c) in enumerate(votes.items(), 1)]
    r = classical_assist(held("no_consensus", votes, rows))
    assert r.picklist is None or r.picklist["id"] != "experts"


def test_the_vet_example_is_coded_on_live_assist() -> None:
    r = assess_classical("vet services for small animals", searcher=searcher(["541940", "311611", "112930"]))
    assert (r.status, r.naics) == ("CODED", "541940")


def test_a_theme_veto_offers_the_industries_that_cover_the_theme() -> None:
    r = assess_classical("install hvac for residential houses", searcher=searcher(["721310", "531110", "238220"]))
    assert (r.status, r.naics, r.picklist["id"]) == ("AMBIGUOUS", None, "theme")
    assert r.picklist["options"][0]["code"] == "238220"
    assert "721310" not in [o["code"] for o in r.picklist["options"]]


def test_software_sold_to_an_industry_gets_the_software_or_service_question() -> None:
    from jev_naics.classical import SOFTWARE_QUESTION
    from jev_naics.search_eval import with_readings

    r = assess_classical("We sell subscriptions to our own cloud software that schedules appointments for hair salons.",
                         searcher=with_readings(saved_searcher(ASSIST_CANDIDATES)))
    assert (r.status, r.naics, r.picklist["id"], r.picklist["question"]) == (
        "AMBIGUOUS", None, "software_or_service", SOFTWARE_QUESTION)
    assert r.picklist["options"][0]["code"] == "513210"
