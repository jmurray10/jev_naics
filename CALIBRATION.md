# Calibration

Every numeric UPPERCASE constant in `backend/src/jev_naics/questions.py`, why it has that value, and
when it was measured. `backend/tests/test_docs.py` checks that every one of these names appears here.

**Model:** every measurement below is on the pinned Jev model, **jev-1.13.0**, the only version named
in `backend/src/jev_naics/_jev/providers.yaml`. **Date:** 2026-09-29, unless a line says otherwise.

## Full NAICS 2022 (JEV-48): the tree walk

| Constant | Value |
|---|---|
| `FULL_BEAM_WIDTH` | 3 |
| `PROB_FULL_PATH` | 0.7 |
| `NOUL_FULL_UNDERSPECIFIED` | 0.7 |
| `NOUL_FULL_FIT_HOLD` | 0.5 |

Justification, copied from the comment above these lines in `questions.py`:

> The path score is the geometric mean of the chosen edge probabilities along the path (the
> TypeSafe hierarchical-classification pattern); PROB_FULL_PATH gates the final pick among the
> finalists. Same lines as the closed agent's calibrated ones, checked 2026-09-29 on jev-1.13.0
> over evals/full_naics.json (33) and full_naics_heldout.json (6), final recorded run: 36 right,
> 1 correct hold, 2 held (vet, car wash), 0 wrong. Wrong final picks reached p 0.63-0.67, so the
> 0.70 bar alone would not always stop them; the fit Noul does the work (wrong-industry fits
> <= 0.16; the closest correct fit, tattoo, was 0.49-0.57 across three recordings, so it sits
> on the 0.50 bar). Not yet swept by tools/calibrate.py, which covers only the closed agent.

("The closed agent" is history: the 30-code `closed` mode, dropped before this repo existed — see
CHANGELOG.md.)

## Search, then Jev picks (JEV-50)

| Constant | Value |
|---|---|
| `SEARCH_K` | 10 |
| `PROB_SEARCH_PICK` | 0.7 (= `PROB_FULL_PATH`) |
| `NOUL_SEARCH_FIT_HOLD` | 0.5 (= `NOUL_FULL_FIT_HOLD`) |
| `NOUL_SEARCH_UNDERSPECIFIED` | 0.7 (= `NOUL_FULL_UNDERSPECIFIED`) |

Justification, copied from the comment above these lines in `questions.py`:

> Postgres full-text search (db.search, IDF-weighted) returns SEARCH_K candidates; Jev picks one
> of only those in one call, with a fit Noul per candidate.
> SEARCH_K: measured 2026-09-29 over the evals with a gold code, no model call: the right
> industry was in the top 10 for 31 of 32 dev and 6 of 6 held-out (top 5: 28 of 32; top 50: 32).
> The three gates are the tree walk's lines above (same questions: the pick's probability, the fit
> Noul, the vagueness Noul), re-checked 2026-09-29 on jev-1.13.0 over the search eval (33 dev + 6
> held-out, search_eval.py): every right pick had p >= 0.96 and fit 0.75-0.98 (lowest: moving
> company); the one miss (the right industry was not in the results) leaned at p 0.99 with fit
> 0.07, so the fit Noul, not the probability, held it. Vagueness: the vague case 0.92, the rest
> <= 0.35. That held-out set informed SEARCH_K and the ranking (gate audit), so a fresh one with
> close competitors (evals/search_heldout.json, committed before its run) was measured once: 7 of
> 8 right, 0 wrong; the retail bakery split with commercial bakeries at p 0.49 and this bar held
> it. Right picks there: p >= 0.97, fit >= 0.92. A lone search result always holds (unmeasured).
> Not yet swept by tools/calibrate.py.
> The hybrid (JEV-53, hybrid.py) adds no line of its own: its second pick, over search's results plus
> the tree walk's new finalists (up to SEARCH_K + FULL_BEAM_WIDTH), is search's pick with these gates.
> In the dev spike (all 51 dev cases run over the union of 10-12 candidates, 2026-09-29, jev-1.13.0)
> right picks had p 0.88-1.00 and fit 0.65-0.98, none wrong. In the recorded evals the fallback asked the
> union pick once (insurtech, 13 candidates: 524210 at p 1.00, fit 0.85); the retail bakery fell back but
> the walk added nothing. The fit Noul on tree-added candidates rests on that one answer, so the union
> pick is lightly measured. Only an industry the walk added can be acted on (hybrid.py).

## Spelling (JEV-52): code corrects typed words before search; no model call

| Constant | Value |
|---|---|
| `SPELL_MIN_SIMILARITY` | 0.4 |
| `SPELL_MAX_EDITS` | 2 |
| `SPELL_WEIGHT` | 0.5 |
| `TERM_WEIGHT` | 0.25 |
| `SPELL_MIN_WORD` | 4 |
| `SPELL_MAX_WORD` | 40 |
| `VOCAB_MIN_WORD` | 3 |

Justification, copied from the comment above these lines in `questions.py`:

> A word that is not in the Census text is corrected to the Census word with the fewest edits (at most
> SPELL_MAX_EDITS, Levenshtein), then the highest trigram similarity (at least SPELL_MIN_SIMILARITY).
> The corrected word counts at SPELL_WEIGHT of a typed word's weight, and the typed words stay in.
> Measured 2026-09-29 on the Census vocabulary (10,313 words) with the JEV-52 dev typos: real
> typos scored 0.44-0.75 at one edit ("clinc" -> clinic 0.44, "comercial" -> commercial 0.75);
> non-typos the Census lacks: "saas" 0.33, "doordash" -> door (4 edits), "kubernetes" 0.21. The
> known false friend, "meditation" -> mediation (1 edit, 0.62), is why a correction is down-weighted
> rather than trusted.
> Weights swept 2026-09-29 (gate audit) on dev only, by search recall of the gold (no model call):
> evals/full_naics.json + messy_dev.json, 50 cases with a gold code. Top 10 / mean reciprocal rank:
>   spell 0.25 / 0.5 / 1.0 at term 0.25:  50 / 0.760,  50 / 0.773,  50 / 0.793
>   term  0 / 0.25 / 0.5 / 1.0 at spell 0.5:  49 / 0.751,  50 / 0.773,  50 / 0.774,  50 / 0.743
> TERM_WEIGHT 1.0 pushed the incidental-term cases down (ranks 3, 3, 5: an app-booked plumber, a
> farm owner's podcast); 0.25 keeps all six at rank 1, and 0 loses the SaaS case. SPELL_WEIGHT 1.0
> scores a little higher on dev (MRR +0.02, same top 10), but its false friends ("seeing" -> seeding,
> "taco" -> tack) are rare in dev: 0.5 is kept as a margin against them, at that measured cost.
> Which words are spelling candidates: typed words of SPELL_MIN_WORD to SPELL_MAX_WORD letters (a
> 3-letter word has too few trigrams to correct safely; Postgres levenshtein refuses over 255, and no
> typo is 40 letters long); the Census vocabulary keeps words of VOCAB_MIN_WORD letters or more.

## Real-time assist (2026-10-05): completeness checks as a broker types

| Constant | Value |
|---|---|
| `NOUL_ASSIST_OPERATIONS` | 0.5 |
| `NOUL_ASSIST_ACTIVITY` | 0.5 |
| `NOUL_ASSIST_CUSTOMERS` | 0.5 (tooltip only, never a status) |
| `NOUL_ASSIST_SINGLE` | 0.5 |

Justification, copied from the comment above these lines in `questions.py`:

> Measured 2026-10-05 on jev-1.13.0 over evals/assist_dev.json (30 synthetic cases, recorded in
> transcripts/naics-assist.json): operations text, revenue/fee/funding-only cases 0.04-0.22 vs every other
> case 0.74-0.99; specific activity, generic one-word cases 0.03-0.17 vs clear cases 0.72-0.98 (mixed
> 0.64-0.79); one main activity, mixed cases 0.07-0.08 vs clear 0.69-0.97 (the three-part IT advisory case
> 0.47, which then fell to its pick-list anyway); customers stated 0.79-0.98 vs not stated 0.04-0.37, but
> "for shippers" read 0.34, so the customers check only picks a tooltip, never a status. 0.5 sits in each
> gap. Of the 11 clear cases 8 were coded, all right; car wash and vet held in the walk (PARTIAL), and one
> SaaS case failed closed on a malformed level answer (ERROR). Not yet checked on a held-out set.

The assist adds no other line. CODED is the tree walk's own act (`PROB_FULL_PATH`, `NOUL_FULL_FIT_HOLD`);
NEEDS_INFO also fires on the walk's vagueness Noul (`NOUL_FULL_UNDERSPECIFIED`); the sector shown on the
meter, and the PARTIAL level (the deepest node shared by the finalists covering the final pick's
probability), both reuse `PROB_FULL_PATH`. Those reuses are not separately measured. Latency on the same
run: NEEDS_INFO 0.16-0.30 s (1 call); a walk to a code 0.68-1.68 s (4-6 calls).

## Refine (2026-10-06, E9): wide pick and verify. PROVISIONAL

| Constant | Value |
|---|---|
| `REFINE_CHOICE_MAX` | 240 |
| `REFINE_SHORT_TERMS` | 3 |
| `REFINE_SHORT_CHARS` | 120 |
| `REFINE_TOP_K` | 4 |
| `REFINE_PER_BLOCK` | 2 |
| `REFINE_BLOCK_MASS_MIN` | 0.05 |
| `REFINE_BOUNDARY_ITEMS` | 4 |
| `REFINE_BOUNDARY_CHARS` | 120 |
| `REFINE_MIN_WORDS` | 1 |
| `REFINE_EXPAND_MAX_WORDS` | 6 |

Measured 2026-10-06 on jev-1.13.0 (experiments/EXPERIMENT.md, E9; recorded in
`transcripts/naics-refine.json`). `REFINE_CHOICE_MAX` is a structural limit (the API allows 255 options per
Choice), not a fitted number. `REFINE_PER_BLOCK`: with the group-weighted top 4, all three veterinary dev
descriptions missed (58 of 61 gold codes in the candidates); each block's own top 2 put 61 of 61 in.
`REFINE_BLOCK_MASS_MIN`: one dev description failed closed because a block of mining and utilities answered
malformed; a malformed block now holds only when its groups carry at least this much of the group pick.
Set from that one case, not yet checked on a held-out set. `REFINE_TOP_K` is used by the `wide`, `verify`,
`score` and `union` variants only. `REFINE_SHORT_TERMS` and `REFINE_SHORT_CHARS` set the wide pick's input
size (about 40k tokens per description) and were not tuned. `REFINE_BOUNDARY_ITEMS` and `REFINE_BOUNDARY_CHARS` (E12, `cascadeb`) size the Census boundary text shown for
each verified candidate (what an industry is not, and what belongs to it) to under about 1,000 characters a
candidate; they are provisional and not tuned. `REFINE_MIN_WORDS` (E15): the three-word gate stopped all 34 single- and two-word cases on the blind short/modern set
(72 cases, jev-1.13.0, 2026-10-07); with the gate off 50 were right (55 with the lexicon) against 23, and the assist
checks held 11 of 12 must-hold cases. `REFINE_EXPAND_MAX_WORDS`: Census wording for a recognised term is appended only
to descriptions of this many words or fewer. With no limit the blind set gave 55 right / 3 wrong, with 6 words
54 right / 4 wrong (one modern case lost), but long descriptions stopped changing: ExioNAICS medium 3 changes
to 0, a soybean farm that mentions a podcast stays correct, and long SaaS descriptions stay pick-lists. Both are
provisional and set from one blind set of 72; the lexicon itself (`data/naics_lexicon.json`) is a draft no person has
reviewed. The refine gate has no fitted number: one
candidate at the top Score level, and both option orders picking it (the entity-alignment pattern).

## Refine verify gate, re-measured (2026-10-07, E16; replay of recorded jev-1.13.0 answers, no new calls)

The refine gate (`refine.py`) codes the best verify candidate when its probability is at least `PROB_SEARCH_PICK` (0.70),
its fit at least `NOUL_SEARCH_FIT_HOLD` (0.50) and the "one main activity" check at least `NOUL_ASSIST_SINGLE` (0.50).
Those values were measured for search and the assist on other candidate lists; this is their first measurement on the refine
verify step. Set: every gold-labelled synthetic case that reached the verify step, 228 cases from six sets
(`full_naics`, `messy_dev`, `assist_dev`, `refine_heldout`, `refine_techenabled`, `refine_shortmodern`; 209 would be right
if coded, 19 wrong, a code on a case that must hold counting as wrong). These sets have been used to choose the
configuration, so this is a calibration set and not a test; the fresh blind set (E16) is the test.

| Setting (others at 0.70 / 0.50 / 0.50) | Coded | Right | Wrong |
|---|---|---|---|
| **current** | **208** | **201** | **7** |
| p at least 0.50 or 0.60 | 210 | 202 | 8 |
| p at least 0.80 | 207 | 201 | 6 |
| p at least 0.90 | 202 | 197 | 5 |
| p at least 0.95 | 197 | 193 | 4 |
| fit at least 0.35 | 211 | 202 | 9 |
| fit at least 0.65 | 202 | 197 | 5 |
| fit at least 0.80 | 187 | 185 | 2 |
| single at least 0.20 | 213 | 206 | 7 |
| single at least 0.80 | 189 | 182 | 7 |

Reading: the three bars sit on a flat part of the curve. The "one main activity" check does not separate right from wrong
at any value (7 wrong throughout). Raising the probability or fit bar buys fewer wrong codes only by giving up right ones:
p 0.95 trades 8 right for 3 wrong; fit 0.80 trades 16 right for 5 wrong. The 7 wrong codes at the current setting are
mostly confident (probability 0.77 to 1.00, fit 0.43 to 0.92), so no threshold removes them. **Decision: keep 0.70 / 0.50 /
0.50**; they are now measured on the refine verify step, and the cost of tightening is quoted above. Not a claim that wrong
codes are controlled by the gate: they are not.

## Jev off (classical.py, 2026-12-14): classical experts, no model

In the order they were built, each measured before the next: the first version (below); on Live assist;
refinements (reading, pick-lists); the theme check; the blind refine_v2 run; at scale on ExioNAICS (and three ideas
spiked); the learned decision and the regression harness (rounds 1 and 2); round 3 (reading real text, the software
question); single-expert runs and Run all; Run all on the 33 examples.

### The first version: three classical experts and a unanimous vote

| Constant | Value |
|---|---|
| `CLASSICAL_TREE_TEMPERATURE` | 0.05 |
| `CLASSICAL_SPECIFIC_IDF` | 2.5 |
| `CLASSICAL_MIN_SPECIFIC_WORDS` | 3 |
| `CLASSICAL_EXCLUSION_VETO` | 8.0 |

No model runs, so these numbers do not depend on the Jev pin; they depend on the Census data and the
search query (both fingerprinted in the saved search results). Justification, copied from the comment
above these lines in `questions.py`:

> No model, so nothing here depends on the Jev pin. Calibrated 2026-12-14 on dev only, from the saved search
> results (no database, no key): evals/full_naics.json (33), messy_dev.json (18), and assist_dev.json (30;
> its 19 NEEDS_INFO, confusable, and mixed cases count as must-hold, its results saved to
> evals/search_candidates_assist.json). 61 of the 81 have a gold code.
> CLASSICAL_TREE_TEMPERATURE: the softmax temperature over a node's children's cosine similarities. The tree
> expert alone was right on 34 / 35 / 36 / 27 / 13 / 1 of the 61 at 0.02 / 0.03 / 0.05 / 0.08 / 0.12 / 0.2;
> a flat softmax makes the cheapest path the one through the fewest siblings, not the best match.
> A description needs CLASSICAL_MIN_SPECIFIC_WORDS words whose IDF over the 1,012 industries' text is at least
> CLASSICAL_SPECIFIC_IDF. At 2.5 every generic or revenue-only must-hold case had at most 2 ("Software",
> "Consulting", "We earn commissions", "Professional services for businesses") and every case with a gold
> code at least 3 (typo-vet: cat, dog, surgery). The gap is one word wide; a one-word description ("Plumber")
> always holds here, where the search method's lexicon and Jev would code it.
> The Census-exclusion veto: hold when the description matches one of the agreed industry's own exclusions
> (classical.phrase_score) at this or more. Of the 26 unanimous dev picks, the 24 right ones matched an
> exclusion at most 5.93 (long-haul truckload vs 484122 less-than-truckload); the CPA firm, coded 541213 by
> all three, matched 541213's "non-CPAs providing accounting ... services" at 10.32. 8.0 sits in that gap,
> and rests on that one case. The other unanimous dev error ("software for insurance agencies" -> 524210,
> a must-hold) has no classical signal found (exclusion 0.32; Census-word coverage 0.28, inside the right
> picks' 0.16-0.82): keyword evidence cannot tell the customer from the activity. It is left as measured.

**Results**, from `python -m jev_naics --classical-eval --heldout` (saved search results; no key, no
database). The dev rows are the calibration sets. The four held-out sets were all written before Jev off
existed, were not read while it was built, and were run once, after the method was final.

| Set | **Jev off** | Hybrid with Jev (replayed, `--hybrid-eval --heldout`) | Each expert alone, right of those with a gold code |
|---|---|---|---|
| Dev (33) | 13 right, 1 correct hold, 19 held | 32 right, 1 correct hold | search 21, index 19, tree 22 of 32 |
| Messy dev (18) | 4 right, 14 held | 18 right | search 11, index 8, tree 6 of 18 |
| Assist dev (30: 11 coded, 19 must hold) | 7 right, 18 correct holds, 4 held, **1 coded that must hold** | not run | search 10, index 8, tree 8 of 11 |
| JEV-48 held-out (6) | 3 right, 3 held | 6 right (seen) | search 6, index 4, tree 4 of 6 |
| Fresh held-out (8) | 3 right, 5 held | 7 right, 1 held (seen) | search 5, index 5, tree 5 of 8 |
| Messy blind held-out (12) | 2 right, 10 held | 12 right (seen) | search 7, index 5, tree 4 of 12 |
| JEV-53 blind held-out (16) | 1 right, 14 held, **1 wrong** | **15 right, 1 held** | search 4, index 2, tree 5 of 16 |
| **Wrong codes** | **2 of 123** (1 dev, 1 held-out) | 0 of 93 | |

The two wrong codes, quoted from the run:

    WRONG conf-sw: auto_act code=524210 gold=None (search rank None) search=524210 index=524210 tree=524210 hold=None missed_hold
    WRONG hy-vocab-crossfit: auto_act code=925110 gold=713940 (search rank None) search=925110 index=925110 tree=925110 hold=None wrong_act

Both are the same failure: the three experts read the same words, so their errors are correlated and a
unanimous vote is weaker evidence than three independent votes would be. "Software for insurance
agencies" names the customer, not the activity; a CrossFit gym's "in-house" stems to "housing", and the
right industry was not in search's top 10. Nothing was tuned on the held-out sets, and neither error has a
rule written for it. On the 93 cases of the six sets both ran, Jev off coded 26 right, held 1 correctly,
held 65, and coded 1 wrong; the hybrid coded 90 right, held 1 correctly, held 2, and coded none wrong. That
is what the PEAS structure alone buys: closed candidates and code-owned holds keep most errors out, at the
cost of holding most descriptions; Jev's judgment, not more keyword rules, is what lets it act on the rest.
The dev lock is `backend/tests/test_classical.py::test_the_dev_eval_matches_its_calibration`.

### Jev off on Live assist (`/v1/classical/assist`, 2026-12-14)

The same vote, read onto the assist's meter, tooltip, and pick-list (`classical.classical_assist`). It adds no
threshold: it reuses the four `CLASSICAL_*` constants above and the assist's fixed `PICKLISTS` and tooltip copy.
The status rules, in code order:

| Jev off result | Status | Shown |
|---|---|---|
| all three agree, no Census veto | `CODED` | the 6-digit code |
| search failed | `ERROR` | nothing |
| `too_vague` or `no_match` | `NEEDS_INFO` | the `states_activity` tip |
| a split on a pair the assist already asks about (`PICKLISTS`, or make or resell) | `AMBIGUOUS` | that pick-list; the broker's answer is the code |
| a split where the named codes do not share a sector | `NEEDS_INFO` | the `states_activity` tip |
| any other split | `PARTIAL` | the deepest NAICS level every named code shares (industry group or sector); a fact about the vote, not a score |
| a Census veto (`misfit`) | `PARTIAL` | nothing placed |

The cross-sector rule was chosen on this dev set: before it, five revenue-only texts with three or more Census
words ("Monthly management fees from clients.") showed `PARTIAL`, the experts scattered over unrelated sectors.
Classical code cannot tell revenue language from a mixed or vague description, so all three get the one
general tip; the assist's main-activity and customers tips need Jev's checks and are not offered.

**Results** on the assist dev set (30 cases, the set the assist bars were measured on), from
`python -m jev_naics --classical-eval` (saved search results; no key, no database, 0 calls):

| Assist dev (30) | Jev off on Live assist | The assist with Jev (replayed, `test_assist_replay.py`) |
|---|---|---|
| Clear (11) | 7 coded, all right; 2 pick-lists (cabinets: make or resell, the broker's "make" sets 337110; dental: the experts' pick-list, 621210 first); 2 `NEEDS_INFO` (SaaS, HVAC) | 8 coded, all right |
| Revenue-only and generic (14) | 13 `NEEDS_INFO`; 1 `PARTIAL` at sector 52 ("A percentage of each transaction volume": search and the index named 522320); never a code | 14 `NEEDS_INFO` (1 call each) |
| Confusable (3) | 2 `NEEDS_INFO`; conf-sw: the theme pick-list, Software Publishers first (before the theme check below: **coded 524210, wrong**, all three named insurance agencies) | pick-lists for conf-it and conf-sw |
| Mixed (2) | 1 `NEEDS_INFO`, 1 `PARTIAL` (sector 53) | 2 `NEEDS_INFO`, main-activity tip |
| Model calls | **0** (about 0.05 s a check) | 1 for vague text, about 5 to a code |

The wrong code was the Classify finding again (correlated experts), not a new one; the theme check below now
holds it. Not yet checked on a held-out set. The lock is `backend/tests/test_classical_assist.py::test_the_assist_dev_set_matches_its_measurement`.

### Jev off refinements (2026-12-14): reading abbreviations, and the experts' pick-list

Two more classical algorithms, chosen after "vet services for small animals" held as too vague: "vet" is not a
Census word, so only two specific words counted, and search ranked animal slaughtering first.

| Constant | Value |
|---|---|
| `CLASSICAL_READ_MIN_CHARS` | 3 |
| `CLASSICAL_READ_MIN_GAIN` | 5 |
| `CLASSICAL_READ_MARGIN` | 1.5 |
| `CLASSICAL_READ_MAX` | 3 |
| `CLASSICAL_EXPERT_WEIGHTS` | search 0.9771, index 0.0076, tree 0.0153 |

**1. Reading an abbreviation** (`classical.read_abbreviations`, a sensor). A typed word the Census text lacks is
matched as a prefix of Census words by binary search over the sorted vocabulary. The **Lesk algorithm** then picks
the sense: each candidate scores its best industry's overlap with the rest of the description (the IDF of the
description's other Census words that industry's text also has). Every expert, search included, reads the
description with the chosen Census words added. Justification, copied from `questions.py`:

> Measured 2026-12-14 on the dev sets only (full_naics, messy_dev, assist_dev): wrong readings added 1-4 letters
> (sit->site, bid->bidets, mid->middies) and right ones 7-9 (metro->metropolitan, rehab->rehabilitation,
> app->applications), so CLASSICAL_READ_MIN_GAIN = 5 sits in the gap. The one ambiguous case ("app" beside
> plumbing: apparatus 12.6 vs applications 11.0, ratio 1.14) and the one clear one ("app" for a software product:
> 9.2 vs 6.0, ratio 1.53) put CLASSICAL_READ_MARGIN at 1.5: few cases, so provisional.

| Typed | Read as | Why |
|---|---|---|
| vet services for small animals | veterinary, veterinarians (overlap 8.2; veterans 1.2) | now `CODED` 541940 on both tabs |
| pharma contract manufacturing | pharmaceutical | |
| help for vet transition to civilian jobs | nothing | no sense overlaps the context |
| a sit-down restaurant | nothing | site adds one letter: an inflection |

On the dev sets the reading changed no outcome (24 right, 1 must-hold coded, as before); the three dev
descriptions it read (metro, rehab, app) still hold, on the vote. Its search results are saved in
`evals/search_candidates_readings.json`, from the live database. Saving them for every eval set showed two wrong
readings in held-out descriptions ("API" read as apiculture, "cow" as coworking); nothing was tuned on them, and
the held-out sets have not been re-run with the reading.

**2. The experts' pick-list** (Live assist only; Classify still acts only on a unanimous vote). When two experts
agree (Go-with-Majority) and every code named shares a subsector, the broker is asked one fixed question over the
codes' official Census titles; their answer is the code. The options are ordered by **Go-with-Weighted-Majority**
(algorithms Module 12): each expert starts at 1 and is halved on each dev mistake, then normalised. Learned on the
61 dev cases with a gold code: search 19 mistakes, tree 25, index 26, so search dominates; weighted majority itself
made 20, inside the textbook bound 2.41 × (19 + log₂ 3). `search_eval.learn_expert_weights` re-derives the weights
and a test checks them: the critic is the evals, never a model. On the dev sets the rule would ask 9 times. The
right code was an option in 6 and listed first in all 6 (supermarket, chiropractor, contract R&D, consumer
lender, fintech lender, dental). In 3 it was not an option (insurance brokerage, a software-and-consulting mix,
and one must-hold description); a broker who picks there picks a wrong code, which is the cost of asking.

**Is the fix general?** No rule names a word or an industry; the reading works on any word the Census text lacks,
and its bars were set on the dev cases where readings went right or wrong (sit, bid, mid, metro, rehab, app),
not on "vet". But the approach was chosen after seeing "vet", and the dev outcomes did not move, so what it adds
beyond that example is not yet shown. The fair test, a set Jev off was never tuned on, is below ("Jev off on the
frozen refine_v2 set").

### The theme check (2026-12-14): semantic roles as a fit check

| Constant | Value |
|---|---|
| `CLASSICAL_THEME_MIN_COVERAGE` | 0.1 |

Found on Live assist: "install hvac for residential houses" was coded **721310 Rooming and Boarding Houses**, all
three experts agreeing (Jev coded 238220). "hvac" is the most specific word (IDF 6.23), but "residential" (3.39)
and "houses" (3.16) together outweigh it, and every expert counts overlap: the correlated-experts failure. A
single "cover the rarest word" rule was measured first and rejected: it would have held 14 of the 25 right dev
picks, because the rarest word is often incidental ("four", "bay", "neighborhood"). Semantic role labeling (NLP
M14) gives the better split: the **theme**, the description up to its first role word (for, to, with, at, in,
and so on), is the activity and what it acts on; the rest is beneficiary, location, or manner. A unanimous pick
must cover the theme. Justification, copied from `questions.py`:

> Measured 2026-12-14 on the dev sets only: the 24 right unanimous picks covered 0.23-1.0 of their theme; conf-sw
> ("We make software" coded as insurance agencies) covered 0.0. The bar sits in that gap. The other wrong
> unanimous pick, cpa-office (0.20), is above it and stays the Census exclusion veto's: the two fit checks are
> complements.

After a theme veto, Live assist offers the closed list's industries that cover at least half the theme, best
first (the `theme` pick-list). Results:

| | Before | After |
|---|---|---|
| Dev sets, Classify (81) | 24 right, 19 correct holds, 37 held, **1 wrong** (conf-sw) | 24 right, 20 correct holds, 37 held, **0 wrong** |
| Assist dev, Live assist (30) | **1 wrong** (conf-sw) | 0 wrong; conf-sw gets the theme pick-list, 513210 Software Publishers first |
| install hvac for residential houses | coded 721310, wrong | held (misfit); Live assist offers 238220 |
| vet services for small animals | 541940 | 541940 (theme coverage 1.0) |

The theme is a pattern, not a parse: a description that leads with its customer ("For dentists, we build
scheduling software") puts the activity after the first role word. The held-out sets have not been re-run.
Pictures of all of this: [docs/HOW_THE_AGENT_NAVIGATES.md](docs/HOW_THE_AGENT_NAVIGATES.md).

### Jev off on the frozen refine_v2 set (blind, run once, 2026-12-14)

The fair test: `backend/evals/refine_v2.json` (E16; sha256 prefix `1cec8e92ff2d6ea2`; 119 descriptions, 104 with a
gold code, 15 holds), written before Jev off existed and never used to tune it. Run once, before and after the
refinements, scored with `experiments/refine/score_v2.py`'s rules (fixed before the run), and reported as it came
out; nothing was changed after. Script: `experiments/classical/run_refine_v2.py`; search results saved from the live
database (`experiments/classical/search_candidates_refine_v2.json`); every row in
`experiments/classical/runs/jevoff-refine_v2-20261214.json`. Jev's own run of this set is still blocked on TypeSafe
credits (experiments/EXPERIMENT.md, E16), so there is no Jev number to put beside it.

| Classify (119) | Right | Wrong code | Correct hold | Held a gold case |
|---|---|---|---|---|
| Jev off, as first built | 22 | **8** | 14 | 75 |
| Jev off, with the refinements | 22 | **5** | 15 | 77 |

| Live assist (119) | Coded right | Wrong code | Pick-list with the gold code | Pick-list without it | Correct hold | Held a gold case |
|---|---|---|---|---|---|---|
| as first built | 22 | 8 | 2 | 1 | 14 | 72 |
| with the refinements | 22 | 5 | 4 | 2 | 15 | 71 |

**What the refinements did.** The theme check stopped 3 wrong codes (a neighbourhood bar coded as a liquor store; a
landscaping crew with a tax office; drone photography for real estate agents coded as a real estate agency). The
reading gained one ("vet" in a boarding kennel that has no vet on staff, now 812910) and cost one (dog walking,
"app" read as applications, now held). Coverage did not move: 22 of 104.

**What it shows.** On blind data Jev off codes about 1 in 5 gold cases, and 5 of its 27 codes are wrong (81%
precision): the dev sets' 0 wrong was optimistic. The remaining wrong codes are a pattern, not noise: 3 are software
sold to an industry coded as that industry (an insurance-agency platform as 524210, a tax-preparation platform as
541213, a bookkeeping platform as 518210; gold 513210), and 2 are near neighbours (CPA 541213 vs 541211; homebuilder
on own land 236115 vs 236117). Short descriptions coded 0 of 18 (the specific-words gate holds them all). The reading
also misfired on ordinary English words the Census text lacks ("see" as seedlings, "come" as comedians, "dig" as
digitizer, "app" as appliances); a list of common English words would stop that, but writing it now would tune on
this set, so it is recorded, not fixed. Where Jev's judgement matters most is exactly these: whether a business sells
software or the service, and reading short and ordinary wording.

### Jev off at scale (2026-12-14): ExioNAICS, and three more ideas from the course notes

Jev off makes no model call, so it can be evaluated on far more text than Jev: the public
[ExioNAICS](https://huggingface.co/datasets/Yvnminc/ExioNAICS) dataset on Hugging Face (apache-2.0; 13,669 distinct
company descriptions with NAICS 2022 labels, git-ignored in `.scratch/exionaics/`). `experiments/classical/exio.py`
reproduces `make_exio.py`'s seed-11 shuffle exactly (13,669 distinct descriptions, as E13 recorded), so its first
2,000 rows are the rows Jev ran in E13/E14, and splits it:

| Split | Rows | Use |
|---|---|---|
| tune | 2,000-2,999 (1,000) | the only ExioNAICS rows used to choose anything |
| large | 0-1,999 (2,000) | blind, run once; Jev's E14 results are on the same rows |
| rest | 3,000-13,668 (10,669) | blind, run once: the large-scale number |

A description may carry several labels (45% do) and the labels are noisy (JEV-57 found about 30% wrong), so a code
matching any label is a **match**; one matching none is **off-label**, which is not the same as wrong. Match rates
carry a bootstrap 95% interval (1,000 resamples).

| Constant | Value |
|---|---|
| `CLASSICAL_THEME_PREDICATES` | 1 |
| `CLASSICAL_SPLIT_VIEWS` | 0 |
| `CLASSICAL_HEAD_CHECK` | 0 |

**The spike** (dev sets, gold; tune split, labels). Three ideas from the course notes, each a switch:

| Variant | Dev right / wrong | Tune coded | Tune matches | Match rate (95% CI) |
|---|---|---|---|---|
| baseline | 24 / 0 | 68 | 21 | 31% (21-43) |
| split views: index and tree read only the theme (decorrelate the experts; ML, ensembles) | 20 / 1 | 48 | 16 | 33% |
| split views + predicate theme | 15 / 1 | 60 | 26 | 43% |
| split views + predicate theme + head-noun check (NLP M13) | 11 / 1 | 45 | 22 | 49% |
| **predicate theme only** (information extraction, NLP M14) | **24 / 0** | **74** | **27** | **36% (26-47)** |
| predicate theme + head-noun check | 17 / 0 | 51 | 20 | 39% |

Justification, copied from `questions.py`: decorrelating by giving the index and tree only the theme cost each
expert more accuracy than the vote gained in independence (the ensemble identity Var = ρσ² + (1-ρ)σ²/B still holds;
starving an expert of text raises σ); the head-noun check held 7 right dev answers and removed no wrong one. Only
the predicate theme was kept: it finds a company profile's activity ("The company operates supermarkets...") after
an activity predicate, for the theme check.

**The blind runs, once each, nothing changed after.**

| ExioNAICS large (2,000) | Coded | Label match | Match rate (95% CI) |
|---|---|---|---|
| **Jev off** (0 calls) | 145 (7%) | 52 | 36% (28-43) |
| Jev off without the predicate theme | 138 (7%) | 52 | 38% (30-46) |
| Jev, current assist (E14, about 5 calls each) | 1,138 (57%) | 579 | 51% |
| Jev, refine cascade (E14, about 2.3 calls each) | 1,192 (60%) | 625 | 52% |

On Live assist Jev off also asked 232 pick-list questions, 83 of them offering a labelled code. The predicate theme's
tune gain did not generalize: on the blind rows it coded 7 more and matched no more. Per the rule it stays as chosen
before the run; the finding is recorded.

| ExioNAICS rest (10,669), blind | Coded | Label match | Match rate (95% CI) |
|---|---|---|---|
| **Jev off** (0 calls) | 715 (6.7%) | 289 | 40% (37-44) |

Live assist on the same rows: 7,845 `NEEDS_INFO`, 831 `PARTIAL`, 1,278 pick-lists (445 offering a labelled code),
715 coded. No Jev run covers these rows; Jev's rate on the first 2,000 (above) is the comparison.

| Gold-labelled sets, blind | Jev off (0 calls) | Jev, current assist | Jev, refine (final) |
|---|---|---|---|
| refine_techenabled (48, all with a code) | 8 right, **5 wrong** (before the refinements: 7, 6) | 43 right, 1 wrong | 45 right, 2 wrong |
| refine_shortmodern (72: 60 with a code) | 8 right, **0 wrong**, 12 of 12 holds | 43 right, 4 wrong | 54 right, 4 wrong |
| refine_v2 (119; above) | 22 right, 5 wrong, 15 of 15 holds | not run (credits) | not run (credits) |

**What scale shows.** On real company profiles Jev off codes about 1 in 14 and about a third of its codes match a
label, against Jev's 57-60% coded at about half matching (same noisy labels). On short synthetic text it is cautious
and clean; on software-and-platform businesses it is wrong 5 times in 13. The classical design holds where its
evidence is thin, but its evidence is thin on most real descriptions, and the ideas from the notes that should have
sharpened it (decorrelated experts, head nouns) did not. Scripts: `experiments/classical/exio.py`,
`run_refine_v2.py [set]`; per-row results for the gold sets in `experiments/classical/runs/`, for ExioNAICS in
`.scratch/exionaics/` (third-party text stays local).

### The learned decision and the regression harness (2026-12-14)

| Constant | Value |
|---|---|
| `CLASSICAL_DECISION` | 1 |
| `CLASSICAL_ACT_PROBABILITY` | 0.6 (round 1: 0.65) |
| `CLASSICAL_DECISION_L2` | 0.01 |
| `CLASSICAL_DECISION_WEIGHTS` | 19 weights (`questions.py`), learned (round 1: 13) |

**Why.** On 1,000 ExioNAICS tune rows, 892 (89%) held because the experts disagreed, yet one of the three votes
named a labelled code in 282: the candidates hold the answer about as often as Jev finds one (579 of 2,000), and the
unanimous vote throws most of it away. Simply coding when two agree would add 414 codes of which 92 match (22%).

**What (round 1).** A utility-based agent's decision (ai_agents 05) with its probability learned by classical statistics (ML
notes: logistic regression, 5-fold cross-validation, L2 shrinkage), pure Python, no model call. The candidate is
the code two experts named, else search's top; `classical.decide` computes 13 features (which experts named it,
search's score margin and the candidate's score, its index share and theme coverage, the tree's path probability,
specific words, a reading); `experiments/classical/learn_decision.py` fits the weights on 1,072 rows (72 dev, gold;
1,000 tune, labels), L2 = 1.0 by cross-validated log-loss (0.471). Code acts when all three agree (as before) or when
P(right) clears the bar; the theme and exclusion checks still hold a candidate. The weights favour search's margin
(2.39), the index share (1.41), theme coverage (0.99) and search naming it (0.79); more words lower P (-0.99).

**The regression harness** (`experiments/classical/regress.py`; baseline in `experiments/classical/baseline.json`,
aggregates only) runs the dev sets (gold) and the ExioNAICS tune and validation splits, and fails a change that adds
a wrong dev code, loses a right one, or drops a split's label matches or match rate below the baseline's interval.
The ExioNAICS 10,669 were split for it into validation (3,000-7,999, for choosing) and sealed (8,000-13,668, run
once at the end of a round).

**Choosing the bar** on validation, with the harness's rule (round 1):

| Act when | Dev right / wrong | Validation coded | Label matches | Match rate |
|---|---|---|---|---|
| all three agree (before) | 24 / 0 | 345 | 150 | 43% |
| learned P >= 0.30 alone | 33 / 7 | 913 | 393 | 43% |
| learned P >= 0.40 alone | 28 / 4 | 450 | 218 | 48% |
| all agree, or P >= 0.45 | 28 / 3 | 472 | 222 | 47% |
| **all agree, or P >= 0.65** | **24 / 0** | **351** | **156** | **44%** |

The lower bars find far more on real profiles, but each codes dev cases wrong: "We help businesses. Call us for more
information." as Temporary Help Services (P 0.64), a misspelled "vetrinary clinc" as Dog and Cat Food Manufacturing,
and revenue-only text as transaction processing. The training rows are mostly long company profiles, so the model
learned that more words mean harder and trusts a large search margin; a short, vague text with one strong hit then
looks confident (distribution shift). 0.65 is the lowest bar the harness passes.

**Sealed, run once for round 1** (5,669 rows never used for any choice): all three agree 370 coded, 139 matches (37.6%); with
the learned check 377 coded, **144 matches (38.2%)**. The gain is small and holds out of sample. The larger one
(validation 222 matches at 0.45) waits on a feature that recognises vague or revenue-only text, so the dev cases stop
looking confident: the next round, measured the same way.

**Round 2: the vagueness features (2026-12-14).** Six features aimed at what round 1 got wrong, each computed by
code: `top_score` (search's absolute best score, ranks run about 0.5-2.9), `max_idf` (the rarest specific word),
`idf_mass` (total specificity), `theme_n` (specific words in the activity), `oov_share` (words outside the Census
vocabulary, for misspellings), `full_coverage` (how much of all the specific words the candidate's text has).
Cross-validation chose L2 = 0.01 (`CLASSICAL_DECISION_L2`; log-loss 0.471 -> 0.461). The heaviest new weights: idf_mass
+4.1, top_score +2.4, full_coverage +1.5.

| Act when all agree, or P >= | Dev right / wrong | Validation coded | Label matches | Rate | Round 1 at that bar: dev wrong, matches |
|---|---|---|---|---|---|
| 0.50 | 32 / 1 | 495 | 242 | 49% | 3, 184 |
| 0.55 | 30 / 1 | 451 | 220 | 49% | 3, 174 |
| **0.60** | **30 / 0** | **417** | **196** | **47%** | 2, 160 |
| 0.65 | 29 / 0 | 391 | 183 | 47% | 0, 156 |

0.60 is the lowest bar the harness passes; dev gains 6 right codes and keeps 0 wrong, validation 156 -> 196 matches.

| Sealed (5,669) | Coded | Label matches | Match rate (95% CI) |
|---|---|---|---|
| all three agree | 370 | 139 | 37.6% (33-42) |
| round 1 (0.65) | 377 | 144 | 38.2% (33-43) |
| **round 2 (0.60)** | **441** | **178** | **40.4% (36-45)** |

Sealed has now been read twice (round 1 and round 2), so it is a little less unseen; a third round should cut a
fresh sealed split. The gold-labelled blind sets, reported only: refine_v2 22 -> 23 right (4 wrong either way),
refine_techenabled 8 right and 5 wrong either way, refine_shortmodern 8 -> 13 right (0 wrong either way). No set
gained a wrong code.

### Round 3 (2026-12-14): reading real text, a dictionary, and the software question

| Constant | Value |
|---|---|
| `CLASSICAL_SPELL_MIN_CHARS` | 5 |
| `CLASSICAL_SPELL_MAX_EDITS` | 2 (one edit below 9 letters) |
| `CLASSICAL_READ_ENGLISH_SHARE` | 0.45 |
| `CLASSICAL_DECISION_GOLD_WEIGHT` | 3 |
| `CLASSICAL_SOFTWARE_VETO` | 0 (measured negative) |

**Why.** On 1,000 real ExioNAICS tune profiles the reading fired 283 times, nearly all noise: "Inc." read as
*included* 141 times, "org" as *organizations* 49, names read as words (Mack as *mackinaws*), "his" as *historical*.
Its abbreviation channel was set on short synthetic text and had never met a company profile.

**What changed in the reading** (`classical.read_abbreviations`), each a classical technique, each measured on the
dev sets and the tune split only:

| Change | Technique | Tune readings |
|---|---|---|
| skip a word capitalized mid-sentence (a name), and company boilerplate (inc, llc, org, ...) | named-entity cue (NLP M14) | |
| the Census word read must itself be specific (IDF at least 2.5) | the vagueness rule's own measure | |
| a spelling channel: the Census word within 1-2 edits ("vetrinary", "clinc", "resturant", "plumbng") | dynamic-programming edit distance (algos M8) | |
| never "correct" an English word (Webster's 2nd, web2, public domain): "since" was read as *sine*, "three" as *tree* | the dictionary a noisy-channel corrector needs (NLP M3) | 283 -> 137 |
| an English word ("fit", "his", "character") is an abbreviation only when its sense is at least 0.45 of the description's specific-word IDF; "vet" beside "small animals" is 1.00 | Lesk share | -> 62 |
| a compound of two dictionary words ("wastewater", "tabletop") is no typo | word segmentation by matching (NLP M2) | -> 44 |
| two edits only from 9 letters ("espresso", an 8-letter word the 1934 dictionary lacks, was read as *express*) | the dev typos' lengths | |

What is left on tune is mostly right (British spellings such as *characterised*, *gov* as government, *metro*)
with a few short names (SMI, UTI). The word list is rebuilt from any `web2` copy with:

```
python3 -c "import gzip; w=sorted({x.strip().lower() for x in open('/usr/share/dict/web2') if x.strip().isalpha() and len(x.strip())>=3}); open('backend/src/jev_naics/data/english_words.txt.gz','wb').write(gzip.compress('\n'.join(w).encode(),9,mtime=0))"
```

**The software signal.** Two features, `sw_cue` (the text sells software: software, platform, SaaS, app, cloud,
subscription, API) and `sw_mismatch` (it does, but the candidate is not a software industry). In the regression they
passed the harness only at a higher bar with fewer validation matches, so they stay out of it (`classical.SIGNALS`)
and drive one thing: on Live assist, a hold whose candidate mismatches asks "Do customers subscribe to or license your
own software, or do you provide the service yourselves?" (513210, or the candidate). A Classify veto on the same signal
(`CLASSICAL_SOFTWARE_VETO`) lost a right dev code and 5 validation matches, so it is off.

**Refitting.** The new reading changed features, so the weights were refit on the current pipeline. A plain refit
passed only at 0.60 with 200-202 matches. Gold dev rows have clean labels and the ExioNAICS rows noisy ones (about
30% wrong), so each gold row now counts `CLASSICAL_DECISION_GOLD_WEIGHT` times in the log-loss, a standard answer to
label noise; chosen with the bar on validation under the harness:

| Gold weight, bar | Dev right / wrong | Validation coded | Matches | Rate |
|---|---|---|---|---|
| 1, 0.60 | 30 / 0 | 412 | 202 | 49% |
| **3, 0.60** | **33 / 0** | **437** | **211** | **48%** |
| 5, 0.65 | 32 / 0 | 432 | 203 | 47% |
| round 2 (baseline) | 30 / 0 | 417 | 196 | 47% |

With 72 gold rows each refit moves a borderline dev case or two (gold 5 passed at 0.60 before the espresso fix, not
after), so every refit goes through the harness. The weighted-majority expert weights were re-derived too (search
0.9697, index and tree 0.0152).

**Sealed.** No fresh public NAICS set was usable: `blackmlengineer/industrybench-naics-l6-graded` (about 12,400 test
descriptions) has a placeholder licence and no stated source, and `skwolvie/caml_naics` is the Census index itself.
So round 3's sealed set is ExioNAICS rows 0-1,999 (`sealed3`, the rows Jev ran on), read once before in round 0. It
was read twice in round 3: once before the espresso fix (200 coded, 78 matches) and once for the final
configuration:

| Sealed3 (2,000) | Coded | Label matches | Match rate |
|---|---|---|---|
| Jev off, round 0 (first version) | 145 | 52 | 36% |
| all three agree, round-3 reading | 146 | 54 | 37% |
| **round 3, final** | **184** | **71** | **39% (32-46)** |
| Jev, current assist (E14) | 1,138 | 579 | 51% |

**Gold-labelled blind sets** (reporting only): refine_v2 23 -> 28 right (4 wrong either way); refine_shortmodern
8 -> 15 right (0 wrong); refine_techenabled 8 right and 5 wrong either way on Classify, while on Live assist the
software question is asked 26 times and offers the right code (513210) in 19. **Live assist dev**: 9 of 11 clear
cases coded right (Jev's assist: 8), the other two on a pick-list that offers the right code, 0 wrong.

### Single-expert runs and Run all (2026-12-14)

| Constant | Value |
|---|---|
| `CLASSICAL_TREE_ACT_PROBABILITY` | 0.25 |
| `CLASSICAL_SEARCH_ACT_MARGIN` | 0.55 |

Two more no-model runs, so each classical expert can be compared with its Jev counterpart: `classical_tree` (the
uniform-cost tree search alone; beside Jev's tree walk) and `classical_search` (full-text search alone; beside
search + Jev pick). Each acts when its own confidence clears its bar, the tree's path probability or search's score
margin, (top - second) / top, and the theme and exclusion checks pass; otherwise it holds. Justification, copied from
`questions.py`:

> Measured 2026-12-14 under the harness rule (no wrong dev code) on the dev sets, then read on the ExioNAICS validation
> split: the tree's path probability first passes at 0.25 (dev 2 right, 0 wrong; validation 89 coded, 22 label
> matches, 25%; at 0.20 dev has 3 wrong); search's score margin first passes at 0.55 (dev 2 right, 0 wrong; validation
> 19 coded, 14 matches, 74%; at 0.50 dev has 1 wrong). Alone, each expert holds nearly everything: the vote and the
> learned check are what make Jev off code.

| One expert alone, no bar | Dev acts | Dev right | Validation acts | Label matches |
|---|---|---|---|---|
| tree | 62 | 36 | 2,596 | 340 (13%) |
| search | 58 | 40 | 3,022 | 776 (26%) |

Alone, the classical tree search is a weak classifier (13% of its picks match a label) and search a better but still
weak one; each needs a high bar to stop coding dev cases wrong, so each codes very little. That is the comparison the
page now makes visible: **Run all** sends one description to all six runs (three with Jev, three with no model) and
lists them side by side with a badge that reads each reply's own `calls` and `model` ("Jev: 5 calls" or "No model: 0
calls"), plus a summary of how many agree and how many of those needed no model.

### Run all on the 33 examples (2026-12-14): where Jev's help comes from

Every run on every example the page offers (`/v1/evals`, the dev set), through the API as Run all sends them, with
the Jev runs replayed from their recordings. "Held, pick right" is a hold whose pick (a single expert's pick, the
vote's candidate, or Jev's most probable finalist) was the gold code: the page now shows that pick on every hold.

| Run | Jev | Right | Wrong | Held, pick right | Held, pick wrong | Correct hold | Jev calls |
|---|---|---|---|---|---|---|---|
| Search + tree fallback | on | 32 | 0 | 0 | 0 | 1 | 33 |
| Search + Jev pick | on | 32 | 0 | 0 | 0 | 1 | 33 |
| Tree walk (Jev) | on | 29 | 0 | 1 | 2 | 1 | 175 |
| Panel (the expert vote) | off | 16 | 0 | 6 | 10 | 1 | 0 |
| Flow (revision 2, comparison; with the dense retriever, 2026-12-15) | off | 26 | 0 | 3 | 3 | 1 | 0 |
| Tree-walk agent, alone | off | 0 | 0 | 22 | 10 | 1 | 0 |
| Search agent, alone | off | 1 | 0 | 20 | 11 | 1 | 0 |

With the dense retriever the flow codes none of the 33 wrong and holds the set's must-hold case; before it, it coded
that case (20 right, 1 wrong). Search + Jev pick and the search agent alone read the same 10 candidates from the same code; only the decision differs. Search's
top pick was already right 21 times, but its own confidence (the score margin), like the tree's path probability,
does not separate right picks from wrong ones, so the only bar that keeps dev clean holds nearly everything. Jev's
contribution is the calibrated judgment between candidates that are already in the closed list. The classical route
to more of it is the same methodology, not a fix for these cases: a learned candidate ranker (a regression over each
candidate's code-computed features), trained on tune, chosen on validation under the harness.

### Revision 2, phase 1 (2026-12-15): the retrievers and the closed list (shadow)

docs/CLASSICAL_AGENTS_PEAS.md, revision 2: retrieve, rank, decide. Phase 1 builds the retrievers
(`agents/retrieval.py`) and measures **recall@K**, the share of cases whose gold code is in the top K; no decision
changes. Chosen on ExioNAICS tune (1,000 rows; a code matching any label counts) with
`experiments/classical/retrieval.py sweep` and `sweep2`; dev and assist dev reported; validation (5,000 rows) read once,
after the constants were set (`report --validation`).

| Constant | Value |
|---|---|
| `RETRIEVAL_DEPTH` | 50 |
| `RETRIEVAL_NB_ALPHA` | 0.1 |
| `RETRIEVAL_BEAM_WIDTH` | 50 |
| `RETRIEVAL_RRF_C` | 10 |
| `RETRIEVAL_FUSED_K` | 50 |

Each retriever alone, recall@1 / @10 / @30 / @50 and MRR:

| Retriever | Tune | Validation |
|---|---|---|
| search (Postgres, its own 10) | 0.195 / 0.535 / 0.535 / 0.535, MRR 0.297 | 0.217 / 0.553 / 0.553 / 0.553, MRR 0.315 |
| index (entries, every industry) | 0.158 / 0.472 / 0.644 / 0.720, MRR 0.260 | 0.178 / 0.487 / 0.638 / 0.707, MRR 0.277 |
| classifier (Naive Bayes, a = 0.1) | 0.182 / 0.513 / 0.643 / 0.706, MRR 0.286 | 0.194 / 0.517 / 0.653 / 0.711, MRR 0.300 |
| vector (TF-IDF cosine, every industry) | 0.222 / 0.536 / 0.689 / 0.754, MRR 0.324 | 0.224 / 0.552 / 0.692 / 0.747, MRR 0.334 |
| hierarchy (beam, width 50) | 0.091 / 0.292 / 0.433 / 0.491, MRR 0.155 | 0.095 / 0.301 / 0.431 / 0.494, MRR 0.160 |
| **closed list: search + index + vector, RRF c = 10** | **0.219 / 0.554 / 0.714 / 0.763, MRR 0.332** | **0.240 / 0.578 / 0.705 / 0.756, MRR 0.350** |

On dev (50) and assist dev (11) the closed list holds every gold code (search's 10 already did); no gold code in
search's list is lost by fusion on any set. Of the 465 tune rows whose gold was not in search's 10, the closed list
holds 228. The ceiling, every retriever at any depth: 0.825.

What the measurements decided (agreed in review, 2026-12-15):

- **The beam is rejected.** The design proposed local beam search down the tree; it is the weakest retriever, and
  fused with the others it lowered recall (four retrievers with it: recall@30 0.687 against 0.704 without, c = 60).
  The flat **vector** retriever, the alternative the design listed, scores every industry at once and is the best
  single retriever. A step near the root that goes wrong costs the beam the answer; scoring every leaf cannot.
- **The classifier is not fused.** Search + index + vector + classifier reaches recall@50 0.765 against 0.763
  without it (c = 10), within noise; it stays as a ranker feature for phase 2.
- **c and K.** Recall is flat in c (recall@30 0.714 and recall@50 0.763 at every c from 5 to 60); 10 is mid-plateau.
  K = 50 keeps the most (recall 0.554 / 0.679 / 0.714 / 0.741 / 0.763 at K 10 / 20 / 30 / 40 / 50); phase 2
  re-measures whether the ranker does better on a shorter list.

Speed: under 50 ms per case for all five retrievers together (the index retriever is the slowest), no model, no
database beyond search.

### Revision 2, phase 2 (2026-12-15): the ranker (shadow)

The ranker (`agents/ranker.py`) orders the closed list by P(right): a pointwise logistic regression over 16
per-candidate features (the retrievers' reciprocal ranks and relative scores, how many proposed it, the classifier's
relative log-probability and rank, sibling contrast within the industry group, group and sector mass of the fused
score, theme coverage, the Census exclusion). Its measure is **pick accuracy**, the first candidate is a gold code.
Trained on ExioNAICS tune only (`experiments/classical/ranker.py`; 50,000 candidate rows from 1,000 cases); L2 and
the features chosen by 5-fold cross-validation grouped by case; validation compares designs once the weights were
fixed, with a paired bootstrap (2,000 resamples); dev and assist dev are reported, never trained on; sealed is not
read. `RANKER_WEIGHTS` in questions.py holds the fit (L2 1.0, the lowest CV log-loss).

| Pick accuracy | Dev (50) | Tune (1,000; CV) | Validation (5,000) |
|---|---|---|---|
| revision 1's panel | 0.700 | 0.193 | 0.220 |
| search's top hit | 0.660 | 0.195 | 0.217 |
| the flat classifier alone (the single-agent alternative) | 0.660 | 0.182 | 0.194 |
| the vector retriever's top hit | 0.700 | 0.222 | 0.224 |
| the fused list's order (phase 1) | 0.680 | 0.219 | 0.240 |
| **the ranker** | **0.740** | **0.229** | **0.253** |

On validation the ranker beats the panel by +0.034 (95% interval +0.025 to +0.042), the flat classifier by +0.059
(+0.049 to +0.069), and the fused order by +0.013 (+0.005 to +0.021). MRR 0.365 (fused order 0.350). Most of the
gain over revision 1 is retrieval's (phase 1); the ranker's features add about a point. Its log-loss is far better
than the fused order's alone (CV 0.0742 against 0.0801): its P(right) carries information the order does not, which
the decision (phase 3) uses.

Ablations (CV on tune, L2 1.0, pick accuracy; all features 0.229): without the retrievers' features 0.220, the
classifier 0.227, group mass 0.228, revision 1's checks 0.227, sibling contrast 0.229. Two features proposed in the
design were measured and dropped: **coverage** and **activity fit** (a sector-level Naive Bayes over the theme,
trained on the Census text) changed nothing (0.229 without either) and activity fit's weight was -0.0003.

**A signal learned from company text** (`experiments/classical/domain.py`, option 2 agreed in review): a sector-level
Naive Bayes trained on the tune descriptions (alpha 0.3 by CV; nested cross-fitting, so no row's signal saw its own
label). It names a labelled sector far more often than the Census-trained one (out of fold on tune 0.531 against
0.372; validation 0.553), but as a ranker feature it adds little: nested CV on tune 0.236 against 0.229 (interval
-0.003 to +0.017), validation 0.259 against 0.253 (+0.001 to +0.010; 80 cases gained, 51 lost). Not adopted: half a
point does not pay for shipping a model fitted on third-party text (the elbow, not the minimum).

Where the ranker still misses (tune): the gold is first in 232 cases, lower in the list in 531, not in it in 237. Of
the 531, the pick is in another sector in 303, the same sector 60, the same subsector 66, the same industry group
102; 250 of the 531 rows carry several labels, and about 30% of labels are wrong (JEV-57). For scale, Jev on the
large split coded 57 to 60% with about half matching a label (E14).

### Revision 2, phase 3 (2026-12-15): the coder and the flow (a comparison run, not the decider)

The flow (`agents/pipeline.py`, nodes from `backend/agents/classical/pipeline.yaml`: reader, three retrievers in
parallel, fusion, the ranker, the coder; each node's output checked before the next takes it) runs as
`mode: "classical_flow"`. Revision 1's panel stays Jev off's decider. `experiments/classical/coder.py`.

| Constant | Value |
|---|---|
| `CODER_ACT_PROBABILITY` | 0.5 |

**The ranker's P is calibrated, but to the wrong thing for a decision.** On validation the ranker's P for its top
candidate is well calibrated against label matches (expected calibration error 0.0125; Platt scaling a = 0.93,
b = -0.015, a near no-op), but it never passes about 0.65 (the labels are noisy) and on the gold dev text it
under-states badly (P 0.3 to 0.4: right 78%). Platt scaling on the 61 gold cases instead, leave-one-out: at the
utility bar 0.6, 42 right and 8 wrong. P orders candidates well; it does not say when to act.

**The coder's own confidence model** (a reject option): a logistic regression over 14 features of the top pick
(the ranker's P, its margin and share, how many retrievers put it first, theme coverage, the exclusion) and of the
text and list (specific words, rarest IDF, IDF mass, coverage of the top candidate, entropy of the ranker's P, sectors
among the five best). Trained on tune (1,000) and the dev sets past the vagueness gate (72, weighted 3); L2 1.0 by
5-fold CV log-loss (0.5155 / 0.5111 / 0.5092 / 0.5252 at 0.01 / 0.1 / 1 / 10). The specificity and ambiguity features
were added after the first fit coded 4 dev must-hold cases at every bar under 0.775; with them, 2.

| Decider | Dev right | Dev wrong | Dev must-hold coded | Validation coded | Label matches |
|---|---|---|---|---|---|
| revision 1's panel | 33 | 0 | 0 | 438 | 212 (48.4%) |
| coder, bar 0.5 (cross-fitted on dev) | 35 | 0 | 2 | 566 | 311 (54.9%) |
| coder, bar 0.775 (the lowest with nothing wrong on dev) | 15 | 0 | 0 | 44 | 25 |
| panel or coder, hold on conflict, 0.775 | 33 | 0 | 0 | 445 | 216 |

The two must-hold cases the coder codes: "We help businesses. Call us for more information." (as 561320, temporary
help: P 0.71) and a confusable marketing pair from the assist dev set (541613: P 0.69). The panel held them only
because its experts disagreed.

**The codability agent, measured and not adopted** (`experiments/classical/codability.py`): an agent to judge whether
the text can support a code at all (specificity, numbers and money, the theme's size, dispersion, confusability; a
logistic regression trained on the dev sets and refine_shortmodern, must-hold as negatives, and tune as codable).
Only 11 must-hold cases pass the vagueness gate (all 12 of refine_shortmodern's are stopped by it), too few to learn
from: no bar kept the gold sets clean (at 0.5 it holds one of the two dev cases and lets the other through), and on
validation it held 9 of 4,998. Not added to the flow; refine_v2, its planned blind check, was not read.

### Revision 2, the dense retriever (2026-12-15): meaning, from local static embeddings

The spike (docs/CLASSICAL_AGENTS_PEAS.md, "Spike: local dense vectors") chose Model2Vec potion-retrieval-32M (pinned
in `jev_naics/vectors.py`; DATA.md). Built as the fourth retriever in the flow's parallel stage (`dense_retriever`),
with two ranker features (`rr_dense`, `rel_dense`); the ranker and the coder refitted, every number re-measured. Tune
to choose, validation reported, dev reported; sealed not read.

| | Before (three lexical retrievers) | With the dense retriever |
|---|---|---|
| the dense retriever alone, recall@50 (validation) | – | 0.806 |
| the closed list, recall@50 (validation) | 0.756 | **0.807** |
| the closed list's own order, gold first (validation) | 0.240 | 0.271 |
| the ranker, gold first: CV on tune | 0.229 | 0.257 |
| the ranker, gold first: validation | 0.253 | **0.284** (panel 0.220; +0.054 to +0.075 over it) |
| the ranker, gold first: dev (50) | 0.74 | **0.88** |
| the coder at 0.5, dev sets (cross-fitted): right, wrong, must-hold coded | 35, 0, 2 | **45, 0, 5** |
| the coder at 0.5, validation: coded, label matches | 566, 311 (55%) | **765, 425 (56%)** (panel: 438, 212) |
| the 33 examples: right, wrong, held with the right pick | 20, 1, 6 | **26, 0, 3** (panel: 16, 0, 6) |

The dense retriever reads what the lexical ones cannot (company wording against Census wording), and the gain shows
at every stage. It also makes the ranker more confident on vague text: the coder now codes 5 of dev's must-hold cases
at its bar (nothing on dev is coded wrong from 0.85, where it codes 13), so the panel stays Jev off's decider until
the labelling loop teaches the coder when text cannot support a code. Speed: about 25 ms per description on a CPU
(the industry matrix is built once per process). The constants `RETRIEVAL_RRF_C` and `RETRIEVAL_FUSED_K` were kept:
their recall curves were flat (phase 1), and the closed list's recall at 50 with four retrievers is 0.807.

## The eval sets these thresholds are checked against

Quoted from `backend/README.md`'s history sections (JEV-48, JEV-50, JEV-52, JEV-53), all live on
jev-1.13.0, 2026-09-29 unless noted:

**JEV-48 (tree walk):**

| Set | Result |
|---|---|
| Dev (33): the 23 JEV-2 descriptions plus 10 synthetic ones written for an intake app (JEV-47) | **31/33**: 30 right, 1 correct hold (vague), 2 unexpected holds |
| Held-out (6, committed on its own before the later changes, never tuned on) | **6/6** |
| Wrong codes | **0** |

**JEV-50 (search, then Jev picks):**

| | Search then Jev pick | Tree walk |
|---|---|---|
| Right industry in the top 10 of search | 31/32 dev, 6/6 held-out (no IDF: 29/32) | - |
| Dev (33) | **31 right**, 1 correct hold, 1 hold | 30 right, 1 correct hold, 2 holds |
| JEV-48 held-out (6) | 6/6 (it informed K and ranking) | 6/6 |
| Fresh held-out (8, close competitors, committed before its run) | **7 right, 1 hold** | - |
| Wrong codes | 0 | 0 |
| Jev calls per description | 1 | about 5 |

**JEV-52 (spelling and modern terms):**

| Set | Before JEV-52 | After |
|---|---|---|
| Messy dev: the first 12 (typos, jargon, several activities) | 10 right, 2 held (1) | **12 right** |
| Messy dev: 6 more where a listed term is incidental (added for the weight sweep) | - | **6 right** |
| Messy blind held-out (12, written and committed by a separate agent) (2) | - | **11 right, 1 held** |
| Dev (33) | 31 right, 1 correct hold, 1 hold | **32 right, 1 correct hold** ("SaaS" fixed) |
| JEV-48 and fresh held-out (14) | 13 right, 1 held | unchanged |
| Wrong codes | 0 | 0 |

1. Measured live before any change and recorded to a scratch transcript outside the repo (the
   before-state has no replay here); the output is quoted on Linear JEV-52.
2. Run twice, never to choose anything: with TERM_WEIGHT 1.0, then again after a dev-only sweep
   (gate audit) set it to 0.25. Both runs gave the same result.

**JEV-53 (search first, the tree walk as a fallback):**

| Set | Search alone | Tree walk alone | **Hybrid** | Hybrid fallbacks |
|---|---|---|---|---|
| **Blind held-out** (16, written and committed by a separate agent before the hybrid existed; run once) | 8 right, 8 held | 14 right, 2 held | **15 right, 1 held** | 8 |
| Dev (33) | 32 right, 1 correct hold | 30 right, 1 correct hold, 2 held | 32 right, 1 correct hold | 0 |
| Messy dev (18) | 18 right | 17 right, 1 held | 18 right | 0 |
| Messy blind held-out (12, seen: it motivated JEV-53) | 11 right, 1 held | 12 right | 12 right | 1 |
| Fresh held-out (8, seen) | 7 right, 1 held | - | 7 right, 1 held | 1 |
| Wrong codes | 0 | 0 | 0 | |

The blind held-out result above is also checked in code, on the recorded transcript, in
`backend/tests/test_hybrid_replay.py::test_the_jev53_blind_held_out_run_once`: hybrid 15 right / 1
held (`hy-quirk-vet`, the veterinary clinic neither search nor the walk offered); search alone on the
same set 8 right / 8 held; the tree walk alone 14 right / 2 held; 0 wrong in any of the three.

## External check, not calibration (JEV-57, 2026-10-01)

60 random unique descriptions from the public ExioNAICS dataset, run live once through the hybrid
and judged blind (README, "External check"): 0 indefensible codes, 20 of 60 held. **No constant in
this file was changed for it**, and none should be tuned on it. It is a test set, and its labels are
noisy. Items it raised for a later, measured calibration pass:
- 4 of the 5 holds that should have acted had leaned to the right code.
- A clearly described freight forwarder was held as `too_vague`.
- Franchisor vs operator (533110 vs the operated industry) is a recurring arguable call.

## The rule

**Re-measure before changing `backend/src/jev_naics/_jev/providers.yaml` (the model pin) or any
threshold above.** `tools/calibrate.py` did not move into this repo — it swept only the 30-code
`closed` agent, which was dropped (CHANGELOG.md); it still exists in `jev_peas`, tied to that
agent, and is not a command in this repo. Re-measuring here means a live run against the pinned
model over the eval sets above, recorded with `JEV_DECIDER=record` (or `record-missing` for only
the new cases), before trusting a changed number.
