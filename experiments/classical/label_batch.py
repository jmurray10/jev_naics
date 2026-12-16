"""The labelling loop (docs/CLASSICAL_AGENTS_PEAS.md, "The labelling loop"): the learning agent's problem generator
picks the ExioNAICS tune descriptions the coder is least sure about, a person labels them, and the coder's fit
(experiments/classical/coder.py fit) reads the labels as gold.

Tune is the training split, so labelling it spends no test set. The descriptions are third-party (ExioNAICS), so the
batch and the labels stay in the git-ignored .scratch/exionaics/labels/; only aggregates and fitted weights are ever
committed.

Usage (inside the test container, from backend/):
  python ../experiments/classical/label_batch.py make [n]       # writes .scratch/exionaics/labels/batch-<k>.csv
  python ../experiments/classical/label_batch.py apply <csv>     # checks a filled batch, merges it into labels.json

In the CSV, fill `decision` with CODE (and the six-digit NAICS 2022 code in `code`; it may be one of the shortlist or
any other industry) or CANNOT_CODE (the description cannot support a code: too vague, revenue only, several
businesses, or a pair it cannot separate). Leave a row blank to skip it. `notes` is free text, for you.
"""
import csv
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import exio  # noqa: E402
from jev_naics.agents import coder as D  # noqa: E402
from jev_naics.agents import ranker as K  # noqa: E402
from jev_naics.agents import retrieval as R  # noqa: E402
from jev_naics.agents.learning import cases_to_label  # noqa: E402
from jev_naics.classical import specific_words  # noqa: E402
from jev_naics.questions import CLASSICAL_MIN_SPECIFIC_WORDS, CODER_ACT_PROBABILITY, SEARCH_K  # noqa: E402
from jev_naics.search_data import load_search_data  # noqa: E402
from jev_naics.search_eval import saved_searcher, with_readings  # noqa: E402

LABELS = exio.DATA / "labels"
LABELS_FILE = LABELS / "labels.json"
COLUMNS = ("id", "description", "coder_pick", "coder_pick_title", "coder_p", "shortlist", "dataset_labels",
           "decision", "code", "notes")
DECISIONS = ("CODE", "CANNOT_CODE")


def load_labels() -> dict[str, dict]:
    """id -> {"decision": CODE or CANNOT_CODE, "code": str or None}. Empty when nothing has been labelled."""
    return json.loads(LABELS_FILE.read_text(encoding="utf-8")) if LABELS_FILE.exists() else {}


def make(n: int) -> None:
    data = load_search_data()
    searcher = with_readings(saved_searcher(exio.search_path("tune")))
    done = load_labels()
    cases = []
    for c in exio.split("tune"):
        if c["id"] in done:
            continue
        r = R.retrieve(c["text"], searcher=searcher, search_k=SEARCH_K)
        words = specific_words(r.read)
        if len(words) < CLASSICAL_MIN_SPECIFIC_WORDS or not r.fused or r.errors:
            continue
        ranked = K.rank(c["text"], r)
        d = D.decide(ranked, words)
        cases.append({"id": c["id"], "text": c["text"], "code": d.code, "p": d.probability,
                      "shortlist": [x["code"] for x in d.shortlist], "labels": c["codes"]})
    batch = cases_to_label(cases, CODER_ACT_PROBABILITY, n)
    LABELS.mkdir(parents=True, exist_ok=True)
    k = 1 + len(list(LABELS.glob("batch-*.csv")))
    path = LABELS / f"batch-{k}.csv"
    with path.open("w", encoding="utf-8", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(COLUMNS)
        for c in batch:
            w.writerow([c["id"], c["text"], c["code"], data.industries[c["code"]].title, f"{c['p']:.2f}",
                        "; ".join(f"{x} {data.industries[x].title}" for x in c["shortlist"]),
                        " ".join(c["labels"]), "", "", ""])
    near = sum(abs(c["p"] - CODER_ACT_PROBABILITY) <= 0.1 for c in batch)
    print(f"{path.relative_to(exio.ROOT)}: {len(batch)} cases to label, from {len(cases)} unlabelled tune cases past "
          f"the vagueness gate; {near} within 0.1 of the bar {CODER_ACT_PROBABILITY}; "
          f"{len({c['code'][:2] for c in batch})} sectors")


def apply(path: Path) -> None:
    industries = load_search_data().industries
    labels, problems, counts = load_labels(), [], {"CODE": 0, "CANNOT_CODE": 0, "blank": 0}
    with path.open(encoding="utf-8", newline="") as fh:
        for n, row in enumerate(csv.DictReader(fh), start=2):
            decision, code = (row.get("decision") or "").strip().upper(), (row.get("code") or "").strip()
            if not decision:
                counts["blank"] += 1
                continue
            if decision not in DECISIONS:
                problems.append(f"line {n}: decision {decision!r} is not CODE or CANNOT_CODE")
            elif decision == "CODE" and code not in industries:
                problems.append(f"line {n}: code {code!r} is not a NAICS 2022 industry")
            else:
                labels[row["id"]] = {"decision": decision, "code": code if decision == "CODE" else None}
                counts[decision] += 1
    if problems:
        print("not applied; fix these and run apply again:\n  " + "\n  ".join(problems))
        sys.exit(1)
    LABELS_FILE.write_text(json.dumps(labels, indent=1, sort_keys=True) + "\n", encoding="utf-8")
    print(f"applied {counts['CODE']} CODE, {counts['CANNOT_CODE']} CANNOT_CODE ({counts['blank']} blank); "
          f"{len(labels)} labels in all. Next: coder.py collect tune, then coder.py fit.")


if __name__ == "__main__":
    if sys.argv[1] == "make":
        make(int(sys.argv[2]) if len(sys.argv) > 2 else 50)
    else:
        apply(Path(sys.argv[2]))
