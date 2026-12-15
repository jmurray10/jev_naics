"""Revision 2, phase 3: the coder (docs/CLASSICAL_AGENTS_PEAS.md, section 4), the utility-based node that ends the
flow. It takes the ranker's best candidate and decides: emit it, or hold (code-owned) with it and the next ones as
the person's shortlist. Its goal: right codes acted on, wrong codes at the bar, holds when the text cannot support a
code.

The decision is a reject option (selective classification). The ranker's P(right) orders well but, fitted on noisy
company labels, does not say how often a pick is correct on clean text (CALIBRATION.md, "Revision 2, phase 3"). So
the coder has its own confidence model: a logistic regression over the top pick's evidence (the ranker's P, its
margin over the runner-up, how many retrievers put it first, theme coverage, the Census exclusion, how specific the
text is), trained on ExioNAICS tune and the gold dev sets (gold weighted up, must-hold cases as negatives), as
revision 1's learned check was. It acts when that P(right) reaches CODER_ACT_PROBABILITY, the lowest bar at which the
dev sets stay at zero wrong (cross-fitted); the expected utilities that bar implies are reported with every result.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Any

from jev_naics import classical as C
from jev_naics.agents import ranker as K
from jev_naics.agents import retrieval as R
from jev_naics.agents.naics import expected_utility
from jev_naics.questions import CODER_ACT_PROBABILITY, CODER_WEIGHTS
from jev_naics.tree import sector_of

CONFIDENCE_FEATURES = ("bias", "rank_logit", "margin", "share", "first_in", "retrievers", "theme_coverage",
                       "exclusion", "words", "max_idf", "idf_mass", "coverage", "entropy", "sectors")
SHORTLIST = 5  # how many ranked candidates a hold shows the person (display only; not a threshold)


@dataclass(frozen=True)
class Decision:
    code: str | None  # the ranker's best candidate (None: no candidate)
    act: bool
    probability: float  # the coder's P(right) for that code
    bar: float
    features: dict[str, float]
    expected_utility: dict[str, float]
    shortlist: list[dict[str, Any]] = field(default_factory=list)


def _logit(p: float) -> float:
    p = min(max(p, 1e-6), 1 - 1e-6)
    return math.log(p / (1 - p))


def confidence_features(ranked: list[K.Ranked], words: list[str]) -> dict[str, float]:
    """The top pick's evidence, how specific the description is, and how ambiguous the list is. Each in about [-1, 1].
    Specificity: the description's specific words (count, rarest IDF, total IDF) and the share of their IDF the top
    candidate's Census text covers. Ambiguity: the entropy of the ranker's P over the list (normalised), and how many
    sectors its five best span."""
    k = C.knowledge()
    top = ranked[0]
    second = ranked[1].p if len(ranked) > 1 else 0.0
    x = top.features
    firsts = sum(x[f"rr_{name}"] == 1.0 for name in R.FUSED)
    idf = [k.industry_idf[w] for w in words]
    own = k.words.get(top.code, frozenset())
    total = sum(r.p for r in ranked) or 1.0
    q = [r.p / total for r in ranked]
    entropy = -sum(v * math.log(v) for v in q if v > 0) / math.log(len(q)) if len(q) > 1 else 0.0
    return {"bias": 1.0, "rank_logit": _logit(top.p) / 10.0, "margin": top.p - second, "share": q[0],
            "first_in": firsts / len(R.FUSED), "retrievers": x["retrievers"], "theme_coverage": x["theme_coverage"],
            "exclusion": x["exclusion"], "words": min(len(words), 10) / 10.0,
            "max_idf": max(idf, default=0.0) / 10.0, "idf_mass": min(sum(idf), 40.0) / 40.0,
            "coverage": sum(k.industry_idf[w] for w in words if w in own) / sum(idf) if idf else 0.0,
            "entropy": entropy, "sectors": len({sector_of(r.code) for r in ranked[:5]}) / 5.0}


def probability(x: dict[str, float], weights: dict[str, float] | None = None) -> float:
    weights = CODER_WEIGHTS if weights is None else weights
    z = sum(weights.get(f, 0.0) * x[f] for f in CONFIDENCE_FEATURES)
    return 1.0 / (1.0 + math.exp(-max(-30.0, min(30.0, z))))


def decide(ranked: list[K.Ranked], words: list[str], bar: float = CODER_ACT_PROBABILITY,
           weights: dict[str, float] | None = None) -> Decision:
    """Act on the top candidate when the coder's P(right) reaches the bar (EU(act) >= EU(hold) under the utilities
    the bar implies); otherwise hold. Fails closed: a probability that is not a finite number in [0, 1] holds."""
    if not ranked:
        return Decision(None, False, 0.0, bar, {}, expected_utility(0.0, bar))
    x = confidence_features(ranked, words)
    p = probability(x, weights)
    ok = math.isfinite(p) and 0.0 <= p <= 1.0
    shortlist = [{"code": r.code, "p": round(r.p, 4)} for r in ranked[:SHORTLIST]]
    return Decision(ranked[0].code, ok and p >= bar, p if ok else 0.0, bar, {f: round(v, 4) for f, v in x.items()},
                    expected_utility(p if ok else 0.0, bar), shortlist)
