"""Search-then-pick eval (JEV-50): the same dev and held-out sets as the tree walk, strict scoring.

CI has no Postgres, so the search results for the eval descriptions are saved in
evals/search_candidates.json when the eval runs against the database; offline replay searches
that file instead. A Postgres test checks the file still equals what the database returns, so it
can never drift into invented candidates.

Record once with a key and the database (JEV_DECIDER=record, NAICS_DATABASE_URL set):
    python -m jev_naics --search-eval
CI replays transcripts/naics-search.json over the saved candidates.
"""

from __future__ import annotations

import hashlib
import json
from collections import Counter
from pathlib import Path
from typing import Any

from jev_naics import db
from jev_naics._jev import Decider
from jev_naics._jev.evals import PASSING, eval_outcome
from jev_naics.db import Hit
from jev_naics.env import repo_root
from jev_naics.full_eval import FULL_EVALS, HELDOUT
from jev_naics.questions import (
    SEARCH_K,
    SPELL_MAX_EDITS,
    SPELL_MAX_WORD,
    SPELL_MIN_SIMILARITY,
    SPELL_MIN_WORD,
    SPELL_WEIGHT,
    TERM_WEIGHT,
    VOCAB_MIN_WORD,
)
from jev_naics.search_data import load_search_data
from jev_naics.search_pick import Searcher, classify_search
from jev_naics.terms import terms_code_version, terms_version

SEARCH_CANDIDATES = repo_root() / "evals" / "search_candidates.json"
# Written after the JEV-50 gate audit and committed (6c28ea3) before any run: the JEV-48 held-out set
# had informed SEARCH_K and the ranking, so it no longer counts as held out for search mode.
SEARCH_HELDOUT = repo_root() / "evals" / "search_heldout.json"
# JEV-52 messy input (typos, jargon, several activities): a dev set, and a blind held-out set written
# and committed (2c5420b) by a separate agent; the tuning session has not read its descriptions.
MESSY_DEV = repo_root() / "evals" / "messy_dev.json"
MESSY_HELDOUT = repo_root() / "evals" / "messy_heldout.json"
# The blind held-out set's search results live apart (gate audit): the tuning file never holds them.
HELDOUT_CANDIDATES = repo_root() / "evals" / "search_candidates_heldout.json"
# JEV-53: a blind set for the hybrid, written by a separate agent and committed (087c462) before it was
# built; its search results also live apart.
HYBRID_HELDOUT = repo_root() / "evals" / "hybrid_heldout.json"
HYBRID_CANDIDATES = repo_root() / "evals" / "search_candidates_hybrid.json"
# Jev off (classical.py): the real-time assist dev set (30 cases; NEEDS_INFO, confusable, and mixed count as
# must-hold) is part of its calibration, so its search results are saved too.
ASSIST_DEV = repo_root() / "evals" / "assist_dev.json"
ASSIST_CANDIDATES = repo_root() / "evals" / "search_candidates_assist.json"
# Jev off reads an abbreviation into the description before it searches (classical.read_abbreviations); the
# search results for those read texts are saved here, from the real database, like the others.
READING_CANDIDATES = repo_root() / "evals" / "search_candidates_readings.json"


def eval_descriptions(paths: tuple[Path, ...] = (FULL_EVALS, HELDOUT, SEARCH_HELDOUT, MESSY_DEV)) -> list[str]:
    """The descriptions whose search results are saved; the blind held-out set only on request."""
    return [c["ops_description"] for path in paths
            for c in json.loads(path.read_text(encoding="utf-8"))]


def search_sql_fingerprint() -> str:
    """A hash of the search query, so saved results made by an older ranking are refused."""
    # The ranking query, how the spelling vocabulary is built, and how terms are matched (JEV-52 audit).
    parts = f"{db._SEARCH}|{db._WORDS}|{terms_code_version()}"
    return hashlib.sha256(parts.encode("utf-8")).hexdigest()[:16]


def _made_with() -> dict[str, Any]:
    return {"search_k": SEARCH_K, "data_version": load_search_data().version,
            "search_sql_sha256": search_sql_fingerprint(), "terms_version": terms_version(),
            "spelling": [SPELL_MIN_SIMILARITY, SPELL_MAX_EDITS, SPELL_WEIGHT, TERM_WEIGHT, SPELL_MIN_WORD,
                         SPELL_MAX_WORD, VOCAB_MIN_WORD]}


def save_candidates(searcher: Searcher, descriptions: list[str] | None = None,
                    path: Path = SEARCH_CANDIDATES) -> dict[str, Any]:
    """Search each description with the real database and save the results, with what made them.
    Defaults: this package's eval descriptions. A caller can save its own set the same way."""
    texts = eval_descriptions() if descriptions is None else descriptions
    saved = {**_made_with(), "results": {
        d: [{"code": h.code, "title": h.title, "rank": round(h.rank, 6), "snippet": h.snippet}
            for h in searcher(d, SEARCH_K)] for d in texts}}
    path.write_text(json.dumps(saved, indent=1, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")
    return saved


def with_readings(searcher: Searcher) -> Searcher:
    """A saved searcher that falls back to the saved results for Jev off's read texts."""
    readings = saved_searcher(READING_CANDIDATES) if READING_CANDIDATES.is_file() else None

    def search(text: str, limit: int) -> list[Hit]:
        try:
            return searcher(text, limit)
        except LookupError:
            if readings is None:
                raise
            return readings(text, limit)

    return search


def saved_searcher(path: Path = SEARCH_CANDIDATES) -> Searcher:
    """Search the saved results. Refuses (LookupError) when they were made with another K, data
    version, or search query, or when a description has none saved: nothing stale or invented."""
    saved = json.loads(path.read_text(encoding="utf-8"))
    stale = {k: (saved.get(k), v) for k, v in _made_with().items() if saved.get(k) != v}
    results = saved.get("results", {})

    def search(text: str, limit: int) -> list[Hit]:
        if stale:
            raise LookupError(f"saved search results are stale {stale}; re-save with --search-eval and the database")
        if limit != saved["search_k"]:
            raise LookupError(f"saved results hold {saved['search_k']} hits, not {limit}")
        if text not in results:
            raise LookupError(f"no saved search results for {text[:60]!r}; run --search-eval with the database")
        return [Hit(**h) for h in results[text]]

    return search


def search_report(decider: Decider, searcher: Searcher, path: Path = FULL_EVALS) -> dict[str, Any]:
    rows = []
    for case in json.loads(path.read_text(encoding="utf-8")):
        r = classify_search(case["ops_description"], decider=decider, searcher=searcher, strict=True)
        outcome = eval_outcome(r.gate, r.code, case["expect_code"], case["expect_hold"])
        found = [f["code"] for f in r.finalists]
        rows.append({"id": case["id"], "gate": r.gate, "code": r.code, "gold": case["expect_code"],
                     "lean": (r.path or r.model_path or [None])[-1], "probability": r.probability,
                     "fit": r.fit_noul, "vague": r.underspecified_noul, "hold": r.hold_reason,
                     "gold_rank": found.index(case["expect_code"]) + 1 if case["expect_code"] in found else None,
                     "outcome": outcome})
    return {"cases": rows, "outcomes": dict(Counter(r["outcome"] for r in rows))}


def hybrid_report(decider: Decider, searcher: Searcher, path: Path = FULL_EVALS) -> dict[str, Any]:
    """The hybrid (JEV-53) on one eval file, strict; `fallback` marks the cases where the tree walk ran."""
    from jev_naics.hybrid import classify_hybrid

    rows = []
    for case in json.loads(path.read_text(encoding="utf-8")):
        r = classify_hybrid(case["ops_description"], decider=decider, searcher=searcher, strict=True)
        outcome = eval_outcome(r.gate, r.code, case["expect_code"], case["expect_hold"])
        found = [f["code"] for f in r.finalists]
        rows.append({"id": case["id"], "gate": r.gate, "code": r.code, "gold": case["expect_code"],
                     "lean": (r.path or r.model_path or [None])[-1], "probability": r.probability,
                     "fit": r.fit_noul, "vague": r.underspecified_noul, "hold": r.hold_reason,
                     "gold_rank": found.index(case["expect_code"]) + 1 if case["expect_code"] in found else None,
                     "fallback": r.fallback, "calls": r.calls, "outcome": outcome})
    return {"cases": rows, "outcomes": dict(Counter(r["outcome"] for r in rows)),
            "fallbacks": sum(r["fallback"] for r in rows), "calls": sum(r["calls"] for r in rows)}


def classical_report(searcher: Searcher, path: Path = FULL_EVALS) -> dict[str, Any]:
    """Jev off (classical.py) on one eval file, strict. A case without `expect_hold` (assist_dev.json) must
    hold when it has no gold code. No model call, so no decider and no recording."""
    from jev_naics.classical import classify_classical

    searcher = with_readings(searcher)
    rows = []
    for case in json.loads(path.read_text(encoding="utf-8")):
        gold = case.get("expect_code")
        must_hold = case.get("expect_hold", gold is None)
        r = classify_classical(case["ops_description"], searcher=searcher)
        votes = (r.classical or {}).get("votes", {})
        found = [f["code"] for f in r.finalists if f.get("source") == "search"]
        rows.append({"id": case["id"], "gate": r.gate, "code": r.code, "gold": gold,
                     "votes": votes, "hold": r.hold_reason,
                     "gold_rank": found.index(gold) + 1 if gold in found else None,
                     "outcome": eval_outcome(r.gate, r.code, gold, must_hold)})
    experts = {e: sum(1 for r in rows if r["gold"] and r["votes"].get(e) == r["gold"])
               for e in ("search", "index", "tree")}
    return {"cases": rows, "outcomes": dict(Counter(r["outcome"] for r in rows)), "experts_right": experts,
            "with_gold": sum(1 for r in rows if r["gold"])}


def classical_assist_report(searcher: Searcher, path: Path = ASSIST_DEV) -> dict[str, Any]:
    """Jev off on the Live assist tab (classical.assess_classical) over the assist dev set. Strict: a code is
    wrong unless the case has that gold code. No model call."""
    from jev_naics.classical import assess_classical

    searcher = with_readings(searcher)
    rows = []
    for case in json.loads(path.read_text(encoding="utf-8")):
        r = assess_classical(case["ops_description"], searcher=searcher)
        gold = case.get("expect_code")
        rows.append({"id": case["id"], "kind": case.get("kind"), "expect": case.get("expect_status"), "gold": gold,
                     "status": r.status, "naics": r.naics, "partial": r.naics_partial, "tooltip": r.tooltip_id,
                     "picklist": r.picklist and r.picklist["id"], "votes": (r.classical or {}).get("votes", {})})
    return {"cases": rows, "statuses": dict(Counter(f"{r['expect']}->{r['status']}" for r in rows)),
            "wrong": [r["id"] for r in rows if r["naics"] and r["naics"] != r["gold"]]}


def print_classical_assist_report(report: dict[str, Any]) -> int:
    print("== assist dev, Live assist with Jev off")
    for r in report["cases"]:
        v = r["votes"]
        mark = "WRONG" if r["id"] in report["wrong"] else "    "
        print(f"{mark} {r['id']}: expect {r['expect']} -> {r['status']} code={r['naics']} gold={r['gold']} "
              f"partial={r['partial']} tip={r['tooltip']} pick={r['picklist']} "
              f"search={v.get('search')} index={v.get('index')} tree={v.get('tree')}")
    print(report["statuses"], "wrong:", report["wrong"])
    return 1 if report["wrong"] else 0


def learn_expert_weights(*reports: dict[str, Any]) -> dict[str, float]:
    """Go-with-Weighted-Majority's weights over classical reports, in case order: halve an expert on each case with
    a gold code it did not name (an abstention is a mistake: it named nothing), then normalise to sum to 1."""
    from jev_naics.classical import EXPERTS

    weight = dict.fromkeys(EXPERTS, 1.0)
    for report in reports:
        for r in report["cases"]:
            if r["gold"]:
                for e in EXPERTS:
                    if r["votes"].get(e) != r["gold"]:
                        weight[e] /= 2
    total = sum(weight.values())
    return {e: round(w / total, 4) for e, w in weight.items()}


def print_classical_report(*reports: tuple[str, dict[str, Any]]) -> int:
    """Each case, then the outcomes and how often each expert alone named the gold code. Exit 1 on a
    wrong code (wrong_act or missed_hold): a hold is the classical method's expected cost, not a failure."""
    wrong = 0
    for name, report in reports:
        print(f"== {name}")
        for r in report["cases"]:
            v = r["votes"]
            mark = "WRONG" if r["outcome"] in ("wrong_act", "missed_hold") else (
                "PASS" if r["outcome"] in PASSING else "HOLD")
            print(f"{mark} {r['id']}: {r['gate']} code={r['code']} gold={r['gold']} (search rank {r['gold_rank']}) "
                  f"search={v.get('search')} index={v.get('index')} tree={v.get('tree')} hold={r['hold']} "
                  f"{r['outcome']}")
        print(report["outcomes"], "expert right alone:",
              ", ".join(f"{e} {n}/{report['with_gold']}" for e, n in report["experts_right"].items()))
        wrong += sum(r["outcome"] in ("wrong_act", "missed_hold") for r in report["cases"])
    return 1 if wrong else 0


def print_search_report(*reports: tuple[str, dict[str, Any]]) -> int:
    num = lambda x: "-" if x is None else f"{x:.2f}"  # noqa: E731
    ok = True
    for name, report in reports:
        print(f"== {name}")
        for r in report["cases"]:
            mark = "PASS" if r["outcome"] in PASSING else "FAIL"
            print(f"{mark} {r['id']}: {r['gate']} code={r['code']} gold={r['gold']} (search rank {r['gold_rank']}) "
                  f"lean={r['lean']} p={num(r['probability'])} fit={num(r['fit'])} vague={num(r['vague'])} "
                  f"hold={r['hold']}{' tree-fallback' if r.get('fallback') else ''} {r['outcome']}")
        print(report["outcomes"], *(f"fallbacks={report['fallbacks']} calls={report['calls']}",)
              if "fallbacks" in report else ())
        ok = ok and all(r["outcome"] in PASSING for r in report["cases"])
    return 0 if ok else 1
