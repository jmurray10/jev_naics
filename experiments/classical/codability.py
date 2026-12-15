"""Revision 2, phase 3b: fit and measure the codability agent (docs/CLASSICAL_AGENTS_PEAS.md, "The codability agent"),
and the flow with it against revision 1's panel. Measured and not adopted (no bar kept the gold sets clean: only 11
must-hold cases pass the vagueness gate), so its features live here, not in the package.

Data. Training: the dev sets (full_naics, messy_dev, assist_dev: 20 must-hold) and refine_shortmodern (12 must-hold),
label codable = the case has a gold code, weighted CLASSICAL_DECISION_GOLD_WEIGHT; and ExioNAICS tune (every row has
a label, so codable), weight 1. L2 by 5-fold CV. The bar is chosen on the gold sets' cross-fitted predictions (each
gold case scored by a model that did not see it): the lowest bar at which the flow (coder at CODER_ACT_PROBABILITY)
codes no dev or refine_shortmodern case wrong and no must-hold case. Blind check, run once: refine_v2 (15 must-hold of
119), against the panel. Validation (ExioNAICS) reported: what the agent costs on real text. Aggregates only.

Usage (inside the test container, from backend/):
  python ../experiments/classical/codability.py collect <dev|shortmodern|refine_v2|tune|validation>
  python ../experiments/classical/codability.py fit
  python ../experiments/classical/codability.py blind      # refine_v2, once, with the weights in questions.py
"""
import json
import math
import random
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import exio  # noqa: E402
from coder import dev_cases  # noqa: E402
from jev_naics.agents import coder as D  # noqa: E402
from jev_naics.agents import ranker as K  # noqa: E402
from jev_naics.agents import retrieval as R  # noqa: E402
from jev_naics.classical import classify_classical, knowledge, read_abbreviations, specific_words, theme_words, tokens  # noqa: E402  # noqa: E402
from jev_naics.questions import (  # noqa: E402
    CLASSICAL_DECISION_GOLD_WEIGHT,
    CLASSICAL_MIN_SPECIFIC_WORDS,
    CODER_ACT_PROBABILITY,
    SEARCH_K,
)
from jev_naics.search_eval import saved_searcher, with_readings  # noqa: E402
from jev_naics.tree import sector_of  # noqa: E402
from learn_decision import fit  # noqa: E402


class A:
    """The codability agent's features and model, as designed (see the docstring)."""

    FEATURES = ("bias", "words", "max_idf", "idf_mass", "unknown_share", "money_share", "theme_words", "entropy",
                "sectors", "confusable")
    CODABILITY_PROBABILITY = 0.5
    WEIGHTS: dict = {}

    @staticmethod
    def features(description, words, theme, ranked):
        import re

        k = knowledge()
        idf = [k.industry_idf[w] for w in words]
        stems, raw = tokens(description), re.findall(r"\S+", description)
        total = sum(r.p for r in ranked[:10]) or 1.0
        q = [r.p / total for r in ranked[:10]]
        entropy = -sum(v * math.log(v) for v in q if v > 0) / math.log(len(q)) if len(q) > 1 else 0.0
        confusable = (ranked[1].p / ranked[0].p if len(ranked) > 1 and ranked[0].code[:4] == ranked[1].code[:4]
                      and ranked[0].p > 0 else 0.0)
        return {"bias": 1.0, "words": min(len(words), 10) / 10.0, "max_idf": max(idf, default=0.0) / 10.0,
                "idf_mass": min(sum(idf), 40.0) / 40.0,
                "unknown_share": sum(w not in k.industry_idf for w in stems) / len(stems) if stems else 1.0,
                "money_share": sum(bool(re.search(r"[\d$%€£]", t)) for t in raw) / len(raw) if raw else 0.0,
                "theme_words": min(len(theme), 5) / 5.0, "entropy": entropy,
                "sectors": len({sector_of(r.code) for r in ranked[:5]}) / 5.0, "confusable": confusable}

    @staticmethod
    def probability(x, weights=None):
        w = A.WEIGHTS if weights is None else weights
        z = sum(w.get(f, 0.0) * x[f] for f in A.FEATURES)
        return 1.0 / (1.0 + math.exp(-max(-30.0, min(30.0, z))))


HERE = Path(__file__).resolve().parent
EVALS = HERE.parents[1] / "backend" / "evals"
CACHE = exio.DATA / "ranker"


def refine_cases(name: str):
    s = saved_searcher(HERE / f"search_candidates_{name}.json")
    return [(c["ops_description"], {c["expect_code"]} if c.get("expect_code") else set(), bool(c.get("expect_hold")),
             s) for c in json.loads((EVALS / f"{name}.json").read_text(encoding="utf-8"))]


def items(name: str):
    if name == "dev":
        return dev_cases()
    if name in ("shortmodern", "refine_v2"):
        return refine_cases("refine_shortmodern" if name == "shortmodern" else name)
    s = saved_searcher(exio.search_path(name))
    return [(c["text"], set(c["codes"]), False, s) for c in exio.split(name)]


def collect(name: str) -> None:
    rows = []
    with_panel = name in ("dev", "shortmodern", "refine_v2")
    for text, golds, must_hold, searcher in items(name):
        searcher = with_readings(searcher)
        r = R.retrieve(text, searcher=searcher, search_k=SEARCH_K)
        words = specific_words(r.read)
        row = {"golds": sorted(golds), "must_hold": must_hold, "gated": False}
        if with_panel:
            row["panel"] = classify_classical(text, searcher=searcher).code
        if len(words) < CLASSICAL_MIN_SPECIFIC_WORDS or not r.fused or r.errors:
            rows.append({**row, "gated": True})
            continue
        ranked = K.rank(text, r)
        _span, theme = theme_words(text, read_abbreviations(text))
        x = A.features(text, words, theme, ranked)
        rows.append({**row, "code": ranked[0].code, "coder_p": D.probability(D.confidence_features(ranked, words)),
                     "x": [x[f] for f in A.FEATURES]})
    CACHE.mkdir(parents=True, exist_ok=True)
    (CACHE / f"codability-{name}.json").write_text(json.dumps({"features": A.FEATURES, "rows": rows}) + "\n")
    print(name, len(rows), "cases;", sum(r["gated"] for r in rows), "held by the vagueness gate or an empty list")


def load(name: str) -> list[dict]:
    saved = json.loads((CACHE / f"codability-{name}.json").read_text())
    if tuple(saved["features"]) != A.FEATURES:
        raise LookupError(f"codability-{name}: collected with other features; run collect {name}")
    return saved["rows"]


def outcome(row: dict, p_codable: float, bar: float, coder_bar: float = CODER_ACT_PROBABILITY) -> str:
    acted = not row["gated"] and p_codable >= bar and row["coder_p"] >= coder_bar
    if not acted:
        return "held, must hold" if row["must_hold"] else ("held, gold" if row["golds"] else "held")
    if row["must_hold"]:
        return "must-hold coded"
    return "right" if row["code"] in row["golds"] else "wrong"


def panel_outcome(row: dict) -> str:
    if not row.get("panel"):
        return "held, must hold" if row["must_hold"] else ("held, gold" if row["golds"] else "held")
    if row["must_hold"]:
        return "must-hold coded"
    return "right" if row["panel"] in row["golds"] else "wrong"


def summary(outs) -> str:
    c = Counter(outs)
    return (f"right {c['right']:3d}  wrong {c['wrong']:3d}  must-hold coded {c['must-hold coded']:3d}  "
            f"held (gold) {c['held, gold']:3d}  held (must hold) {c['held, must hold']:3d}")


def fit_codability() -> None:
    rows = {s: load(s) for s in ("dev", "shortmodern")}
    gold = [(r, s) for s, rs in rows.items() for r in rs if not r["gated"]]
    tune = [r for r in load("tune") if not r["gated"]]
    gw = float(CLASSICAL_DECISION_GOLD_WEIGHT)
    gx = [r["x"] for r, _ in gold]
    gy = [0.0 if r["must_hold"] or not r["golds"] else 1.0 for r, _ in gold]
    tx, ty = [r["x"] for r in tune], [1.0] * len(tune)
    idx = list(range(len(gold)))
    random.Random(5).shuffle(idx)
    folds = [idx[i::5] for i in range(5)]

    def prob(w, x):
        return 1 / (1 + math.exp(-max(-30, min(30, sum(a * b for a, b in zip(w, x))))))

    def cross_fit(l2):
        p = [0.0] * len(gold)
        for f in folds:
            held = set(f)
            tr = [i for i in idx if i not in held]
            w = fit([gx[i] for i in tr] + tx, [gy[i] for i in tr] + ty, l2, weights=[gw] * len(tr) + [1.0] * len(tx))
            for i in f:
                p[i] = prob(w, gx[i])
        return p

    cv = {}
    for l2 in (0.1, 1.0, 10.0):
        p = cross_fit(l2)
        cv[l2] = -sum(y * math.log(q + 1e-9) + (1 - y) * math.log(1 - q + 1e-9) for q, y in zip(p, gy)) / len(gy)
    l2 = min(cv, key=cv.get)
    print(f"gold rows {len(gold)} (codable {int(sum(gy))}, must hold {len(gy) - int(sum(gy))}), tune rows {len(tune)}; "
          f"gold CV log-loss by L2 {({k: round(v, 4) for k, v in cv.items()})} -> {l2}")
    oof = cross_fit(l2)
    p_of = {id(r): q for (r, _), q in zip(gold, oof)}  # the same row objects as `rows`
    print(f"\nthe flow on the gold sets (cross-fitted P(codable); coder at {CODER_ACT_PROBABILITY}); panel first:")
    for s, rs in rows.items():
        print(f"  {s:12s} panel     {summary(panel_outcome(r) for r in rs)}")
    safe = None
    for bar in [round(0.05 * i, 2) for i in range(0, 20)]:
        line = {s: [outcome(r, p_of.get(id(r), 0.0), bar) for r in rs] for s, rs in rows.items()}
        bad = sum(o in ("wrong", "must-hold coded") for out in line.values() for o in out)
        if bad == 0 and safe is None:
            safe = bar
        print(f"  bar {bar:.2f}  " + "  |  ".join(f"{s}: {summary(o)}" for s, o in line.items()))
    print(f"lowest codability bar with no wrong code and no must-hold coded: {safe}")
    w = fit(gx + tx, gy + ty, l2, weights=[gw] * len(gx) + [1.0] * len(tx))
    weights = {f: round(v, 4) for f, v in zip(A.FEATURES, w)}
    print("CODABILITY_WEIGHTS =", json.dumps(weights))
    val = [r for r in load("validation") if not r["gated"]]
    for bar in sorted({0.5, safe or 0.5}):
        kept = [r for r in val if A.probability(dict(zip(A.FEATURES, r["x"])), weights) >= bar]
        acted = [r for r in kept if r["coder_p"] >= CODER_ACT_PROBABILITY]
        base = [r for r in val if r["coder_p"] >= CODER_ACT_PROBABILITY]
        print(f"validation, codability bar {bar}: passes {len(kept)} of {len(val)}; the flow codes {len(acted)} "
              f"({sum(r['code'] in r['golds'] for r in acted)} label matches), against {len(base)} "
              f"({sum(r['code'] in r['golds'] for r in base)}) without the agent")


def blind() -> None:
    rows = load("refine_v2")
    print(f"refine_v2 ({len(rows)} cases, {sum(r['must_hold'] for r in rows)} must hold), run once:")
    print(f"  panel {summary(panel_outcome(r) for r in rows)}")
    print(f"  flow  {summary(outcome(r, A.probability(dict(zip(A.FEATURES, r['x']))), A.CODABILITY_PROBABILITY) if not r['gated'] else outcome(r, 0.0, 1.0) for r in rows)}")  # noqa: E501


if __name__ == "__main__":
    cmd = sys.argv[1]
    if cmd == "collect":
        collect(sys.argv[2])
    elif cmd == "fit":
        fit_codability()
    else:
        blind()
