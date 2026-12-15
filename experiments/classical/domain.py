"""Revision 2, phase 2, option 2 (agreed 2026-12-15): one ranker signal learned from real company text. A multinomial
Naive Bayes over sectors, trained on the ExioNAICS tune descriptions and their labels (uniform prior; a row with
several labelled sectors counts toward each, split evenly). Census wording and company wording differ, and 303 of the
ranker's 531 tune misses with the gold in the list picked another sector; this asks whether in-domain text fixes that.

No leakage: every row's domain signal comes from a model that never saw the row. In the ranker's cross-validation it
is nested (outer folds as ranker.py's; within each outer training set an inner 5-fold cross-fit gives the training
rows their signal, and a model on the whole outer training set gives the held-out rows theirs). For validation, the
ranker trains on tune with the cross-fitted signal and validation's comes from a model on all of tune.

Usage (inside the test container, from backend/; after ranker.py collect tune and validation):
  python ../experiments/classical/domain.py
"""
import math
import random
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import exio  # noqa: E402
import ranker as X  # noqa: E402
from jev_naics import classical as C  # noqa: E402
from jev_naics.agents import ranker as K  # noqa: E402
from jev_naics.tree import sector_of  # noqa: E402

ALPHAS = (0.1, 0.3, 1.0)


def census_sector_posterior(text: str, alpha: float = 0.1) -> dict[str, float]:
    """The comparison: the same model trained on the Census text (the classifier's counts summed by sector); it was
    the ranker's activity-fit feature, dropped after it added nothing."""
    from jev_naics.agents import retrieval as R

    nb = R.naive_bayes()
    counts, totals = {}, Counter()
    for c, n in nb.totals.items():
        totals[sector_of(c)] += n
    words = [w for w in C.tokens(text) if w in nb.counts]
    if not words:
        return {}
    for w in set(words):
        row = Counter()
        for c, n in nb.counts[w].items():
            row[sector_of(c)] += n
        counts[w] = row
    score = {s: sum(math.log((counts[w][s] + alpha) / (totals[s] + alpha * nb.vocab)) for w in words) for s in totals}
    top = max(score.values())
    z = sum(math.exp(x - top) for x in score.values())
    return {s: math.exp(x - top) / z for s, x in score.items()}


def nb_fit(docs: list[tuple[str, list[str]]], alpha: float):
    counts: dict[str, Counter] = {}
    totals: Counter = Counter()
    for text, codes in docs:
        sectors = sorted({sector_of(c) for c in codes})
        bag = Counter(C.tokens(text))
        for s in sectors:
            row = counts.setdefault(s, Counter())
            for w, n in bag.items():
                row[w] += n / len(sectors)
                totals[s] += n / len(sectors)
    vocab = {w for row in counts.values() for w in row}
    return counts, totals, vocab, alpha


def nb_predict(model, text: str) -> dict[str, float]:
    counts, totals, vocab, alpha = model
    words = [w for w in C.tokens(text) if w in vocab]
    if not words:
        return {}
    v = len(vocab)
    score = {s: sum(math.log((counts[s][w] + alpha) / (totals[s] + alpha * v)) for w in words) for s in counts}
    top = max(score.values())
    z = sum(math.exp(x - top) for x in score.values())
    return {s: math.exp(x - top) / z for s, x in score.items()}


def cross_fit(docs, idx: list[int], alpha: float, k: int = 5) -> dict[int, dict[str, float]]:
    """Each doc in idx gets a sector posterior from a model trained on the other folds of idx."""
    order = idx[:]
    random.Random(11).shuffle(order)
    out = {}
    for f in range(k):
        held = order[f::k]
        heldset = set(held)
        model = nb_fit([docs[i] for i in order if i not in heldset], alpha)
        for i in held:
            out[i] = nb_predict(model, docs[i][0])
    return out


def with_domain(rows: list[dict], post: dict[int, dict[str, float]], idx) -> list[dict]:
    """Rows with the domain signal appended to each candidate's features."""
    return [{**rows[i], "cands": [[c, x + [post[i].get(sector_of(c), 0.0)]] for c, x in rows[i]["cands"]]}
            for i in idx]


def main() -> None:
    docs = [(c["text"], c["codes"]) for c in exio.split("tune")]
    rows = X.load("tune")
    n = len(rows)
    every = list(range(n))

    print("sector accuracy on tune (the top sector is a labelled sector), out of fold:")
    census = sum(bool(p := census_sector_posterior(t)) and max(p, key=p.get) in {sector_of(c) for c in codes}
                 for t, codes in docs)
    print(f"  Census-trained sector Naive Bayes (whole text): {census / n:.3f}")
    for a in ALPHAS:
        post = cross_fit(docs, every, a)
        right = sum(bool(post[i]) and max(post[i], key=post[i].get) in {sector_of(c) for c in docs[i][1]}
                    for i in every)
        print(f"  domain sector Naive Bayes, alpha {a}: {right / n:.3f}")
    alpha = max(ALPHAS, key=lambda a: sum(
        bool(p) and max(p, key=p.get) in {sector_of(c) for c in docs[i][1]}
        for i, p in cross_fit(docs, every, a).items()))
    print(f"  chosen alpha: {alpha}")

    base_keep = tuple(range(len(K.FEATURES)))
    dom_keep = tuple(range(len(K.FEATURES) + 1))
    l2 = 1.0
    ranks_base, ranks_dom = [None] * n, [None] * n
    for fold in X.folds(rows):
        held = set(fold)
        train = [i for i in every if i not in held]
        inner = cross_fit(docs, train, alpha)
        outer_model = nb_fit([docs[i] for i in train], alpha)
        outer = {i: nb_predict(outer_model, docs[i][0]) for i in fold}
        w_base = X.fit(*X.design([rows[i] for i in train], base_keep), l2)
        w_dom = X.fit(*X.design(with_domain(rows, inner, train), dom_keep), l2)
        for i, r in zip(fold, X.picks([rows[i] for i in fold], w_base, base_keep)):
            ranks_base[i] = r
        for i, r in zip(fold, X.picks(with_domain(rows, outer, fold), w_dom, dom_keep)):
            ranks_dom[i] = r
    print("\ntune, nested 5-fold CV (pick accuracy, MRR):")
    for name, ranks in (("ranker", ranks_base), ("ranker + domain sector", ranks_dom)):
        print(f"  {name:24s} {X.accuracy(ranks)}  {sum(1 / r for r in ranks if r) / n:.4f}")
    lo, hi, p = X.bootstrap([r == 1 for r in ranks_dom], [r == 1 for r in ranks_base])
    print(f"  difference [{lo:+.4f}, {hi:+.4f}]  P(<=0) {p:.3f}")

    # validation: the ranker on tune (cross-fitted signal), validation's signal from a model on all of tune
    val_items = exio.split("validation")
    val = X.load("validation")
    model = nb_fit(docs, alpha)
    val_post = {i: nb_predict(model, c["text"]) for i, c in enumerate(val_items)}
    w_base = X.fit(*X.design(rows, base_keep), l2)
    w_dom = X.fit(*X.design(with_domain(rows, cross_fit(docs, every, alpha), every), dom_keep), l2)
    rb = X.picks(val, w_base, base_keep)
    rd = X.picks(with_domain(val, val_post, range(len(val))), w_dom, dom_keep)
    print(f"\nvalidation ({len(val)}): ranker {X.accuracy(rb)}  ranker + domain sector {X.accuracy(rd)}")
    lo, hi, p = X.bootstrap([r == 1 for r in rd], [r == 1 for r in rb])
    print(f"  difference [{lo:+.4f}, {hi:+.4f}]  P(<=0) {p:.3f}")
    hits = sum(bool(p) and max(p, key=p.get) in {sector_of(c) for c in val_items[i]["codes"]}
               for i, p in val_post.items())
    print(f"  domain weight: {w_dom[-1]:+.4f}; sector accuracy on validation: {hits / len(val):.3f}")
    close = Counter()
    for row, r_b, r_d in zip(val, rb, rd):
        close[("base first" if r_b == 1 else "base not") + ", " + ("domain first" if r_d == 1 else "domain not")] += 1
    print("  case by case:", dict(close))


if __name__ == "__main__":
    main()
