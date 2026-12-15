"""Revision 2, phase 1 (docs/CLASSICAL_AGENTS_PEAS.md section 8): measure the retrievers and fusion by recall@K, the
share of cases whose gold code is in the top K. Chooses the constants on ExioNAICS tune only; reports dev and assist
dev alongside; validation only with --validation, once the constants are set. Prints aggregates only (ExioNAICS rows
stay in .scratch/).

Usage (inside the test container, from backend/):
  python ../experiments/classical/retrieval.py sweep          # tune: alpha, beam width, RRF c, fused K, subsets
  python ../experiments/classical/retrieval.py report         # dev, assist dev, tune at the chosen constants
  python ../experiments/classical/retrieval.py report --validation
"""
import itertools
import sys
import time
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import exio  # noqa: E402
from funnel import gold_cases  # noqa: E402
from jev_naics.agents import retrieval as R  # noqa: E402
from jev_naics.full_eval import FULL_EVALS  # noqa: E402
from jev_naics.questions import SEARCH_K  # noqa: E402
from jev_naics.search_eval import ASSIST_CANDIDATES, ASSIST_DEV, MESSY_DEV, saved_searcher, with_readings  # noqa: E402

KS = (1, 3, 5, 10, 20, 30, 50)


def sets() -> dict[str, tuple[list[tuple[str, set]], object]]:
    dev = [c for c in gold_cases(FULL_EVALS) + gold_cases(MESSY_DEV) if c[1]]
    assist = [c for c in gold_cases(ASSIST_DEV) if c[1]]
    out = {"dev": (dev, saved_searcher()), "assist dev": (assist, saved_searcher(ASSIST_CANDIDATES)),
           "tune": ([(c["text"], set(c["codes"])) for c in exio.split("tune")],
                    saved_searcher(exio.search_path("tune")))}
    if "--validation" in sys.argv:
        out["validation"] = ([(c["text"], set(c["codes"])) for c in exio.split("validation")],
                             saved_searcher(exio.search_path("validation")))
    return out


def first_rank(ranked: R.Ranked, golds: set) -> int | None:
    return next((n for n, (c, _s) in enumerate(ranked, start=1) if c in golds), None)


def recall(ranks: list, ks=KS) -> str:
    n = len(ranks)
    return "  ".join(f"@{k}:{sum(r is not None and r <= k for r in ranks) / n:.3f}" for k in ks)


def mrr(ranks: list) -> float:
    return sum(1 / r for r in ranks if r) / len(ranks)


def collect(cases, searcher, alphas=(R.RETRIEVAL_NB_ALPHA,), widths=(R.RETRIEVAL_BEAM_WIDTH,)) -> list[dict]:
    """Every retriever's list per case, at each alpha and beam width asked for."""
    searcher = with_readings(searcher)
    out, clock = [], Counter()
    for text, golds in cases:
        read, view = R.retrieval_text(text)
        row = {"golds": golds}
        t = time.perf_counter()
        row["search"] = R.search_retriever(read, searcher, SEARCH_K)
        clock["search(saved)"] += time.perf_counter() - t
        t = time.perf_counter()
        row["index"] = R.index_retriever(view)
        clock["index"] += time.perf_counter() - t
        for a in alphas:
            t = time.perf_counter()
            row[f"classifier a={a}"] = R.classifier_retriever(view, alpha=a)
            clock[f"classifier a={a}"] += time.perf_counter() - t
        for w in widths:
            t = time.perf_counter()
            row[f"hierarchy w={w}"] = R.hierarchy_retriever(view, width=w)
            clock[f"hierarchy w={w}"] += time.perf_counter() - t
        t = time.perf_counter()
        row["vector"] = R.vector_retriever(view)
        clock["vector"] += time.perf_counter() - t
        t = time.perf_counter()
        row["dense"] = R.dense_retriever(text)
        clock["dense"] += time.perf_counter() - t
        out.append(row)
    print("  ms per case:", {k: round(1000 * v / len(cases), 1) for k, v in clock.items()})
    return out


def per_retriever(rows: list[dict]) -> None:
    for name in [k for k in rows[0] if k != "golds"]:
        ranks = [first_rank(r[name], r["golds"]) for r in rows]
        print(f"  {name:22s} {recall(ranks)}  MRR {mrr(ranks):.3f}")


def fusion(rows: list[dict], combos, cs=(R.RETRIEVAL_RRF_C,), ks=KS) -> None:
    for combo in combos:
        for c in cs:
            ranks = [first_rank(R.reciprocal_rank_fusion({n: r[n] for n in combo}, c=c, k=max(ks)), r["golds"])
                     for r in rows]
            print(f"  fused c={c:<3} {'+'.join(combo):60s} {recall(ranks, ks)}  MRR {mrr(ranks):.3f}")
    union = [r["golds"] & {code for n in combos[-1] for code, _ in r[n]} for r in rows]
    print(f"  union of {'+'.join(combos[-1])} (any depth): {sum(map(bool, union)) / len(rows):.3f}")


def sweep2() -> None:
    """Round 2: the vector retriever in place of the beam; fusion constant and K for the best subsets."""
    cases, searcher = sets()["tune"]
    rows = collect(cases, searcher)
    a, w = f"classifier a={R.RETRIEVAL_NB_ALPHA}", f"hierarchy w={R.RETRIEVAL_BEAM_WIDTH}"
    print(f"\n=== tune ({len(rows)} cases): each retriever alone")
    per_retriever(rows)
    combos = [("search", "index", "vector"), ("search", "index", a, "vector"), ("search", a, "vector"),
              ("search", "vector"), ("search", "index", a, "vector", w)]
    print("\n=== tune: fusion, c swept")
    fusion(rows, combos, cs=(5, 10, 20, 30, 60), ks=(10, 20, 30, 40, 50))


def sweep() -> None:
    cases, searcher = sets()["tune"]
    alphas, widths = (0.01, 0.03, 0.1, 0.3, 1.0), (10, 20, 50, 100)
    rows = collect(cases, searcher, alphas, widths)
    print(f"\n=== tune ({len(rows)} cases): each retriever alone")
    per_retriever(rows)
    best_a = max(alphas, key=lambda a: mrr([first_rank(r[f"classifier a={a}"], r["golds"]) for r in rows]))
    best_w = min(widths, key=lambda w: (-round(sum(first_rank(r[f"hierarchy w={w}"], r["golds"]) is not None
                                                   and first_rank(r[f"hierarchy w={w}"], r["golds"]) <= 30
                                                   for r in rows), 0), w))
    print(f"\n  best alpha by MRR: {best_a}; smallest beam width at the best recall@30: {best_w}")
    names = ["search", "index", f"classifier a={best_a}", f"hierarchy w={best_w}", "centroid"]
    combos = [c for n in range(2, 6) for c in itertools.combinations(names, n)]
    print("\n=== tune: fusion, every subset, c=60")
    fusion(rows, combos, cs=(60,), ks=(10, 20, 30, 50))
    four = ("search", "index", f"classifier a={best_a}", f"hierarchy w={best_w}")
    print("\n=== tune: fusion of the four, c swept")
    fusion(rows, [four], cs=(5, 10, 30, 60, 120), ks=(10, 20, 30, 50))


def report() -> None:
    """At the chosen constants: each retriever alone, then the fused closed list (R.FUSED) against search's own 10."""
    for name, (cases, searcher) in sets().items():
        rows = collect(cases, searcher)
        print(f"\n=== {name} ({len(rows)} cases with a gold code)")
        per_retriever(rows)
        fused = [first_rank(R.reciprocal_rank_fusion({n: r[n] for n in R.FUSED}), r["golds"]) for r in rows]
        search = [first_rank(r["search"], r["golds"]) for r in rows]
        print(f"  closed list ({'+'.join(R.FUSED)}, K={R.RETRIEVAL_FUSED_K}, c={R.RETRIEVAL_RRF_C}): "
              f"{recall(fused, (1, 10, 30, R.RETRIEVAL_FUSED_K))}  MRR {mrr(fused):.3f}")
        print(f"  search's own {SEARCH_K}: {recall(search, (1, SEARCH_K))}; gold lost from search's list by fusion: "
              f"{sum(s is not None and f is None for s, f in zip(search, fused))}")


if __name__ == "__main__":
    {"sweep": sweep, "sweep2": sweep2, "report": report}[sys.argv[1]]()
