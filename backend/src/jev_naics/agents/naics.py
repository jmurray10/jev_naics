"""The classical NAICS agents (docs/CLASSICAL_AGENTS_PEAS.md; each has a PEAS config in backend/agents/classical/).

- SearchAgent     simple reflex: condition-action rules over the search scores.
- IndexAgent      model-based reflex: the Census index is its model; its state is which entries the text covers.
- TreeWalkAgent   goal-based: formulates NaicsTreeProblem and solves it with uniform-cost search (AIMA 3.4.2).
- Panel           utility-based and a multi-agent coordinator: consults the three in parallel, then acts when they
                  all agree or when the expected utility of acting beats holding (AIMA 16), and the fit checks pass.
- AssistAgent     model-based reflex for Live assist (sequential): reads the panel's result onto the meter.

Phase 1 moved today's decision logic here unchanged (the reasons, numbers, and order are the same); the agents are
how it is organised, not a new method.
"""

from __future__ import annotations

from typing import Any

from jev_naics import classical as C
from jev_naics.agents.base import Act, Agent, Hold, Percept, Proposal

# Thresholds and switches are read through the classical module at call time (C.CLASSICAL_...), so an experiment that
# switches one there (learn_decision.py, run_refine_v2.py) switches it for the agents too: one place to change them.


class SearchAgent(Agent):
    """Simple reflex: the percept alone decides. Proposes search's top hit with its score margin."""

    name, architecture, measure = "search", "simple-reflex", "score margin"

    @property
    def bar(self) -> float:
        return C.CLASSICAL_SEARCH_ACT_MARGIN

    def propose(self, p: Percept) -> Proposal:
        return Proposal(self.name, p.codes[0] if p.codes else None, C.expert_confidence("search", p.rows, p.branch),
                        self.measure)

    def program(self, p: Percept) -> Act | Hold:
        return _alone(self, p, "search")


class IndexAgent(Agent):
    """Model-based reflex: its model is the Census index; `update_state` records how fully the description covers
    each candidate's index entries (IDF mass), and it proposes the best-covered one, abstaining on a tie."""

    name, architecture, measure = "index", "model-based-reflex", "index margin"

    def update_state(self, p: Percept) -> None:
        p.scores = C.index_scores(p.view or p.read, p.codes)

    def propose(self, p: Percept) -> Proposal:
        code = C.index_vote(p.scores) if len(p.codes) > 1 else None
        ranked = sorted(p.scores.values(), reverse=True)
        margin = (ranked[0] - ranked[1]) / ranked[0] if len(ranked) > 1 and ranked[0] > 0 else 0.0
        return Proposal(self.name, code, margin, self.measure)


class TreeWalkAgent(Agent):
    """Goal-based: formulates NaicsTreeProblem (states = NAICS nodes, goal = an industry) and solves it with
    uniform-cost search; proposes the industry reached with its path probability."""

    name, architecture, measure = "tree_walk", "goal-based", "path probability"

    @property
    def bar(self) -> float:
        return C.CLASSICAL_TREE_ACT_PROBABILITY

    def search(self, p: Percept) -> None:
        p.branch = C.tree_vote(C.tree_text(p.view or p.read), p.tree)

    def propose(self, p: Percept) -> Proposal:
        b = p.branch
        return Proposal(self.name, b.code if b else None, b.probability if b else 0.0, self.measure)

    def program(self, p: Percept) -> Act | Hold:
        return _alone(self, p, "tree")


def _alone(agent: Agent, p: Percept, expert: str) -> Act | Hold:
    """A single agent acting alone: its own proposal, its own measured bar, then the fit checks."""
    proposal = agent.propose(p)
    code, confidence, bar, measure = proposal.code, proposal.confidence, agent.bar, agent.measure
    p.detail["single"] = {"expert": expert, "candidate": code, "confidence": round(confidence, 4), "bar": bar,
                          "measure": measure}
    if code is None:
        return Hold("no_match", f"The {expert} expert named no industry.")
    if confidence < bar:
        return Hold("low_probability", f"The {expert} expert chose {code}, but its {measure} {confidence:.2f} is "
                    f"under the bar {bar}.")
    covered = C.theme_coverage(p.theme, code)
    p.detail["theme"] = {"text": p.span, "words": p.theme, "coverage": None if covered is None else round(covered, 4)}
    if covered is not None and covered < C.CLASSICAL_THEME_MIN_COVERAGE:
        p.detail["vetoed_by"] = "theme"
        return Hold("misfit", f"The {expert} expert chose {code}, but its Census text has none of what the business "
                    f"does (\"{p.span}\": {', '.join(p.theme)}).")
    score, where, activity = C.exclusion_match(p.read, code, p.data)
    if where is not None:
        p.detail["exclusion"] = {"score": round(score, 4), "classified_in": where, "activity": activity}
    if score >= C.CLASSICAL_EXCLUSION_VETO:
        p.detail["vetoed_by"] = "exclusion"
        return Hold("misfit", f"The {expert} expert chose {code}, but the description matches what the Census says "
                    "it is not.")
    return Act(code, f"The {expert} expert chose {code}; its {measure} {confidence:.2f} clears the bar {bar}.")


def expected_utility(p_right: float, bar: float) -> dict[str, float]:
    """The panel's utilities, derived from its measured bar (not new numbers): with U(right) = 1 and U(hold) = 0,
    acting at P >= bar means U(wrong) = -bar / (1 - bar) (at 0.60, a wrong code costs 1.5 times a right code's gain).
    EU(act) = P U(right) + (1 - P) U(wrong); EU(hold) = U(hold)."""
    u_wrong = -bar / (1 - bar)
    return {"act": round(p_right + (1 - p_right) * u_wrong, 4), "hold": 0.0, "u_wrong": round(u_wrong, 4)}


class Panel(Agent):
    """Utility-based, and the coordinator of a cooperative multi-agent system: consults the search, index, and
    tree-walk agents in parallel, then acts when they all agree, or when the expected utility of acting on the
    candidate beats holding (the learned P(right)); the fit checks still hold an answer."""

    name, architecture = "panel", "utility"

    def __init__(self) -> None:
        self.search, self.index, self.tree_walk = SearchAgent(), IndexAgent(), TreeWalkAgent()

    def consult(self, p: Percept) -> dict[str, Proposal]:
        """Each agent perceives, then proposes (search, index, tree: the votes the response reports)."""
        self.index.update_state(p)
        self.tree_walk.search(p)
        return {"search": self.search.propose(p), "index": self.index.propose(p), "tree": self.tree_walk.propose(p)}

    def program(self, p: Percept) -> Act | Hold:
        votes = p.detail["votes"]
        decision = C.decide(votes, p.rows, p.theme, p.words, p.readings, p.branch, p.read, p.data)
        decision["expected_utility"] = expected_utility(decision["probability"], C.CLASSICAL_ACT_PROBABILITY)
        p.detail["decision"] = decision
        return self._utility(p, votes, decision) if C.CLASSICAL_DECISION else self._unanimous(p, votes)

    def _utility(self, p: Percept, votes: dict[str, Any], decision: dict[str, Any]) -> Act | Hold:
        code, prob = decision["candidate"], decision["probability"]
        p.detail["exclusion"] = decision["exclusion"]
        who = [e for e in C.EXPERTS if votes[e] == code]
        named = ", ".join(f"{e} {votes[e] or 'abstained'}" for e in C.EXPERTS)
        unanimous = len(set(votes.values())) == 1 and None not in votes.values()
        if not unanimous and prob < C.CLASSICAL_ACT_PROBABILITY:  # EU(act) < EU(hold): the same decision as the bar
            return Hold("no_consensus", f"The experts did not all agree ({named}), and the learned check gives {code} "
                        f"P(right) {prob:.2f}, under the bar {C.CLASSICAL_ACT_PROBABILITY}.")
        if decision["vetoed"] == "theme":
            p.detail["vetoed_by"] = "theme"
            covered = C.theme_coverage(p.theme, code)
            p.detail["theme"] = {"text": p.span, "words": p.theme,
                                 "coverage": None if covered is None else round(covered, 4)}
            return Hold("misfit", f"{code} clears the learned bar, but its Census text has none of what the business "
                        f"does (\"{p.span}\": {', '.join(p.theme)}).")
        if C.CLASSICAL_SOFTWARE_VETO and decision["features"].get("sw_mismatch"):
            p.detail["vetoed_by"] = "software"
            return Hold("misfit", f"The description sells software, but {code} is the customers' industry, not a "
                        "software one: a person decides which the business is.")
        if decision["vetoed"] == "exclusion":
            p.detail["vetoed_by"] = "exclusion"
            return Hold("misfit", f"{code} clears the learned bar, but the description matches what the Census says "
                        "it is not.")
        covered = C.theme_coverage(p.theme, code)
        p.detail["theme"] = {"text": p.span, "words": p.theme,
                             "coverage": None if covered is None else round(covered, 4)}
        reason = (f"Search, the Census index, and the tree search all chose {code}." if unanimous
                  else f"{' and '.join(who)} chose {code}; the learned check gives P(right) {prob:.2f} "
                  f"(bar {C.CLASSICAL_ACT_PROBABILITY}).")
        return Act(code, reason, prob)

    def _unanimous(self, p: Percept, votes: dict[str, Any]) -> Act | Hold:
        """The first version's rule (CLASSICAL_DECISION = 0): act only when all three agree."""
        if len(p.codes) == 1:
            return Hold("no_consensus", f"Search found one industry ({p.codes[0]}): the index has nothing to compare, "
                        "so a person decides.")
        named = ", ".join(f"{e} {votes[e] or 'abstained'}" for e in C.EXPERTS)
        if len(set(votes.values())) != 1 or None in votes.values():
            return Hold("no_consensus", f"The experts did not agree ({named}).")
        code = p.codes[0]
        covered = C.theme_coverage(p.theme, code)
        head = C.theme_head(p.span, p.theme)
        p.detail["theme"] = {"text": p.span, "words": p.theme,
                             "coverage": None if covered is None else round(covered, 4),
                             **({"head": head} if C.CLASSICAL_HEAD_CHECK else {})}
        if covered is not None and covered < C.CLASSICAL_THEME_MIN_COVERAGE:
            p.detail["vetoed_by"] = "theme"
            return Hold("misfit", f"All three chose {code}, but its Census text has none of what the business does "
                        f"(\"{p.span}\": {', '.join(p.theme)}).")
        if C.CLASSICAL_HEAD_CHECK and head and head not in C.knowledge().words[code]:
            p.detail["vetoed_by"] = "theme"
            return Hold("misfit", f"All three chose {code}, but its Census text lacks the head of what the business "
                        f"does (\"{p.span}\": {head}).")
        score, where, activity = C.exclusion_match(p.read, code, p.data)
        if where is not None:
            p.detail["exclusion"] = {"score": round(score, 4), "classified_in": where, "activity": activity}
        if score >= C.CLASSICAL_EXCLUSION_VETO:
            p.detail["vetoed_by"] = "exclusion"
            return Hold("misfit", f"All three chose {code}, but the description matches what the Census says {code} "
                        f"is not ({activity[:80]}…, classified in {where}).")
        return Act(code, f"Search, the Census index, and the tree search all chose {code}.")


class AssistAgent(Agent):
    """Model-based reflex, for Live assist (a sequential environment): on each typing pause it reads the panel's
    result onto the meter, one fixed tip, or a pick-list question (classical.classical_assist). The session state
    (the last result, the broker's answer) is kept by the page and sent back with Submit."""

    name, architecture = "assist", "model-based-reflex"

    def program(self, result: Any, tree: Any = None) -> Any:
        return C.classical_assist(result, tree)


AGENTS = {"search": SearchAgent, "index": IndexAgent, "tree": TreeWalkAgent}
