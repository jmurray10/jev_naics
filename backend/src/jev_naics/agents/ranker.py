"""Revision 2, phase 2: the ranker (docs/CLASSICAL_AGENTS_PEAS.md, section 4). Its goal: order the closed candidate
list so the correct industry is first; its measure is pick accuracy (the first candidate is right) and MRR.

Learning to rank, pointwise: a logistic regression over each candidate's features gives P(this candidate is right).
Every feature is computed by code from the retrievers' lists and the Census data (no hand list, no model):

- the retrievers' evidence: each list's reciprocal rank and relative score, and how many retrievers proposed it
- the classifier's log-probability relative to its best (a trained signal over every industry)
- sibling contrast: the IDF share of the description's specific words in the candidate's text and in none of its
  siblings' (the other industries in its industry group): the few words that separate local from long-distance
  trucking
- group mass: the share of the fused list's score under the candidate's industry group and its sector
- theme coverage and the Census exclusion the description matches (revision 1's checks, as features, not vetoes)

Measured and dropped (CALIBRATION.md, "Revision 2, phase 2"): coverage and activity fit (a sector-level Naive Bayes
over the theme) changed nothing in cross-validation; a sector model trained on company text added 0.6 points.
The weights are fitted on ExioNAICS tune (experiments/classical/ranker.py) and live in questions.py.
"""

from __future__ import annotations

import math
from collections import Counter
from dataclasses import dataclass
from functools import lru_cache
from typing import Any

from jev_naics import classical as C
from jev_naics.agents import retrieval as R
from jev_naics.questions import RANKER_WEIGHTS
from jev_naics.search_data import load_search_data
from jev_naics.tree import load_tree, sector_of

FEATURES = ("bias", "rr_fused", "rr_search", "rr_index", "rr_vector", "rr_dense", "rel_search", "rel_index",
            "rel_vector", "rel_dense", "retrievers", "classifier", "rr_classifier", "sibling_contrast", "group_mass",
            "sector_mass",
            "theme_coverage", "exclusion")


@dataclass(frozen=True)
class Ranked:
    code: str
    p: float  # P(right) from the fitted logistic regression (calibration is checked in phase 3)
    features: dict[str, float]


def _sigmoid(z: float) -> float:
    return 1.0 / (1.0 + math.exp(-max(-30.0, min(30.0, z))))


@lru_cache(maxsize=1)
def _siblings() -> dict[str, tuple[str, ...]]:
    """Each industry's siblings: the other industries in its industry group (the first four digits). The funnel's
    sibling confusions are within a group (484110 vs 484121 sit under different five-digit parents, and 484110 is
    its parent's only child), so the group, not the parent, is where the separating words are."""
    leaves = load_tree().leaves()
    by: dict[str, list[str]] = {}
    for c in leaves:
        by.setdefault(c[:4], []).append(c)
    return {c: tuple(s for s in by[c[:4]] if s != c) for c in leaves}


def _reciprocal(ranked: R.Ranked) -> dict[str, float]:
    return {c: 1.0 / n for n, (c, _s) in enumerate(ranked, start=1)}


def _relative(ranked: R.Ranked) -> dict[str, float]:
    top = ranked[0][1] if ranked and ranked[0][1] > 0 else None
    return {c: s / top for c, s in ranked} if top else {}


def features(description: str, retrieval: R.Retrieval) -> dict[str, dict[str, float]]:
    """Every fused candidate's features (FEATURES order), each in about [0, 1] (the classifier's in [-1, 0])."""
    k, data = C.knowledge(), load_search_data()
    text = retrieval.text
    words = C.specific_words(text, k)
    idf = {w: k.industry_idf[w] for w in words}
    mass = sum(idf.values())
    _span, theme = C.theme_words(description, C.read_abbreviations(description))
    cls = R.classifier_scores(text)
    cls_top = max(cls.values()) if cls else None
    cls_rr = _reciprocal(sorted(cls.items(), key=lambda cp: (-cp[1], cp[0]))[:R.RETRIEVAL_DEPTH])
    lists = retrieval.lists
    rr = {name: _reciprocal(lists.get(name, [])) for name in R.FUSED}
    rel = {name: _relative(lists.get(name, [])) for name in R.FUSED}
    fused_total = sum(s for _c, s in retrieval.fused) or 1.0
    group: Counter = Counter()
    sector: Counter = Counter()
    for c, s in retrieval.fused:
        group[c[:4]] += s
        sector[sector_of(c)] += s
    siblings = _siblings()
    out: dict[str, dict[str, float]] = {}
    for n, (c, _s) in enumerate(retrieval.fused, start=1):
        own = k.words.get(c, frozenset())
        sib_words = set().union(*(k.words.get(s, frozenset()) for s in siblings.get(c, ())))
        theme_cov = C.theme_coverage(theme, c, k) if theme else None
        excl = C.exclusion_match(text, c, data, k)[0] if data.industries[c].excludes else 0.0
        out[c] = {
            "bias": 1.0,
            "rr_fused": 1.0 / n,
            **{f"rr_{name}": rr[name].get(c, 0.0) for name in R.FUSED},
            **{f"rel_{name}": rel[name].get(c, 0.0) for name in R.FUSED},
            "retrievers": sum(c in rr[name] for name in R.FUSED) / len(R.FUSED),
            "classifier": max(-1.0, (math.log(cls[c]) - math.log(cls_top)) / 20.0) if cls_top else -1.0,
            "rr_classifier": cls_rr.get(c, 0.0),
            "sibling_contrast": sum(v for w, v in idf.items() if w in own and w not in sib_words) / mass
            if mass else 0.0,
            "group_mass": group[c[:4]] / fused_total,
            "sector_mass": sector[sector_of(c)] / fused_total,
            "theme_coverage": theme_cov or 0.0,
            "exclusion": math.log1p(excl) / 3.0,
        }
    return out


def score(x: dict[str, float], weights: dict[str, float] | None = None) -> float:
    weights = RANKER_WEIGHTS if weights is None else weights
    return _sigmoid(sum(weights.get(f, 0.0) * x[f] for f in FEATURES))


def rank(description: str, retrieval: R.Retrieval, weights: dict[str, float] | None = None) -> list[Ranked]:
    """The closed list ordered by P(right), best first; ties by the fused order (stable sort)."""
    feats = features(description, retrieval)
    ranked = [Ranked(c, score(x, weights), x) for c, x in feats.items()]
    return sorted(ranked, key=lambda r: -r.p)


def explain(r: Ranked, weights: dict[str, float] | None = None, top: int = 4) -> list[dict[str, Any]]:
    """The features that moved this candidate's score most (weight times value), for the page."""
    weights = RANKER_WEIGHTS if weights is None else weights
    parts = [{"feature": f, "contribution": round(weights.get(f, 0.0) * r.features[f], 4)} for f in FEATURES
             if f != "bias"]
    return sorted(parts, key=lambda p: -abs(p["contribution"]))[:top]
