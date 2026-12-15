"""Jev off's one blind run on a gold-labelled set (default: the frozen refine_v2 set, E16): Classify and Live assist,
before and after the refinements (abbreviation reading, the experts' and theme pick-lists, the theme check). No model
call, no key.
Scored with experiments/refine/score_v2.py's outcome rules, fixed before this run: a code on a hold case or a
code other than the gold is wrong; a hold on a gold case is a miss; a pick-list is reported separately.
Usage: python experiments/classical/run_refine_v2.py [set]   (reads search_candidates_refine_v2.json; writes runs/)"""
import collections
import hashlib
import json
import sys
from contextlib import contextmanager
from pathlib import Path

from jev_naics import classical
from jev_naics.classical import assess_classical, classify_classical
from jev_naics.search_eval import saved_searcher

ROOT = Path(__file__).resolve().parents[2]

NAME = sys.argv[1] if len(sys.argv) > 1 else "refine_v2"
SET_PATH = ROOT / "backend" / "evals" / f"{NAME}.json"
SET = json.loads(SET_PATH.read_text(encoding="utf-8"))
SEARCH = saved_searcher(Path(__file__).resolve().parent / f"search_candidates_{NAME}.json")


@contextmanager
def refinements(on: bool):
    """Off: Jev off as first built (no reading, no theme check, no experts' or theme pick-list)."""
    saved = (classical.read_abbreviations, classical.CLASSICAL_THEME_MIN_COVERAGE, classical._experts_picklist,
             classical._theme_picklist)
    if not on:
        classical.read_abbreviations = lambda text, k=None: []
        classical.CLASSICAL_THEME_MIN_COVERAGE = -1.0
        classical._experts_picklist = lambda votes, tree: None
        classical._theme_picklist = lambda r, tree: None
    try:
        yield
    finally:
        (classical.read_abbreviations, classical.CLASSICAL_THEME_MIN_COVERAGE, classical._experts_picklist,
         classical._theme_picklist) = saved


def outcome(code, status, picklist, case):
    if code:
        return "coded_wrong" if case["expect_hold"] or code != case["expect_code"] else "right"
    if status == "AMBIGUOUS":
        if case["expect_hold"]:
            return "picklist_on_hold_case"
        return "picklist_has_gold" if case["expect_code"] in picklist else "picklist_no_gold"
    if status == "ERROR":
        return "error"
    return "held_ok" if case["expect_hold"] else "held_missed"


def run(on: bool) -> list[dict]:
    rows = []
    with refinements(on):
        for case in SET:
            text = case["ops_description"]
            r = classify_classical(text, searcher=SEARCH)
            a = assess_classical(text, searcher=SEARCH)
            picks = [o["code"] for o in (a.picklist or {}).get("options", [])]
            rows.append({"id": case["id"], "kind": case["kind"], "gold": case["expect_code"],
                         "hold": case["expect_hold"],
                         "classify": {"gate": r.gate, "code": r.code, "hold_reason": r.hold_reason,
                                      "votes": r.classical["votes"], "readings": r.classical["readings"],
                                      "vetoed_by": r.classical.get("vetoed_by"),
                                      "outcome": outcome(r.code, "CODED" if r.code else "HOLD", [], case)},
                         "assist": {"status": a.status, "code": a.naics, "picklist": picks,
                                    "picklist_id": (a.picklist or {}).get("id"),
                                    "outcome": outcome(a.naics, a.status, picks, case)}})
    return rows


def main() -> None:
    digest = hashlib.sha256(SET_PATH.read_bytes()).hexdigest()[:16]
    result = {"set": NAME, "sha256": digest, "before": run(False), "after": run(True)}
    out = Path(__file__).resolve().parent / "runs" / f"jevoff-{NAME}-20261214.json"
    out.write_text(json.dumps(result, indent=1) + "\n", encoding="utf-8")
    print("set sha256", digest)
    for surface in ("classify", "assist"):
        for kind in sorted({c["kind"] for c in SET}) + ["ALL"]:
            line = []
            for when in ("before", "after"):
                rows = [r for r in result[when] if kind == "ALL" or r["kind"] == kind]
                line.append(f"{when} {dict(sorted(collections.Counter(r[surface]['outcome'] for r in rows).items()))}")
            print(f"{surface:8s} {kind:14s} ({len(rows):3d})  " + "  |  ".join(line))
        print()


if __name__ == "__main__":
    main()
