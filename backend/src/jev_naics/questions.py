"""Human-reviewed TypeSafe questions and gate thresholds.

Full NAICS 2022 (the tree walk), the search-then-pick classifier, their hybrid, and the
spelling correction used by search. Thresholds are calibrated on the model pinned in
_jev/providers.yaml; each block below says how and when.
"""

# ---- Full NAICS 2022 (JEV-48): hierarchical beam search over the Census tree ------------
# The path score is the geometric mean of the chosen edge probabilities along the path (the
# TypeSafe hierarchical-classification pattern); PROB_FULL_PATH gates the final pick among the
# finalists. Same lines as the closed agent's calibrated ones, checked 2026-09-29 on jev-1.13.0
# over evals/full_naics.json (33) and full_naics_heldout.json (6), final recorded run: 36 right,
# 1 correct hold, 2 held (vet, car wash), 0 wrong. Wrong final picks reached p 0.63-0.67, so the
# 0.70 bar alone would not always stop them; the fit Noul does the work (wrong-industry fits
# <= 0.16; the closest correct fit, tattoo, was 0.49-0.57 across three recordings, so it sits
# on the 0.50 bar). Not yet swept by tools/calibrate.py, which covers only the closed agent.
FULL_BEAM_WIDTH = 3
PROB_FULL_PATH = 0.7
NOUL_FULL_UNDERSPECIFIED = 0.7
# Hold when Jev does not think the best industry describes the business at all.
NOUL_FULL_FIT_HOLD = 0.5

# ---- Search, then Jev picks (JEV-50) -------------------------------------------------------------
# Postgres full-text search (db.search, IDF-weighted) returns SEARCH_K candidates; Jev picks one
# of only those in one call, with a fit Noul per candidate.
# SEARCH_K: measured 2026-09-29 over the evals with a gold code, no model call: the right
# industry was in the top 10 for 31 of 32 dev and 6 of 6 held-out (top 5: 28 of 32; top 50: 32).
SEARCH_K = 10
# The three gates are the tree walk's lines above (same questions: the pick's probability, the fit
# Noul, the vagueness Noul), re-checked 2026-09-29 on jev-1.13.0 over the search eval (33 dev + 6
# held-out, search_eval.py): every right pick had p >= 0.96 and fit 0.75-0.98 (lowest: moving
# company); the one miss (the right industry was not in the results) leaned at p 0.99 with fit
# 0.07, so the fit Noul, not the probability, held it. Vagueness: the vague case 0.92, the rest
# <= 0.35. That held-out set informed SEARCH_K and the ranking (gate audit), so a fresh one with
# close competitors (evals/search_heldout.json, committed before its run) was measured once: 7 of
# 8 right, 0 wrong; the retail bakery split with commercial bakeries at p 0.49 and this bar held
# it. Right picks there: p >= 0.97, fit >= 0.92. A lone search result always holds (unmeasured).
# Not yet swept by tools/calibrate.py.
# The hybrid (JEV-53, hybrid.py) adds no line of its own: its second pick, over search's results plus
# the tree walk's new finalists (up to SEARCH_K + FULL_BEAM_WIDTH), is search's pick with these gates.
# In the dev spike (all 51 dev cases run over the union of 10-12 candidates, 2026-09-29, jev-1.13.0)
# right picks had p 0.88-1.00 and fit 0.65-0.98, none wrong. In the recorded evals the fallback asked the
# union pick once (insurtech, 13 candidates: 524210 at p 1.00, fit 0.85); the retail bakery fell back but
# the walk added nothing. The fit Noul on tree-added candidates rests on that one answer, so the union
# pick is lightly measured. Only an industry the walk added can be acted on (hybrid.py).
PROB_SEARCH_PICK = PROB_FULL_PATH
NOUL_SEARCH_FIT_HOLD = NOUL_FULL_FIT_HOLD
NOUL_SEARCH_UNDERSPECIFIED = NOUL_FULL_UNDERSPECIFIED

# ---- Jev off (classical.py): three classical experts and a unanimous vote, no model ------------------
# No model, so nothing here depends on the Jev pin. Calibrated 2026-12-14 on dev only, from the saved search
# results (no database, no key): evals/full_naics.json (33), messy_dev.json (18), and assist_dev.json (30;
# its 19 NEEDS_INFO, confusable, and mixed cases count as must-hold, its results saved to
# evals/search_candidates_assist.json). 61 of the 81 have a gold code.
# CLASSICAL_TREE_TEMPERATURE: the softmax temperature over a node's children's cosine similarities. The tree
# expert alone was right on 34 / 35 / 36 / 27 / 13 / 1 of the 61 at 0.02 / 0.03 / 0.05 / 0.08 / 0.12 / 0.2;
# a flat softmax makes the cheapest path the one through the fewest siblings, not the best match.
CLASSICAL_TREE_TEMPERATURE = 0.05
# A description needs CLASSICAL_MIN_SPECIFIC_WORDS words whose IDF over the 1,012 industries' text is at least
# CLASSICAL_SPECIFIC_IDF. At 2.5 every generic or revenue-only must-hold case had at most 2 ("Software",
# "Consulting", "We earn commissions", "Professional services for businesses") and every case with a gold
# code at least 3 (typo-vet: cat, dog, surgery). The gap is one word wide; a one-word description ("Plumber")
# always holds here, where the search method's lexicon and Jev would code it.
CLASSICAL_SPECIFIC_IDF = 2.5
CLASSICAL_MIN_SPECIFIC_WORDS = 3
# Jev off's reading of a word the Census text lacks (classical.read_abbreviations): a typed word of at least
# CLASSICAL_READ_MIN_CHARS letters is matched as a prefix of Census words (binary search), and Lesk overlap with the
# rest of the description picks the sense. Measured 2026-12-14 on the dev sets only (full_naics, messy_dev,
# assist_dev): wrong readings added 1-4 letters (sit->site, bid->bidets, mid->middies) and right ones 7-9
# (metro->metropolitan, rehab->rehabilitation, app->applications), so CLASSICAL_READ_MIN_GAIN = 5 sits in the
# gap. The one ambiguous case ("app" beside plumbing: apparatus 12.6 vs applications 11.0, ratio 1.14) and the
# one clear one ("app" for a software product: 9.2 vs 6.0, ratio 1.53) put CLASSICAL_READ_MARGIN at 1.5: few
# cases, so provisional. 3 letters is the shortest common abbreviation ("vet"); CLASSICAL_READ_MAX caps the words
# one sense adds (veterinary and veterinarians are one sense).
CLASSICAL_READ_MIN_CHARS = 3
CLASSICAL_READ_MIN_GAIN = 5
CLASSICAL_READ_MARGIN = 1.5
CLASSICAL_READ_MAX = 3
# Round 3 adds a spelling channel to the reading (classical.read_abbreviations): a typed word of at least
# CLASSICAL_SPELL_MIN_CHARS letters that the Census text lacks, is not an English word (web2), and no abbreviation
# explains is read as the Census word within CLASSICAL_SPELL_MAX_EDITS edits (one edit below 9 letters), by
# dynamic-programming edit distance. Chosen 2026-12-14 from the dev sets' typos ("clinc" is 5 letters; every typo
# 2 edits from its Census word is 9 letters or more: "vetrinary", "resturant", "vacinations", "conditoning"); at 8
# letters "espresso", a word the 1934 dictionary lacks, was read as "express". Checked on the ExioNAICS tune split;
# CALIBRATION.md, "Round 3".
CLASSICAL_SPELL_MIN_CHARS = 5
# A typed word that is itself an English word (web2) is read as an abbreviation only when its sense's Lesk overlap
# is at least CLASSICAL_READ_ENGLISH_SHARE of the description's specific-word IDF. Measured 2026-12-14 on the dev
# sets and the ExioNAICS tune split: the English words wrongly read ("fit", "his", "came", "character", "total",
# "super") all had a share of 0.40 or less; "vet" beside "small animals" had 1.00 and beside "horses" 0.50.
CLASSICAL_READ_ENGLISH_SHARE = 0.45
CLASSICAL_SPELL_MAX_EDITS = 2
# Jev off's fit check on the theme (classical.theme_words): semantic role labeling's split, done with a
# hand-written pattern. The theme is the description up to its first role word (for, to, with, at, in, ...): the
# activity and what it acts on, before the beneficiary, location, and manner. A unanimous pick whose Census text
# covers less than CLASSICAL_THEME_MIN_COVERAGE of the theme's specific-word IDF holds as misfit. Measured
# 2026-12-14 on the dev sets only: the 24 right unanimous picks covered 0.23-1.0 of their theme; conf-sw ("We
# make software" coded as insurance agencies) covered 0.0. The bar sits in that gap. The other wrong unanimous
# pick, cpa-office (0.20), is above it and stays the Census exclusion veto's: the two fit checks are complements.
CLASSICAL_THEME_MIN_COVERAGE = 0.1
# Three switches spiked 2026-12-14 on the dev sets (gold) and 1,000 ExioNAICS descriptions (rows 2,000-2,999 of
# experiments/classical/exio.py's split, labels noisy; CALIBRATION.md, "Jev off at scale"). On is 1.
# CLASSICAL_THEME_PREDICATES: find the theme after an activity predicate ("operates", "manufactures", "is a leading
# provider of") before the first role word. Dev unchanged (24 right, 0 wrong); ExioNAICS 68 -> 74 coded, 21 -> 27
# label matches (match rate 31% -> 36%). Kept on.
# CLASSICAL_SPLIT_VIEWS: the index and tree experts read only the theme, to decorrelate them from search. Dev 24 ->
# 20 right and 0 -> 1 wrong (with the predicate theme, 15 right): each expert lost more accuracy than the vote
# gained in independence. Off.
# CLASSICAL_HEAD_CHECK: a unanimous pick must cover the theme's head (last specific) word. Dev 24 -> 17 right with no
# wrong code removed. Off.
CLASSICAL_THEME_PREDICATES = 1
CLASSICAL_SPLIT_VIEWS = 0
CLASSICAL_HEAD_CHECK = 0
# The learned decision (a utility-based agent's P(right); classical.decide). A logistic regression on 19 features
# code computes, fitted 2026-12-14 on 1,072 rows (the dev sets, gold; the ExioNAICS tune split, labels) with L2 =
# CLASSICAL_DECISION_L2, chosen by 5-fold cross-validation (log-loss 0.461); experiments/classical/learn_decision.py
# re-derives the weights. CLASSICAL_DECISION = 1 acts when all three experts agree (as before) OR P(right) >=
# CLASSICAL_ACT_PROBABILITY, the fit vetoes still applying. The bar is the lowest the regression harness passes on
# the validation split (5,000): no dev code may become wrong. Round 1 (13 features) passed only at 0.65 (dev 24 right,
# 0 wrong; validation 156 label matches): its training rows are mostly long company profiles, so short vague text
# with one strong search hit looked confident. Round 2 added six features for how specific the text is and how much
# of it the candidate covers (top_score, max_idf, idf_mass, theme_n, oov_share, full_coverage) and passes at 0.60:
# dev 30 right, 0 wrong; validation 417 coded, 196 matches (47%). At 0.55 one dev case is coded wrong.
# CALIBRATION.md, "The learned decision".
CLASSICAL_DECISION = 1
CLASSICAL_ACT_PROBABILITY = 0.6
CLASSICAL_DECISION_L2 = 0.01
# Round 3 (CALIBRATION.md, "Round 3"): the reading gained guards and a spelling channel, which changed some features,
# so the weights were refit on the current pipeline. Gold dev rows have clean labels and the ExioNAICS rows noisy ones
# (about 30% wrong), so each gold row's log-loss counts CLASSICAL_DECISION_GOLD_WEIGHT times (a weighted loss, chosen
# with the bar on validation among 1, 3 and 5 under the harness rule): 3 at 0.60 gives dev 33 right, 0 wrong and
# validation 437 coded, 211 matches (48%); 1 passes at 0.60 with 202, 5 only at 0.65 with 203. Each refit moves a
# borderline dev case or two: with 72 gold rows the fit is sensitive, so every refit goes through the harness.
CLASSICAL_DECISION_GOLD_WEIGHT = 3
# Round 3's software veto (classical._act_on_decision), spiked behind this switch: hold when the text sells software
# (classical._SOFTWARE_CUES) but the candidate is not a software industry. CALIBRATION.md, "Round 3".
CLASSICAL_SOFTWARE_VETO = 0
# Single-expert runs (classify_classical(expert=...); modes classical_tree and classical_search): one classical
# expert alone acts when its own confidence clears its bar (and the theme and exclusion checks pass). Measured
# 2026-12-14 under the harness rule (no wrong dev code) on the dev sets, then read on the ExioNAICS validation split:
# the tree's path probability first passes at 0.25 (dev 2 right, 0 wrong; validation 89 coded, 22 label matches, 25%;
# at 0.20 dev has 3 wrong); search's score margin first passes at 0.55 (dev 2 right, 0 wrong; validation 19 coded, 14
# matches, 74%; at 0.50 dev has 1 wrong). Alone, each expert holds nearly everything: the vote and the learned check
# are what make Jev off code. CALIBRATION.md, "Single-expert runs".
CLASSICAL_TREE_ACT_PROBABILITY = 0.25
CLASSICAL_SEARCH_ACT_MARGIN = 0.55
CLASSICAL_DECISION_WEIGHTS: dict[str, float] = {
    "bias": -11.7936,
    "agree2": -0.0178,
    "agree3": 0.3164,
    "search_named": 0.0272,
    "index_named": 0.1425,
    "tree_named": 0.4453,
    "search_margin": 2.4331,
    "search_score": 4.1254,
    "index_share": 0.9716,
    "theme_coverage": 0.9542,
    "tree_p": -3.6652,
    "words": -4.228,
    "reading": 0.3891,
    "top_score": 1.5355,
    "max_idf": 1.2513,
    "idf_mass": 5.8249,
    "theme_n": 0.5898,
    "oov_share": 1.2332,
    "full_coverage": 3.1398,
}
# Jev off on Live assist orders its experts' pick-list by Go-with-Weighted-Majority (algorithms Module 12): every
# expert starts at weight 1 and is halved on each mistake over the dev cases with a gold code (full_naics, messy_dev,
# assist_dev: 61 cases), then normalised. Learned 2026-12-14; re-derived in round 3, when the reading changed what the
# experts read (search 0.9771 -> 0.9697): search's weight still dominates. The weights only order the broker's
# options; they never act. search_eval.learn_expert_weights re-derives them and a test checks they match (the critic
# is the deterministic evals, never a model).
CLASSICAL_EXPERT_WEIGHTS = {"search": 0.9697, "index": 0.0152, "tree": 0.0152}
# The Census-exclusion veto: hold when the description matches one of the agreed industry's own exclusions
# (classical.phrase_score) at this or more. Of the 26 unanimous dev picks, the 24 right ones matched an
# exclusion at most 5.93 (long-haul truckload vs 484122 less-than-truckload); the CPA firm, coded 541213 by
# all three, matched 541213's "non-CPAs providing accounting ... services" at 10.32. 8.0 sits in that gap,
# and rests on that one case. The other unanimous dev error ("software for insurance agencies" -> 524210,
# a must-hold) has no classical signal found (exclusion 0.32; Census-word coverage 0.28, inside the right
# picks' 0.16-0.82): keyword evidence cannot tell the customer from the activity. It is left as measured.
CLASSICAL_EXCLUSION_VETO = 8.0

# ---- Jev off, revision 2 (agents/retrieval.py): the retrievers and fusion, no model ----------------------
# Measured 2026-12-15 on ExioNAICS tune (1,000 company descriptions, noisy labels; a code matching any label counts)
# with experiments/classical/retrieval.py; dev, assist dev, and validation reported, not chosen on. The goal is
# recall@K: the gold code in the closed list. Search's own 10 hold it on 53.5% of tune.
# RETRIEVAL_DEPTH: how many industries each retriever returns. 50: the fused list is cut at RETRIEVAL_FUSED_K, so
# a retriever's list deeper than that adds nothing.
RETRIEVAL_DEPTH = 50
# RETRIEVAL_NB_ALPHA: the Naive Bayes classifier's Laplace smoothing. MRR 0.266 / 0.281 / 0.286 / 0.276 / 0.256 at
# 0.01 / 0.03 / 0.1 / 0.3 / 1.0. The classifier is not fused (it added about a point, within noise); it is kept as
# a ranker feature for phase 2.
RETRIEVAL_NB_ALPHA = 0.1
# RETRIEVAL_BEAM_WIDTH: the hierarchy retriever's beam (local beam search down the tree). Measured and rejected for
# fusion: recall@30 0.327 / 0.385 / 0.433 / 0.431 at width 10 / 20 / 50 / 100, against 0.689 for the vector
# retriever (every industry scored, no tree), and adding it lowered the fused recall. Kept for comparison runs.
RETRIEVAL_BEAM_WIDTH = 50
# RETRIEVAL_RRF_C: reciprocal rank fusion's constant, 1 / (c + rank). Search + index + vector: recall@50 0.763 at
# every c from 5 to 60, recall@30 0.714 throughout, MRR 0.334 / 0.332 / 0.329 / 0.329 / 0.328 at 5 / 10 / 20 /
# 30 / 60. Flat; 10 sits mid-plateau.
RETRIEVAL_RRF_C = 10
# RETRIEVAL_FUSED_K: the closed candidate list's length. Search + index + vector at c = 10: recall 0.554 / 0.679 /
# 0.714 / 0.741 / 0.763 at K 10 / 20 / 30 / 40 / 50 (any depth, all five retrievers: 0.825). 50 keeps the most; phase
# 2 (the ranker) re-measures whether a shorter list ranks better.
RETRIEVAL_FUSED_K = 50
# RANKER_WEIGHTS (agents/ranker.py): the ranker's logistic-regression weights, one per ranker.FEATURES entry (L2 on
# all but the bias). Refitted 2026-12-15 with the dense retriever in the fused list, on ExioNAICS tune (1,000 cases,
# 50,000 candidate rows; label: the candidate matches one of the row's labels) by experiments/classical/ranker.py; L2
# 1.0 has the lowest 5-fold CV log-loss (folds grouped by case; 0.07909 / 0.07907 / 0.07917 / 0.08063 at 0.1 / 1 /
# 10 / 100). Pick accuracy (the first candidate is right), CV on tune 0.257 against the fused order's 0.254; validation
# and dev: CALIBRATION.md, "Revision 2, the dense retriever".
RANKER_WEIGHTS: dict[str, float] = {
    "bias": -6.4417, "rr_fused": 0.1162, "rr_search": 0.5966, "rr_index": -0.2298, "rr_vector": 0.5546,
    "rr_dense": 0.9097, "rel_search": -0.1078, "rel_index": 0.8401, "rel_vector": -0.0337, "rel_dense": 2.2202,
    "retrievers": 0.9275, "classifier": 0.0876, "rr_classifier": 0.043, "sibling_contrast": 0.68, "group_mass": 1.3786,
    "sector_mass": -0.0461, "theme_coverage": 0.4624, "exclusion": 0.2218,
}

# CODER_WEIGHTS and CODER_ACT_PROBABILITY (agents/coder.py): the coder's confidence model (a logistic regression
# over agents.coder.CONFIDENCE_FEATURES) and its act bar. Refitted 2026-12-15 with the dense retriever by
# experiments/classical/coder.py on ExioNAICS tune (1,000) and the dev sets (72 past the vagueness gate, weighted
# CLASSICAL_DECISION_GOLD_WEIGHT); L2 0.1 by 5-fold CV log-loss (0.5391 / 0.539 / 0.541 / 0.5531 at 0.01 / 0.1 / 1 /
# 10). The bar serves the comparison run (classical_flow), not Jev off's decision: at 0.5 the dev sets' cross-fitted
# outcome is 45 right, 0 wrong codes, 5 must-hold cases coded; validation 765 coded, 425 label matches (56%), against
# the panel's 438 and 212. Nothing is coded on dev only from 0.85 (13 right) (CALIBRATION.md, "Revision 2, the dense
# retriever").
CODER_WEIGHTS: dict[str, float] = {
    "bias": -2.2588, "rank_logit": -3.5732, "margin": 0.1538, "share": 6.6049, "first_in": 0.3829,
    "retrievers": -0.1166,
    "theme_coverage": 0.5239, "exclusion": -0.2584, "words": -2.4405, "max_idf": -1.1427, "idf_mass": 2.2416,
    "coverage": 2.4637, "entropy": -1.2625, "sectors": 0.5574,
}
CODER_ACT_PROBABILITY = 0.5

# ---- Spelling (JEV-52): code corrects typed words before search; no model call ---------------------
# A word that is not in the Census text is corrected to the Census word with the fewest edits (at most
# SPELL_MAX_EDITS, Levenshtein), then the highest trigram similarity (at least SPELL_MIN_SIMILARITY).
# The corrected word counts at SPELL_WEIGHT of a typed word's weight, and the typed words stay in.
# Measured 2026-09-29 on the Census vocabulary (10,313 words) with the JEV-52 dev typos: real
# typos scored 0.44-0.75 at one edit ("clinc" -> clinic 0.44, "comercial" -> commercial 0.75);
# non-typos the Census lacks: "saas" 0.33, "doordash" -> door (4 edits), "kubernetes" 0.21. The
# known false friend, "meditation" -> mediation (1 edit, 0.62), is why a correction is down-weighted
# rather than trusted.
# Weights swept 2026-09-29 (gate audit) on dev only, by search recall of the gold (no model call):
# evals/full_naics.json + messy_dev.json, 50 cases with a gold code. Top 10 / mean reciprocal rank:
#   spell 0.25 / 0.5 / 1.0 at term 0.25:  50 / 0.760,  50 / 0.773,  50 / 0.793
#   term  0 / 0.25 / 0.5 / 1.0 at spell 0.5:  49 / 0.751,  50 / 0.773,  50 / 0.774,  50 / 0.743
# TERM_WEIGHT 1.0 pushed the incidental-term cases down (ranks 3, 3, 5: an app-booked plumber, a
# farm owner's podcast); 0.25 keeps all six at rank 1, and 0 loses the SaaS case. SPELL_WEIGHT 1.0
# scores a little higher on dev (MRR +0.02, same top 10), but its false friends ("seeing" -> seeding,
# "taco" -> tack) are rare in dev: 0.5 is kept as a margin against them, at that measured cost.
SPELL_MIN_SIMILARITY = 0.4
SPELL_MAX_EDITS = 2
SPELL_WEIGHT = 0.5
# A listed modern term (data/naics_terms.json, JEV-52) adds its Census wording at TERM_WEIGHT of a
# typed word: enough to find the industry the term names, not so much that an incidental mention
# ("we also host a podcast") outranks the business. Swept with SPELL_WEIGHT above.
TERM_WEIGHT = 0.25
# Which words are spelling candidates: typed words of SPELL_MIN_WORD to SPELL_MAX_WORD letters (a
# 3-letter word has too few trigrams to correct safely; Postgres levenshtein refuses over 255, and no
# typo is 40 letters long); the Census vocabulary keeps words of VOCAB_MIN_WORD letters or more.
SPELL_MIN_WORD = 4
SPELL_MAX_WORD = 40
VOCAB_MIN_WORD = 3

# ---- Real-time assist (assist.py): completeness checks as a broker types ---------------------------
# Asked together with the tree walk's first level (the sector Choice and its vagueness Noul) in one call.
# A check under its bar decides the status and the one tooltip shown (assist.py); none is a pick.
# Measured 2026-10-05 on jev-1.13.0 over evals/assist_dev.json (30 synthetic cases, recorded in
# transcripts/naics-assist.json): operations text, revenue/fee/funding-only cases 0.04-0.22 vs every other
# case 0.74-0.99; specific activity, generic one-word cases 0.03-0.17 vs clear cases 0.72-0.98 (mixed
# 0.64-0.79); one main activity, mixed cases 0.07-0.08 vs clear 0.69-0.97 (the three-part IT advisory case
# 0.47, which then fell to its pick-list anyway); customers stated 0.79-0.98 vs not stated 0.04-0.37, but
# "for shippers" read 0.34, so the customers check only picks a tooltip, never a status. 0.5 sits in each
# gap. Of the 11 clear cases 8 were coded, all right; car wash and vet held in the walk (PARTIAL), and one
# SaaS case failed closed on a malformed level answer (ERROR). Not yet checked on a held-out set.
NOUL_ASSIST_OPERATIONS = 0.5
NOUL_ASSIST_ACTIVITY = 0.5
NOUL_ASSIST_CUSTOMERS = 0.5
NOUL_ASSIST_SINGLE = 0.5
ASSIST_CONFIG_VERSION = "2026-10-05"
ASSIST_QUESTIONS = {
    "assist_operations_text": (
        "Does `ops_description` describe what the business does? Answer false if it only names a revenue amount, "
        "a fee type, a funding detail, or how the business is paid, or is unrelated text.",
        "Yes: it describes what the business does.",
        "No: it is only revenue, fees, funding, payment, or unrelated text."),
    "assist_states_activity": (
        "Does `ops_description` say what the business does or sells specifically enough to identify its industry? "
        "'Sells subscription software that schedules dental appointments' is specific. 'Software', 'services', "
        "'sales', 'consulting', or 'e-commerce' alone are not.",
        "Yes: the activity is specific enough to identify the industry.",
        "No: the activity is too general to identify the industry."),
    "assist_states_customers": (
        "Does `ops_description` say who the business's customers are, for example consumers, small businesses, "
        "hospitals, law firms, or government agencies?",
        "Yes: it says who the customers are.",
        "No: it does not say who the customers are."),
    "assist_single_activity": (
        "Does `ops_description` describe one main business activity, or say which activity is the main one? "
        "Answer false if it lists several unrelated activities without saying which is the main one.",
        "Yes: one main activity is clear.",
        "No: several unrelated activities and no main one."),
}
ASSIST_DELIVERY = {
    "own_software_product": "Licenses or subscribes customers to software or an app the business owns",
    "custom_work_per_client": "Builds, designs, or advises to each client's specification",
    "ongoing_managed_service": "Operates or monitors systems or processes for clients on an ongoing basis",
    "makes_physical_goods": "Manufactures or produces physical products",
    "resells_to_businesses": "Buys and resells goods to other businesses",
    "sells_to_consumers": "Sells goods directly to consumers",
    "in_person_service": "Performs a service in person, for example repairs, cleaning, care, or food service",
    "not_stated": "The description does not say how it is delivered",
}

# ---- Refine (refine.py): a wide pick over every industry, then a verify step -----------------------
# PROVISIONAL until the spike on the dev sets is recorded (CALIBRATION.md).
# REFINE_CHOICE_MAX: the API allows 255 options per Choice; each wide Choice holds whole sector groups.
REFINE_CHOICE_MAX = 240
# The short profile of each industry in the wide pick: its title and up to REFINE_SHORT_TERMS Census index
# entries, cut at REFINE_SHORT_CHARS. Every wide call carries all 1,012, so this sets its input tokens.
REFINE_SHORT_TERMS = 3
REFINE_SHORT_CHARS = 120
# How many of the wide pick's best industries the verify step judges.
REFINE_TOP_K = 4
# scoreb: how many of each block's own best industries the verify step judges (5 blocks, so up to 10).
REFINE_PER_BLOCK = 2
# A wide block that is malformed only holds the case when its groups carry at least this much of the group
# pick (provisional: set from the one E9 dev error, a mining/utilities block on an insurance description).
REFINE_BLOCK_MASS_MIN = 0.05
# cascadeb (E12): the Census boundary text shown for each verified candidate, at most this many items of each kind
# (what the industry is not, what belongs to it), each cut to this many characters. PROVISIONAL: sized so a
# candidate profile stays under about 1,000 characters; not tuned.
REFINE_BOUNDARY_ITEMS = 4
REFINE_BOUNDARY_CHARS = 120
# The short-text gate of /v1/refine/assist (E15). 1: only blank text is too short. The three-word rule stopped all
# 34 single- and two-word cases on the blind short/modern set (plumber, dentist, winery, SaaS), which the assist
# checks (operations, specific activity) handle: they held 11 of 12 must-hold cases. PROVISIONAL.
REFINE_MIN_WORDS = 1
# A recognised lexicon term adds its Census wording for Jev only to a description of at most this many words; in a
# longer one the user's own words are enough, and the added wording once made a soybean farm that mentions a
# podcast read as two activities (E15). Recognition is never limited. PROVISIONAL, a round number not tuned.
REFINE_EXPAND_MAX_WORDS = 6
