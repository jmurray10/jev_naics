"""Save the real database's search results for the frozen refine_v2 set (E16), for Jev off's one blind run: the
descriptions as typed, and as Jev off reads them (with an abbreviation's Census words added). No model call.
Usage (needs NAICS_DATABASE_URL): python experiments/classical/save_refine_v2_search.py"""
import json
import sys
from pathlib import Path

from jev_naics import database_searcher
from jev_naics.classical import read_abbreviations, reading_text
from jev_naics.search_eval import save_candidates

ROOT = Path(__file__).resolve().parents[2]
NAME = sys.argv[1] if len(sys.argv) > 1 else "refine_v2"
SET = json.loads((ROOT / "backend" / "evals" / f"{NAME}.json").read_text(encoding="utf-8"))
OUT = ROOT / "experiments" / "classical" / f"search_candidates_{NAME}.json"

texts = [c["ops_description"] for c in SET]
texts += [reading_text(t, r) for t in texts if (r := read_abbreviations(t))]
saved = save_candidates(database_searcher(), list(dict.fromkeys(texts)), OUT)
print(len(saved["results"]), "descriptions saved to", OUT.name)
