"""Revision 2, phase 1: the retrievers and fusion (docs/CLASSICAL_AGENTS_PEAS.md, sections 4 to 6).

Each retriever is an agent whose one goal is to put the correct industry in the candidates; its measure is recall@K.
Five are built and measured; three are fused (FUSED, chosen on ExioNAICS tune):

- search      the Postgres full-text ranking (IDF, spelling, modern terms), as built; reached through a `Searcher`
- index       the Census index entries the description states (phrase coverage by IDF mass), over all 1,012
              industries, not only search's candidates
- classifier  multinomial Naive Bayes trained on the Census's own labelled text (each industry's title, description,
              examples, and index entries), uniform prior; every industry is scored, so it can propose one search
              never matched (not fused: a ranker feature in phase 2)
- vector      TF-IDF cosine against every industry's Census text (Rocchio), exhaustive, no tree
- dense       cosine against every industry with static embeddings (Model2Vec, jev_naics.vectors): reads meaning
              the lexical retrievers miss (company wording against Census wording); no model call
- hierarchy   local beam search (AIMA 4.1.3) down the NAICS tree on the tree-walk agent's edge probabilities,
              keeping the best `width` nodes per level; returns every industry reached, by path probability
              (not fused: measured weaker than the vector retriever, and it lowered fused recall)

Fusion is reciprocal rank fusion (Cormack, Clarke and Buettcher 2009): a candidate's score is the sum over retrievers
of 1 / (c + its rank there); scores on different scales need no normalising. The fused list is the closed candidate
list the ranker will order (phase 2). Phase 1 is shadow: nothing here changes a decision yet.

No model, no database except through the searcher, and every number is computed by code that ran. The constants are
measured on ExioNAICS tune (experiments/classical/retrieval.py) and live in questions.py.
"""

from __future__ import annotations

import heapq
import math
from collections import Counter
from dataclasses import dataclass, field
from functools import lru_cache

from jev_naics import classical as C
from jev_naics.questions import (
    RETRIEVAL_BEAM_WIDTH,
    RETRIEVAL_DEPTH,
    RETRIEVAL_FUSED_K,
    RETRIEVAL_NB_ALPHA,
    RETRIEVAL_RRF_C,
)
from jev_naics.search_data import load_search_data
from jev_naics.search_pick import Searcher
from jev_naics.tree import ROOT, load_tree
from psycopg import Error as DatabaseError

RETRIEVERS = ("search", "index", "classifier", "vector", "dense", "hierarchy")
# The fused list (measured on ExioNAICS tune, questions.py): search + index + vector, and since the vectors spike the
# dense retriever (validation recall@50 0.756 -> 0.807). The classifier added about a point (within noise) and is a
# ranker feature; the hierarchy's beam lowered fused recall.
FUSED = ("search", "index", "vector", "dense")

Ranked = list[tuple[str, float]]  # (industry, the retriever's own score), best first


@dataclass(frozen=True)
class Retrieval:
    text: str  # what the retrievers read: the description, its readings' Census words, modern terms' Census wording
    lists: dict[str, Ranked]  # each retriever's ranked list
    fused: Ranked  # the closed candidate list, by reciprocal-rank-fusion score
    errors: dict[str, str] = field(default_factory=dict)  # a retriever that failed (search's service error)
    read: str = ""  # what search reads: the description and its readings' Census words (the vagueness gate's text)

    def rank(self, retriever: str, code: str) -> int | None:
        """The code's 1-based rank in one retriever's list (or "fused"), None when absent."""
        ranked = self.fused if retriever == "fused" else self.lists.get(retriever, [])
        return next((n for n, (c, _s) in enumerate(ranked, start=1) if c == code), None)


def retrieval_text(description: str) -> tuple[str, str]:
    """(what search reads, what the other retrievers read): the reader's output. Search gets the description with the
    readings' Census words (search applies modern terms itself); the others also get the modern terms' Census
    wording, as the tree walk does."""
    read = C.reading_text(description, C.read_abbreviations(description))
    return read, C.tree_text(read)


# ---- index retriever: phrase coverage over every industry --------------------------------------------------------

@lru_cache(maxsize=1)
def _entry_postings() -> dict[str, tuple[tuple[str, int], ...]]:
    """stem -> the (industry, entry number) pairs whose index entry or title has it: only entries sharing a word with
    the description are scored."""
    k = C.knowledge()
    post: dict[str, list[tuple[str, int]]] = {}
    for code, entries in k.entries.items():
        for i, entry in enumerate(entries):
            for w in entry:
                post.setdefault(w, []).append((code, i))
    return {w: tuple(p) for w, p in post.items()}


def index_retriever(text: str, depth: int = RETRIEVAL_DEPTH) -> Ranked:
    """Every industry with an index entry (or title) the description covers, by its best entry's phrase_score."""
    k = C.knowledge()
    words = set(C.tokens(text))
    post = _entry_postings()
    seen = {pair for w in words for pair in post.get(w, ())}
    best: dict[str, float] = {}
    for code, i in seen:
        s = C.phrase_score(words, k.entries[code][i], k)
        if s > best.get(code, 0.0):
            best[code] = s
    return heapq.nsmallest(depth, ((c, s) for c, s in best.items()), key=lambda cs: (-cs[1], cs[0]))


# ---- classifier retriever: multinomial Naive Bayes on the Census text -----------------------------------------------

@dataclass(frozen=True)
class NaiveBayes:
    """Per-industry stem counts from its Census text. log P(w | c) = log((n_cw + a) / (N_c + a V)), uniform prior (the
    Census lists each industry once; how common an industry is among businesses is not in the training text)."""

    counts: dict[str, dict[str, int]]  # stem -> industry -> count
    totals: dict[str, int]  # industry -> its token count
    vocab: int


@lru_cache(maxsize=1)
def naive_bayes() -> NaiveBayes:
    data = load_search_data()
    counts: dict[str, dict[str, int]] = {}
    totals: dict[str, int] = {}
    for code, i in data.industries.items():
        bag = Counter(C.tokens(" ".join((i.title, i.description, *i.examples, *i.index_entries))))
        totals[code] = sum(bag.values())
        for w, n in bag.items():
            counts.setdefault(w, {})[code] = n
    return NaiveBayes(counts=counts, totals=totals, vocab=len(counts))


def classifier_scores(text: str, alpha: float = RETRIEVAL_NB_ALPHA) -> dict[str, float]:
    """P(industry | description) for every industry (softmax of the Naive Bayes log-likelihoods). Only stems the Census
    text has count; with none, every industry is equally likely and the result is empty."""
    nb = naive_bayes()
    query = Counter(w for w in C.tokens(text) if w in nb.counts)
    if not query:
        return {}
    length = sum(query.values())
    log_alpha = math.log(alpha)
    score = {c: length * (log_alpha - math.log(n + alpha * nb.vocab)) for c, n in nb.totals.items()}
    for w, q in query.items():
        for c, n in nb.counts[w].items():
            score[c] += q * (math.log(n + alpha) - log_alpha)
    top = max(score.values())
    z = sum(math.exp(s - top) for s in score.values())
    return {c: math.exp(s - top) / z for c, s in score.items()}


def classifier_retriever(text: str, depth: int = RETRIEVAL_DEPTH, alpha: float = RETRIEVAL_NB_ALPHA) -> Ranked:
    scores = classifier_scores(text, alpha)
    return heapq.nsmallest(depth, scores.items(), key=lambda cs: (-cs[1], cs[0]))


# ---- vector retriever: TF-IDF cosine against every industry ------------------------------------------------------

def vector_retriever(text: str, depth: int = RETRIEVAL_DEPTH) -> Ranked:
    """Every industry scored at once (Rocchio: cosine between the description and the industry's TF-IDF vector of its
    Census text, the tree walk's own leaf vectors), no tree to descend: exhaustive, so no early step can lose the
    answer. Industries with no shared word are left out."""
    k = C.knowledge()
    words = C.tokens(text)
    query = C._unit(Counter(words), {w: 1.0 for w in words})
    scores = ((c, sum(x * k.vectors[c].get(w, 0.0) for w, x in query.items())) for c in _leaves())
    return [cs for cs in heapq.nsmallest(depth, scores, key=lambda cs: (-cs[1], cs[0])) if cs[1] > 0]


@lru_cache(maxsize=1)
def _leaves() -> tuple[str, ...]:
    return tuple(load_tree().leaves())


# ---- dense retriever: static embeddings, every industry -----------------------------------------------------------

def dense_retriever(description: str, depth: int = RETRIEVAL_DEPTH) -> Ranked:
    """Every industry by cosine between the description's static embedding and its Census text's (jev_naics.vectors).
    Raises VectorsUnavailable when the pinned vectors are not installed."""
    import numpy as np
    from jev_naics import vectors

    codes, matrix = vectors.industry_matrix()
    sims = matrix @ vectors.load_embedder()([description])[0]
    top = np.argsort(-sims, kind="stable")[:depth]
    return [(codes[i], float(sims[i])) for i in top if sims[i] > 0]


# ---- hierarchy retriever: local beam search down the tree ------------------------------------------------------------

def hierarchy_retriever(text: str, width: int = RETRIEVAL_BEAM_WIDTH, depth: int = RETRIEVAL_DEPTH) -> Ranked:
    """Local beam search: from the root, expand every node in the beam, keep the `width` most probable children (path
    probability = the product of the tree-walk agent's softmax edges), until only industries remain. Unlike uniform-
    cost search it commits to no single path, so one wrong step near the root costs a rank, not the answer."""
    tree, k = load_tree(), C.knowledge()
    problem = C.NaicsTreeProblem(text, tree, k)
    if not problem.has_evidence():
        return []
    beam: list[tuple[float, str]] = [(0.0, ROOT)]
    reached: list[tuple[float, str]] = []
    while beam:
        children = [(cost + step, child) for cost, node in beam for child, step in problem.edge_costs(node).items()]
        best = heapq.nsmallest(width, children)
        reached.extend(cn for cn in best if tree.is_leaf(cn[1]))
        beam = [cn for cn in best if not tree.is_leaf(cn[1])]
    reached.sort()
    return [(code, math.exp(-cost)) for cost, code in reached[:depth]]


# ---- search retriever, and fusion ------------------------------------------------------------------------------------

def search_retriever(read: str, searcher: Searcher, limit: int) -> Ranked:
    data = load_search_data()
    out: dict[str, float] = {}
    for hit in searcher(read, limit):
        if hit.code in data.industries and isinstance(hit.rank, (int, float)) and math.isfinite(hit.rank):
            out.setdefault(hit.code, float(hit.rank))
    return list(out.items())


def reciprocal_rank_fusion(lists: dict[str, Ranked], c: float = RETRIEVAL_RRF_C,
                           k: int = RETRIEVAL_FUSED_K) -> Ranked:
    """sum over lists of 1 / (c + rank); ties broken by the code, so the order is deterministic."""
    score: dict[str, float] = {}
    for ranked in lists.values():
        for n, (code, _s) in enumerate(ranked, start=1):
            score[code] = score.get(code, 0.0) + 1.0 / (c + n)
    return heapq.nsmallest(k, score.items(), key=lambda cs: (-cs[1], cs[0]))


def retrieve(description: str, *, searcher: Searcher, search_k: int, use: tuple[str, ...] = FUSED,
             c: float = RETRIEVAL_RRF_C, k: int = RETRIEVAL_FUSED_K) -> Retrieval:
    """Run the retrievers named in `use` on the reader's output and fuse their lists. A search failure is recorded,
    not raised: the other retrievers still propose (the decision, phase 3, decides what a failure means)."""
    read, text = retrieval_text(description)
    lists: dict[str, Ranked] = {}
    errors: dict[str, str] = {}
    if "search" in use:
        try:
            lists["search"] = search_retriever(read, searcher, search_k)
        except (DatabaseError, OSError, RuntimeError, ValueError, LookupError) as exc:
            errors["search"] = type(exc).__name__
    if "index" in use:
        lists["index"] = index_retriever(text)
    if "classifier" in use:
        lists["classifier"] = classifier_retriever(text)
    if "vector" in use:
        lists["vector"] = vector_retriever(text)
    if "dense" in use:
        from jev_naics.vectors import VectorsUnavailable

        try:
            lists["dense"] = dense_retriever(description)
        except VectorsUnavailable:
            errors["dense"] = "VectorsUnavailable"
    if "hierarchy" in use:
        lists["hierarchy"] = hierarchy_retriever(text)
    return Retrieval(text=text, read=read, lists=lists, fused=reciprocal_rank_fusion(lists, c, k), errors=errors)
