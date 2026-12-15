"""Load a classical agent's PEAS config (backend/agents/classical/<name>/agent.yaml; concept 09: PEAS as config).

The same keys as the Jev agent's config (`backend/agents/naics/agent.yaml`, loaded by `_jev/agent_config.py`, a copy
kept in sync with jev_peas and not changed here), with two differences: `judgment.decider` is `classical` (no
model), and `judgment.thresholds` names the `questions.py` bars the agent uses, which must exist there (thresholds
live only in questions.py; a config names them, never restates them). The architecture is one of AIMA's five.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml
from jev_naics import questions
from jev_naics.env import repo_root

ROOT = repo_root() / "agents" / "classical"
ARCHITECTURES = frozenset({"simple-reflex", "model-based-reflex", "goal-based", "utility", "learning"})
REQUIRED = ("name", "goal", "architecture", "performance", "environment", "sensors", "actuators", "judgment")


class AgentSpecError(ValueError):
    pass


@dataclass(frozen=True)
class AgentSpec:
    name: str
    goal: str
    architecture: str
    performance: dict[str, Any]
    environment: dict[str, Any]
    sensors: list[dict[str, Any]]
    actuators: list[dict[str, Any]]
    decider: str
    thresholds: tuple[str, ...]
    algorithm: str
    path: Path
    problem: dict[str, Any] | None = None  # goal-based agents: the formal search problem (AIMA 3.1)
    parts: dict[str, Any] | None = None  # the learning agent: its four parts (AIMA 2.4.6)


def load_classical_agent(name: str, root: Path = ROOT, check_paths: bool = False) -> AgentSpec:
    """Load and validate one agent's config. `check_paths` also requires its eval file to exist: on in the tests and
    any source checkout; off when serving, since an image ships the specs but not the experiments they name."""
    path = root / name / "agent.yaml"
    raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    agent = (raw or {}).get("agent") or {}
    missing = [k for k in REQUIRED if not agent.get(k)]
    if missing:
        raise AgentSpecError(f"{path}: missing PEAS keys {missing}")
    if agent["architecture"] not in ARCHITECTURES:
        raise AgentSpecError(f"{path}: architecture {agent['architecture']!r} is not one of {sorted(ARCHITECTURES)}")
    judgment = agent["judgment"]
    if judgment.get("decider") != "classical":
        raise AgentSpecError(f"{path}: judgment.decider must be 'classical' (no model); "
                             f"got {judgment.get('decider')!r}")
    thresholds = tuple(judgment.get("thresholds") or ())
    unknown = [t for t in thresholds if not hasattr(questions, t)]
    if unknown:
        raise AgentSpecError(f"{path}: thresholds not in questions.py: {unknown}")
    if not agent["performance"].get("metrics"):
        raise AgentSpecError(f"{path}: performance.metrics is required")
    evaluation = agent["performance"].get("eval")
    if check_paths and evaluation and not (path.parent / evaluation).resolve().exists():
        raise AgentSpecError(f"{path}: performance.eval {evaluation!r} does not exist")
    return AgentSpec(name=agent["name"], goal=agent["goal"], architecture=agent["architecture"],
                     performance=agent["performance"], environment=agent["environment"], sensors=agent["sensors"],
                     actuators=agent["actuators"], decider=judgment["decider"], thresholds=thresholds,
                     algorithm=judgment.get("algorithm", ""), path=path, problem=agent.get("problem"),
                     parts=agent.get("parts"))


# Revision 1 (the panel decides) first, then revision 2's flow in node order (backend/agents/classical/pipeline.yaml).
ORDER = ("panel", "search", "index", "tree_walk", "assist", "learning",
         "search_retriever", "index_retriever", "vector_retriever", "dense_retriever", "ranker", "coder")


def list_classical_agents(root: Path = ROOT) -> list[AgentSpec]:
    """Every classical agent's spec, the coordinator first, then the agents it consults, then the rest."""
    names = sorted((d.name for d in root.iterdir() if (d / "agent.yaml").is_file()),
                   key=lambda n: (ORDER.index(n) if n in ORDER else len(ORDER), n))
    return [load_classical_agent(n, root) for n in names]
