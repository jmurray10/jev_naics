"""Revision 2, phase 2 (docs/CLASSICAL_AGENTS_PEAS.md section 8): fit and measure the ranker by pick accuracy (the
first candidate is a gold code) and MRR, against the baselines: revision 1's panel, the fused list's own order, the
vector retriever alone, and the flat classifier (the single-agent alternative).

Discipline (ML eval notes): the ranker trains on ExioNAICS tune only; the L2 strength and the feature groups are
chosen by 5-fold cross-validation on tune, folds grouped by case (a case's 50 candidates never straddle a fold);
validation compares the designs once the weights are fixed, with a paired bootstrap; dev and assist dev are reported,
never trained on; sealed is not read. Prints aggregates only; the per-case rows are cached in .scratch/exionaics/.

Usage (inside the test container, from backend/):
  python ../experiments/classical/ranker.py collect <dev|assist|tune|validation>
  python ../experiments/classical/ranker.py cv          # tune: L2, ablations, out-of-fold pick accuracy
  python ../experiments/classical/ranker.py fit         # tune: the weights, printed for questions.py
  python ../experiments/classical/ranker.py report      # every collected set, with the weights in questions.py
"""
import json
import math
import random
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import exio  # noqa: E402
from funnel import gold_cases  # noqa: E402
from jev_naics.agents import ranker as K  # noqa: E402
from jev_naics.agents import retrieval as R  # noqa: E402
from jev_naics.classical import classify_classical  # noqa: E402
from jev_naics.full_eval import FULL_EVALS  # noqa: E402
from jev_naics.questions import RANKER_WEIGHTS, SEARCH_K  # noqa: E402
from jev_naics.search_eval import ASSIST_CANDIDATES, ASSIST_DEV, MESSY_DEV, saved_searcher, with_readings  # noqa
from learn_decision import solve  # noqa: E402

CACHE = exio.DATA / "ranker"
BASELINES = ("panel", "search", "vector", "classifier", "fused")
GROUPS = {"retrievers": ("rr_search", "rr_index", "rr_vector", "rel_search", "rel_index", "rel_vector",
                         "retrievers"),
          "classifier": ("classifier", "rr_classifier"), "sibling contrast": ("sibling_contrast",),
          "group mass": ("group_mass", "sector_mass"),
          "revision 1 checks": ("theme_coverage", "exclusion")}


def cases(name: str):
    if name == "dev":
        return [c for c in gold_cases(FULL_EVALS) + gold_cases(MESSY_DEV) if c[1]], saved_searcher()
    if name == "assist":
        return [c for c in gold_cases(ASSIST_DEV) if c[1]], saved_searcher(ASSIST_CANDIDATES)
    return [(c["text"], set(c["codes"])) for c in exio.split(name)], saved_searcher(exio.search_path(name))


def collect(name: str) -> None:
    items, searcher = cases(name)
    searcher = with_readings(searcher)
    rows = []
    for text, golds in items:
        r = R.retrieve(text, searcher=searcher, search_k=SEARCH_K)
        feats = K.features(text, r)
        c = classify_classical(text, searcher=searcher).classical or {}
        votes = c.get("votes", {})
        panel = (c.get("decision") or {}).get("candidate") or next((v for v in votes.values() if v), None)
        cls = R.classifier_scores(r.text)
        base = {"panel": panel, "search": (r.lists.get("search") or [(None, 0)])[0][0],
                "vector": (r.lists.get("vector") or [(None, 0)])[0][0],
                "classifier": max(cls, key=cls.get) if cls else None,
                "fused": r.fused[0][0] if r.fused else None}
        rows.append({"golds": sorted(golds), "base": base,
                     "cands": [[code, [x[f] for f in K.FEATURES]] for code, x in feats.items()]})
    CACHE.mkdir(parents=True, exist_ok=True)
    (CACHE / f"{name}.json").write_text(json.dumps({"features": K.FEATURES, "rows": rows}) + "\n", encoding="utf-8")
    print(name, len(rows), "cases collected")


def load(name: str) -> list[dict]:
    """The cached rows; refuses a cache made with other features (re-collect)."""
    saved = json.loads((CACHE / f"{name}.json").read_text(encoding="utf-8"))
    if not isinstance(saved, dict) or tuple(saved["features"]) != K.FEATURES:
        raise LookupError(f"{name}: the cache was collected with other features; run collect {name}")
    return saved["rows"]


# ---- logistic regression (pure Python, Newton's method, L2 on every weight but the bias) ------------------------

def fit(xs: list[list[float]], ys: list[float], l2: float, iters: int = 30) -> list[float]:
    n = len(xs[0])
    w = [0.0] * n
    for _ in range(iters):
        grad = [0.0] * n
        hess = [[0.0] * n for _ in range(n)]
        for x, y in zip(xs, ys):
            p = 1 / (1 + math.exp(-max(-30, min(30, sum(a * b for a, b in zip(w, x))))))
            g, h = p - y, p * (1 - p)
            for i in range(n):
                xi = x[i]
                if xi:
                    grad[i] += g * xi
                    hi, row = h * xi, hess[i]
                    for j in range(i, n):
                        if x[j]:
                            row[j] += hi * x[j]
        for i in range(n):
            for j in range(i):
                hess[i][j] = hess[j][i]
        for i in range(1, n):
            grad[i] += l2 * w[i]
            hess[i][i] += l2
        step = solve(hess, grad)
        w = [a - b for a, b in zip(w, step)]
        if max(abs(s) for s in step) < 1e-6:
            break
    return w


def design(rows: list[dict], keep: tuple[int, ...]):
    xs, ys = [], []
    for row in rows:
        golds = set(row["golds"])
        for code, x in row["cands"]:
            xs.append([x[i] for i in keep])
            ys.append(float(code in golds))
    return xs, ys


def picks(rows: list[dict], w: list[float], keep: tuple[int, ...]) -> list[int | None]:
    """The gold's rank after ranking each case's candidates by w (None: not in the list)."""
    out = []
    for row in rows:
        golds = set(row["golds"])
        scored = sorted(((-sum(a * x[i] for a, i in zip(w, keep)), n, code) for n, (code, x) in
                         enumerate(row["cands"])))
        out.append(next((n for n, (_s, _o, code) in enumerate(scored, start=1) if code in golds), None))
    return out


def log_loss(rows, w, keep) -> float:
    xs, ys = design(rows, keep)
    eps, total = 1e-9, 0.0
    for x, y in zip(xs, ys):
        p = 1 / (1 + math.exp(-max(-30, min(30, sum(a * b for a, b in zip(w, x))))))
        total -= y * math.log(p + eps) + (1 - y) * math.log(1 - p + eps)
    return total / len(xs)


def folds(rows: list[dict], k: int = 5) -> list[list[int]]:
    idx = list(range(len(rows)))
    random.Random(5).shuffle(idx)
    return [idx[i::k] for i in range(k)]


def cross_validate(rows, keep, l2) -> dict:
    ranks, loss = [None] * len(rows), 0.0
    for fold in folds(rows):
        held = set(fold)
        train = [rows[i] for i in range(len(rows)) if i not in held]
        test = [rows[i] for i in fold]
        w = fit(*design(train, keep), l2)
        for i, r in zip(fold, picks(test, w, keep)):
            ranks[i] = r
        loss += log_loss(test, w, keep) * len(fold)
    return {"pick": accuracy(ranks), "mrr": round(sum(1 / r for r in ranks if r) / len(ranks), 4),
            "log_loss": round(loss / len(rows), 5)}


def accuracy(ranks) -> float:
    return round(sum(r == 1 for r in ranks) / len(ranks), 4)


def cv() -> None:
    rows = load("tune")
    all_ = tuple(range(len(K.FEATURES)))
    print("tune, 5-fold CV grouped by case; baselines (no fitting):",
          {b: round(sum(r["base"][b] in r["golds"] for r in rows) / len(rows), 4) for b in BASELINES})
    scores = {l2: cross_validate(rows, all_, l2) for l2 in (0.1, 1.0, 10.0, 100.0)}
    for l2, s in scores.items():
        print(f"  all features, L2 {l2:<6}: {s}")
    l2 = min(scores, key=lambda v: scores[v]["log_loss"])
    print(f"  chosen L2 (lowest CV log-loss): {l2}")
    for group, names in GROUPS.items():
        keep = tuple(i for i, f in enumerate(K.FEATURES) if f not in names)
        print(f"  without {group:18s}: {cross_validate(rows, keep, l2)}")
    only = tuple(i for i, f in enumerate(K.FEATURES) if f in ("bias", "rr_fused"))
    print(f"  the fused order alone       : {cross_validate(rows, only, l2)}")


def fit_weights() -> None:
    rows = load("tune")
    l2 = float(sys.argv[2]) if len(sys.argv) > 2 else 1.0
    keep = tuple(range(len(K.FEATURES)))
    w = fit(*design(rows, keep), l2)
    print(f"L2 {l2}, {sum(len(r['cands']) for r in rows)} candidate rows from {len(rows)} tune cases")
    print("RANKER_WEIGHTS =", json.dumps({f: round(v, 4) for f, v in zip(K.FEATURES, w)}, indent=4))


def bootstrap(a: list[bool], b: list[bool], n: int = 2000) -> tuple[float, float, float]:
    """Paired bootstrap of the accuracy difference a - b: (low, high) of the 95% interval, and the share <= 0."""
    rng, m = random.Random(7), len(a)
    deltas = []
    for _ in range(n):
        idx = [rng.randrange(m) for _ in range(m)]
        deltas.append(sum(a[i] - b[i] for i in idx) / m)
    deltas.sort()
    return round(deltas[int(0.025 * n)], 4), round(deltas[int(0.975 * n)], 4), sum(d <= 0 for d in deltas) / n


def report() -> None:
    keep = tuple(range(len(K.FEATURES)))
    w = [RANKER_WEIGHTS.get(f, 0.0) for f in K.FEATURES]
    for name in ("dev", "assist", "tune", "validation"):
        if not (CACHE / f"{name}.json").exists():
            continue
        rows = load(name)
        ranks = picks(rows, w, keep)
        right = [r == 1 for r in ranks]
        print(f"\n=== {name} ({len(rows)} cases){'  [trained on]' if name == 'tune' else ''}")
        print(f"  ranker: pick {accuracy(ranks)}  MRR {sum(1 / r for r in ranks if r) / len(ranks):.4f}  "
              f"gold in list {sum(r is not None for r in ranks) / len(ranks):.4f}")
        for b in BASELINES:
            base = [r["base"][b] in r["golds"] for r in rows]
            lo, hi, p = bootstrap(right, base)
            print(f"  {b:10s} pick {sum(base) / len(rows):.4f}   ranker - {b}: [{lo:+.4f}, {hi:+.4f}]  P(<=0) {p:.3f}")


if __name__ == "__main__":
    cmd = sys.argv[1]
    if cmd == "collect":
        collect(sys.argv[2])
    else:
        {"cv": cv, "fit": fit_weights, "report": report}[cmd]()
