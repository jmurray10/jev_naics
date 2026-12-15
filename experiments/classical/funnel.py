"""Where Jev off loses the gold code, stage by stage: the sensors (is it among search's candidates?), the agents (does
any pick it?), the panel (does it choose it, and act?). The evidence for docs/CLASSICAL_AGENTS_PEAS.md section 2.
Prints aggregates and a few dev examples; ExioNAICS rows stay in .scratch/. Uses the dev sets and the ExioNAICS tune
split only (the split for choosing; validation and sealed are not read here).
Usage (inside the test container, from backend/): python ../experiments/classical/funnel.py
"""
import collections
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import exio  # noqa: E402
from jev_naics.classical import classify_classical  # noqa: E402
from jev_naics.full_eval import FULL_EVALS  # noqa: E402
from jev_naics.search_eval import (  # noqa: E402
    ASSIST_CANDIDATES,
    ASSIST_DEV,
    MESSY_DEV,
    saved_searcher,
    with_readings,
)


def closeness(pick: str, gold: str) -> str:
    if pick[:4] == gold[:4]:
        return "same industry group"
    if pick[:3] == gold[:3]:
        return "same subsector"
    return "same sector" if pick[:2] == gold[:2] else "other sector"


def stage_lost(rank, votes: dict, pick, acted, golds: set) -> str:
    if rank is None:
        return "gold not in candidates"
    if not any(v in golds for v in votes.values()):
        return "in candidates, no agent picked it"
    if pick not in golds:
        return "an agent picked it, panel chose another"
    return "coded right" if acted else "panel's pick right, but held"


def run(name: str, cases: list[tuple[str, set]], searcher, show_examples: bool) -> None:
    searcher = with_readings(searcher)
    n, ranks, lost, close = (collections.Counter() for _ in range(4))
    examples = []
    for text, golds in cases:
        if not golds:
            continue
        r = classify_classical(text, searcher=searcher)
        c = r.classical or {}
        votes = c.get("votes", {})
        pick = (c.get("decision") or {}).get("candidate")
        found = [f["code"] for f in r.finalists if f.get("source") == "search"]
        rank = min((found.index(g) + 1 for g in golds if g in found), default=None)
        n["cases"] += 1
        ranks[rank or "none"] += 1
        for expert in ("search", "index", "tree"):
            n[f"{expert}_right"] += votes.get(expert) in golds
        n["any_agent_right"] += any(v in golds for v in votes.values())
        n["panel_pick_right"] += pick in golds
        n["acted"] += bool(r.code)
        n["acted_right"] += bool(r.code) and r.code in golds
        n["right_pick_held"] += (not r.code) and pick in golds
        lost[stage_lost(rank, votes, pick, bool(r.code), golds)] += 1
        best = pick or next(iter(votes.values()), None)
        if best and best not in golds and rank is not None:
            gold = sorted(golds)[0]
            close[closeness(best, gold)] += 1
            if show_examples and len(examples) < 12:
                examples.append((text[:90], gold, best))
    print(f"\n=== {name}: {n.pop('cases')} cases with a gold code")
    print(" where it is lost:", dict(lost))
    print(" counts:", dict(n))
    print(" gold rank in search's candidates:", dict(sorted(ranks.items(), key=str)))
    print(" wrong picks with the gold among the candidates, how close:", dict(close))
    for example in examples:
        print("   ", example)


def gold_cases(path: Path) -> list[tuple[str, set]]:
    return [(c["ops_description"], {c["expect_code"]} if c.get("expect_code") else set())
            for c in json.loads(Path(path).read_text(encoding="utf-8"))]


if __name__ == "__main__":
    run("dev (full_naics + messy)", gold_cases(FULL_EVALS) + gold_cases(MESSY_DEV), saved_searcher(), True)
    run("assist dev", gold_cases(ASSIST_DEV), saved_searcher(ASSIST_CANDIDATES), True)
    run("ExioNAICS tune (labels noisy)", [(c["text"], set(c["codes"])) for c in exio.split("tune")],
        saved_searcher(exio.search_path("tune")), False)
