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
import heapq
import math
import re
import time
from collections import Counter
from dataclasses import dataclass
from functools import lru_cache
from typing import Any

from psycopg import Error as DatabaseError

from jev_naics.assist import AssistResult, _deepest_shared, picklist_for
from jev_naics.full import FullResult
from jev_naics.questions import (
    CLASSICAL_ACT_PROBABILITY,
    CLASSICAL_DECISION,
    CLASSICAL_DECISION_WEIGHTS,
    CLASSICAL_EXCLUSION_VETO,
    CLASSICAL_EXPERT_WEIGHTS,
    CLASSICAL_HEAD_CHECK,
    CLASSICAL_MIN_SPECIFIC_WORDS,
    CLASSICAL_READ_MARGIN,
    CLASSICAL_READ_MAX,
    CLASSICAL_READ_MIN_CHARS,
    CLASSICAL_READ_MIN_GAIN,
    CLASSICAL_SPECIFIC_IDF,
    CLASSICAL_SPLIT_VIEWS,
    CLASSICAL_THEME_MIN_COVERAGE,
    CLASSICAL_THEME_PREDICATES,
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

def read_abbreviations(text: str, k: Knowledge | None = None) -> list[dict[str, Any]]:
    """A typed word the Census text lacks ("vet", "pharma") read as the Census word it abbreviates. Two classical
    steps: binary search over the sorted vocabulary finds every Census word the typed word is a prefix of; the
    Lesk algorithm picks among them, scoring each by its best industry's overlap with the rest of the
    description (the IDF of the description's other Census words that industry's text also has). A reading needs
    three things, else nothing is guessed: the Census word adds at least CLASSICAL_READ_MIN_GAIN letters (an
    abbreviation, not an inflection: "sit" is not "site"); some overlap ("vet" beside "civilian jobs" is not read);
    and a clear sense: the winning words' best industry beats every other sense by CLASSICAL_READ_MARGIN times.
    Words that point to the same industry are one sense and are all kept (veterinary and veterinarians), at most
    CLASSICAL_READ_MAX of them."""
    k = k or knowledge()
    typed = [w for w in re.findall(r"[a-z]+", text.lower()) if len(w) > 2 and w not in _STOP]
    known = [stem(w) for w in typed if stem(w) in k.industry_idf]
    out = []
    for word in dict.fromkeys(w for w in typed if stem(w) not in k.industry_idf):
        if len(word) < CLASSICAL_READ_MIN_CHARS:
            continue
        at = bisect.bisect_left(k.vocab, word)
        senses: dict[str, tuple[float, str]] = {}  # candidate -> (its Lesk overlap, the industry that gives it)
        while at < len(k.vocab) and k.vocab[at].startswith(word):
            c = k.vocab[at]
            at += 1
            if len(k.surface[c]) - len(word) < CLASSICAL_READ_MIN_GAIN:
                continue
            senses[c] = max(((sum(k.industry_idf[s] for s in set(known) if s in k.words[i]), i) for i in k.holders[c]),
                            default=(0.0, ""))
        if not senses:
            continue
        best, where = max(senses.values())
        rival = max((v for v, i in senses.values() if i != where), default=0.0)
        if best <= 0 or best < CLASSICAL_READ_MARGIN * rival:
            continue
        chosen = sorted(c for c, (v, i) in senses.items() if i == where and v == best)[:CLASSICAL_READ_MAX]
        out.append({"typed": word, "read": [k.surface[c] for c in chosen], "overlap": round(best, 4),
                    "runner_up": round(rival, 4)})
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


def tree_vote(text: str, tree: NaicsTree | None = None, k: Knowledge | None = None) -> TreeVote | None:
    """Uniform-cost search from the root; the first industry popped has the most probable path.
    None when no word of the description is in the Census text (every edge would be a coin flip)."""
    tree, k = tree or load_tree(), k or knowledge()
    query = _unit(Counter(tokens(text)), {w: 1.0 for w in tokens(text)})
    if not any(w in k.vectors[ROOT] for w in query):
        return None

    def cosine(node: str) -> float:
        vec = k.vectors[node]
        return sum(q * vec.get(w, 0.0) for w, q in query.items())

    frontier: list[tuple[float, str, tuple[str, ...]]] = [(0.0, ROOT, ())]
    reached: dict[str, float] = {ROOT: 0.0}  # each node's path cost (a tree: one path per node)
    expansions: dict[int, list[tuple[float, str, list[tuple[str, float]]]]] = {}
    while frontier:
        cost, node, path = heapq.heappop(frontier)
        if tree.is_leaf(node):
            return TreeVote(code=node, path=path, probability=math.exp(-cost),
                            expanded=sum(len(v) for v in expansions.values()), nodes=len(k.vectors),
                            levels=_levels(path, expansions, reached, tree))
        children = tree.children(node)
        logits = [cosine(c) / CLASSICAL_TREE_TEMPERATURE for c in children]
        top = max(logits)
        log_z = top + math.log(sum(math.exp(x - top) for x in logits))
        edges = []
        for child, logit in zip(children, logits):
            reached[child] = cost + (log_z - logit)
            edges.append((child, math.exp(logit - log_z)))
            heapq.heappush(frontier, (reached[child], child, path + (child,)))
        expansions.setdefault(len(path), []).append((cost, node, edges))
    return None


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
                       tree: NaicsTree | None = None, k: int = SEARCH_K) -> FullResult:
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

    # Decorrelated views (the ensemble lesson, ML trees: averaging cannot remove the correlated error rho*sigma^2):
    # search reads the whole description, the index and the tree read only its theme when it has enough words.
    span, theme = theme_words(description, readings)
    view = reading_text(span, [r for r in readings if r["typed"] in span.lower()]) \
        if CLASSICAL_SPLIT_VIEWS and len(theme) >= CLASSICAL_MIN_SPECIFIC_WORDS - 1 else read
    detail["views"] = {"search": "description", "index": "theme" if view is not read else "description",
                       "tree": "theme" if view is not read else "description"}
    scores = index_scores(view, codes)
    branch = tree_vote(tree_text(view), tree)
    votes = {"search": codes[0], "index": index_vote(scores) if len(codes) > 1 else None,
             "tree": branch.code if branch else None}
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
    decision = decide(votes, rows, theme, words, readings, branch, read, data)
    detail["decision"] = decision
    if CLASSICAL_DECISION:
        return _act_on_decision(decision, votes, span, theme, detail, data, tree, done, hold)
    if len(codes) == 1:
        return hold("no_consensus", f"Search found one industry ({codes[0]}): the index has nothing to compare, "
                    "so a person decides.")
    named = ", ".join(f"{e} {votes[e] or 'abstained'}" for e in EXPERTS)
    if len(set(votes.values())) != 1 or None in votes.values():
        return hold("no_consensus", f"The experts did not agree ({named}).")
    code = codes[0]
    covered = theme_coverage(theme, code)
    head = theme_head(span, theme)
    detail["theme"] = {"text": span, "words": theme, "coverage": None if covered is None else round(covered, 4),
                       **({"head": head} if CLASSICAL_HEAD_CHECK else {})}
    if covered is not None and covered < CLASSICAL_THEME_MIN_COVERAGE:
        detail["vetoed_by"] = "theme"
        return hold("misfit", f"All three chose {code}, but its Census text has none of what the business does "
                    f"(\"{span}\": {', '.join(theme)}).")
    if CLASSICAL_HEAD_CHECK and head and head not in knowledge().words[code]:
        detail["vetoed_by"] = "theme"
        return hold("misfit", f"All three chose {code}, but its Census text lacks the head of what the business does "
                    f"(\"{span}\": {head}).")
    score, where, activity = exclusion_match(read, code, data)
    if where is not None:
        detail["exclusion"] = {"score": round(score, 4), "classified_in": where, "activity": activity}
    if score >= CLASSICAL_EXCLUSION_VETO:
        detail["vetoed_by"] = "exclusion"
        return hold("misfit", f"All three chose {code}, but the description matches what the Census says {code} is "
                    f"not ({activity[:80]}…, classified in {where}).")
    return done(gate="auto_act", code=code, title=data.industries[code].title, path=tree.path(code),
                hold_reason=None, reason=f"Search, the Census index, and the tree search all chose {code}.")


# ---- the learned decision (CLASSICAL_DECISION = 1): a utility-based agent's P(right) ------------------------

DECISION_FEATURES = ("bias", "agree2", "agree3", "search_named", "index_named", "tree_named", "search_margin",
                     "search_score", "index_share", "theme_coverage", "tree_p", "words", "reading",
                     # The vagueness round (CALIBRATION.md): how specific the text is, and how much of it fits.
                     "top_score", "max_idf", "idf_mass", "theme_n", "oov_share", "full_coverage")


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
         "full_coverage": theme_coverage(words, candidate) or 0.0}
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


def _act_on_decision(decision, votes, span, theme, detail, data, tree, done, hold) -> FullResult:
    code, p = decision["candidate"], decision["probability"]
    detail["exclusion"] = decision["exclusion"]
    who = [e for e in EXPERTS if votes[e] == code]
    named = ", ".join(f"{e} {votes[e] or 'abstained'}" for e in EXPERTS)
    unanimous = len(set(votes.values())) == 1 and None not in votes.values()
    if not unanimous and p < CLASSICAL_ACT_PROBABILITY:
        return hold("no_consensus", f"The experts did not all agree ({named}), and the learned check gives {code} "
                    f"P(right) {p:.2f}, under the bar {CLASSICAL_ACT_PROBABILITY}.")
    if decision["vetoed"] == "theme":
        detail["vetoed_by"] = "theme"
        covered = theme_coverage(theme, code)
        detail["theme"] = {"text": span, "words": theme, "coverage": None if covered is None else round(covered, 4)}
        return hold("misfit", f"{code} clears the learned bar, but its Census text has none of what the business "
                    f"does (\"{span}\": {', '.join(theme)}).")
    if decision["vetoed"] == "exclusion":
        detail["vetoed_by"] = "exclusion"
        return hold("misfit", f"{code} clears the learned bar, but the description matches what the Census says it "
                    "is not.")
    covered = theme_coverage(theme, code)
    detail["theme"] = {"text": span, "words": theme, "coverage": None if covered is None else round(covered, 4)}
    result = done(gate="auto_act", code=code, title=data.industries[code].title, path=tree.path(code),
                  hold_reason=None,
                  reason=(f"Search, the Census index, and the tree search all chose {code}." if unanimous
                          else f"{' and '.join(who)} chose {code}; the learned check gives P(right) {p:.2f} "
                          f"(bar {CLASSICAL_ACT_PROBABILITY})."))
    result.probability = p
    return result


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
    """Live assist with Jev off: classify_classical, read onto the assist's meter. No call, no key."""
    tree = tree or load_tree()
    return classical_assist(classify_classical(description, searcher=searcher, data=data, tree=tree), tree)


__all__ = ["EXPERTS", "Knowledge", "TreeVote", "assess_classical", "classical_assist", "classify_classical",
           "exclusion_match", "index_scores", "index_vote", "knowledge", "phrase_score", "read_abbreviations",
           "reading_text", "specific_words", "stem", "theme_coverage", "theme_words", "tokens", "tree_text",
           "tree_vote"]
