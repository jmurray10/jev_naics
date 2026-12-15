"""Learn Jev off's decision: a logistic regression on classical.decide's features, predicting whether the candidate
is right. Classical statistical learning (ML notes: logistic regression; k-fold cross-validation; L2 shrinkage), pure
Python, no model call. Training rows: the dev sets (gold; a must-hold case is a 0 for any candidate) and the
ExioNAICS tune split (1 when the candidate is one of the dataset's labels). The operating point (the bar P must clear
to act) is chosen on the validation split, never on sealed.
Usage (inside the test container, from backend/; needs .scratch/exionaics):
  python ../experiments/classical/learn_decision.py
Prints the cross-validated choice of L2 strength, the weights, and the coverage / match curve on validation.
"""
import json
import math
import random
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import exio  # noqa: E402
from jev_naics import classical  # noqa: E402
from jev_naics.classical import DECISION_FEATURES, classify_classical  # noqa: E402
from jev_naics.env import repo_root  # noqa: E402
from jev_naics.search_eval import ASSIST_CANDIDATES, saved_searcher, with_readings  # noqa: E402


def collect(cases, searcher):
    """(features, label, outcome info) for every case that reaches the decision. The decision is what is learned, so
    features are collected with it off, and the switch is restored after: never changed at import, since tests
    import this module in the same process as everything else."""
    out = []
    saved, classical.CLASSICAL_DECISION = classical.CLASSICAL_DECISION, 0
    try:
        results = [(classify_classical(text, searcher=searcher), labels, must_hold)
                   for text, labels, must_hold in cases]
    finally:
        classical.CLASSICAL_DECISION = saved
    for r, labels, must_hold in results:
        d = r.classical.get("decision")
        if not d:
            continue
        y = 0.0 if must_hold else float(d["candidate"] in labels)
        out.append(([d["features"][f] for f in DECISION_FEATURES], y, d))
    return out


def dev_rows():
    E = repo_root() / "evals"
    rows = []
    for name, s in (("full_naics", saved_searcher()), ("messy_dev", saved_searcher()),
                    ("assist_dev", saved_searcher(ASSIST_CANDIDATES))):
        cases = json.loads((E / f"{name}.json").read_text(encoding="utf-8"))
        rows += collect([(c["ops_description"], {c["expect_code"]} if c.get("expect_code") else set(),
                          c.get("expect_hold", c.get("expect_code") is None)) for c in cases], with_readings(s))
    return rows


def exio_rows(split):
    s = saved_searcher(exio.search_path(split))
    return collect([(c["text"], set(c["codes"]), False) for c in exio.split(split)], s)


def solve(a, b):
    """Gaussian elimination with partial pivoting."""
    n = len(b)
    m = [row[:] + [b[i]] for i, row in enumerate(a)]
    for col in range(n):
        piv = max(range(col, n), key=lambda r: abs(m[r][col]))
        m[col], m[piv] = m[piv], m[col]
        for r in range(n):
            if r != col and m[col][col]:
                f = m[r][col] / m[col][col]
                m[r] = [x - f * y for x, y in zip(m[r], m[col])]
    return [m[i][n] / m[i][i] if m[i][i] else 0.0 for i in range(n)]


def fit(xs, ys, l2, iters=25, weights=None):
    """L2-regularised logistic regression by Newton's method (the bias is not shrunk). `weights` weighs each row's
    log-loss: the gold dev rows count more than the noisy ExioNAICS labels (round 3)."""
    k = len(xs[0])
    w = [0.0] * k
    weights = weights or [1.0] * len(xs)
    for _ in range(iters):
        grad = [0.0] * k
        hess = [[0.0] * k for _ in range(k)]
        for x, y, r in zip(xs, ys, weights):
            p = 1 / (1 + math.exp(-max(-30, min(30, sum(a * b for a, b in zip(w, x))))))
            for i in range(k):
                grad[i] += r * (p - y) * x[i]
                for j in range(k):
                    hess[i][j] += r * p * (1 - p) * x[i] * x[j]
        for i in range(1, k):
            grad[i] += l2 * w[i]
            hess[i][i] += l2
        step = solve(hess, grad)
        w = [a - b for a, b in zip(w, step)]
    return w


def prob(w, x):
    return 1 / (1 + math.exp(-max(-30, min(30, sum(a * b for a, b in zip(w, x))))))


def log_loss(w, xs, ys):
    eps = 1e-9
    return -sum(y * math.log(prob(w, x) + eps) + (1 - y) * math.log(1 - prob(w, x) + eps)
                for x, y in zip(xs, ys)) / len(xs)


def cross_validate(xs, ys, l2s=(0.01, 0.1, 1.0, 10.0), k=5):
    idx = list(range(len(xs)))
    random.Random(5).shuffle(idx)
    folds = [idx[i::k] for i in range(k)]
    scores = {}
    for l2 in l2s:
        loss = 0.0
        for f in folds:
            held = set(f)
            tr = [i for i in idx if i not in held]
            w = fit([xs[i] for i in tr], [ys[i] for i in tr], l2)
            loss += log_loss(w, [xs[i] for i in f], [ys[i] for i in f]) * len(f)
        scores[l2] = round(loss / len(xs), 4)
    return scores


def curve(w, rows, bars):
    out = []
    for bar in bars:
        acted = [(y, d) for x, y, d in rows if prob(w, x) >= bar and not d["vetoed"]]
        right = sum(y for y, _ in acted)
        out.append({"bar": bar, "coded": len(acted), "right": int(right),
                    "rate": round(right / len(acted), 4) if acted else None})
    return out


def main():
    dev, tune = dev_rows(), exio_rows("tune")
    train = dev + tune
    xs, ys = [x for x, _, _ in train], [y for _, y, _ in train]
    from jev_naics.questions import CLASSICAL_DECISION_GOLD_WEIGHT

    rw = [float(CLASSICAL_DECISION_GOLD_WEIGHT)] * len(dev) + [1.0] * len(tune)
    cv = cross_validate(xs, ys)
    l2 = min(cv, key=cv.get)
    w = fit(xs, ys, l2, weights=rw)
    weights = {f: round(v, 4) for f, v in zip(DECISION_FEATURES, w)}
    print("training rows:", len(train), "(dev", len(dev), "+ tune", len(tune), ") positives:", int(sum(ys)))
    print("5-fold CV log-loss by L2:", cv, "-> L2", l2)
    print("weights:", json.dumps(weights))
    bars = [round(0.3 + 0.05 * i, 2) for i in range(13)]
    val = exio_rows("validation")
    print("\nvalidation (5,000; labels noisy): bar, coded, label matches, match rate")
    for c in curve(w, val, bars):
        print(f"  {c['bar']:.2f}  {c['coded']:5d}  {c['right']:5d}  {c['rate']}")
    print("\ndev (gold; in training, so optimistic): bar, coded, right, wrong")
    for c in curve(w, dev, bars):
        print(f"  {c['bar']:.2f}  {c['coded']:5d}  {c['right']:5d}  {c['coded'] - c['right']}")
    (exio.DATA / "decision-learned.json").write_text(json.dumps({"l2": l2, "cv": cv, "weights": weights}) + "\n")


if __name__ == "__main__":
    main()
