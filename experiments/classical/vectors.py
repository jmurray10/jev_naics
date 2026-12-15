"""Spike (2026-12-15): a local dense-vector retriever for Jev off, measured the way every revision 2 stage is.
Hypothesis: the classical agents' evidence is all lexical (full-text search, index phrases, TF-IDF), and the measured
remaining loss is vocabulary (company wording is not Census wording; 303 of the ranker's 531 tune misses with the gold
in the list picked another sector). Static word embeddings are a lookup table plus averaging: deterministic, CPU-only,
no model call at inference.

Embedders:
  m2v-8M        minishlab/potion-base-8M (Model2Vec, MIT)
  m2v-ret-32M   minishlab/potion-retrieval-32M (Model2Vec, MIT)
  fasttext      Facebook's wiki-news-300d-1M-subword vectors (CC-BY-SA 3.0), the plain-text .vec, read only for
                the words needed; a description's vector is the mean of its words' vectors (stop words dropped)

Measures (tune to choose; validation reported once; dev reported): (a) recall@K alone and in the fused list (search,
index, vector, + dense; RRF c and K as questions.py); (b) as two ranker features (the dense cosine relative to the
best, and its reciprocal rank) over the current closed list: pick accuracy by 5-fold CV on tune, then validation with
a paired bootstrap against the ranker without them, and how many wrong-sector picks it removes. Aggregates only.

Usage (inside the test container, from backend/; the models download to $HF_HOME, the .vec is passed by path):
  python ../experiments/classical/vectors.py <embedder> [path-to-.vec]
"""
import re
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import exio  # noqa: E402
import ranker as X  # noqa: E402
from funnel import gold_cases  # noqa: E402
from jev_naics import classical as C  # noqa: E402
from jev_naics.agents import ranker as K  # noqa: E402
from jev_naics.agents import retrieval as R  # noqa: E402
from jev_naics.full_eval import FULL_EVALS  # noqa: E402
from jev_naics.questions import SEARCH_K  # noqa: E402
from jev_naics.search_data import load_search_data  # noqa: E402
from jev_naics.search_eval import MESSY_DEV, saved_searcher, with_readings  # noqa: E402
from jev_naics.tree import sector_of  # noqa: E402

DEPTH = 50
WORD = re.compile(r"[a-z]+")


def industry_texts() -> tuple[list[str], list[str]]:
    data = load_search_data()
    codes = sorted(data.industries)
    return codes, [" ".join((i.title, i.title, i.description, *i.index_entries)) for i in
                   (data.industries[c] for c in codes)]


def sets() -> dict[str, list[tuple[str, set]]]:
    return {"dev": [c for c in gold_cases(FULL_EVALS) + gold_cases(MESSY_DEV) if c[1]],
            "tune": [(c["text"], set(c["codes"])) for c in exio.split("tune")],
            "validation": [(c["text"], set(c["codes"])) for c in exio.split("validation")]}


def model2vec_embedder(name: str):
    from model2vec import StaticModel

    model = StaticModel.from_pretrained(name)

    def embed(texts: list[str]) -> np.ndarray:
        v = np.asarray(model.encode(texts), dtype=np.float32)
        return v / np.maximum(np.linalg.norm(v, axis=1, keepdims=True), 1e-9)

    return embed


def fasttext_embedder(vec_path: Path, texts: list[str]):
    """Read only the vectors for words that occur in `texts` (the .vec is ~1M words, 300 floats each)."""
    need = {w for t in texts for w in WORD.findall(t.lower()) if w not in C._STOP and len(w) > 2}
    vectors: dict[str, np.ndarray] = {}
    with open(vec_path, encoding="utf-8", errors="ignore") as fh:
        next(fh)  # header: count, dimension
        for line in fh:
            word, _, rest = line.partition(" ")
            if word in need:
                vectors[word] = np.asarray(rest.split(), dtype=np.float32)
    dim = len(next(iter(vectors.values())))
    print(f"  fastText: {len(vectors)} of {len(need)} needed words have vectors")

    def embed(batch: list[str]) -> np.ndarray:
        out = np.zeros((len(batch), dim), dtype=np.float32)
        for i, t in enumerate(batch):
            ws = [vectors[w] for w in WORD.findall(t.lower()) if w in vectors]
            if ws:
                out[i] = np.mean(ws, axis=0)
        return out / np.maximum(np.linalg.norm(out, axis=1, keepdims=True), 1e-9)

    return embed


def first_rank(ranked, golds):
    return next((n for n, (c, _s) in enumerate(ranked, start=1) if c in golds), None)


def recall(ranks, ks=(1, 10, 30, 50)) -> str:
    return "  ".join(f"@{k}:{sum(r is not None and r <= k for r in ranks) / len(ranks):.3f}" for k in ks)


def main() -> None:
    name = sys.argv[1]
    cases = sets()
    codes, texts = industry_texts()
    if name == "fasttext":
        every = texts + [t for cs in cases.values() for t, _ in cs]
        embed = fasttext_embedder(Path(sys.argv[2]), every)
    else:
        embed = model2vec_embedder({"m2v-8M": "minishlab/potion-base-8M",
                                    "m2v-ret-32M": "minishlab/potion-retrieval-32M"}[name])
    ind = embed(texts)
    print(f"=== {name}: {len(codes)} industries embedded, dimension {ind.shape[1]}")
    searchers = {"dev": saved_searcher(), "tune": saved_searcher(exio.search_path("tune")),
                 "validation": saved_searcher(exio.search_path("validation"))}
    dense_cos: dict[str, list[dict[str, float]]] = {}
    for split, cs in cases.items():
        q = embed([t for t, _ in cs])
        sims = q @ ind.T
        dense, fused3, fused4 = [], [], []
        cos_maps = []
        searcher = with_readings(searchers[split])
        for i, (text, golds) in enumerate(cs):
            top = np.argsort(-sims[i])[:DEPTH]
            ranked = [(codes[j], float(sims[i, j])) for j in top]
            cos_maps.append({codes[j]: float(sims[i, j]) for j in range(len(codes))})
            r = R.retrieve(text, searcher=searcher, search_k=SEARCH_K)
            dense.append(first_rank(ranked, golds))
            fused3.append(first_rank(r.fused, golds))
            fused4.append(first_rank(R.reciprocal_rank_fusion({**r.lists, "dense": ranked}), golds))
        dense_cos[split] = cos_maps
        print(f"\n{split} ({len(cs)} cases)")
        print(f"  dense alone            {recall(dense)}")
        print(f"  fused, 3 (now)         {recall(fused3)}")
        print(f"  fused, 3 + dense       {recall(fused4)}")

    # (b) the dense cosine as two ranker features over the current closed list (the ranker's cached rows)
    def with_dense(rows, maps):
        out = []
        for row, m in zip(rows, maps):
            cos = {c: m.get(c, 0.0) for c, _ in row["cands"]}
            best = max(cos.values()) if cos else 1.0
            order = {c: n for n, c in enumerate(sorted(cos, key=lambda c: -cos[c]), start=1)}
            out.append({**row, "cands": [[c, x + [cos[c] / best if best > 0 else 0.0, 1.0 / order[c]]]
                                         for c, x in row["cands"]]})
        return out

    base_keep = tuple(range(len(K.FEATURES)))
    dense_keep = tuple(range(len(K.FEATURES) + 2))
    tune = X.load("tune")
    tune_d = with_dense(tune, dense_cos["tune"])
    print("\nranker, 5-fold CV on tune (pick, MRR, log-loss):")
    print("  without dense:", X.cross_validate(tune, base_keep, 1.0))
    print("  with dense:   ", X.cross_validate(tune_d, dense_keep, 1.0))
    w_base = X.fit(*X.design(tune, base_keep), 1.0)
    w_dense = X.fit(*X.design(tune_d, dense_keep), 1.0)
    for split in ("dev", "validation"):
        rows = X.load(split)
        rows_d = with_dense(rows, dense_cos[split])
        rb, rd = X.picks(rows, w_base, base_keep), X.picks(rows_d, w_dense, dense_keep)
        lo, hi, p = X.bootstrap([r == 1 for r in rd], [r == 1 for r in rb])
        print(f"{split}: ranker {X.accuracy(rb)} -> with dense {X.accuracy(rd)}  "
              f"difference [{lo:+.4f}, {hi:+.4f}]  P(<=0) {p:.3f}")
        if split == "validation":
            def wrong_sector(rows_, w, keep):
                n = 0
                for row in rows_:
                    golds = set(row["golds"])
                    if not any(c in golds for c, _ in row["cands"]):
                        continue
                    best = max(row["cands"], key=lambda cx: sum(a * cx[1][i] for a, i in zip(w, keep)))[0]
                    n += best not in golds and all(sector_of(best) != sector_of(g) for g in golds)
                return n
            print(f"  wrong-sector picks with the gold in the list: {wrong_sector(rows, w_base, base_keep)} -> "
                  f"{wrong_sector(rows_d, w_dense, dense_keep)}")
    print(f"  dense feature weights: {w_dense[-2]:+.3f} (relative cosine), {w_dense[-1]:+.3f} (reciprocal rank)")


if __name__ == "__main__":
    main()
