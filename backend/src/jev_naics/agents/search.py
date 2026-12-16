"""Problem formulation and uninformed / informed search, after AIMA chapter 3 (Russell & Norvig, *Artificial
Intelligence: A Modern Approach*): a `Problem` names the initial state, the actions in a state, the transition model,
the goal test, and the step cost; `best_first_search` expands the frontier node with the lowest f(n), so with f = g
it is uniform-cost search and with f = g + h (h admissible) it is A*. Domain-free: nothing here knows NAICS."""

from __future__ import annotations

import heapq
import itertools
from collections.abc import Callable, Hashable, Iterable
from dataclasses import dataclass, field


class Problem:
    """A search problem (AIMA 3.1). Subclasses define the five parts; states must be hashable."""

    def __init__(self, initial: Hashable) -> None:
        self.initial = initial

    def actions(self, state: Hashable) -> Iterable[Hashable]:
        raise NotImplementedError

    def result(self, state: Hashable, action: Hashable) -> Hashable:
        raise NotImplementedError

    def is_goal(self, state: Hashable) -> bool:
        raise NotImplementedError

    def action_cost(self, state: Hashable, action: Hashable, next_state: Hashable) -> float:
        return 1.0

    def h(self, node: Node) -> float:
        """Heuristic: an admissible estimate of the cost from `node` to a goal. 0 is always admissible."""
        return 0.0


@dataclass(order=False)
class Node:
    """A node in the search tree: a state, its parent, the action that reached it, and the path cost g."""

    state: Hashable
    parent: Node | None = None
    action: Hashable | None = None
    path_cost: float = 0.0
    depth: int = field(default=0, compare=False)

    def path(self) -> list[Node]:
        node, out = self, []
        while node:
            out.append(node)
            node = node.parent
        return out[::-1]


@dataclass
class SearchResult:
    goal: Node | None
    expanded: int  # nodes taken off the frontier and expanded
    generated: int  # nodes put on the frontier
    expansions: list[Node]  # the expanded nodes, in order (for showing how the search navigated)


def expand(problem: Problem, node: Node) -> Iterable[Node]:
    for action in problem.actions(node.state):
        nxt = problem.result(node.state, action)
        yield Node(nxt, node, action, node.path_cost + problem.action_cost(node.state, action, nxt), node.depth + 1)


def best_first_search(problem: Problem, f: Callable[[Node], float]) -> SearchResult:
    """Expand the frontier node with the lowest f(n); the goal test is applied when a node is expanded (not when it is
    generated), which is what makes uniform-cost search and A* optimal (AIMA 3.3.1, 3.5.2)."""
    counter = itertools.count()  # ties broken by insertion order: deterministic
    start = Node(problem.initial)
    frontier = [(f(start), next(counter), start)]
    reached = {problem.initial: start}
    expanded, generated, order = 0, 1, []
    while frontier:
        _, _, node = heapq.heappop(frontier)
        if problem.is_goal(node.state):
            return SearchResult(node, expanded, generated, order)
        expanded += 1
        order.append(node)
        for child in expand(problem, node):
            s = child.state
            if s not in reached or child.path_cost < reached[s].path_cost:
                reached[s] = child
                generated += 1
                heapq.heappush(frontier, (f(child), next(counter), child))
    return SearchResult(None, expanded, generated, order)


def uniform_cost_search(problem: Problem) -> SearchResult:
    """f(n) = g(n): the cheapest path first (AIMA 3.4.2); optimal for non-negative step costs."""
    return best_first_search(problem, lambda n: n.path_cost)


def astar_search(problem: Problem) -> SearchResult:
    """f(n) = g(n) + h(n): optimal when h is admissible (AIMA 3.5.2)."""
    return best_first_search(problem, lambda n: n.path_cost + problem.h(n))
