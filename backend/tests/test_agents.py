"""The classical agents (jev_naics.agents; docs/CLASSICAL_AGENTS_PEAS.md): AIMA's search framework, the agent core,
the PEAS configs, and the NAICS agents. Phase 1 restructures Jev off into agents with no change in behaviour, so most
tests here pin an agent to what the code did before it."""

import pytest
from jev_naics.agents.search import Problem, astar_search, uniform_cost_search

# ---- the search framework, on AIMA's own example (Romania, Figure 3.2) ---------------------------------------

ROADS = {("Arad", "Zerind"): 75, ("Arad", "Sibiu"): 140, ("Arad", "Timisoara"): 118, ("Zerind", "Oradea"): 71,
         ("Oradea", "Sibiu"): 151, ("Timisoara", "Lugoj"): 111, ("Lugoj", "Mehadia"): 70, ("Mehadia", "Drobeta"): 75,
         ("Drobeta", "Craiova"): 120, ("Sibiu", "Fagaras"): 99, ("Sibiu", "Rimnicu Vilcea"): 80,
         ("Rimnicu Vilcea", "Pitesti"): 97, ("Rimnicu Vilcea", "Craiova"): 146, ("Craiova", "Pitesti"): 138,
         ("Fagaras", "Bucharest"): 211, ("Pitesti", "Bucharest"): 101}
STRAIGHT_LINE = {"Arad": 366, "Bucharest": 0, "Craiova": 160, "Drobeta": 242, "Fagaras": 176, "Lugoj": 244,
                 "Mehadia": 241, "Oradea": 380, "Pitesti": 100, "Rimnicu Vilcea": 193, "Sibiu": 253,
                 "Timisoara": 329, "Zerind": 374}


class Romania(Problem):
    def __init__(self, start: str, goal: str) -> None:
        super().__init__(start)
        self.goal = goal
        self.links: dict[str, dict[str, int]] = {}
        for (a, b), d in ROADS.items():
            self.links.setdefault(a, {})[b] = d
            self.links.setdefault(b, {})[a] = d

    def actions(self, state):
        return sorted(self.links[state])

    def result(self, state, action):
        return action

    def is_goal(self, state):
        return state == self.goal

    def action_cost(self, state, action, next_state):
        return self.links[state][action]

    def h(self, node):
        return STRAIGHT_LINE[node.state]


def test_uniform_cost_search_finds_the_cheapest_route() -> None:
    res = uniform_cost_search(Romania("Arad", "Bucharest"))
    assert [n.state for n in res.goal.path()] == ["Arad", "Sibiu", "Rimnicu Vilcea", "Pitesti", "Bucharest"]
    assert res.goal.path_cost == 418  # not the 450 of the shorter-looking route through Fagaras


def test_astar_with_an_admissible_heuristic_finds_the_same_route_expanding_fewer_nodes() -> None:
    ucs, astar = uniform_cost_search(Romania("Arad", "Bucharest")), astar_search(Romania("Arad", "Bucharest"))
    assert astar.goal.path_cost == ucs.goal.path_cost == 418
    assert astar.expanded < ucs.expanded


def test_astar_with_a_zero_heuristic_is_uniform_cost_search() -> None:
    class Blind(Romania):
        def h(self, node):
            return 0.0

    ucs, astar = uniform_cost_search(Romania("Arad", "Bucharest")), astar_search(Blind("Arad", "Bucharest"))
    assert (astar.goal.path_cost, astar.expanded, [n.state for n in astar.expansions]) == (
        ucs.goal.path_cost, ucs.expanded, [n.state for n in ucs.expansions])


def test_an_unreachable_goal_returns_no_node() -> None:
    assert uniform_cost_search(Romania("Arad", "Atlantis")).goal is None


# ---- the PEAS configs: one agent.yaml per classical agent (concept 09) ----------------------------------------

AGENTS = {"search": "simple-reflex", "index": "model-based-reflex", "tree_walk": "goal-based", "panel": "utility",
          "assist": "model-based-reflex", "learning": "learning"}


@pytest.mark.parametrize("name, architecture", AGENTS.items())
def test_every_classical_agent_has_a_complete_peas_config(name, architecture) -> None:
    from jev_naics.agents.peas import load_classical_agent

    spec = load_classical_agent(name, check_paths=True)  # in a source checkout, its eval file must exist
    assert (spec.name, spec.architecture, spec.decider) == (name, architecture, "classical")
    assert spec.performance["metrics"] and spec.environment["type"] and spec.sensors and spec.actuators
    assert spec.goal  # the agent's goal, in one sentence


def test_a_config_may_name_only_thresholds_that_exist() -> None:
    from jev_naics import questions
    from jev_naics.agents.peas import load_classical_agent

    for name in AGENTS:
        for t in load_classical_agent(name).thresholds:
            assert hasattr(questions, t), (name, t)


@pytest.mark.parametrize("broken, error", [
    ({"architecture": "telepathic"}, "architecture"),
    ({"decider": "jev"}, "decider"),
    ({"performance": None}, "performance"),
    ({"thresholds": ["NO_SUCH_BAR"]}, "NO_SUCH_BAR"),
    ({"performance": {"metrics": ["x"], "eval": "no/such/eval.json"}}, "eval"),
])
def test_an_incomplete_or_wrong_config_is_refused(tmp_path, broken, error) -> None:
    import yaml
    from jev_naics.agents.peas import AgentSpecError, load_classical_agent

    good = yaml.safe_load(open(load_classical_agent("search").path, encoding="utf-8"))
    agent = good["agent"]
    if "decider" in broken or "thresholds" in broken:
        agent["judgment"].update(broken)
    else:
        for k, v in broken.items():
            agent[k] = v
    (tmp_path / "bad").mkdir()
    (tmp_path / "bad" / "agent.yaml").write_text(yaml.safe_dump(good), encoding="utf-8")
    with pytest.raises(AgentSpecError, match=error):
        load_classical_agent("bad", root=tmp_path, check_paths=True)


def test_a_served_image_loads_the_specs_without_the_experiments_they_name(tmp_path) -> None:
    import shutil

    from jev_naics.agents.peas import ROOT, list_classical_agents

    shutil.copytree(ROOT, tmp_path / "classical")  # the specs alone, as the image ships them
    names = [s.name for s in list_classical_agents(tmp_path / "classical")]
    assert names == ["panel", "search", "index", "tree_walk", "assist", "learning",
                     "search_retriever", "index_retriever", "vector_retriever", "dense_retriever", "ranker", "coder"]


# ---- the NAICS agents: each matches its PEAS config; the panel decides as before ---------------------------------

def test_each_agent_declares_the_architecture_its_peas_config_names() -> None:
    from jev_naics.agents.naics import (
        AssistAgent,
        IndexAgent,
        Panel,
        SearchAgent,
        TreeWalkAgent,
    )
    from jev_naics.agents.peas import load_classical_agent

    for agent in (SearchAgent(), IndexAgent(), TreeWalkAgent(), Panel(), AssistAgent()):
        assert agent.architecture == load_classical_agent(agent.name).architecture, agent.name


@pytest.mark.parametrize("bar", [0.5, 0.6, 0.65, 0.25])
def test_the_panels_expected_utility_decides_exactly_as_its_bar(bar) -> None:
    from jev_naics.agents.naics import expected_utility

    for p in [i / 100 for i in range(101)]:
        eu = expected_utility(p, bar)
        assert (eu["act"] >= eu["hold"] - 1e-9) == (p >= bar - 1e-12), (p, bar, eu)
    assert expected_utility(0.6, 0.6)["u_wrong"] == -1.5  # at the measured bar, a wrong code costs 1.5 right ones


def test_the_tree_walk_agent_solves_a_formal_search_problem() -> None:
    from jev_naics.classical import NaicsTreeProblem, knowledge
    from jev_naics.tree import ROOT, load_tree

    problem = NaicsTreeProblem("Small-animal veterinary clinic: exams, vaccinations, surgery", load_tree(), knowledge())
    assert problem.initial == ROOT and not problem.is_goal(ROOT) and problem.is_goal("541940")
    costs = problem.edge_costs(ROOT)
    assert len(costs) == 20 and all(c >= 0 for c in costs.values())  # non-negative: uniform-cost search is optimal
    found = uniform_cost_search(problem)
    assert found.goal.state == "541940" and problem.is_goal(found.goal.state)


def test_an_experiment_switching_a_bar_on_the_classical_module_switches_it_for_the_agents(monkeypatch) -> None:
    # learn_decision.py and run_refine_v2.py switch these on jev_naics.classical; the agents must follow.
    from jev_naics import classical
    from test_classical import VET_TEXT, searcher

    monkeypatch.setattr(classical, "CLASSICAL_SEARCH_ACT_MARGIN", -1.0)
    acted = classical.classify_classical(VET_TEXT, searcher=searcher(["541940", "812910"], ranks=[1.0, 0.99]),
                                         expert="search")
    assert acted.gate == "auto_act" and acted.classical["single"]["bar"] == -1.0
    monkeypatch.setattr(classical, "CLASSICAL_SEARCH_ACT_MARGIN", 2.0)
    held = classical.classify_classical(VET_TEXT, searcher=searcher(["541940", "812910"], ranks=[1.0, 0.99]),
                                        expert="search")
    assert held.hold_reason == "low_probability"


def test_the_response_names_the_agent_that_decided() -> None:
    from jev_naics.classical import classify_classical
    from test_classical import VET_TEXT, searcher

    for expert, name, arch in ((None, "panel", "utility"), ("tree", "tree_walk", "goal-based"),
                               ("search", "search", "simple-reflex")):
        r = classify_classical(VET_TEXT, searcher=searcher(["541940", "812910", "621999"]), expert=expert)
        assert r.classical["agent"] == {"name": name, "architecture": arch}


# ---- the API shows the agents: who decided, its expected utilities, and every agent's PEAS spec -----------------

@pytest.fixture
def api():
    from fastapi.testclient import TestClient
    from jev_naics.api.app import app, get_searcher
    from test_classical import searcher

    app.dependency_overrides[get_searcher] = lambda: searcher(["541940", "812910", "621999"])
    yield TestClient(app)
    app.dependency_overrides.clear()


def test_a_classical_response_names_its_agent_and_the_panels_expected_utility(api) -> None:
    from test_classical import VET_TEXT

    body = api.post("/v1/classify", json={"description": VET_TEXT, "mode": "classical"}).json()
    assert body["classical"]["agent"] == {"name": "panel", "architecture": "utility"}
    eu = body["classical"]["decision"]["expected_utility"]
    assert eu["hold"] == 0.0 and eu["u_wrong"] == -1.5 and "act" in eu
    tree = api.post("/v1/classify", json={"description": VET_TEXT, "mode": "classical_tree"}).json()
    assert tree["classical"]["agent"] == {"name": "tree_walk", "architecture": "goal-based"}


def test_the_agents_endpoint_serves_every_agents_peas_spec(api) -> None:
    from jev_naics.agents.peas import list_classical_agents

    body = api.get("/v1/agents").json()
    assert [a["name"] for a in body] == [s.name for s in list_classical_agents()]
    tree = next(a for a in body if a["name"] == "tree_walk")
    assert tree["architecture"] == "goal-based" and "uniform-cost search" in tree["algorithm"]
    assert tree["goal"] and tree["performance"] and tree["environment"] and tree["sensors"] and tree["actuators"]
    assert tree["problem"]["goal_test"].startswith("the node is an industry")
    assert next(a for a in body if a["name"] == "panel")["model"] is None  # no model: classical


def test_each_agent_is_in_the_panel_or_the_flow(api) -> None:
    body = {a["name"]: a["group"] for a in api.get("/v1/agents").json()}
    assert {n for n, g in body.items() if g == "flow"} == {"search_retriever", "index_retriever", "vector_retriever",
                                                          "dense_retriever", "ranker", "coder"}
    assert body["panel"] == "panel" and body["tree_walk"] == "panel"


def test_the_flow_runs_through_the_api_as_classical_flow(api) -> None:
    from test_classical import VET_TEXT

    response = api.post("/v1/classify", json={"description": VET_TEXT, "mode": "classical_flow"})
    assert response.status_code == 200, response.text
    body = response.json()
    c = body["classical"]
    assert body["mode"] == "classical_flow" and body["calls"] == 0 and body["model"] is None
    assert c["agent"] == {"name": "coder", "architecture": "utility"}
    assert [s["node"] for s in c["flow"]["trace"]] == ["reader", "retrieve", "fusion", "ranker", "coder"]
    assert c["flow"]["ranked"] and c["flow"]["ranked"][0]["code"] == c["decision"]["candidate"]
    assert set(c["flow"]["retrievers"]) == {"search", "index", "vector", "dense"}
