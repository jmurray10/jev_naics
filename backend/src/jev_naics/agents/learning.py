"""The learning agent's problem generator (AIMA 2.4.6; AI agents notes, concept 06): which cases a person should
label next. The critic (experiments/classical/regress.py) and the learning element (the fits in experiments/classical/)
are offline; this part chooses the experience that would teach the coder most.

Uncertainty sampling (active learning): the cases whose coder P(right) is nearest the act bar are the ones the coder
is least sure how to decide, so a person's label there moves the decision most. Ties and near-ties are spread across
the pick's sector (round robin), so one confusable family cannot fill the batch. Deterministic: the same cases give
the same batch.
"""

from __future__ import annotations

from collections import defaultdict
from typing import Any

from jev_naics.tree import sector_of


def cases_to_label(cases: list[dict[str, Any]], bar: float, n: int = 50) -> list[dict[str, Any]]:
    """Up to `n` cases, nearest the bar first, round robin over the pick's sector. Each case needs `id`, `p` (the
    coder's P(right), a number in [0, 1]) and `code` (the coder's pick); a case without a finite P or a pick is
    skipped."""
    usable = [c for c in cases if c.get("code") and isinstance(c.get("p"), (int, float)) and 0.0 <= c["p"] <= 1.0]
    by_sector: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for c in sorted(usable, key=lambda c: (abs(c["p"] - bar), str(c["id"]))):
        by_sector[sector_of(c["code"])].append(c)
    order = sorted(by_sector, key=lambda s: (abs(by_sector[s][0]["p"] - bar), s))
    batch: list[dict[str, Any]] = []
    while len(batch) < n and any(by_sector[s] for s in order):
        for s in order:
            if by_sector[s] and len(batch) < n:
                batch.append(by_sector[s].pop(0))
    return batch
