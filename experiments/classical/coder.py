"""Revision 2, phase 3 (docs/CLASSICAL_AGENTS_PEAS.md section 8): the coder.

`calibration` (the first measurement): is the ranker's P(right) for its top candidate calibrated, and what does the
utility bar do? The coder acts on the top candidate when EU(act) > EU(hold):
with U(right) = 1, U(hold) = 0, U(wrong) = -CODER_WRONG_COST, that is P >= cost / (1 + cost). The bar is derived from
the utilities, not tuned. Calibration (Platt scaling: P' = sigmoid(a logit(P) + b)) is fitted on validation, the
split for choosing; the reliability table is printed before and after. Uses ranker.py's cached rows (gold cases
only; must-hold cases are measured by the real harness, regress.py and --classical-eval). Aggregates only.

`collect <set>` and `fit`: the coder's own confidence model (agents/coder.py), after the calibration showed the
ranker's P does not transfer from noisy company labels to clean text. Rows: every case that passes the vagueness gate
(the dev sets' must-hold cases too, as negatives); label: the ranker's top candidate is a gold code. Trained on tune
and the dev sets, gold rows weighted CLASSICAL_DECISION_GOLD_WEIGHT; L2 by 5-fold CV; the bar is the lowest at which
the dev sets' cross-fitted predictions code nothing wrong; validation reported; sealed not read.

Usage (inside the test container, from backend/):
  python ../experiments/classical/coder.py calibration
  python ../experiments/classical/coder.py collect <dev|tune|validation>
  python ../experiments/classical/coder.py fit
"""
import math
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import ranker as X  # noqa: E402
from jev_naics.agents import ranker as K  # noqa: E402
from jev_naics.questions import RANKER_WEIGHTS  # noqa: E402
from learn_decision import solve  # noqa: E402

COST = 1.5


def tops(rows):
    """(P of the ranker's top candidate, whether it is a gold code) per case."""
    w = [RANKER_WEIGHTS.get(f, 0.0) for f in K.FEATURES]
    out = []
    for row in rows:
        best = max(row["cands"], key=lambda cx: sum(a * b for a, b in zip(w, cx[1])))
        z = sum(a * b for a, b in zip(w, best[1]))
        out.append((1 / (1 + math.exp(-max(-30, min(30, z)))), best[0] in set(row["golds"])))
    return out


def logit(p: float) -> float:
    p = min(max(p, 1e-6), 1 - 1e-6)
    return math.log(p / (1 - p))


def platt(pairs, iters: int = 50) -> tuple[float, float]:
    """Logistic regression of the outcome on logit(P): (a, b), by Newton's method."""
    a, b = 1.0, 0.0
    for _ in range(iters):
        g, h = [0.0, 0.0], [[0.0, 0.0], [0.0, 0.0]]
        for p, y in pairs:
            x = logit(p)
            q = 1 / (1 + math.exp(-max(-30, min(30, a * x + b))))
            g[0] += (q - y) * x
            g[1] += q - y
            w = q * (1 - q)
            h[0][0] += w * x * x
            h[0][1] += w * x
            h[1][1] += w
        h[1][0] = h[0][1]
        step = solve(h, g)
        a, b = a - step[0], b - step[1]
        if max(map(abs, step)) < 1e-9:
            break
    return a, b


def calibrate(p: float, a: float, b: float) -> float:
    return 1 / (1 + math.exp(-max(-30, min(30, a * logit(p) + b))))


def reliability(pairs, title: str) -> None:
    print(f"  {title}: bin, cases, mean P, observed")
    edges = (0.0, 0.1, 0.2, 0.3, 0.4, 0.5, 0.6, 0.7, 0.8, 1.01)
    for lo, hi in zip(edges, edges[1:]):
        b = [(p, y) for p, y in pairs if lo <= p < hi]
        if b:
            print(f"    [{lo:.1f}, {min(hi, 1):.1f})  {len(b):5d}  {sum(p for p, _ in b) / len(b):.3f}  "
                  f"{sum(y for _, y in b) / len(b):.3f}")
    ece = sum(abs(sum(p for p, _ in b) - sum(y for _, y in b)) for b in
              ([(p, y) for p, y in pairs if lo <= p < hi] for lo, hi in zip(edges, edges[1:]))) / len(pairs)
    print(f"    expected calibration error {ece:.4f}")


def curve(pairs, bars) -> None:
    print("    bar, coded, right, wrong (off-label), precision")
    for bar in bars:
        acted = [y for p, y in pairs if p >= bar]
        r = sum(acted)
        print(f"    {bar:.2f}  {len(acted):5d}  {r:5d}  {len(acted) - r:5d}  "
              f"{r / len(acted) if acted else float('nan'):.3f}")


def main() -> None:
    bar = COST / (1 + COST)
    val = tops(X.load("validation"))
    print(f"utility bar: P >= {bar:.2f} (wrong costs {COST}, hold 0, right 1)")
    print("\n=== validation (5,000; labels noisy): the ranker's P as fitted")
    reliability(val, "before")
    a, b = platt(val)
    print(f"  Platt scaling fitted on validation: a {a:.4f}, b {b:.4f}")
    cal = [(calibrate(p, a, b), y) for p, y in val]
    reliability(cal, "after")
    print("  the coder at the utility bar, and around it (calibrated P):")
    curve(cal, (0.4, 0.5, bar, 0.7, 0.8))
    for name in ("tune", "dev", "assist"):
        pairs = [(calibrate(p, a, b), y) for p, y in tops(X.load(name))]
        print(f"\n=== {name} ({len(pairs)} gold cases){' [ranker trained on]' if name == 'tune' else ''}")
        reliability(pairs, "calibrated")
        curve(pairs, (0.4, 0.5, bar, 0.7, 0.8))


# ---- the coder's confidence model -----------------------------------------------------------------------------

def dev_cases():
    """(text, golds, must_hold) for every dev-set case, with the searcher its saved results need."""
    import json

    from jev_naics.full_eval import FULL_EVALS
    from jev_naics.search_eval import ASSIST_CANDIDATES, ASSIST_DEV, MESSY_DEV, saved_searcher

    out = []
    for path, searcher in ((FULL_EVALS, saved_searcher()), (MESSY_DEV, saved_searcher()),
                           (ASSIST_DEV, saved_searcher(ASSIST_CANDIDATES))):
        for c in json.loads(Path(path).read_text(encoding="utf-8")):
            gold = c.get("expect_code")
            out.append((c["ops_description"], {gold} if gold else set(), c.get("expect_hold", gold is None),
                        searcher))
    return out


def collect(name: str) -> None:
    import json

    import exio
    from jev_naics.agents import coder as D2
    from jev_naics.agents import retrieval as R
    from jev_naics.classical import specific_words
    from jev_naics.questions import CLASSICAL_MIN_SPECIFIC_WORDS, SEARCH_K
    from jev_naics.search_eval import saved_searcher, with_readings
    from label_batch import load_labels

    labels = load_labels() if name == "tune" else {}  # a person's labels (label_batch.py) override the dataset's
    if name == "dev":
        items, ids = dev_cases(), None
    else:
        s = saved_searcher(exio.search_path(name))
        split = exio.split(name)
        items, ids = [(c["text"], set(c["codes"]), False, s) for c in split], [c["id"] for c in split]
    rows, gated = [], 0
    for n, (text, golds, must_hold, searcher) in enumerate(items):
        label = labels.get(ids[n]) if ids else None
        if label:
            golds, must_hold = ({label["code"]}, False) if label["decision"] == "CODE" else (set(), True)
        r = R.retrieve(text, searcher=with_readings(searcher), search_k=SEARCH_K)
        words = specific_words(r.read)
        if len(words) < CLASSICAL_MIN_SPECIFIC_WORDS or not r.fused:
            gated += 1
            rows.append({"gated": True, "must_hold": must_hold, "gold": bool(golds), "labelled": bool(label)})
            continue
        ranked = K.rank(text, r)
        x = D2.confidence_features(ranked, words)
        rows.append({"gated": False, "must_hold": must_hold, "gold": bool(golds), "code": ranked[0].code,
                     "id": text[:70] if name == "dev" else None, "labelled": bool(label),
                     "y": float(ranked[0].code in golds and not must_hold),
                     "x": [x[f] for f in D2.CONFIDENCE_FEATURES]})
    X.CACHE.mkdir(parents=True, exist_ok=True)
    (X.CACHE / f"coder-{name}.json").write_text(json.dumps({"features": D2.CONFIDENCE_FEATURES, "rows": rows}) + "\n")
    print(name, len(rows), "cases;", gated, "held by the vagueness gate or an empty list")


def load_coder(name: str) -> list[dict]:
    import json

    from jev_naics.agents import coder as D2

    saved = json.loads((X.CACHE / f"coder-{name}.json").read_text())
    if tuple(saved["features"]) != D2.CONFIDENCE_FEATURES:
        raise LookupError(f"coder-{name}: collected with other features; run collect {name}")
    return saved["rows"]


def outcome(row: dict, p: float, bar: float) -> str:
    if row["gated"] or p < bar:
        return "held, must hold" if row["must_hold"] else "held"
    if row["must_hold"]:
        return "wrong (must hold)"
    return "right" if row["y"] else "wrong"


def fit_coder() -> None:
    import random

    from jev_naics.agents import coder as D2
    from jev_naics.questions import CLASSICAL_DECISION_GOLD_WEIGHT
    from learn_decision import fit

    # Gold: the dev sets and every tune row a person labelled (label_batch.py); other tune rows keep the dataset label.
    tune = load_coder("tune")
    dev = load_coder("dev") + [r for r in tune if r.get("labelled")]
    train = [(r, float(CLASSICAL_DECISION_GOLD_WEIGHT)) for r in dev if not r["gated"]] + \
        [(r, 1.0) for r in tune if not r["gated"] and not r.get("labelled")]
    xs, ys, ws = [r["x"] for r, _ in train], [r["y"] for r, _ in train], [w for _, w in train]
    idx = list(range(len(train)))
    random.Random(5).shuffle(idx)
    folds = [idx[i::5] for i in range(5)]

    def cross_fit(l2):
        p = [0.0] * len(train)
        for f in folds:
            held = set(f)
            tr = [i for i in idx if i not in held]
            w = fit([xs[i] for i in tr], [ys[i] for i in tr], l2, weights=[ws[i] for i in tr])
            for i in f:
                p[i] = 1 / (1 + math.exp(-max(-30, min(30, sum(a * b for a, b in zip(w, xs[i]))))))
        return p

    cv = {}
    for l2 in (0.01, 0.1, 1.0, 10.0):
        p = cross_fit(l2)
        cv[l2] = sum(-(y * math.log(q + 1e-9) + (1 - y) * math.log(1 - q + 1e-9)) * w
                     for q, y, w in zip(p, ys, ws)) / sum(ws)
    l2 = min(cv, key=cv.get)
    print("training rows:", len(train), "(dev", sum(1 for r in dev if not r["gated"]), "+ tune",
          sum(1 for r in tune if not r["gated"]), "); weighted CV log-loss by L2:",
          {k: round(v, 4) for k, v in cv.items()}, "->", l2)
    oof = cross_fit(l2)
    n_dev = sum(1 for r in dev if not r["gated"])
    dev_p = iter(oof[:n_dev])
    dev_probs = [0.0 if r["gated"] else next(dev_p) for r in dev]
    bars = [round(0.30 + 0.025 * i, 3) for i in range(27)]
    print(f"\ngold: the dev sets and {sum(1 for r in tune if r.get('labelled'))} labelled tune rows "
          "(cross-fitted P): bar, right, wrong, must-hold coded, held")
    safe = None
    for bar in bars:
        out = [outcome(r, p, bar) for r, p in zip(dev, dev_probs)]
        wrong = out.count("wrong") + out.count("wrong (must hold)")
        if wrong == 0 and safe is None:
            safe = bar
        print(f"  {bar:.3f}  {out.count('right'):3d}  {out.count('wrong'):3d}  {out.count('wrong (must hold)'):3d}  "
              f"{out.count('held') + out.count('held, must hold'):3d}")
    print(f"lowest bar with no wrong dev code: {safe}")
    w = fit(xs, ys, l2, weights=ws)
    weights = {f: round(v, 4) for f, v in zip(D2.CONFIDENCE_FEATURES, w)}
    print("CODER_WEIGHTS =", json_dumps(weights))
    val = load_coder("validation")
    print("\nvalidation (5,000; noisy labels), the fitted model: bar, coded, label matches, rate")
    for bar in (0.4, 0.5, 0.6, safe or 0.6, 0.7, 0.8):
        acted = [r["y"] for r in val if not r["gated"] and D2.probability(dict(zip(D2.CONFIDENCE_FEATURES, r["x"])),
                                                                         weights) >= bar]
        print(f"  {bar:.3f}  {len(acted):5d}  {int(sum(acted)):5d}  {sum(acted) / len(acted) if acted else 0:.3f}")


def json_dumps(d) -> str:
    import json

    return json.dumps(d)


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "calibration"
    if cmd == "calibration":
        main()
    elif cmd == "collect":
        collect(sys.argv[2])
    else:
        fit_coder()
