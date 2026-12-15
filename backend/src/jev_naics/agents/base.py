"""The agent core, after AIMA chapter 2: an agent is an architecture plus a program, and the program maps a percept to
an action. Here the percept is what the shared sensors read from one description (docs/CLASSICAL_AGENTS_PEAS.md,
"the reader is a sensor"), the actions are `Act` (emit a code from the closed list) and `Hold` (escalate to a person,
code-owned), and an agent can also `propose` (a candidate and its confidence) without acting, which is how the panel
consults the other agents."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any


@dataclass
class Percept:
    """What the sensors read from one description, shared by every agent."""

    description: str
    read: str  # the description with any readings' Census words added
    readings: list[dict[str, Any]]
    codes: list[str]  # the closed list: search's candidates, real industries only
    rows: list[dict[str, Any]]  # the candidates as the page lists them
    words: list[str]  # specific Census words
    span: str  # the theme (the activity)
    theme: list[str]  # the theme's specific words
    scores: dict[str, float]  # index coverage per candidate
    branch: Any  # the tree-walk agent's search result (TreeVote) or None
    data: Any
    tree: Any
    detail: dict[str, Any] = field(default_factory=dict)  # what the response reports (the `classical` block)
    view: str = ""  # what the index and tree-walk agents read: the theme under CLASSICAL_SPLIT_VIEWS, else `read`


@dataclass(frozen=True)
class Proposal:
    agent: str
    code: str | None
    confidence: float
    measure: str


@dataclass(frozen=True)
class Act:
    code: str
    reason: str
    probability: float | None = None


@dataclass(frozen=True)
class Hold:
    reason: str  # a HoldReason
    why: str


class Agent:
    """A classical agent: `program(percept)` returns an `Act` or a `Hold`; `propose(percept)` names a candidate and a
    confidence without acting. `name` and `architecture` match the agent's PEAS config."""

    name = ""
    architecture = ""

    def propose(self, percept: Percept) -> Proposal:
        raise NotImplementedError

    def program(self, percept: Percept) -> Act | Hold:
        raise NotImplementedError


Actuator = Callable[[Act | Hold], Any]
