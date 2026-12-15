"""The Jev-off flow, revision 2: agents as nodes (AI agents notes, concept 07, a cooperative orchestrated pipeline;
concept 09, an orchestration config that references the agents and contains none of them).

`backend/agents/classical/pipeline.yaml` names the nodes in order. A node is a sensor (the reader), a parallel stage
(the retrievers, each its own agent with its own measure), a component (fusion), or an agent (the ranker, then the
coder). The orchestrator runs them in order and checks, deterministically, that each node's output is what the next
node may take (the closed list is real industries; every number is finite and in range; the coder's code is in the
ranked list). A failed check raises FlowError, and the caller holds (gates fail closed). The trace records each node
and its time, for the page.
"""

from __future__ import annotations

import math
import time
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path
from typing import Any

import yaml
from jev_naics.agents import coder as D
from jev_naics.agents import ranker as K
from jev_naics.agents import retrieval as R
from jev_naics.agents.peas import ROOT as AGENTS_ROOT
from jev_naics.classical import specific_words
from jev_naics.questions import CLASSICAL_MIN_SPECIFIC_WORDS
from jev_naics.search_data import SearchData, load_search_data
from jev_naics.search_pick import Searcher

PIPELINE = AGENTS_ROOT / "pipeline.yaml"
KINDS = frozenset({"sensor", "parallel", "component", "agent"})
ORDER = ("reader", "retrieve", "fusion", "ranker", "coder")


class FlowError(RuntimeError):
    """A node's output failed the check before the next node: the flow stops and the caller holds."""


@dataclass(frozen=True)
class Node:
    name: str
    kind: str
    agents: tuple[str, ...] = ()


@lru_cache(maxsize=4)
def load_pipeline(path: Path = PIPELINE) -> tuple[Node, ...]:
    """The nodes, in order. Every agent a node names must have its own PEAS config directory."""
    raw = (yaml.safe_load(path.read_text(encoding="utf-8")) or {}).get("system") or {}
    if raw.get("pattern") != "workflow":
        raise FlowError(f"{path}: pattern must be 'workflow'")
    nodes = []
    for n in raw.get("nodes") or []:
        kind = n.get("kind")
        if kind not in KINDS:
            raise FlowError(f"{path}: node {n.get('name')!r} has kind {kind!r}, not one of {sorted(KINDS)}")
        agents = tuple(n.get("agents") or ((n["agent"],) if n.get("agent") else ()))
        missing = [a for a in agents if not (path.parent / a / "agent.yaml").is_file()]
        if missing:
            raise FlowError(f"{path}: node {n['name']!r} names agents with no config: {missing}")
        nodes.append(Node(n["name"], kind, agents))
    if [n.name for n in nodes] != list(ORDER):
        raise FlowError(f"{path}: the flow is {', '.join(ORDER)}; got {[n.name for n in nodes]}")
    return tuple(nodes)


def retrievers(node: Node) -> tuple[str, ...]:
    """The retrievers a parallel node runs: each agent is named <retriever>_retriever (search_retriever -> search)."""
    names = tuple(a.removesuffix("_retriever") for a in node.agents)
    unknown = [n for n in names if n not in R.RETRIEVERS]
    if unknown or not all(a.endswith("_retriever") for a in node.agents):
        raise FlowError(f"node {node.name!r}: not retrievers: {list(node.agents)}")
    return names


@dataclass
class Flow:
    """What each node produced, and the trace."""

    description: str
    retrieval: R.Retrieval | None = None
    words: list[str] = field(default_factory=list)
    ranked: list[K.Ranked] = field(default_factory=list)
    decision: D.Decision | None = None
    trace: list[dict[str, Any]] = field(default_factory=list)


def _check_ranked_list(name: str, ranked: R.Ranked, data: SearchData) -> None:
    for code, score in ranked:
        if code not in data.industries:
            raise FlowError(f"{name} proposed {code!r}, not an industry")
        if not isinstance(score, (int, float)) or not math.isfinite(score):
            raise FlowError(f"{name} gave {code} a score that is not a finite number")


def check_retrieval(r: R.Retrieval, retrievers: tuple[str, ...], data: SearchData) -> None:
    for name in retrievers:
        if name not in r.lists and name not in r.errors:
            raise FlowError(f"the {name} retriever returned nothing and recorded no error")
    for name, ranked in r.lists.items():
        _check_ranked_list(name, ranked, data)


def check_fusion(r: R.Retrieval, data: SearchData) -> None:
    _check_ranked_list("fusion", r.fused, data)
    proposed = {c for ranked in r.lists.values() for c, _ in ranked}
    if not {c for c, _ in r.fused} <= proposed or len(r.fused) > R.RETRIEVAL_FUSED_K:
        raise FlowError("the fused list holds a code no retriever proposed, or is longer than K")


def check_ranked(ranked: list[K.Ranked], r: R.Retrieval) -> None:
    if {x.code for x in ranked} != {c for c, _ in r.fused}:
        raise FlowError("the ranker's list is not the fused list")
    if any(not (math.isfinite(x.p) and 0.0 <= x.p <= 1.0) for x in ranked):
        raise FlowError("the ranker gave a probability that is not a number in [0, 1]")


def check_decision(d: D.Decision, ranked: list[K.Ranked]) -> None:
    if d.code is not None and d.code != ranked[0].code:
        raise FlowError("the coder's code is not the ranker's best candidate")
    if not (math.isfinite(d.probability) and 0.0 <= d.probability <= 1.0):
        raise FlowError("the coder's probability is not a number in [0, 1]")


def run(description: str, *, searcher: Searcher, search_k: int, data: SearchData | None = None,
        path: Path = PIPELINE) -> Flow:
    """Run the flow's nodes in order. Stops early (no ranker, no coder) when the retrievers found nothing or the text
    is too vague; the caller turns that, a search error, or a FlowError into a hold."""
    data = data or load_search_data()
    flow = Flow(description)
    for node in load_pipeline(path):
        started = time.perf_counter()
        if node.name == "reader":
            pass  # retrieval_text runs inside retrieve(); timed with it
        elif node.name == "retrieve":
            use = retrievers(node)
            flow.retrieval = R.retrieve(description, searcher=searcher, search_k=search_k, use=use)
            check_retrieval(flow.retrieval, use, data)
            flow.words = specific_words(flow.retrieval.read)  # as revision 1's gate counts them
        elif node.name == "fusion":
            check_fusion(flow.retrieval, data)  # fused inside retrieve(); checked as its own node
        elif node.name == "ranker":
            if not flow.retrieval.fused or flow.retrieval.errors or len(flow.words) < CLASSICAL_MIN_SPECIFIC_WORDS:
                break  # nothing to rank, search failed, or too vague: the caller holds
            flow.ranked = K.rank(description, flow.retrieval)
            check_ranked(flow.ranked, flow.retrieval)
        elif node.name == "coder":
            flow.decision = D.decide(flow.ranked, flow.words)
            check_decision(flow.decision, flow.ranked)
        flow.trace.append({"node": node.name, "kind": node.kind, "agents": list(node.agents),
                           "ms": round(1000 * (time.perf_counter() - started), 1)})
    return flow
