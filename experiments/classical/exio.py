"""Jev off at scale on ExioNAICS (Hugging Face Yvnminc/ExioNAICS, public, apache-2.0): no model call, so every one of
the 13,669 distinct descriptions can be run. Third-party data stays in the git-ignored .scratch/exionaics/.

Splits of make_exio.py's seed-11 shuffle (its first 2,000 are exio-large, the rows Jev ran in E13/E14):
  large  rows 0-1,999       blind; Jev's E14 results are on the same rows
  tune   rows 2,000-2,999   the only rows used to choose anything
  rest   rows 3,000-13,668  blind, the large-scale number (run once, 2026-12-14); since then split in two:
    validation  rows 3,000-7,999   chooses among changes (aggregates were seen once, rows never)
    sealed      rows 8,000-13,668  run once at the end of rounds 1 and 2 (so read twice)
  sealed3       rows 0-1,999       round 3's sealed set: the large split again, read once before (round 0, in
                                   aggregate), now the least-read rows; no fresh public NAICS set was usable
A description may carry several dataset codes (45% do) and the labels are noisy (JEV-57 found about 30% wrong), so a
code that matches any label is a "match" and one that matches none is "off-label", which is not the same as wrong.

Usage (inside the test container, from backend/):
  python ../experiments/classical/exio.py save <split>        # search results from the database (NAICS_DATABASE_URL)
  python ../experiments/classical/exio.py run <split> [name]  # Jev off; writes .scratch/exionaics/jevoff-*.json
"""
import collections
import csv
import json
import random
import sys
from pathlib import Path

from jev_naics.tree import load_tree

ROOT = Path(__file__).resolve().parents[2]
DATA = ROOT / ".scratch" / "exionaics"
SPLITS = {"large": (0, 2000), "tune": (2000, 3000), "rest": (3000, None), "validation": (3000, 8000),
          "sealed": (8000, None), "sealed3": (0, 2000)}
SEARCH_FILE = {"validation": "rest", "sealed": "rest", "sealed3": "large"}
csv.field_size_limit(10**9)


def items() -> list[dict]:
    """make_exio.py's items, in its exact order (same filter, same seed)."""
    leaves = set(load_tree().leaves())
    by: dict[str, set[str]] = collections.defaultdict(set)
    with open(DATA / "ExioNAICS.csv", encoding="utf-8-sig", newline="") as fh:
        for r in csv.DictReader(fh):
            text = " ".join(r["Company Description"].split())
            code = r["2022 NAICS Code"].strip()
            if text and 3 <= len(text.split()) and len(text) <= 1500 and code in leaves:
                by[text].add(code)
    out = [{"text": t, "codes": sorted(c)} for t, c in sorted(by.items())]
    random.Random(11).shuffle(out)
    for i, item in enumerate(out):
        item["id"] = f"exio:{i}"
    return out


def split(name: str) -> list[dict]:
    lo, hi = SPLITS[name]
    return items()[lo:hi]


def search_path(name: str) -> Path:
    return DATA / f"search-{SEARCH_FILE.get(name, name)}.json"


def save(name: str) -> None:
    from jev_naics import database_searcher
    from jev_naics.classical import read_abbreviations, reading_text
    from jev_naics.search_eval import save_candidates

    texts = [c["text"] for c in split(name)]
    texts += [reading_text(t, r) for t in texts if (r := read_abbreviations(t))]
    path = search_path(name)
    old = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {"results": {}}
    missing = [t for t in dict.fromkeys(texts) if t not in old["results"]]
    if missing:  # search only what is new (a reading changed), then merge; same database, same fingerprint
        fresh = save_candidates(database_searcher(), missing, DATA / "search-new.json")
        old.update({k: v for k, v in fresh.items() if k != "results"})
        old["results"].update(fresh["results"])
        path.write_text(json.dumps(old, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    print(name, len(missing), "new search results;", len(old["results"]), "saved")


def run(name: str, tag: str = "current") -> dict:
    from jev_naics.classical import classical_assist, classify_classical
    from jev_naics.search_eval import saved_searcher

    searcher = saved_searcher(search_path(name))
    rows = []
    for c in split(name):
        r = classify_classical(c["text"], searcher=searcher)
        a = classical_assist(r)  # Live assist reads the same vote; no second search
        picks = [o["code"] for o in (a.picklist or {}).get("options", [])]
        rows.append({"id": c["id"], "codes": c["codes"], "code": r.code, "hold": r.hold_reason,
                     "votes": r.classical["votes"], "vetoed_by": r.classical.get("vetoed_by"),
                     "assist": {"status": a.status, "code": a.naics, "picklist": picks}})
    result = {"split": name, "tag": tag, "rows": rows, "summary": summary(rows), "assist": assist_summary(rows)}
    (DATA / f"jevoff-{name}-{tag}.json").write_text(json.dumps(result) + "\n", encoding="utf-8")
    return result


def assist_summary(rows: list[dict]) -> dict:
    """Live assist, in E13/E14's terms: statuses, codes matching a label, pick-lists offering a labelled code."""
    s = collections.Counter(r["assist"]["status"] for r in rows)
    coded = [r for r in rows if r["assist"]["code"]]
    return {"statuses": dict(s), "coded": len(coded),
            "coded_match": sum(r["assist"]["code"] in r["codes"] for r in coded),
            "picklist_has_label": sum(bool(set(r["assist"]["picklist"]) & set(r["codes"])) for r in rows)}


def summary(rows: list[dict], boots: int = 1000) -> dict:
    """Coded, label matches, off-label; with a bootstrap 95% interval on the match rate among coded (ML05)."""
    coded = [r for r in rows if r["code"]]
    match = [r["code"] in r["codes"] for r in coded]
    rng = random.Random(7)
    rates = sorted(sum(rng.choice(match) for _ in match) / len(match) for _ in range(boots)) if match else []
    return {"cases": len(rows), "coded": len(coded), "match": sum(match), "off_label": len(match) - sum(match),
            "coverage": round(len(coded) / len(rows), 4) if rows else None,
            "match_rate": round(sum(match) / len(match), 4) if match else None,
            "match_rate_95": ([round(rates[int(0.025 * boots)], 4), round(rates[int(0.975 * boots)], 4)]
                              if rates else None),
            "holds": dict(collections.Counter(r["hold"] for r in rows if not r["code"]))}


if __name__ == "__main__":
    cmd, name = sys.argv[1], sys.argv[2]
    if cmd == "save":
        save(name)
    else:
        result = run(name, *(sys.argv[3:4] or ["current"]))
        print(json.dumps(result["summary"]))
        print(json.dumps(result["assist"]))
