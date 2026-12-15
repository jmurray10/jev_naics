"""Jev off's regression check: run the dev sets (gold, CI-tested too) and the ExioNAICS tune and validation splits
(local, labels noisy) and compare with the committed baseline. Aggregates only, so the baseline can be committed;
the ExioNAICS text stays in .scratch/. A change fails when it adds a wrong dev code, loses a right one, or drops an
ExioNAICS split's label matches or match rate below the baseline's bootstrap 95% interval.
Usage (inside the test container, from backend/):
  python ../experiments/classical/regress.py check    # exit 1 on a regression
  python ../experiments/classical/regress.py update   # write the baseline (after a deliberate, measured change)
"""
import collections
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import exio  # noqa: E402
from jev_naics.full_eval import FULL_EVALS  # noqa: E402
from jev_naics.search_eval import (  # noqa: E402
    ASSIST_CANDIDATES,
    ASSIST_DEV,
    MESSY_DEV,
    classical_report,
    saved_searcher,
)

BASELINE = Path(__file__).resolve().parent / "baseline.json"


def measure() -> dict:
    dev = collections.Counter()
    for rep in (classical_report(saved_searcher(), FULL_EVALS), classical_report(saved_searcher(), MESSY_DEV),
                classical_report(saved_searcher(ASSIST_CANDIDATES), ASSIST_DEV)):
        dev.update(rep["outcomes"])
    out = {"dev": {"right": dev["correct_act"], "wrong": dev.get("wrong_act", 0) + dev.get("missed_hold", 0),
                   "correct_hold": dev.get("expected_hold", 0)}}
    for split in ("tune", "validation"):
        s = exio.run(split, "regress")["summary"]
        out[split] = {k: s[k] for k in ("cases", "coded", "match", "match_rate", "match_rate_95")}
    return out


def compare(base: dict, now: dict) -> list[str]:
    bad = []
    if now["dev"]["wrong"] > base["dev"]["wrong"]:
        bad.append(f"dev wrong codes {base['dev']['wrong']} -> {now['dev']['wrong']}")
    if now["dev"]["right"] < base["dev"]["right"]:
        bad.append(f"dev right {base['dev']['right']} -> {now['dev']['right']}")
    for split in ("tune", "validation"):
        b, n = base[split], now[split]
        if n["match"] < b["match"]:
            bad.append(f"{split} label matches {b['match']} -> {n['match']}")
        if b["match_rate_95"] and n["match_rate"] is not None and n["match_rate"] < b["match_rate_95"][0]:
            bad.append(f"{split} match rate {n['match_rate']} under the baseline's interval {b['match_rate_95']}")
    return bad


if __name__ == "__main__":
    now = measure()
    print(json.dumps(now, indent=1))
    if sys.argv[1] == "update":
        BASELINE.write_text(json.dumps(now, indent=1) + "\n", encoding="utf-8")
        print("baseline written")
    else:
        bad = compare(json.loads(BASELINE.read_text(encoding="utf-8")), now)
        print("REGRESSION:\n  " + "\n  ".join(bad) if bad else "no regression")
        sys.exit(1 if bad else 0)
