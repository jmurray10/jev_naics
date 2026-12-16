# Classical agents for NAICS, specified first (PEAS, then architecture)

**Status: revision 2, approved 2026-12-15 with the section 10 recommendations; phases 1 (retrieval) and 2
(ranking) built and measured in shadow; phase 3 built the flow as a comparison run (`classical_flow`), with the panel
still deciding, because the coder codes 2 of dev's must-hold cases (section 8, "Phase 3"); phase 4 put the flow on
the page; the labelling loop is the next step (section 8, "The labelling loop"); and the design amended by them (section 8, "Phase 1 result", "Phase 2
result"): the flat vector retriever replaces the tree's beam, the classifier moves from retrieval to the ranker, and
two ranker features (coverage, activity fit) were measured and dropped.** Revision 1 (the three experts and a voting
panel) is built, measured, and still what `mode="classical"` runs; the flow gained a fourth, dense retriever after a
spike ("Spike: local dense vectors"); section 2 shows, stage by stage on every labelled case, why it falls short of the
goal, and the rest of this document redesigns the agents around that evidence. Revision 1's spec, its phase 1 and
phase 4 results, stay at the end (section 11) as history.

The method is the one in the AI agents notes and *Artificial Intelligence: A Modern Approach* (Russell and Norvig, the
pre-LLM source those notes build on): write the PEAS spec; classify the environment; make something an agent only if
it has its own performance measure (concept 07); pick the simplest architecture that works (concept 02); keep every
component deterministic and every number measured; put each agent's spec in an `agent.yaml` that references, never
contains (concept 09). Nothing here has to be a tree walk: an agent or a component is in the design only because it
removes a loss that section 2 measures.

Jev on is unchanged: Jev fills the action-selection slot of the existing agent (`backend/agents/naics/agent.yaml`).
This document is the Jev-off side: the same task, with classical agents only.

## 1. The goal, as a PEAS spec

**Goal: the correct NAICS 2022 code for the business, from its description of operations.**

| | |
|---|---|
| **Performance** | (1) **pick accuracy**: the agent's best code is the correct one, on every case (its competence, measured at full coverage); (2) **right codes acted on**, with wrong codes acted on kept at the bar the utilities set (a wrong code misprices risk silently; a hold costs a person a minute); (3) correct holds when the description cannot support a code; (4) no model call, well under a second |
| **Environment** | a business's description of operations (typed by a broker, or a company profile); the NAICS 2022 classification and the Census text around it; a person who reviews holds and answers pick-list questions |
| **Actuators** | `emit_naics_code` (one of the 1,012 industries, from a closed list built in code); `hold` (code-owned, with the agent's pick and the closest alternatives for the person); on Live assist also `show_tip`, `ask_picklist`, `place_partial` |
| **Sensors** | the description; the Census knowledge (section 3); on Live assist, the text as it changes and the broker's answer |

Pick accuracy is the new primary measure. Revision 1 measured only acted-on codes, so an agent that held almost
everything looked safe while rarely reaching the goal. Separating the two says what to fix: competence (is the pick
right?) is the agents' job; whether to stand behind the pick is the decision's job.

**Environment classification** (concept 01): partially observable (a description never states the industry);
stochastic from the agent's view (the same words fit several industries); episodic on Classify, sequential and dynamic
on Live assist; static per request; discrete (1,012 industries in a five-level tree); single agent on Classify,
cooperative with the broker on Live assist. Partial observability and uncertainty call for a utility-based decision
over a probability; the discrete, closed answer set calls for generating and ranking candidates, the classic
retrieve-then-rank design of information retrieval.

## 2. The evidence: where revision 1 loses the correct code

`experiments/classical/funnel.py` follows every labelled case through the stages: is the correct code among the
candidates (sensors)? does any agent pick it (agents)? does the panel choose it, and act (decision)? Dev = the gold
sets with a code (full NAICS and messy, 50 cases); ExioNAICS tune = 1,000 company descriptions (labels noisy: about 30%
wrong per JEV-57, so these are lower bounds; a code matching any of a row's labels counts).

| Where the correct code is lost | Dev (50) | ExioNAICS tune (1,000) |
|---|---|---|
| not among search's 10 candidates (**sensing / retrieval**) | 0 | **465** |
| among the candidates, but no agent picked it (**ranking**) | 8 | **252** |
| an agent picked it, the panel chose another (**ranking / combining**) | 7 | 90 |
| the panel's pick was right, but it held (**decision**) | 11 | 162 |
| coded right | 24 | 31 |

Other measured facts:

- **Pick accuracy** (the panel's best code, right or not, acted or not): dev 35 of 50; tune 193 of 1,000. The best
  single signal is search's top result: dev 33, tune 195. The three agents together reach 42 (dev) and 283 (tune) only
  if one could always tell which of them is right.
- **Retrieval recall:** the correct code is in search's top 10 on all 50 dev cases, but on only 535 of 1,000 tune
  cases (rank 1: 195; ranks 2 to 10: 340). Real company text, with its boilerplate and its products-not-activities
  wording, is where retrieval breaks.
- **What wrong picks look like** (when the correct code was among the candidates): dev 9 in another sector, 2 in the
  same subsector, 4 in the same industry group; tune 221 another sector, 37 same sector, 41 same subsector, 43 same
  group. Two kinds of error, two different remedies:
  - **sibling confusions**: long-distance truckload trucking picked as local trucking (484121 vs 484110), auditors as
    tax preparers (541211 vs 541213), physicians as mental-health physicians (621111 vs 621112). The words that
    separate siblings are few, and a score over all of an industry's text drowns them.
  - **wrong kind of activity**: an electrical contractor coded as a lighting manufacturer (238210 vs 335132), a
    mobile dog groomer as a pet store (812910 vs 459930), a SaaS company as a consultant (513210 vs 541614). The
    business's activity (installs, makes, sells, provides) points at one sector; the product words point at another.
- **Acted precision on real text:** the panel acted on 81 tune rows, 31 matching a label (38%; the labels' noise
  explains part, not all).

What this says about revision 1's design: three agents that each commit to one code, then a vote, throw information
away. A vote over three top-1 picks cannot choose a candidate none of them named (252 + 8), and agreement is a weak
confidence when all three read the same words. The largest loss on real text is upstream of every agent: the correct
code never enters the closed list (465).

## 3. Data sources and intakes

| Source | What it is | Used by | Intake |
|---|---|---|---|
| Census NAICS 2022 tree | 20 sectors to 1,012 industries, titles, descriptions | vector retriever (each industry's TF-IDF vector); ranker's group features; sibling contrast | build time (`build_tree.py`) |
| Census index entries | about 20,000 phrases people code by ("Animal hospitals" -> 541940): **labelled examples, public** | index retriever; the classifier's training data | build time (`build_search.py`) |
| Census cross-references | what each industry is **not**, and where that goes | ranker's exclusion feature | build time |
| Postgres full-text index | every industry's text, IDF-weighted, with spelling and modern terms | search retriever | `db_cli`; per request |
| Webster's Second (web2), modern-terms list | real words; "SaaS" to Census wording | the reader | packaged |
| Eval sets (gold) | the dev sets, assist dev, refine sets | the critic | offline only |
| ExioNAICS (third-party, labels noisy, local only) | 13,669 company descriptions with codes | the critic; the ranker's training rows (tune split only) | `.scratch/`, never shipped; only fitted weights and aggregates are committed |
| **Per request** | the description, or the text so far and a pick-list answer | all | the API |

## 4. The agents (revision 2)

A **cooperative pipeline** (concept 07: orchestrated, retrieve then rank then decide) inside one utility-based coding
agent. Each stage is an agent because it has its own performance measure, and section 2 shows the losses separate by
stage, so each can be improved and measured on its own:

| Agent | Goal | Own measure | Architecture | Algorithm |
|---|---|---|---|---|
| **Reader** (a sensor, not an agent) | interpret the text: readings, the theme (the activity and its object), the specific words, boilerplate skipped | readings right on tune | component | as built: prefix search + Lesk, Levenshtein + web2, the semantic-role pattern |
| **Search retriever** | put the correct industry in the candidates via its official text | recall@K | simple reflex | full-text retrieval, IDF ranking (Postgres), as built |
| **Index retriever** | ... via the Census index entries the description states | recall@K | model-based reflex | index-entry coverage by IDF mass, as built, now returning a ranked list, not one pick |
| **Vector retriever** (new; replaces the hierarchy retriever after phase 1) | ... by scoring every industry's Census text at once | recall@K | model-based reflex (its model: a TF-IDF vector per industry) | **Rocchio / vector-space retrieval**: cosine between the description and each of the 1,012 industries' TF-IDF vectors (the tree walk's own leaf vectors), exhaustive, no tree to descend |
| Classifier (built in phase 1; a **ranker feature**, not fused) | a probability over every industry, trained on the Census's own labelled text | its own top-1 and MRR | model-based (a learned model) | multinomial Naive Bayes, Laplace smoothing, uniform prior, trained on each industry's title, description, examples, and index entries (NLP M1); fused, it added about a point of recall (within noise), so it feeds the ranker instead |
| Hierarchy retriever (built and **rejected** in phase 1) | ... by descending the tree, keeping several branches | recall@K | goal-based | local beam search (AIMA 4.1.3) over the NAICS tree; recall@50 0.49 on tune against the vector retriever's 0.75, and fused it lowered recall: one wrong step near the root still loses the answer. Kept for comparison runs |
| **Fusion** (a component) | one closed candidate list | recall@K at the chosen K | component | **reciprocal rank fusion** of search, index, and vector (a standard, parameter-light IR method); c = 10 and K = 50, measured |
| **Ranker** (new) | order the candidates so the correct one is first | **pick accuracy** given the candidates; mean reciprocal rank | utility-based scorer (learned) | **learning to rank**, pointwise logistic regression over per-candidate features (below), L2, cross-validated; its output is P(right) per candidate, calibrated |
| **Coder** (the coordinator) | act on the best candidate when that is worth more than holding | right codes acted on, wrong at the bar, correct holds | **utility-based** | maximum expected utility (AIMA 16) on the ranker's calibrated P(right); otherwise hold with the pick and its closest siblings (the person's shortlist) |
| **Assist agent** | help the broker reach a codable description, then a code | as now | model-based reflex | as built, reading the ranker's list (its pick-list is the ranker's top siblings) |
| **Learning agent** (offline) | improve the pipeline release over release | the critic's measures, no regression | learning | critic = the funnel plus the regression harness; learning element = fitting the classifier and the ranker; problem generator = the cases nearest the bar, for a person to label |

**The ranker's features** (each computed in code from the Census data, none a hand list; each answers a measured loss):

| Feature | Answers |
|---|---|
| each retriever's rank and score for the candidate, and how many retrievers proposed it | combining (the 90) without a vote: agreement is one feature among many |
| the classifier's probability | ranking (the 252): a trained signal over every industry |
| **sibling contrast**: the IDF mass of the description's words found in this candidate's Census text and in none of its siblings' (same parent) | sibling confusions (long-distance vs local, audit vs tax) |
| **group mass**: the sum of the candidates' scores under the same industry group, subsector, sector | evidence spread over siblings still says where the answer is |
| ~~activity fit~~: P(the candidate's sector given the theme), Naive Bayes at the sector level on the Census text; **measured and dropped in phase 2** (weight -0.0003; a version trained on company text added 0.6 points, not adopted) | wrong kind of activity (contractor vs manufacturer, groomer vs store): still open |
| index-entry coverage; the theme's and full-text coverage; the Census exclusion hit | as in revision 1 (they become features, not vetoes) |

**Why multi-agent (the justification asked for).** Not for cost (every stage is milliseconds, no tokens) but for
separate, measurable responsibilities: retrieval recall, ranking accuracy, and the act/hold policy fail for different
reasons (section 2) and need different algorithms; a pipeline lets each be measured, improved, and blamed alone. The
retrievers are separate agents because they are decorrelated by construction (official text, the index's phrases, a
model trained on labelled phrases, the tree's structure), which is exactly what revision 1's three experts were not.
Phase 1 measured that claim: the fused list of three holds the gold code on 76% of tune and validation rows, against
search's 53.5% and 55.3%, and no retriever alone reaches it.

**The single-agent alternative tested against it:** the classifier alone, a **flat classifier** over all 1,012
industries (one model-based agent, no retrieval, no ranker), acting on its own calibrated top probability. Simpler,
and if it matches the pipeline on validation, it wins (concept 02: the simplest architecture that works). Revision 1's
panel stays as a third run for comparison.

## 5. How they work together

![The flow as built: the reader, four retrievers in parallel (the fourth dense, added after the vectors spike), fusion, the ranker, the coder, and the offline learning agent](diagrams/10-jev-off-flow.png)

The design as first written (three lexical retrievers and the classifier; the build changed it, section 8):

```
description -> reader (sensor: readings, theme, specific words, boilerplate dropped)
                 |
                 +-> search retriever     -+
                 +-> index retriever      -+  (parallel; each returns a ranked list)
                 +-> vector retriever     -+
                 (the classifier scores every industry too; its probability goes to the ranker)
                                           v
                     fusion: one closed candidate list of K industries (code-built)
                                           v
                     ranker: features per candidate -> calibrated P(right) per candidate
                                           v
                     coder (utility): EU(act on the top) vs EU(hold)
                                           v
                     emit_naics_code   or   hold (code-owned; with the pick and its siblings)
```

Hard requirements kept: the candidate list is closed and built in code; hold is the coder's, never a candidate; every
probability is computed by code that ran; every threshold (K, beam width, the act bar) is measured and lives in
`questions.py` with its calibration note.

## 6. The algorithms, and why each one

| Stage | Algorithm | Why | Alternatives (to measure, not assume) |
|---|---|---|---|
| Classifier | multinomial Naive Bayes, Laplace smoothing; logistic regression | strong, fast text classifiers with ~20,000 labelled Census phrases and no model; NB is robust with short training texts | TF-IDF nearest centroid (Rocchio); LR with word pairs |
| Vector retrieval | TF-IDF cosine against every industry (Rocchio) | exhaustive, so no early step can lose the answer; the best single retriever measured (recall@30 0.69 on tune) | local beam search down the tree (measured, rejected: recall@30 0.43); UCS (revision 1: one leaf) |
| Fusion | reciprocal rank fusion | combines rankings on different scales with one constant; robust (recall flat for c from 5 to 60) | CombSUM over normalized scores; the union, unranked |
| Ranker | pointwise logistic regression (learning to rank) | calibrated probabilities, few parameters, explainable weights; the data is small | pairwise ranking (RankNet-style, linear); gradient-boosted trees (too little gold) |
| Decision | maximum expected utility | states what the bar means (a wrong code's cost against a hold's) | a bare threshold (same decision, unexplained) |
| Calibration | reliability check (binned predicted vs observed) on validation; Platt scaling if needed | the coder's decision is only as good as P(right) | isotonic regression (needs more data) |

## 7. Measures and data discipline

- **Every stage reports on every case**, not only the 33 page examples: dev (gold), assist dev, the refine sets
  (reported, not tuned on), ExioNAICS tune (to build and choose features), validation (to choose between designs),
  sealed (once, at the end). The funnel table of section 2 is the scoreboard: each phase must move its row.
- **Stage measures:** recall@K of the fused list; pick accuracy and MRR of the ranker; for the coder, right, wrong,
  and held (and held with the right pick) at the chosen bar, with bootstrap intervals.
- **Training data:** the classifier trains on Census text only (public, shipped as fitted counts). The ranker trains
  on the tune split and the dev gold, with cross-validation; only its weights are committed, as revision 1's learned
  check already is. Dev gold keeps its zero-wrong rule.

## 8. Phases (each a PR: tests first, the harness passing, numbers in CALIBRATION.md)

| Phase | Goal | Done when |
|---|---|---|
| **0. Spike** (done) | find where the goal is lost | section 2, `experiments/classical/funnel.py` |
| **1. Retrieval** (done) | the correct code in the closed list | classifier, index, and hierarchy retrievers return ranked lists; fusion; K and beam width chosen on tune; recall@K reported on dev, tune, validation; **no decision changes yet** (shadow) |
| **2. Ranking** (done) | the correct code first | ranker features and fit; pick accuracy and MRR against revision 1's panel and the flat classifier, on dev, tune (CV), validation |
| **3. Deciding** | act when it is worth it | calibration check; the bar from the utilities and the measured curve; the coder replaces the panel behind `mode="classical"`; revision 1 kept as a comparison run; sealed run once |
| **4. Assist, page, docs** | show and use it | the assist agent on the ranker; the page's runs and agents panel follow the new agents; docs updated |

### Phase 1 result (2026-12-15)

Built: `jev_naics/agents/retrieval.py` (five retrievers, reciprocal rank fusion, `retrieve()`), its tests
(`backend/tests/test_retrieval.py`), and `experiments/classical/retrieval.py` (the sweeps and the report). Not wired
into any decision; `mode="classical"` still runs revision 1. Full numbers and the chosen constants:
CALIBRATION.md, "Revision 2, phase 1".

| Recall of the gold code | Dev (50) | Tune (1,000) | Validation (5,000, read once) |
|---|---|---|---|
| search's own 10 (revision 1's closed list) | 1.000 | 0.535 | 0.553 |
| the fused list, search + index + vector, top 10 | 1.000 | 0.554 | 0.578 |
| the fused list, top 50 (K) | 1.000 | **0.763** | **0.756** |
| gold at rank 1 of the fused list | 0.680 | 0.219 | 0.240 |

The funnel's first row (gold not among the candidates) falls from 465 to 237 on tune. Two design changes came out of
the measurement and were agreed in review: the vector retriever replaces the beam (section 4), and the classifier is
a ranker feature, not a retriever. The agents' `agent.yaml` configs are written in phase 3, when the new agents
first decide anything (the page's agents panel lists only agents that run).

Phase 2 now has a harder and more useful job: the gold code is in the list three times out of four, but first only
about one time in five.

### Phase 2 result (2026-12-15)

Built: `jev_naics/agents/ranker.py` (16 features, a logistic regression, `rank()` and `explain()`), its tests
(`backend/tests/test_ranker.py`), `experiments/classical/ranker.py` (collect, cross-validate, fit, report) and
`experiments/classical/domain.py` (the company-text sector signal). Still shadow: `mode="classical"` runs revision 1.
Numbers: CALIBRATION.md, "Revision 2, phase 2".

| Pick accuracy | Dev (50) | Tune (CV) | Validation (5,000) |
|---|---|---|---|
| revision 1's panel | 0.700 | 0.193 | 0.220 |
| the flat classifier (single-agent alternative) | 0.660 | 0.182 | 0.194 |
| the fused order (phase 1) | 0.680 | 0.219 | 0.240 |
| **the ranker** | **0.740** | **0.229** | **0.253** |

What it says about the design. The pipeline beats both the panel (+3.4 points on validation) and the single-agent
alternative (+5.9), both significant, so the multi-agent design stands. But the ranker's own features add only about
a point over the fused order: the sibling-contrast and group features help a little, and the activity-fit feature
(the remedy for the wrong-sector errors) did nothing. On real company text the remaining loss is mostly the wrong
sector (303 of 531 tune misses with the gold in the list), and Census-derived word evidence does not separate it; a
sector model trained on company text names the right sector far more often (55% against 37%) but moves the pick by
only 0.6 points. The ranker's real contribution to the next phase is a P(right) far better than the order alone
(log-loss 0.0742 against 0.0801), which is what the coder decides on.

### Phase 3, first result (2026-12-15): the coder alone does not keep the must-hold cases held

Built: the orchestrator (`jev_naics/agents/pipeline.py`, run from `backend/agents/classical/pipeline.yaml`: reader,
the three retrievers in parallel, fusion, the ranker, the coder, each checked before the next node takes its
output), the coder (`jev_naics/agents/coder.py`), and an agent config per node. Measured (CALIBRATION.md, "Revision
2, phase 3"):

- The ranker's P is well calibrated on validation (expected calibration error 0.0125) but to *matching a noisy
  label on a company profile*: it never passes about 0.65, and on the clean dev text it under-states (P 0.3 to 0.4 is
  right 78% of the time). A utility bar needs P(correct), which no large labelled set provides.
- So the coder has its own confidence model (a reject option): a logistic regression over the top pick's evidence,
  how specific the text is, and how ambiguous the list is, trained on tune and the dev sets (gold weighted up).
- At bar 0.5 it beats the panel on real text (validation: 566 coded, 311 label matches, 55%, against the panel's 438
  and 212, 48%) and on dev's codes (36 right, 0 wrong, against 33 and 0), **but codes 2 of dev's 20 must-hold cases**
  ("We help businesses. Call us for more information." as temporary help; a confusable marketing pair). The bar that
  holds them (0.775) leaves 14 right on dev. Two deciders as nodes (panel or coder, hold on conflict) reproduce the
  panel.

Decision (review, 2026-12-15): the panel stays Jev off's decider; the flow ships as a comparison run
(`classical_flow`); and a codability agent is added to the flow (below). The coder replaces the panel only when the
flow keeps every dev case right or held, and beats the panel on validation and on a blind set.

### The codability agent (phase 3b, designed 2026-12-15)

| | |
|---|---|
| **Goal** | decide whether the description can support a code at all: it states an activity specific enough, one activity, not a pair the text cannot separate |
| **Performance** | correct holds (must-hold cases held) without holding codable ones; measured on the dev sets and refine_shortmodern (trained on, cross-fitted) and refine_v2 (blind for revision 2, run once) |
| **Environment** | the description, the reader's output, and the ranker's list (same classification as the flow) |
| **Actuators** | pass to the coder, or hold (code-owned, reason `too_vague` with what was missing) |
| **Sensors** | specificity (specific words, rarest IDF, IDF mass, the share of words the Census text lacks, the share of tokens that are numbers or money); whether a theme was found and its size; dispersion (entropy of the ranker's P, sectors among its five best); confusability (the top two in one industry group, and their P ratio) |
| **Architecture** | model-based reflex, its model learned: a logistic regression for P(codable) |

Why a separate agent (concept 07): it has its own performance measure (correct holds), different from the coder's
(right codes at the bar) and the ranker's (pick accuracy); "can this text be coded" is a property of the text, not of
any one candidate. Data: must-hold cases are few (dev 20, refine_shortmodern 12), so the model is small (about ten
features, L2) and its bar is chosen on cross-fitted predictions, then checked once on refine_v2 (15 must-hold of 119),
which neither the coder nor the codability agent has seen. Flow: reader, retrieve, fusion, ranker, **codability**,
coder.

**Result (2026-12-15): not adopted.** Only 11 must-hold cases reach it (the vagueness gate stops the rest, all 12 of
refine_shortmodern's included); no bar kept the gold sets clean, and it held 9 of 4,998 validation rows. It is not in
the flow; refine_v2 stays unread. The classical remedy for too few examples is the learning agent's problem generator:
the held descriptions nearest the coder's bar, labelled by a person (codable, and which code, or not), then refit. The
coder replaces the panel when the flow keeps every dev case right or held and beats the panel on validation and a
blind set. Numbers: CALIBRATION.md, "Revision 2, phase 3".

### Phase 4 result (2026-12-15): the page

The flow is a run on the page, **Flow · retrieve, rank, code** (`mode: "classical_flow"`), in Run all with Jev off
and Jev on. Its strip fills the Decide slot with the ranker's top three and the coder's P(right) and expected
utilities, and its gates are the flow's (search ran, industries matched, specific words, the coder's bar); a second
view, "How the flow ranked the candidates", lists each node as it ran and the ranked candidates with the features
that moved each. A hold names the coder's candidate (`heldPick`). `GET /v1/agents` gives each agent a `group`
(`panel` or `flow`, from `pipeline.yaml`), and the agents panel shows the two groups. On the 33 examples: the flow 20
right, 1 wrong (the must-hold case), 6 held with the right pick, 6 held with a wrong one; the panel 16, 0, 6, 10.
Live assist stays on the panel (section 10's question 4 assumed the coder would decide; it does not yet).

### The labelling loop (2026-12-15)

The measured gap is labelled data: the coder needs more examples of text that cannot be coded, and of hard sibling
choices, than 11 must-hold cases. The classical answer is the learning agent's problem generator (AIMA 2.4.6):

1. `experiments/classical/label_batch.py make 50` runs the flow on ExioNAICS tune (the training split, so no test set
   is spent) and picks, with `jev_naics.agents.learning.cases_to_label`, the descriptions whose coder P(right) is
   nearest the bar (uncertainty sampling), spread over the pick's sector. It writes a CSV with the description, the
   coder's pick and P, the ranker's shortlist, and the dataset's labels, to `.scratch/exionaics/labels/` (local: the
   text is third-party).
2. A person fills `decision` (CODE with a code, or CANNOT_CODE) for each row they can judge.
3. `label_batch.py apply <csv>` checks every code is a NAICS 2022 industry and merges the labels.
4. `coder.py collect tune` then `coder.py fit` read them as gold: a labelled code replaces the dataset's, CANNOT_CODE
   makes the row a must-hold case, both weighted as gold and counted in the bar's zero-wrong check.
5. The critic decides: the regression harness, then the flow against the panel on dev, validation, and (once, at the
   end) refine_v2.

Batch 1 (2026-12-15): 50 descriptions from 21 sectors, coder P 0.38 to 0.57, 48 within 0.1 of the bar.

### Spike: local dense vectors (2026-12-15, not built)

The remaining loss is vocabulary: company wording is not Census wording, and every retriever and ranker feature was
lexical. `experiments/classical/vectors.py` measured three local static-embedding embedders (lookup tables plus
averaging: deterministic, CPU-only, no model call) as a dense retriever, alone and fused, and as two ranker features
(relative cosine, reciprocal rank) over the current closed list. Tune to choose; validation read once; dev reported.

| | potion-base-8M (Model2Vec, MIT, 30 MB) | potion-retrieval-32M (Model2Vec, MIT, 129 MB) | fastText wiki-news subword (CC-BY-SA, mean of word vectors) |
|---|---|---|---|
| dense alone, recall@50 (validation) | 0.778 | **0.806** | 0.567 |
| fused with the three, recall@50 (validation; now 0.756) | 0.802 | **0.807** | 0.767 |
| ranker pick accuracy, CV on tune (now 0.229) | 0.260 | 0.259 | 0.227 |
| ranker pick accuracy, validation (now 0.253) | 0.274 (+0.013 to +0.029) | **0.283 (+0.021 to +0.039)** | 0.252 (no change) |
| ranker pick accuracy, dev (now 0.74) | 0.84 | **0.88** | 0.76 |
| wrong-sector picks with the gold in the list, validation (now 1,349) | 1,258 | **1,190** | 1,373 |

The retrieval-tuned Model2Vec model is the largest single gain on the classical side so far: alone it retrieves
better than the three lexical retrievers fused, and as a ranker feature it lifts pick accuracy by 3 points on
validation and 14 on dev, removing 159 wrong-sector picks. fastText's unweighted average of word vectors is
dominated by common words and adds nothing; Model2Vec's learned per-token weights are the difference. NVIDIA's local
options on Hugging Face (Nemotron-3-Embed 1B and 8B, llama-nemotron-embed-1b-v2, NV-Embed-v2) are 1B+ parameter
transformer encoders built on LLMs: a neural model at inference, out of place in Jev off (it would blur the
comparison it exists for) and large for this image; NVIDIA's vector-search library itself (cuVS) is a GPU library, not
on the Hub.

**Built (2026-12-15, after review):** `dense_retriever` is the flow's fourth retriever (its PEAS config, a line in
`pipeline.yaml`, `jev_naics/vectors.py` for the pinned vectors, `model2vec` as a dependency, the vectors fetched into
the API image at build), with the two ranker features; the ranker and the coder were refitted. Results with every
stage re-measured: CALIBRATION.md, "Revision 2, the dense retriever". In short: recall@50 0.756 to 0.807, the ranker's
pick 0.253 to 0.284 on validation and 0.74 to 0.88 on dev, the flow 26 of the 33 examples right with none wrong; the
coder now codes 5 of dev's must-hold cases at its bar, so the panel still decides.

## 9. What changes for the user of the page

The Jev-off run becomes the coder (retrieve, rank, decide); its strip shows the stages (candidates from each
retriever, the ranker's top candidates with P(right), the coder's EU), and a hold always shows the pick and its
siblings. Revision 1's panel and the single-retriever runs stay available for comparison until the measurements
settle them.

## 10. Open questions for review (answered 2026-12-15: the recommendations, as written)

1. **The cost of a wrong code against a hold.** Revision 1's bar implies a wrong code costs 1.5 times a right code's
   gain. With pick accuracy now the primary measure, should the coder act more often (a lower cost), or keep that
   cost and gain coverage only through a better ranker? Recommended: keep the cost for now; report the full
   right-versus-wrong curve so the choice is visible.
2. **Training the ranker on ExioNAICS tune rows** (third-party, noisy, local): acceptable as revision 1's learned check
   was, with only weights committed? Recommended: yes, with dev gold weighted up and validation for choosing.
3. **The flat classifier as the single-agent alternative**, and revision 1's panel as the baseline: any other design to
   put in the comparison?
4. **Live assist**: move it to the ranker in phase 4 (recommended), or keep it on revision 1 until the coder is proven?

## 11. Revision 1 (history): the spec as built

Revision 1 is built (phases 1 and 4) and is what `mode="classical"` runs today. Its sections follow, unchanged, numbered 1 to 10 within this history.

### 1. The task, as one PEAS spec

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

### 2. Data sources and intakes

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

### 3. The agents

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

#### Per-agent PEAS

| Agent | Performance (its own measure) | Environment | Actuators | Sensors |
|---|---|---|---|---|
| Search | its pick is the gold code (alone: right codes with 0 wrong on dev) | the Postgres index over Census text | `propose(code, margin)`; alone also `emit` / `hold` | the read description |
| Index | its pick is the gold code | the Census index (about 20,000 entries) | `propose(code, index margin)`; alone also `emit` / `hold` | the read description |
| Tree walk | the goal it reaches is the gold industry; nodes expanded | the NAICS tree as a state space | `propose(code, path probability)`; alone also `emit` / `hold`; the path it took | the read description |
| Panel | right codes, **0 wrong**, correct holds (the regression harness: dev, validation, sealed) | the three agents' proposals; the Census exclusions | `emit_naics_code`, `hold` | proposals, the theme, the specific words |
| Assist | clear descriptions coded right, vague ones asked for more, never a wrong code; questions asked | the broker, typing | `show_tip`, `ask_picklist`, `place_partial`, `emit_naics_code` (on submit), `hold` | the text so far; the broker's answer |
| Learning | the panel's measure, release over release, with no regression | the eval sets and the harness | updated weights and bars (via measured commits); a list of cases to label | eval results |

#### How they work together (the flow)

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

### 4. Configuration (concept 09)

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

### 5. What changes and what does not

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

### 6. Why a multi-agent design, and the single-agent alternative to test against it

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

### 7. The algorithms, and why each one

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

### 8. Development in phases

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

### 9. Spike already done

A generic AIMA problem (`agents/search.py`: `Problem`, `Node`, best-first search, UCS, A*) and a `NaicsTreeProblem`
written outside the package reproduce today's tree expert exactly (same industry, path probability, nodes expanded)
on 381 of 381 descriptions (the three dev sets and 300 tune rows). It is not wired in; phase 1 adds its tests.

### 10. Open questions for review

1. The reader: a shared sensor (as above) or its own agent? Recommended: a sensor, since it never acts.
2. The assist agent: specify it now with the others, or after? Recommended: now, since its environment is the only
   sequential one, and that is the point of a separate architecture.
3. The utilities: show them as written above (derived from the measured bar), or keep only the bar? Recommended:
   show both; the utility form says what the bar means (a wrong code costs 1.5 times a right code's gain).
4. Phase 2's approaches: the multi-agent panel (A) against a single utility agent with a learned candidate ranker
   (B), plus the single-agent baselines. Any other design to put in the comparison?
