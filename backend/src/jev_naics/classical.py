"""Jev off: the same PEAS agent with the action-selection slot filled by classical code, no model.

Search, the gates, and the holds are the agent's code in every method; Jev only ever picks from a
closed list code built. Here that pick is three deterministic experts and a vote instead:

1. search   the top hit of Postgres full-text search (db.search: IDF-weighted ranking, spelling
            correction, modern terms), the same SEARCH_K results the search method shows Jev.
2. index    the Census alphabetical index, as a person codes NAICS by hand: among search's results,
            the industry with an index entry (or title) whose words the description covers most, by
            IDF mass. It abstains when no entry matches or two industries tie for the top.
3. tree     best-first (uniform-cost) search down the NAICS tree from the 20 sectors. Each node is a
            TF-IDF vector of its whole subtree's Census text; an edge's probability is a softmax of
            the children's cosine similarity to the description, and its cost is -log of that. All
            costs are non-negative and the graph is a tree, so the first industry popped is the most
            probable path (Dijkstra's argument); nothing is pruned, so the result is exact.

Code decides (the vote is Go-with-Majority at its strict end, see CALIBRATION.md):
- no_match        search found nothing
- service_error   the search failed, or returned a score that is not a finite number
- too_vague       fewer than CLASSICAL_MIN_SPECIFIC_WORDS specific words (a Census word at least
                  CLASSICAL_SPECIFIC_IDF rare); checked before any vote
- no_consensus    search found one industry (nothing for the index to compare), an expert abstained,
                  or the three experts did not all name the same industry
- misfit          the description matches one of the agreed industry's own Census exclusions (what
                  the Census says it is not, and where that goes) at CLASSICAL_EXCLUSION_VETO or more:
                  the classical counterpart of Jev's fit check
Otherwise the industry all three named is the answer, or (CLASSICAL_DECISION) the candidate two named when a
learned check gives it P(right) at least CLASSICAL_ACT_PROBABILITY: a logistic regression over features code
computes, its weights learned on the evals (experiments/classical/learn_decision.py). That P is the only
probability reported; there is no model and no fit probability.
"""

from __future__ import annotations

import bisect
import gzip
import math
import re
import time
from collections import Counter
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any

from psycopg import Error as DatabaseError

from jev_naics.agents.search import Problem, uniform_cost_search
from jev_naics.assist import AssistResult, _deepest_shared, picklist_for
from jev_naics.full import FullResult
from jev_naics.questions import (
    CLASSICAL_ACT_PROBABILITY,
    CLASSICAL_DECISION,  # noqa: F401 - read by agents/naics.py through this module
    CLASSICAL_DECISION_WEIGHTS,
    CLASSICAL_EXCLUSION_VETO,
    CLASSICAL_EXPERT_WEIGHTS,
    CLASSICAL_HEAD_CHECK,  # noqa: F401 - read by agents/naics.py through this module
    CLASSICAL_MIN_SPECIFIC_WORDS,
    CLASSICAL_READ_ENGLISH_SHARE,
    CLASSICAL_READ_MARGIN,
    CLASSICAL_READ_MAX,
    CLASSICAL_READ_MIN_CHARS,
    CLASSICAL_READ_MIN_GAIN,
    CLASSICAL_SEARCH_ACT_MARGIN,  # noqa: F401 - read by agents/naics.py through this module
    CLASSICAL_SOFTWARE_VETO,  # noqa: F401 - read by agents/naics.py through this module
    CLASSICAL_SPECIFIC_IDF,
    CLASSICAL_SPELL_MAX_EDITS,
    CLASSICAL_SPELL_MIN_CHARS,
    CLASSICAL_SPLIT_VIEWS,
    CLASSICAL_THEME_MIN_COVERAGE,
    CLASSICAL_THEME_PREDICATES,
    CLASSICAL_TREE_ACT_PROBABILITY,  # noqa: F401 - read by agents/naics.py through this module
    CLASSICAL_TREE_TEMPERATURE,
    SEARCH_K,
)
from jev_naics.search_data import SearchData, load_search_data
from jev_naics.search_pick import Searcher
from jev_naics.terms import expand_terms
from jev_naics.tree import ROOT, NaicsTree, load_tree, sector_of

EXPERTS = ("search", "index", "tree")

# Function words and the Census's own boilerplate ("establishments primarily engaged in ..."): they
# say nothing about which industry, and the boilerplate is in every description.
_STOP = frozenset("""
a an the and or of for to in on at by with from our we us is are be as that this their its it into per
other than not except all any each etc including primarily engaged establishment establishments comprises
comprise industry industries such also who which these those they them you your has have had was were will
can may more most some such so if no nor but own
""".split())
_SUFFIXES = (("ations", ""), ("ation", ""), ("ings", ""), ("ing", ""), ("ies", "y"), ("ers", ""), ("er", ""),
             ("ed", ""), ("es", "e"), ("s", ""))


def stem(word: str) -> str:
    """A light suffix stripper (no dependency): strip one inflection, then a final e, so "services",
    "service", and "serviced" meet. Crude by design; the experts only compare stems with stems."""
    for suffix, replacement in _SUFFIXES:
        if word.endswith(suffix) and len(word) - len(suffix) >= 3 and not (suffix == "s" and word.endswith("ss")):
            word = word[: -len(suffix)] + replacement
            break
    return word[:-1] if word.endswith("e") and len(word) > 4 else word


def tokens(text: str) -> list[str]:
    return [stem(w) for w in re.findall(r"[a-z]+", text.lower()) if len(w) > 2 and w not in _STOP]


# ---- the knowledge the experts read: built once from the package data, no database -----------------

@dataclass(frozen=True)
class Knowledge:
    entries: dict[str, tuple[frozenset[str], ...]]  # code -> its index entries and title, as stem sets
    entry_idf: dict[str, float]  # stem -> IDF over every index entry and title
    industry_idf: dict[str, float]  # stem -> IDF over the 1,012 industries' full text
    vectors: dict[str, dict[str, float]]  # tree node -> unit TF-IDF vector of its subtree's text
    vocab: tuple[str, ...] = ()  # every industry-text stem, sorted: binary search finds a prefix's words
    surface: dict[str, str] | None = None  # stem -> its commonest spelling in the Census text
    holders: dict[str, tuple[str, ...]] | None = None  # stem -> the industries whose text has it
    words: dict[str, frozenset[str]] | None = None  # industry -> its text's stems (Lesk's "definition")


def _unit(counts: Counter, idf: dict[str, float]) -> dict[str, float]:
    v = {w: (1 + math.log(f)) * idf[w] for w, f in counts.items() if idf.get(w, 0) > 0}
    norm = math.sqrt(sum(x * x for x in v.values())) or 1.0
    return {w: x / norm for w, x in v.items()}


@lru_cache(maxsize=1)
def knowledge() -> Knowledge:
    data, tree = load_search_data(), load_tree()
    entries = {c: tuple(frozenset(tokens(e)) for e in (*i.index_entries, i.title)) for c, i in data.industries.items()}
    n_entries = sum(len(e) for e in entries.values())
    entry_df = Counter(w for es in entries.values() for e in es for w in e)
    entry_idf = {w: math.log(1 + n_entries / (1 + df)) for w, df in entry_df.items()}

    text = {c: " ".join((i.title, i.description, *i.index_entries, *i.examples)) for c, i in data.industries.items()}
    industry_df = Counter(w for t in text.values() for w in set(tokens(t)))
    industry_idf = {w: math.log(len(text) / df) for w, df in industry_df.items()}

    bags: dict[str, Counter] = {}

    def bag(node: str) -> Counter:
        own = Counter(tokens(f"{tree.title(node)} {tree.description(node)}")) if node != ROOT else Counter()
        if node in data.industries:
            i = data.industries[node]
            own.update(tokens(" ".join((*i.index_entries, *i.examples))))
        for child in tree.children(node):
            own.update(bag(child))
        bags[node] = own
        return own

    bag(ROOT)
    node_df = Counter(w for b in bags.values() for w in b)
    node_idf = {w: math.log(len(bags) / df) for w, df in node_df.items()}
    vectors = {n: _unit(b, node_idf) for n, b in bags.items()}
    words = {c: frozenset(tokens(t)) for c, t in text.items()}
    spellings: dict[str, Counter] = {}
    for t in text.values():
        for w in re.findall(r"[a-z]+", t.lower()):
            if len(w) > 2 and w not in _STOP:
                spellings.setdefault(stem(w), Counter())[w] += 1
    holders: dict[str, list[str]] = {}
    for c, ws in words.items():
        for w in ws:
            holders.setdefault(w, []).append(c)
    return Knowledge(entries=entries, entry_idf=entry_idf, industry_idf=industry_idf, vectors=vectors,
                     vocab=tuple(sorted(industry_idf)),
                     surface={w: n.most_common(1)[0][0] for w, n in spellings.items()},
                     holders={w: tuple(cs) for w, cs in holders.items()}, words=words)


# ---- a sensor: reading a word the Census text lacks -------------------------------------------------

# Company boilerplate the reading must leave alone (round 3: on 1,000 ExioNAICS tune profiles, "Inc." was read as
# "included" 141 times and "org" as "organizations" 49 times).
_CORPORATE = frozenset("inc llc ltd corp co org com www http https plc llp lp gmbh".split())


def _typed_words(text: str) -> list[str]:
    """The words a reading may touch: lower-cased, not stop words or company boilerplate, and not proper nouns. A word
    capitalized mid-sentence is a name ("Mack Trucks", "Ann & Robert"), not an abbreviation (named-entity
    recognition's simplest cue, NLP M14); when the text has no mixed case, there is nothing to tell, so none is
    skipped."""
    mixed = text != text.lower() and text != text.upper()
    out = []
    for m in re.finditer(r"[A-Za-z]+", text):
        word = m.group().lower()
        if len(word) <= 2 or word in _STOP or word in _CORPORATE:
            continue
        before = text[: m.start()].rstrip()
        if mixed and m.group()[0].isupper() and before and before[-1] not in ".!?:;\"'(":
            continue
        out.append(word)
    return out


ENGLISH_WORDS = Path(__file__).resolve().parent / "data" / "english_words.txt.gz"


@lru_cache(maxsize=1)
def english_words() -> frozenset[str]:
    """Valid English words of three letters or more: Webster's Second International (web2, 1934, public domain; the
    BSD /usr/share/dict/words), so the spelling channel never "corrects" a real word the Census text happens not to
    use ("since" to sine, "three" to tree): the dictionary a noisy-channel spell corrector needs (NLP M3)."""
    with gzip.open(ENGLISH_WORDS, "rt", encoding="utf-8") as fh:
        return frozenset(fh.read().split())


def is_english(word: str) -> bool:
    """In the dictionary as written, after stripping one common inflection (web2 lists base forms), or as a compound
    of two dictionary words of at least three letters ("wastewater", "tabletop": word segmentation by matching, NLP
    M2), which a 1934 dictionary lacks but is no typo."""
    words = english_words()
    if word in words:
        return True
    if any(word[:i] in words and word[i:] in words for i in range(3, len(word) - 2)):
        return True
    for suffix, base in (("ied", "y"), ("ies", "y"), ("ing", ""), ("ing", "e"), ("ed", ""), ("ed", "e"), ("es", ""),
                         ("s", ""), ("ly", ""), ("ally", "al"), ("ers", ""), ("er", ""), ("est", "")):
        if word.endswith(suffix) and len(word) - len(suffix) >= 3:
            stem_ = word[: -len(suffix)] + base
            if stem_ in words or stem_[:-1] in words and stem_[-1] == stem_[-2]:  # committed -> commit
                return True
    return False


def edit_distance(a: str, b: str, cap: int) -> int:
    """Levenshtein distance by dynamic programming (algorithms Module 8), stopping early past `cap`."""
    if abs(len(a) - len(b)) > cap:
        return cap + 1
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        cur = [i] + [0] * len(b)
        for j, cb in enumerate(b, 1):
            cur[j] = min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (ca != cb))
        if min(cur) > cap:
            return cap + 1
        prev = cur
    return prev[-1]


def read_abbreviations(text: str, k: Knowledge | None = None) -> list[dict[str, Any]]:
    """A typed word the Census text lacks read as the Census word it stands for, by one of two classical channels:
    - abbreviation ("vet", "pharma"): binary search over the sorted vocabulary finds every Census word the typed
      word is a prefix of, at least CLASSICAL_READ_MIN_GAIN letters longer; the Lesk algorithm picks the sense,
      each scored by its best industry's overlap with the rest of the description, and the winner must have some
      overlap and beat every other sense by CLASSICAL_READ_MARGIN times ("vet" beside "civilian jobs" is not read);
    - spelling ("vetrinary", "clinc"): the Census words within CLASSICAL_SPELL_MAX_EDITS edits (one below 9
      letters), by dynamic-programming edit distance, for a typed word of at least CLASSICAL_SPELL_MIN_CHARS
      letters that is not an English word (english_words); the fewest edits win, Lesk overlap breaks a tie, and a
      tie Lesk cannot break is not read.
    Either way the Census word read must itself be specific (IDF at least CLASSICAL_SPECIFIC_IDF: a generic word
    adds nothing), and proper nouns and company boilerplate are never read. Words that point to the same industry
    are one sense and are all kept (veterinary and veterinarians), at most CLASSICAL_READ_MAX."""
    k = k or knowledge()
    typed = _typed_words(text)
    known = set(stem(w) for w in typed if stem(w) in k.industry_idf)
    mass = sum(k.industry_idf[s] for s in known)

    def lesk(c: str) -> tuple[float, str]:
        return max(((sum(k.industry_idf[s] for s in known if s in k.words[i]), i) for i in k.holders[c]),
                   default=(0.0, ""))

    out = []
    for word in dict.fromkeys(w for w in typed if stem(w) not in k.industry_idf):
        if len(word) < CLASSICAL_READ_MIN_CHARS:
            continue
        at = bisect.bisect_left(k.vocab, word)
        senses: dict[str, tuple[float, str]] = {}  # candidate -> (its Lesk overlap, the industry that gives it)
        while at < len(k.vocab) and k.vocab[at].startswith(word):
            c = k.vocab[at]
            at += 1
            if len(k.surface[c]) - len(word) >= CLASSICAL_READ_MIN_GAIN and k.industry_idf[c] >= CLASSICAL_SPECIFIC_IDF:
                senses[c] = lesk(c)
        if senses:
            best, where = max(senses.values())
            rival = max((v for v, i in senses.values() if i != where), default=0.0)
            # A typed word that is itself English ("fit", "his", "character") is read as an abbreviation only when its
            # sense accounts for a real share of the description ("vet" beside "small animals": all of it).
            english_ok = not is_english(word) or best >= CLASSICAL_READ_ENGLISH_SHARE * mass
            if best > 0 and best >= CLASSICAL_READ_MARGIN * rival and english_ok:
                chosen = sorted(c for c, (v, i) in senses.items() if i == where and v == best)[:CLASSICAL_READ_MAX]
                out.append({"typed": word, "read": [k.surface[c] for c in chosen], "overlap": round(best, 4),
                            "runner_up": round(rival, 4), "kind": "abbreviation"})
            continue
        if len(word) < CLASSICAL_SPELL_MIN_CHARS or is_english(word):
            continue
        cap = CLASSICAL_SPELL_MAX_EDITS if len(word) >= 9 else 1
        near: dict[int, list[str]] = {}
        for c in k.vocab:
            if c[0] == word[0] and k.industry_idf[c] >= CLASSICAL_SPECIFIC_IDF:
                d = edit_distance(word, k.surface[c], cap)
                if d <= cap:
                    near.setdefault(d, []).append(c)
        if not near:
            continue
        fewest = near[min(near)]
        scored = sorted(((lesk(c), c) for c in fewest), reverse=True)
        (best, where), c = scored[0]
        rival = max((v for (v, i), _ in scored[1:] if i != where), default=-1.0)
        if len(scored) > 1 and best <= rival:
            continue
        chosen = sorted(x for (v, i), x in scored if i == where and v == best)[:CLASSICAL_READ_MAX]
        out.append({"typed": word, "read": [k.surface[x] for x in chosen], "overlap": round(best, 4),
                    "runner_up": round(max(rival, 0.0), 4), "kind": "spelling"})
    return out


# Where the theme ends: the first role word or clause break. A hyphen on either side keeps "drive-through" and
# "sit-in" whole.
_ROLE = re.compile(r"(?<![-\w])(for|to|with|at|in|across|serving|including|from|on|by|through|near|via|throughout)"
                   r"(?![-\w])|[;:.,()]", re.I)


# The activity predicate (information extraction's hand-written patterns, NLP M14): the verb or "is a ... provider
# of" phrase that introduces what a business does. Company profiles open with a name and a history; the activity
# follows one of these.
_PREDICATE = re.compile(
    r"\b(?:provides?|providing|offers?|offering|operates?|operating|owns and operates|manufactures?|manufacturing|"
    r"produces?|producing|makes?|making|builds?|building|designs?|designing|develops?|developing|sells?|selling|"
    r"distributes?|distributing|retails?|installs?|installing|publishes?|publishing|writes?|repairs?|"
    r"engaged in|engages in|specializ(?:es|ing) in|focus(?:es)? on|"
    r"(?:is|are) an? (?:[\w&-]+ ){0,4}?(?:provider|manufacturer|producer|operator|developer|distributor|retailer|"
    r"designer|maker|supplier|builder|contractor|publisher|chain|firm|agency|company) of)\b", re.I)
# Where a theme after a predicate ends: a sentence or clause break, or a role word (commas stay: "manufactures,
# markets, and distributes ... products" is one activity).
_PREDICATE_END = re.compile(r"(?<![-\w])(for|to|with|at|in|across|serving|including|from|on|by|through|near|via|"
                            r"throughout|under|since|that|which|who)(?![-\w])|[;:.()]", re.I)


def theme_words(text: str, readings: list[dict[str, Any]] | None = None,
                k: Knowledge | None = None) -> tuple[str, list[str]]:
    """The theme (the activity and what it acts on, before any beneficiary, location, or manner: semantic role
    labeling's split, by a hand-written pattern) and its specific Census words, with any reading of a word in it.
    With CLASSICAL_THEME_PREDICATES, the theme is first looked for after an activity predicate (information
    extraction), which finds the activity in a company profile that opens with a name and a history."""
    span = ""
    found = _PREDICATE.search(text) if CLASSICAL_THEME_PREDICATES else None
    if found:
        rest = text[found.start():]
        end = _PREDICATE_END.search(rest, len(found.group(0)))
        span = rest[: end.start()] if end else rest
    if not span.strip():
        end = _ROLE.search(text)
        span = text[: end.start()] if end and end.start() > 0 else text
    span = span.strip()
    typed = set(re.findall(r"[a-z]+", span.lower()))
    return span, specific_words(reading_text(span, [r for r in readings or [] if r["typed"] in typed]), k)


def theme_head(span: str, words: list[str], k: Knowledge | None = None) -> str | None:
    """The theme's head: in an English noun phrase the last noun is the head ("insurance agency management
    platform" is a platform), so the last specific word of the theme, by position (dependency parsing, NLP M13)."""
    order = [stem(w) for w in re.findall(r"[a-z]+", span.lower())]
    placed = [w for w in order if w in set(words)]
    return placed[-1] if placed else None


def theme_coverage(words: list[str], code: str, k: Knowledge | None = None) -> float | None:
    """How much of the theme's specific-word IDF the industry's Census text has (None: no specific word)."""
    k = k or knowledge()
    total = sum(k.industry_idf[w] for w in words)
    return sum(k.industry_idf[w] for w in words if w in k.words[code]) / total if total else None


def reading_text(text: str, readings: list[dict[str, Any]]) -> str:
    """What the experts read: the description plus each reading's Census words (words, never codes)."""
    return " ".join([text, *(w for r in readings for w in r["read"])])


# ---- the three experts --------------------------------------------------------------------------

def specific_words(text: str, k: Knowledge | None = None) -> list[str]:
    """The description's Census words that are rare enough to point at an industry (sorted stems)."""
    k = k or knowledge()
    return sorted({w for w in tokens(text) if k.industry_idf.get(w, 0.0) >= CLASSICAL_SPECIFIC_IDF})


def phrase_score(words: set[str], phrase: frozenset[str], k: Knowledge) -> float:
    """How fully the description's words hold one Census phrase: the covered IDF mass times the
    share covered, squared, so a phrase held whole counts fully and a half-covered one an eighth."""
    total = sum(k.entry_idf.get(w, 0.0) for w in phrase)
    if total <= 0:
        return 0.0
    hit = sum(k.entry_idf.get(w, 0.0) for w in phrase if w in words)
    return hit * (hit / total) ** 2


def index_scores(text: str, codes: list[str], k: Knowledge | None = None) -> dict[str, float]:
    """Per candidate, the phrase_score of its best index entry (or its title)."""
    k = k or knowledge()
    words = set(tokens(text))
    return {code: max((phrase_score(words, e, k) for e in k.entries.get(code, ())), default=0.0) for code in codes}


def exclusion_match(text: str, code: str, data: SearchData | None = None,
                    k: Knowledge | None = None) -> tuple[float, str | None, str | None]:
    """The picked industry's Census exclusion the description matches best: (score, where the Census
    sends it, the activity). (0, None, None) when none matches."""
    data, k = data or load_search_data(), k or knowledge()
    words = set(tokens(text))
    best: tuple[float, str | None, str | None] = (0.0, None, None)
    for where, activity in data.industries[code].excludes:
        score = phrase_score(words, frozenset(tokens(activity)), k)
        if score > best[0]:
            best = (score, where, activity)
    return best


def index_vote(scores: dict[str, float]) -> str | None:
    """The top index match, or None (abstain) when nothing matched or the top is tied."""
    ranked = sorted(scores.values(), reverse=True)
    if not ranked or ranked[0] <= 0 or (len(ranked) > 1 and ranked[0] == ranked[1]):
        return None
    return max(scores, key=scores.get)


@dataclass(frozen=True)
class TreeVote:
    code: str
    path: tuple[str, ...]  # sector to industry
    probability: float  # the path's product of softmax edges: the tree expert's own number, not gated
    expanded: int = 0  # nodes the uniform-cost search expanded before it reached the industry
    nodes: int = 0  # every node in the tree, for scale
    # What it weighed, level by level, for the page: at each level the node on the path (first) and up to two
    # other nodes expanded at that depth, each with its five most probable children; the chosen child; and the
    # chosen path's probability so far. Numbers are the search's own edge probabilities, never Jev's.
    levels: tuple[dict[str, Any], ...] = ()


class NaicsTreeProblem(Problem):
    """The tree-walk agent's search problem (AIMA 3.1; docs/CLASSICAL_AGENTS_PEAS.md): states are NAICS nodes, the
    initial state is the root, an action descends to a child, the transition is that child, the goal test is an
    industry (a leaf), and the step cost is -log P(child | parent, description), where P is a softmax over the
    children's cosine similarity to the description (TF-IDF vectors of each subtree's Census text) at temperature
    CLASSICAL_TREE_TEMPERATURE. All costs are non-negative, so uniform-cost search returns the most probable path."""

    def __init__(self, text: str, tree: NaicsTree, k: Knowledge) -> None:
        super().__init__(ROOT)
        self.tree, self.k = tree, k
        self.query = _unit(Counter(tokens(text)), {w: 1.0 for w in tokens(text)})
        self._costs: dict[str, dict[str, float]] = {}

    def has_evidence(self) -> bool:
        """At least one word of the description is in the Census text; otherwise every edge is a coin flip."""
        return any(w in self.k.vectors[ROOT] for w in self.query)

    def edge_costs(self, node: str) -> dict[str, float]:
        if node not in self._costs:
            children = self.tree.children(node)
            logits = [sum(q * self.k.vectors[c].get(w, 0.0) for w, q in self.query.items()) / CLASSICAL_TREE_TEMPERATURE
                      for c in children]
            top = max(logits)
            log_z = top + math.log(sum(math.exp(x - top) for x in logits))
            self._costs[node] = {c: log_z - lg for c, lg in zip(children, logits)}
        return self._costs[node]

    def actions(self, state: str) -> list[str]:
        return [] if self.tree.is_leaf(state) else list(self.edge_costs(state))

    def result(self, state: str, action: str) -> str:
        return action

    def is_goal(self, state: str) -> bool:
        return self.tree.is_leaf(state)

    def action_cost(self, state: str, action: str, next_state: str) -> float:
        return self.edge_costs(state)[action]


def tree_vote(text: str, tree: NaicsTree | None = None, k: Knowledge | None = None) -> TreeVote | None:
    """The tree-walk agent's search: formulate NaicsTreeProblem and solve it with uniform-cost search (AIMA 3.4.2);
    the first industry reached has the most probable path. None when no word of the description is in the Census
    text."""
    tree, k = tree or load_tree(), k or knowledge()
    problem = NaicsTreeProblem(text, tree, k)
    if not problem.has_evidence():
        return None
    found = uniform_cost_search(problem)
    if found.goal is None:
        return None
    goal = found.goal
    path = tuple(n.state for n in goal.path()[1:])
    reached = {n.state: n.path_cost for n in goal.path()}
    expansions: dict[int, list[tuple[float, str, list[tuple[str, float]]]]] = {}
    for node in found.expansions:
        edges = [(c, math.exp(-cost)) for c, cost in problem.edge_costs(node.state).items()]
        expansions.setdefault(node.depth, []).append((node.path_cost, node.state, edges))
    return TreeVote(code=goal.state, path=path, probability=math.exp(-goal.path_cost), expanded=found.expanded,
                    nodes=len(k.vectors), levels=_levels(path, expansions, reached, tree))


def _levels(path: tuple[str, ...], expansions: dict[int, list[tuple[float, str, list[tuple[str, float]]]]],
            reached: dict[str, float], tree: NaicsTree) -> tuple[dict[str, Any], ...]:
    out = []
    for depth, chosen in enumerate(path):
        at = ROOT if depth == 0 else path[depth - 1]
        here = sorted(expansions.get(depth, []), key=lambda e: (e[1] != at, e[0]))[:3]
        out.append({"level": depth + 1, "chosen": chosen, "path_probability": math.exp(-reached[chosen]),
                    "expanded": [{"node": node, "title": "All sectors" if node == ROOT else tree.title(node),
                                  "top": [{"code": c, "title": tree.title(c), "p": p}
                                          for c, p in sorted(edges, key=lambda e: -e[1])[:5]]}
                                 for _cost, node, edges in here]})
    return tuple(out)


def tree_text(text: str) -> str:
    """What the tree expert reads: the description plus the Census wording of any listed modern term
    (terms.py; words, never codes), as search reads it."""
    return " ".join([text, *(census for _term, census in expand_terms(text[:4000]))])


# ---- the agent ----------------------------------------------------------------------------------

def classify_classical(description: str, *, searcher: Searcher, data: SearchData | None = None,
                       tree: NaicsTree | None = None, k: int = SEARCH_K, expert: str | None = None) -> FullResult:
    """Jev off. By default (or `expert="panel"`) revision 1's panel decides: the three experts' vote. "flow" is revision
    2's flow (retrieve, rank, code; classify_flow), a comparison run until it holds the dev sets' must-hold cases
    (docs/CLASSICAL_AGENTS_PEAS.md, phase 3). "tree" or "search" is one expert alone, its pick judged by its own
    confidence against a measured bar (the tree's path probability, search's score margin), through the same
    vagueness, theme, and exclusion checks. No model in any of them."""
    if expert == "flow":
        return classify_flow(description, searcher=searcher, data=data, tree=tree, k=k)
    data, tree = data or load_search_data(), tree or load_tree()
    started = time.perf_counter()
    rows: list[dict[str, Any]] = []
    detail: dict[str, Any] = {"votes": {e: None for e in EXPERTS}, "specific_words": [], "tree_path": [],
                              "tree_probability": None, "exclusion": None, "tree_search": None,
                              "outcome": None, "min_specific_words": CLASSICAL_MIN_SPECIFIC_WORDS,
                              "readings": [], "theme": None, "vetoed_by": None}

    def done(**kwargs) -> FullResult:
        detail["outcome"] = kwargs["hold_reason"] or kwargs["gate"]
        return FullResult(probability=None, path_score=None, finalists=rows, model=None, calls=0,
                          seconds=round(time.perf_counter() - started, 3), classical=detail, **kwargs)

    def hold(reason: str, why: str) -> FullResult:
        return done(gate="hold", code=None, title=None, path=[], hold_reason=reason, reason=why)

    # Sensors first: a word the Census text lacks is read as the Census word it abbreviates, and every expert
    # (search included) reads the description with those words added.
    readings = read_abbreviations(description)
    detail["readings"] = readings
    read = reading_text(description, readings)
    try:
        hits = searcher(read, k)
    except (DatabaseError, OSError, RuntimeError, ValueError, LookupError) as exc:
        return hold("service_error", f"The search failed: {type(exc).__name__}")
    hits = [h for h in hits if h.code in data.industries]  # the closed set: real industries only
    if any(not isinstance(h.rank, (int, float)) or not math.isfinite(h.rank) for h in hits):
        return hold("service_error", "The search returned a score that is not a finite number; fail closed.")
    codes = list(dict.fromkeys(h.code for h in hits))
    words = specific_words(read)
    detail["specific_words"] = words
    if not codes:
        return hold("no_match", "No NAICS industry's official text matches these words.")

    # The panel (a utility-based coordinator) consults its three agents, each of which perceives the read text:
    # the index agent updates its state from its model (the Census index); the tree-walk agent formulates and
    # solves its search problem. Their proposals are the votes the response reports (agents/naics.py).
    from jev_naics.agents.base import Act, Percept
    from jev_naics.agents.naics import AGENTS, Panel

    span, theme = theme_words(description, readings)
    view = reading_text(span, [r for r in readings if r["typed"] in span.lower()]) \
        if CLASSICAL_SPLIT_VIEWS and len(theme) >= CLASSICAL_MIN_SPECIFIC_WORDS - 1 else read
    detail["views"] = {"search": "description", "index": "theme" if view is not read else "description",
                       "tree": "theme" if view is not read else "description"}
    percept = Percept(description=description, read=read, readings=readings, codes=codes, rows=rows, words=words,
                      span=span, theme=theme, scores={}, branch=None, data=data, tree=tree, detail=detail, view=view)
    panel = Panel()
    proposals = panel.consult(percept)
    scores, branch = percept.scores, percept.branch
    votes = {e: proposals[e].code for e in EXPERTS}
    detail.update(votes=votes, tree_path=list(branch.path) if branch else [],
                  tree_probability=round(branch.probability, 4) if branch else None,
                  tree_search={"expanded": branch.expanded, "nodes": branch.nodes, "levels": [
                      {**lv, "path_probability": round(lv["path_probability"], 4), "expanded": [
                          {**e, "top": [{**o, "p": round(o["p"], 4)} for o in e["top"]]} for e in lv["expanded"]]}
                      for lv in branch.levels]} if branch else None)
    first_score = {}
    for h in hits:
        first_score.setdefault(h.code, h.rank)
    rows.extend({"code": c, "title": data.industries[c].title, "p": None, "fit": None, "path_score": None,
                 "search_rank": n, "search_score": round(first_score[c], 4), "source": "search",
                 "index_score": round(scores[c], 4), "votes": [e for e in EXPERTS if votes[e] == c]}
                for n, c in enumerate(codes, start=1))
    if branch and branch.code not in codes and branch.code in data.industries:
        rows.append({"code": branch.code, "title": data.industries[branch.code].title, "p": None, "fit": None,
                     "path_score": None, "search_rank": None, "search_score": None, "source": "tree",
                     "index_score": None, "votes": ["tree"]})

    if len(words) < CLASSICAL_MIN_SPECIFIC_WORDS:
        return hold("too_vague", f"Only {len(words)} specific word{'' if len(words) == 1 else 's'} "
                    f"({', '.join(words) or 'none'}); at least {CLASSICAL_MIN_SPECIFIC_WORDS} are needed.")
    agent = AGENTS[expert]() if expert in AGENTS else panel
    detail["agent"] = {"name": agent.name, "architecture": agent.architecture}
    action = agent.program(percept)
    # The actuators: emit a code from the closed list, or hold (code-owned).
    if isinstance(action, Act):
        result = done(gate="auto_act", code=action.code, title=data.industries[action.code].title,
                      path=tree.path(action.code), hold_reason=None, reason=action.reason)
        result.probability = action.probability
        return result
    return hold(action.reason, action.why)


# ---- revision 2: the flow (agents/pipeline.py) ------------------------------------------------------------------

FLOW_SHOWN = 10  # how many ranked candidates the response lists (display only; not a threshold)


def classify_flow(description: str, *, searcher: Searcher, data: SearchData | None = None,
                  tree: NaicsTree | None = None, k: int = SEARCH_K) -> FullResult:
    """Jev off, revision 2: the reader, four retrievers in parallel, fusion, the ranker, and the coder, run as nodes by
    the orchestrator (pipeline.yaml). Holds, all code-owned: service_error (search failed, or a node's output failed
    its check), no_match (no retriever found an industry), too_vague (as revision 1), low_probability (the coder's
    P(right) for the best candidate is under its bar; the response names the candidate and a shortlist)."""
    from jev_naics.agents import pipeline as F
    from jev_naics.agents.ranker import explain

    data, tree = data or load_search_data(), tree or load_tree()
    started = time.perf_counter()
    detail: dict[str, Any] = {"votes": {}, "specific_words": [], "tree_path": [], "tree_probability": None,
                              "exclusion": None, "outcome": None, "min_specific_words": CLASSICAL_MIN_SPECIFIC_WORDS,
                              "readings": read_abbreviations(description), "agent": {"name": "coder",
                                                                                     "architecture": "utility"}}
    rows: list[dict[str, Any]] = []

    def done(**kwargs) -> FullResult:
        detail["outcome"] = kwargs["hold_reason"] or kwargs["gate"]
        return FullResult(probability=None, path_score=None, finalists=rows, model=None, calls=0,
                          seconds=round(time.perf_counter() - started, 3), classical=detail, **kwargs)

    def hold(reason: str, why: str) -> FullResult:
        return done(gate="hold", code=None, title=None, path=[], hold_reason=reason, reason=why)

    try:
        flow = F.run(description, searcher=searcher, search_k=k, data=data)
    except F.FlowError as exc:
        return hold("service_error", f"A step of the flow failed its check: {exc}. Held (fail closed).")
    r = flow.retrieval
    detail["specific_words"] = flow.words
    detail["flow"] = {"trace": flow.trace,
                      "retrievers": {n: [{"code": c, "score": round(s, 4)} for c, s in lst[:5]]
                                     for n, lst in r.lists.items()},
                      "fused": [c for c, _ in r.fused[:FLOW_SHOWN]], "ranked": []}
    if r.errors:
        failed = ", ".join(f"{name} ({kind})" for name, kind in sorted(r.errors.items()))
        return hold("service_error", f"A retriever could not run: {failed}. Held (fail closed).")
    if not r.fused:
        return hold("no_match", "No NAICS industry's official text matches these words.")
    if len(flow.words) < CLASSICAL_MIN_SPECIFIC_WORDS:
        return hold("too_vague", f"Only {len(flow.words)} specific word{'' if len(flow.words) == 1 else 's'} "
                    f"({', '.join(flow.words) or 'none'}); at least {CLASSICAL_MIN_SPECIFIC_WORDS} are needed.")
    rank_of = {name: {c: n for n, (c, _s) in enumerate(lst, start=1)} for name, lst in r.lists.items()}
    for x in flow.ranked[:FLOW_SHOWN]:
        rows.append({"code": x.code, "title": data.industries[x.code].title, "p": round(x.p, 4), "fit": None,
                     "path_score": None, "search_rank": rank_of.get("search", {}).get(x.code),
                     "search_score": None, "source": "ranker", "index_score": None, "votes": []})
        detail["flow"]["ranked"].append({"code": x.code, "title": data.industries[x.code].title, "p": round(x.p, 4),
                                         "why": explain(x)})
    d = flow.decision
    detail["decision"] = {"candidate": d.code, "probability": round(d.probability, 4), "bar": d.bar,
                          "features": d.features, "vetoed": None, "expected_utility": d.expected_utility}
    title = data.industries[d.code].title
    if d.act:
        result = done(gate="auto_act", code=d.code, title=title, path=tree.path(d.code), hold_reason=None,
                      reason=f"The ranker put {d.code} ({title}) first; the coder's P(right) {d.probability:.2f} "
                      f"reaches the bar {d.bar}.")
        result.probability = round(d.probability, 4)
        return result
    others = ", ".join(c["code"] for c in d.shortlist[1:4])
    return hold("low_probability", f"The ranker's best candidate is {d.code} ({title}), but the coder's P(right) "
                f"{d.probability:.2f} is under the bar {d.bar}; a person decides (next: {others}).")


# ---- the learned decision (CLASSICAL_DECISION = 1): a utility-based agent's P(right) ------------------------

# Words that say the business sells software rather than the service its customers' industry provides (round 3: the
# blind sets' most frequent wrong code was software sold to an industry, coded as that industry).
_SOFTWARE_CUES = re.compile(
    r"\b(?:software|saas|platform|apps?|cloud|subscriptions?|subscribers?|subscribe|api)\b", re.I)
# Industries where software is the activity: publishers, hosting, custom programming and systems design, web portals.
_SOFTWARE_INDUSTRIES = ("513210", "518210", "519290", "541511", "541512", "541519")

DECISION_FEATURES = ("bias", "agree2", "agree3", "search_named", "index_named", "tree_named", "search_margin",
                     "search_score", "index_share", "theme_coverage", "tree_p", "words", "reading",
                     # The vagueness round (CALIBRATION.md): how specific the text is, and how much of it fits.
                     "top_score", "max_idf", "idf_mass", "theme_n", "oov_share", "full_coverage")
# Computed and reported but not in the regression: round 3 measured them in (CALIBRATION.md) and the harness passed a
# higher bar with fewer validation matches, so they only drive Live assist's software-or-service question.
SIGNALS = ("sw_cue", "sw_mismatch")


def decide(votes: dict[str, str | None], rows: list[dict[str, Any]], theme: list[str], words: list[str],
           readings: list[dict[str, Any]], branch: TreeVote | None, read: str, data: SearchData) -> dict[str, Any]:
    """The candidate (the code two experts named, else search's top: Go-with-Majority, search breaking ties as the
    weighted-majority weights do), the features a logistic regression reads, its P(right), and whether a fit check
    would veto the candidate. Every feature is a number code computed; the weights are learned on the evals
    (experiments/classical/learn_decision.py), so the probability is code's own, not a model's."""
    k = knowledge()
    typed = tokens(read)
    named = [v for v in votes.values() if v]
    agreed = [c for c in dict.fromkeys(named) if named.count(c) >= 2]
    candidate = agreed[0] if agreed else votes["search"]
    by_code = {r["code"]: r for r in rows}
    searched = sorted((r for r in rows if r.get("search_rank")), key=lambda r: r["search_rank"])
    top = searched[0]["search_score"] if searched else 0.0
    second = searched[1]["search_score"] if len(searched) > 1 else 0.0
    index_max = max((r["index_score"] or 0.0 for r in searched), default=0.0)
    row = by_code.get(candidate, {})
    covered = theme_coverage(theme, candidate)
    x = {"bias": 1.0, "agree2": float(named.count(candidate) == 2), "agree3": float(named.count(candidate) == 3),
         "search_named": float(votes["search"] == candidate), "index_named": float(votes["index"] == candidate),
         "tree_named": float(votes["tree"] == candidate),
         "search_margin": (top - second) / top if top > 0 else 0.0,
         "search_score": (row.get("search_score") or 0.0) / top if top > 0 else 0.0,
         "index_share": (row.get("index_score") or 0.0) / index_max if index_max > 0 else 0.0,
         "theme_coverage": 0.5 if covered is None else covered,
         "tree_p": branch.probability if branch and branch.code == candidate else 0.0,
         "words": min(len(words), 10) / 10, "reading": float(bool(readings)),
         "top_score": min(top, 3.0) / 3,  # search ranks run about 0.5-2.9 (tune), so / 3
         "max_idf": max((k.industry_idf[w] for w in words), default=0.0) / 7,
         "idf_mass": min(sum(k.industry_idf[w] for w in words), 30.0) / 30,
         "theme_n": min(len(theme), 5) / 5,
         "oov_share": sum(t not in k.industry_idf for t in typed) / len(typed) if typed else 1.0,
         "full_coverage": theme_coverage(words, candidate) or 0.0,
         "sw_cue": float(bool(_SOFTWARE_CUES.search(read))),
         "sw_mismatch": float(bool(_SOFTWARE_CUES.search(read)) and candidate not in _SOFTWARE_INDUSTRIES)}
    z = sum(CLASSICAL_DECISION_WEIGHTS.get(f, 0.0) * v for f, v in x.items())
    p = 1 / (1 + math.exp(-max(-30.0, min(30.0, z))))
    vetoed, exclusion = None, None
    if covered is not None and covered < CLASSICAL_THEME_MIN_COVERAGE:
        vetoed = "theme"
    else:
        score, where, activity = exclusion_match(read, candidate, data)
        if where is not None:
            exclusion = {"score": round(score, 4), "classified_in": where, "activity": activity}
        if score >= CLASSICAL_EXCLUSION_VETO:
            vetoed = "exclusion"
    return {"candidate": candidate, "probability": round(p, 4), "bar": CLASSICAL_ACT_PROBABILITY,
            "features": {f: round(v, 4) for f, v in x.items()}, "vetoed": vetoed, "exclusion": exclusion}


def expert_confidence(expert: str, rows: list[dict[str, Any]], branch: TreeVote | None) -> float:
    """An expert's own confidence in its pick: the tree's path probability (the product of its softmaxed edges), or
    search's margin, (top score - second) / top score. Numbers the experts computed; no model."""
    if expert == "tree":
        return branch.probability if branch else 0.0
    searched = sorted((r for r in rows if r.get("search_rank")), key=lambda r: r["search_rank"])
    top = searched[0]["search_score"] if searched else 0.0
    second = searched[1]["search_score"] if len(searched) > 1 else 0.0
    return (top - second) / top if top > 0 else 0.0


# ---- Live assist with Jev off --------------------------------------------------------------------

def classical_assist(r: FullResult, tree: NaicsTree | None = None) -> AssistResult:
    """The assist's meter, tooltip, and pick-list from a Jev off result. The meter shows no probability (the learned
    P(right) is in the classical block); its partial level is a fact about the vote, not a score: the deepest NAICS node
    that every code the experts named sits in (at least two named, the same rule as the assist's _deepest_shared).
    Status:
    - CODED       all three agreed, or two did and the learned check cleared its bar; no fit check held it
    - NEEDS_INFO  too few specific words, no search result, or experts that do not even share a sector (on
                  the assist dev set that is revenue-only and mixed text); the states_activity tooltip, nothing
                  placed. Classical code cannot tell why the text is short of an industry, so it has one tooltip
    - AMBIGUOUS   the experts split on a pair the assist already has a fixed question for (PICKLISTS, or make
                  or resell); or two of them agree (Go-with-Majority) and every code they named is in one subsector:
                  near neighbours, so the broker is asked EXPERTS_QUESTION over the codes' official titles,
                  ordered by weighted vote (CLASSICAL_EXPERT_WEIGHTS). Either way the broker's answer is the code
    - PARTIAL     any other split (placed where the named codes meet), or a Census veto (nothing placed)
    - ERROR       the search failed; nothing is shown"""
    tree = tree or load_tree()
    votes = (r.classical or {}).get("votes") or {}
    named = list(dict.fromkeys(c for c in (votes.get(e) for e in EXPERTS) if c))
    rows = sorted(r.finalists, key=lambda f: (-len(f.get("votes") or []), f.get("search_rank") or 99))[:3]
    candidates = [{"code": f["code"], "title": f["title"], "p": None, "path_score": None, "fit": None,
                   "votes": list(f.get("votes") or [])} for f in rows]
    base = dict(candidates=candidates, reason=r.reason, model=None, calls=0, seconds=r.seconds,
                classical=r.classical)
    if r.gate == "auto_act":
        return AssistResult("CODED", naics=r.code, naics_title=r.title, naics_partial=r.code, partial_title=r.title,
                            level=6, **base)
    if r.hold_reason in ("service_error", "invalid_answer"):
        return AssistResult("ERROR", **{**base, "candidates": []})
    if r.hold_reason in ("too_vague", "no_match"):
        return AssistResult("NEEDS_INFO", tooltip_id="states_activity", **base)
    shared = _deepest_shared(named, tree) if len(named) >= 2 and r.hold_reason == "no_consensus" else None
    shown = dict(naics_partial=shared, partial_title=tree.title(shared) if shared else None,
                 level=(4 if len(shared) == 4 else 2) if shared else None)
    if r.hold_reason in ("no_consensus", "misfit"):
        pick = _software_picklist(r, tree)
        if pick:
            return AssistResult("AMBIGUOUS", picklist=pick, **shown, **base)
    if r.hold_reason == "no_consensus":
        pick = picklist_for(set(named), named + [f["code"] for f in rows]) or _experts_picklist(votes, tree)
        if pick:
            return AssistResult("AMBIGUOUS", picklist=pick, **shown, **base)
    if r.hold_reason == "misfit" and (r.classical or {}).get("vetoed_by") == "theme":
        pick = _theme_picklist(r, tree)
        if pick:
            return AssistResult("AMBIGUOUS", picklist=pick, tooltip_id=None, **base)
    if r.hold_reason == "no_consensus" and len({sector_of(c) for c in named}) > 1:
        return AssistResult("NEEDS_INFO", tooltip_id="states_activity", **base)
    return AssistResult("PARTIAL", tooltip_id="states_activity", **shown, **base)


EXPERTS_QUESTION = "Which of these best describes what the business does?"
SOFTWARE_QUESTION = ("Do customers subscribe to or license your own software, or do you provide the service "
                     "yourselves?")


def _software_picklist(r: FullResult, tree: NaicsTree) -> dict[str, Any] | None:
    """The text sells software but the experts' candidate is the customers' industry: ask which it is. The answers
    are fixed copy; the broker's answer is the code (Software Publishers, or the candidate)."""
    d = (r.classical or {}).get("decision") or {}
    if not (d.get("features") or {}).get("sw_mismatch"):
        return None
    code = d["candidate"]
    return {"id": "software_or_service", "question": SOFTWARE_QUESTION,
            "options": [{"code": "513210", "label": "Customers subscribe to or license our own software"},
                        {"code": code, "label": f"We provide the service ourselves ({tree.title(code)})"}]}


def _theme_picklist(r: FullResult, tree: NaicsTree) -> dict[str, Any] | None:
    """After a theme veto: the closed list's industries whose Census text covers the theme best (at least half
    of it), at most three, best first; the broker's answer is the code."""
    words = ((r.classical or {}).get("theme") or {}).get("words") or []
    vetoed = next(iter((r.classical or {}).get("votes", {}).values()), None)
    scored = [(theme_coverage(words, f["code"]) or 0.0, -(f.get("search_rank") or 99), f["code"])
              for f in r.finalists if f["code"] != vetoed]
    best = sorted((s for s in scored if s[0] >= 0.5), reverse=True)[:3]
    if not best:
        return None
    return {"id": "theme", "question": EXPERTS_QUESTION,
            "options": [{"code": c, "label": tree.title(c)} for _, _, c in best]}


def _experts_picklist(votes: dict[str, str | None], tree: NaicsTree) -> dict[str, Any] | None:
    """Two experts agree and every named code shares a subsector: ask the broker, best weighted vote first."""
    named = [v for v in votes.values() if v]
    codes = list(dict.fromkeys(named))
    if len(codes) < 2 or not any(named.count(c) >= 2 for c in codes) or len({c[:3] for c in codes}) != 1:
        return None
    weight = {c: sum(CLASSICAL_EXPERT_WEIGHTS[e] for e, v in votes.items() if v == c) for c in codes}
    ranked = sorted(codes, key=lambda c: (-weight[c], c))
    return {"id": "experts", "question": EXPERTS_QUESTION,
            "options": [{"code": c, "label": tree.title(c)} for c in ranked]}


def assess_classical(description: str, *, searcher: Searcher, data: SearchData | None = None,
                     tree: NaicsTree | None = None) -> AssistResult:
    """Live assist with Jev off: the panel's result, read onto the assist's meter by the assist agent (a model-based
    reflex agent; agents/naics.py). No call, no key."""
    from jev_naics.agents.naics import AssistAgent

    tree = tree or load_tree()
    return AssistAgent().program(classify_classical(description, searcher=searcher, data=data, tree=tree), tree)


__all__ = ["EXPERTS", "Knowledge", "TreeVote", "assess_classical", "classical_assist", "classify_classical",
           "exclusion_match", "index_scores", "index_vote", "knowledge", "phrase_score", "read_abbreviations",
           "reading_text", "specific_words", "stem", "theme_coverage", "theme_words", "tokens", "tree_text",
           "tree_vote"]
