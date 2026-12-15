# Classical agents for NAICS, specified first (PEAS, then architecture)

**Status: spec for review (design, justification, and phased plan).** Done on a local branch: phase 0 (the spike),
phase 1 (the structure, proved identical), and phase 4 (the agents on the page and the API). Phases 2 and 3 wait for
review. See section 8. It follows the checklist in the AI agents notes
(concept 02) and *Artificial Intelligence: A Modern Approach* (Russell and Norvig), the pre-LLM source those notes build on:

1. write the PEAS spec; 2. classify the environment; 3. decide what is an agent (concept 07: only something with its
own performance measure); 4. pick the simplest architecture that works (reflex before goal-based before utility);
5. default every component to deterministic; 6. make it config-driven (concept 09: an `agent.yaml` per agent that
references, never contains); 7. measure against the performance spec.

Jev on is unchanged: there, Jev fills the action-selection slot of the existing model-based reflex agent
(`backend/agents/naics/agent.yaml`). This document is the Jev-off side: the same task, done by classical agents only.

## 1. The task, as one PEAS spec

| | |
|---|---|
| **Performance** | a correct NAICS 2022 code when it acts; a hold when the description cannot support one; **no wrong code** (it misprices risk silently; a hold costs a person a minute); low cost and latency (no model call) |
| **Environment** | a business's description of operations (typed by a broker, or a company profile); the NAICS 2022 classification; a person who reviews holds and answers pick-list questions |
| **Actuators** | `emit_naics_code` (one of the 1,012 industries, from a closed list built in code); `hold` (escalation, code-owned); on Live assist also `show_tip` (fixed copy), `ask_picklist` (a fixed question over closed options), `place_partial` (sector or industry group on the meter) |
| **Sensors** | the description text; the Census knowledge (below); on Live assist, the text as it changes and the broker's pick-list answer |

**Environment classification** (concept 01):

| Dimension | Classify | Live assist | Why it matters |
|---|---|---|---|
| Observable | partially (a description never states the industry) | partially | the agent must infer the industry from evidence: an internal model helps |
| Deterministic | stochastic, from the agent's view (the same words fit several industries; the true code is uncertain) | stochastic | decisions carry risk: a utility (cost of a wrong code vs a hold) is needed |
| Episodic / sequential | **episodic** (each description independent) | **sequential** (the percept sequence as the broker types; a question, then an answer) | Live assist needs state across turns |
| Static / dynamic | static | **dynamic** (the text changes while the agent thinks; hence the typing pause) | |
| Discrete | discrete (1,012 industries, a finite tree) | discrete | classical search applies |
| Agents | single (the broker cooperates) | multi-agent, cooperative (agent and broker) | the broker is a partner, not an opponent |

## 2. Data sources and intakes

| Source | What it is | Used by | Intake |
|---|---|---|---|
| Census NAICS 2022 tree | 20 sectors to 1,012 industries, titles, descriptions | tree-walk agent | build time (`build_tree.py`), loaded at start |
| Census index entries and titles | about 20,000 short phrases people code by ("Animal hospitals") | index agent | build time (`build_search.py`), loaded at start |
| Census cross-references | what each industry is **not**, and where that goes | the panel's fit check (exclusion veto) | build time |
| Postgres full-text index | every industry's text, IDF-weighted, with spelling and modern terms | search agent | built and verified by `db_cli`; queried per request |
| Webster's Second (web2, public domain) | English words, to tell a typo from a real word | the shared reader | packaged file |
| Modern-terms list (`naics_terms.json`) | "SaaS", "telehealth" to Census wording | the shared reader and search | packaged file |
| Eval sets (dev, gold); ExioNAICS (labels, local only) | labelled descriptions | the learning agent's critic | offline only, never at request time |
| **Per request** | the description (Classify) or the text so far (Live assist); a pick-list answer | all | the API |

**The reader is a sensor, not an agent.** Reading abbreviations and misspellings, finding the theme, and counting
specific words interpret the percept for every agent. It has a measure of its own (readings right on tune), but no
decision or action of its own, so by concept 07 it stays a shared perception component: `interpret_input` in AIMA's
agent programs.

## 3. The agents

Five agents, each with its own performance measure (concept 07), and the simplest architecture that fits its
environment (concept 02):

| Agent | Goal | Architecture | Why that one |
|---|---|---|---|
| **Search agent** | name the industry whose official text best matches the description | **simple reflex** | the percept alone decides: condition-action rules over the search scores; no memory, no plan |
| **Index agent** | name the industry whose index entry the description states, as a person codes by hand | **model-based reflex** | it keeps an internal model (the Census index) and updates its state (which entries the description covers) from the percept |
| **Tree-walk agent** | reach the industry (a leaf) by the most probable path from the 20 sectors | **goal-based** | a search problem: states = NAICS nodes, actions = descend to a child, transition = the child, step cost = -log P(child given the description), goal test = an industry; uniform-cost search (or A* with an admissible heuristic) is optimal |
| **Panel (coordinator)** | act with a code only when acting is worth more than holding | **utility-based, multi-agent (parallel)** | outcomes are uncertain and costs are asymmetric: EU(act) = P(right) U(right) + (1 - P(right)) U(wrong) against EU(hold) = U(hold); it runs the three agents in parallel (concept 07: parallelization = multi-agent) and aggregates their proposals |
| **Assist agent** (Live assist) | help the broker reach a codable description, then a code | **model-based reflex** | sequential and dynamic: it keeps state across the typing session (the last result, the pick-list answer) and reacts to each new percept with a meter, one tip, or a question |
| **Learning agent** (offline) | improve the panel without breaking it | **learning** | AIMA's four parts: performance element = the panel; **critic** = the eval sets and the regression harness; **learning element** = fitting the decision weights and the experts' weights; **problem generator** = proposing the held descriptions nearest the bar for a person to label (active learning) |

The search, index, and tree-walk agents can also run **alone** (the single-agent runs on the page), each acting only
when its own confidence clears its measured bar; in the panel they **propose** (a candidate and a confidence) and the
panel decides. That is the concept-07 distinction: each has its own performance measure, so each is an agent.

### Per-agent PEAS

| Agent | Performance (its own measure) | Environment | Actuators | Sensors |
|---|---|---|---|---|
| Search | its pick is the gold code (alone: right codes with 0 wrong on dev) | the Postgres index over Census text | `propose(code, margin)`; alone also `emit` / `hold` | the read description |
| Index | its pick is the gold code | the Census index (about 20,000 entries) | `propose(code, index margin)`; alone also `emit` / `hold` | the read description |
| Tree walk | the goal it reaches is the gold industry; nodes expanded | the NAICS tree as a state space | `propose(code, path probability)`; alone also `emit` / `hold`; the path it took | the read description |
| Panel | right codes, **0 wrong**, correct holds (the regression harness: dev, validation, sealed) | the three agents' proposals; the Census exclusions | `emit_naics_code`, `hold` | proposals, the theme, the specific words |
| Assist | clear descriptions coded right, vague ones asked for more, never a wrong code; questions asked | the broker, typing | `show_tip`, `ask_picklist`, `place_partial`, `emit_naics_code` (on submit), `hold` | the text so far; the broker's answer |
| Learning | the panel's measure, release over release, with no regression | the eval sets and the harness | updated weights and bars (via measured commits); a list of cases to label | eval results |

### How they work together (the flow)

```
description ──► reader (sensor: readings, theme, specific words)
                 │
                 ├─► search agent  ─┐  (parallel; each proposes a code and a confidence)
                 ├─► index agent   ─┤
                 └─► tree-walk agent┘
                                    ▼
                        panel (utility): EU(act) vs EU(hold), then the fit checks
                                    ▼
                         emit_naics_code  or  hold (code-owned)

Live assist: assist agent (state across the typing session) ──► the panel on each pause ──► meter / tip / question
Offline:     learning agent: critic (harness) ──► learning element (fit) ──► new measured weights; problem generator ──► cases to label
```

## 4. Configuration (concept 09)

One directory per agent, each with a PEAS `agent.yaml` that references its parts:

```
backend/agents/
  naics/agent.yaml                 (existing: Jev on, model-based reflex, decider jev)
  classical/
    search/agent.yaml              simple-reflex       eval: evals/full_naics.json
    index/agent.yaml               model-based-reflex  eval: evals/full_naics.json
    tree_walk/agent.yaml           goal-based          eval: evals/full_naics.json
    panel/agent.yaml               utility             eval: the regression harness
    assist/agent.yaml              model-based-reflex  eval: evals/assist_dev.json
    learning/agent.yaml            learning            critic: experiments/classical/regress.py
```

Thresholds stay in `questions.py` (the repo's rule); the configs name them, never restate them. A small local
loader validates these files (`decider: classical`); the Jev loader copied from `jev_peas` stays untouched.

## 5. What changes and what does not

- **No behaviour change from the restructure.** The panel is the expert vote and learned check as they were; the three
  agents are today's experts; the assist agent is today's Live assist with Jev off. A regression check must show
  identical results on the dev sets and the tune split. A spike already shows the goal-based formulation (a generic
  AIMA problem and uniform-cost search) gives the same industry, path probability, and node count as today's tree
  expert on 381 of 381 descriptions.
- **New:** the index agent can run alone (its bar measured like the others); the learning agent's problem generator
  (a list of cases worth labelling); the panel's utilities written out, derived from its measured bar (acting at
  P >= 0.60 is the same as U(right) = 1, U(hold) = 0, U(wrong) = -1.5), not new numbers.
- **The page** lists the Jev-off runs as agents with their architecture (search agent: reflex; index agent: model
  based; tree-walk agent: goal-based; panel: utility).

## 6. Why a multi-agent design, and the single-agent alternative to test against it

Concept 07's rule: model something as a separate agent only when it has **its own performance measure**, and go
multi-agent only when it is justified (parallel work, separate expertise, aggregation). The cost objection in the
notes (a multi-agent LLM system costs about 15 times a single call) does not apply here: every classical agent costs
about 0.05 s and no tokens. So the question is only accuracy, safety, and explainability, and it is answered by
measurement, not by preference.

**What the evidence says so far** (CALIBRATION.md, "Run all on the 33 examples" and "Single-expert runs"):

| Design | 33 examples: right / wrong / held with the right pick | Dev (81): right / wrong |
|---|---|---|
| single agent, search alone (simple reflex) | 1 / 0 / 20 | 2 / 0 |
| single agent, tree walk alone (goal-based) | 0 / 0 / 22 | 2 / 0 |
| **multi-agent panel** (three agents, utility coordinator) | **16 / 0 / 6** | **33 / 0** |

- **For multi-agent:** each agent alone often picks the right code but its own confidence cannot tell a right pick
  from a wrong one, so alone it must hold. Agreement between agents that read the evidence differently (the full text,
  the index entries, the tree) is a far better confidence signal: the panel codes 16 where the best single agent
  codes 1, with no wrong code. Each agent also keeps its own measure, so a failure can be traced to the agent that
  caused it, and the page can show each agent's proposal.
- **Against it (honestly):** the agents read the same words, so their errors are correlated (all three named Rooming
  Houses for "install hvac for residential houses"); the theme check exists because a unanimous vote can still be
  wrong. Decorrelating them by giving each a different view was measured and made things worse.
- **The single-agent alternative worth testing:** one **utility-based agent with a learned candidate ranker**. It is
  one agent with many sensors: for every candidate in the closed list (search's 10, the tree's industry) it computes
  the same evidence the three agents use (search score and rank, index coverage, the tree's path probability to that
  candidate, theme and full coverage, the exclusion score), a logistic regression turns that into P(right) per
  candidate, and it acts on the best candidate when EU(act) > EU(hold). It can choose a candidate no agent named,
  and it does not need agents to agree; it gives up the per-agent explanation. This is the comparison phase 2 runs.

The design is chosen by the harness, not by this argument: both approaches, and the single-agent baselines, run on the
same splits, and the one that codes the most on validation with no wrong dev code wins; the losers stay in the code,
off, as measured negatives (as the decorrelated views and the head-noun check do today).

## 7. The algorithms, and why each one

| Component | Algorithm | Why this one | Alternatives considered | Evidence |
|---|---|---|---|---|
| Candidate list (search agent's sensor) | inverted-index full-text retrieval, IDF-weighted ranking (Postgres) | builds the closed list fast and exactly over 1,012 industries; the same list Jev reads | in-memory TF-IDF cosine over all industries | search's top 10 holds the gold code on most dev cases; top pick right 21 of 32 examples |
| Reading abbreviations | binary search over the sorted vocabulary (prefix), Lesk word-sense disambiguation | an abbreviation is a prefix; the sense is the one its context supports (AIMA-era NLP) | a hand-written abbreviation list | "vet" read right; tune noise 283 to 44 with the guards |
| Reading misspellings | Levenshtein edit distance (dynamic programming), a dictionary (web2), compound segmentation | the noisy-channel corrector needs a dictionary of real words (NLP M3) | correcting against Census words only | "vetrinary" corrected; "since", "three", "espresso" left alone |
| Index agent | coverage of Census index entries by IDF mass (a model of how people code) | the Census index is the human coding method; the model is its state | none for this agent | 35 of 61 dev gold right alone (no bar) |
| Tree-walk agent | **uniform-cost search** (best-first on path cost), AIMA chapter 3; edges are a softmax over TF-IDF cosine similarity (vector-space semantics, NLP M4) | optimal for non-negative costs; the goal test on expansion makes the first industry reached the most probable one; cheap enough to search exactly | greedy best-first (not optimal), beam search (what Jev's tree walk uses; not needed when steps cost nothing), A* with h = 0 (identical; no admissible h better than 0 found yet) | exact against all 1,012 paths; 5 of 2,126 nodes expanded for "vet services for small animals" |
| Panel: combining proposals | Go-with-Majority (algorithms M12), a learned check | agreement of different evidence is the confidence the single agents lack | weighted majority as the decider (search's weight dominates: it reduces to search alone) | 16 right vs 1 for the best single agent on the examples |
| Panel: P(right) | logistic regression, L2 shrinkage, 5-fold cross-validation, gold rows weighted (ML notes) | a calibrated probability from code-computed features; reproducible; small data | hand-set thresholds; tree models (too little gold data) | sealed matches 139 to 178 with no new wrong gold code |
| Panel: act or hold | maximum expected utility (AIMA chapter 16) | says what the bar means: acting at P >= 0.60 is U(right) = 1, U(hold) = 0, U(wrong) = -1.5 | a bare threshold (the same decision, unexplained) | |
| Fit checks | a semantic-role pattern (the theme) and the Census exclusion veto | a unanimous vote can be wrong together; these check the answer against what the business does | the head-noun check (measured negative) | dev wrong codes 1 to 0 |
| Ordering a pick-list | Go-with-Weighted-Majority (halving), algorithms M12 | the experts' track record orders the options | equal weights | |
| Learning agent | critic = the regression harness (tune / validation / sealed, bootstrap intervals); learning element = the fits; problem generator = the held cases nearest the bar (active learning) | AIMA's learning-agent parts; the critic stays deterministic (concept 06) | none | |

## 8. Development in phases

Each phase is one PR: tests first, the regression harness passing, every measured number recorded in CALIBRATION.md
with what chose it.

| Phase | Goal | Steps | Done when |
|---|---|---|---|
| **0. Spike** (done) | prove the goal-based formulation is exact | AIMA `Problem` + UCS against today's tree expert | 381 of 381 identical (section 9) |
| **1. Structure** | today's behaviour as PEAS agents, unchanged | search framework with tests; agent core; PEAS configs and loader; the reader as a sensor; the search, index, and tree-walk agents; the panel with its utilities; the assist agent | dev, tune, validation, the gold sets, and the assist dev lock all identical |
| **2. Compare designs** | choose the architecture by measurement | build **approach B**, the single utility agent with a learned candidate ranker, behind a switch; run it, approach A (the multi-agent panel), and the single-agent baselines (search, index, tree walk alone, each with its measured bar) on dev, tune, and validation | the winner chosen on validation with no wrong dev code; the sealed set run once; section 6's table filled with the measured numbers and the justification |
| **3. More agents** | the remaining agents | the index agent alone (`classical_index`, bar measured); the learning agent (critic, learning element, problem generator) | the index bar measured; the generator lists the cases to label next |
| **4. Page and docs** | show the agents | each response names its agent and architecture; the Jev-off runs listed as agents; PEAS.md, DESIGN.md, the navigation guide | live check; docs tests |

**Phase 1 result (2026-12-15).** `jev_naics/agents/`: `search.py` (AIMA problem, UCS, A*; tested on AIMA's
Romania example), `base.py` (percept, proposal, act, hold), `peas.py` (the classical config loader), `naics.py` (the
search, index, tree-walk, panel, and assist agents); six configs in `backend/agents/classical/`. `classify_classical`
now senses, lets the panel consult its agents, and hands the percept to the agent the mode names; `tree_vote` is the
tree-walk agent's uniform-cost search over `NaicsTreeProblem`. Every output of every Jev-off mode on dev, tune, and
validation (24,324 outputs, 8,108 descriptions) was compared with a snapshot taken before: **every decision is
identical** (gate, code, votes, the learned decision, reasons). Two descriptions show one more node expanded in the
tree-search view (51 to 52, 47 to 48): two frontier paths had exactly equal cost, and the generic search breaks ties
by insertion order where the old code broke them by node name; both reach the same industry. The API's schema is
unchanged; the regression harness passes. The response's `classical` block adds the deciding agent's name and
architecture, and the panel's decision adds its expected utilities.

**Phase 4 plan (2026-12-15), done before phases 2 and 3 because it does not depend on the design choice.** Spike:
the API image copies only `backend/src`, `evals`, and `transcripts`, so the PEAS configs were not in it, and two
configs name `experiments/classical/regress.py` (never shipped) as their eval. Steps: the loader checks eval paths in
tests and source checkouts only, and lists every agent; the image copies `backend/agents/`; the API adds
`classical.agent`, the decision's `expected_utility`, and `GET /v1/agents` (each agent's PEAS spec); the page labels
the Jev-off runs as agents with their architecture, names the deciding agent and its expected utilities in the
strip, and shows a "The classical agents" panel built from `/v1/agents`.

**Phase 4 result (2026-12-15).** `GET /v1/agents` serves the six specs (coordinator first); each Jev-off response
carries `classical.agent` and the panel's `expected_utility`; the API image copies `backend/agents/`. The page labels
the runs as agents with their architecture, names the deciding agent and EU(act) against EU(hold) in the strip, and
shows a "The classical agents (PEAS)" panel under Jev off. No decision changed.

**Sealed data, honestly:** every ExioNAICS split has been read at least once in aggregate. Phase 2 will split the
validation rows (never read row by row) into a choosing half and a held-back half, and say so; the gold-labelled refine
sets are reported, not tuned on, as before.

## 9. Spike already done

A generic AIMA problem (`agents/search.py`: `Problem`, `Node`, best-first search, UCS, A*) and a `NaicsTreeProblem`
written outside the package reproduce today's tree expert exactly (same industry, path probability, nodes expanded)
on 381 of 381 descriptions (the three dev sets and 300 tune rows). It is not wired in; phase 1 adds its tests.

## 10. Open questions for review

1. The reader: a shared sensor (as above) or its own agent? Recommended: a sensor, since it never acts.
2. The assist agent: specify it now with the others, or after? Recommended: now, since its environment is the only
   sequential one, and that is the point of a separate architecture.
3. The utilities: show them as written above (derived from the measured bar), or keep only the bar? Recommended:
   show both; the utility form says what the bar means (a wrong code costs 1.5 times a right code's gain).
4. Phase 2's approaches: the multi-agent panel (A) against a single utility agent with a learned candidate ranker
   (B), plus the single-agent baselines. Any other design to put in the comparison?
