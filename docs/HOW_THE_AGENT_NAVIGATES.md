# How the agent navigates: the visuals, and what classical code can do without a model

This page explains the pictures the app draws for every result, and what they show about AI agent design: one
PEAS agent, written in code, with a single slot that a model can fill or classical algorithms can fill instead.
Every number in the screenshots is real output from the running app (`docker compose up`, the **Jev off**
buttons); nothing here is a mock-up.

- [The one idea](#the-one-idea-the-same-agent-one-swappable-slot)
- [The Learn tab](#the-learn-tab-the-same-agent-two-ways-to-decide)
- [Visual 1: how the agent decided](#visual-1-how-the-agent-decided-both-tabs)
- [Visual 2: how the tree search navigated](#visual-2-how-the-tree-search-navigated-jev-off)
- [The Jev off pipeline](#the-jev-off-pipeline-start-to-finish)
- [Worked example: a wrong answer, caught](#worked-example-a-wrong-answer-caught-and-recovered)
- [The algorithms, and where they come from](#the-algorithms-and-where-they-come-from)
- [What it can and cannot do](#what-it-can-and-cannot-do-measured)

## The one idea: the same agent, one swappable slot

![The same PEAS agent: environment, sensors, decide, gates, actuator; Decide filled by Jev or by three classical experts](diagrams/08-how-agents-navigate.png)

The classifier is a PEAS agent (performance, environment, actuators, sensors; see [PEAS.md](../PEAS.md)). Code
owns the sensors (search, spelling, the Census index), the gates (is it vague, do the answers agree, does the
answer fit) and the actuators (act with a code, or hold for a person). One component, **Decide**, picks from a
closed list of real industries that code built. With Jev on, Jev fills it. With **Jev off**, three classical
experts vote instead, and no model runs at all. Everything else is the same code either way, which is the point:
the agent's safety comes from its design, and a model is one way, not the only way, to fill the decision.

## The Learn tab: the same agent, two ways to decide

The page's third tab teaches what the rest of the page shows. Everything on it is computed from real responses or
taken from the measurements, with no mock-ups.

1. **The agent.** The PEAS parts as buttons. Each says what the part is, why it is code or the one swappable slot,
   where it lives in the code, and what it did on the last side-by-side run. Below, the five AI agent architectures
   (simple reflex, model-based reflex, goal-based, utility-based, learning), each with the real agents here that use
   it, from revision 1 and from the flow.
2. **Side by side.** One description runs twice, through Jev on (Search + Jev pick) and through Jev off (the panel,
   or the flow), drawn as two strips. Lines computed from the two responses say whether both decided over the same
   candidates, who acted, and, on a page example, who was right. Five guided steps each teach one thing: the loop
   end to end, siblings, what a business does against what it handles, modern words and software sold to an
   industry, and holding as an answer. Typed text runs too; Jev's side then needs the API to have a key.
3. **What the measurements show.** Six lesson cards, each a claim with its numbers and the doc they come from (a test
   checks every number against that doc).

![The Learn tab's side by side: a long-haul trucking example; Jev codes 484121, the flow ranks 484110 first and its own gate holds it](media/learn-side-by-side.png)

| The agent, and the five architectures | What the measurements show |
|---|---|
| ![The PEAS parts as buttons, the Decide slot explained, and the five architectures with their agents](media/learn-the-agent.png) | ![Six lesson cards, each a measured claim and its source](media/learn-lessons.png) |

## Jev on or off, and Run all

![Every run is the same PEAS agent: Jev on's three runs and Jev off's four, each filling the one slot](diagrams/09-every-run-one-agent.png)

Both tabs have a **Jev on / Jev off** toggle; it offers only the runs of that kind. With Jev off, every run is a
classical agent with its own PEAS spec (`backend/agents/classical/`), labelled by its architecture: on Classify the
**panel · utility** (it consults the search, index, and tree-walk agents, then acts when they agree or the expected
utility of acting beats holding), the **tree-walk agent · goal-based** (uniform-cost search alone), and the **search
agent · simple reflex**; on Live assist the **assist agent · model-based reflex**. Each sits beside its Jev
counterpart: search + tree fallback, search + Jev pick, and Jev's tree walk. A **"The classical agents (PEAS)"**
panel lists every agent's goal, architecture, algorithm, performance measure, sensors, and actuators (and the
tree-walk agent's search problem), from `GET /v1/agents`; the strip's Decide box names the agent that decided and,
for the panel, EU(act) against EU(hold). **Run all** runs all six on one description and lists them side by side, with how
many agree and how many of those needed no model.

Run all follows the toggle: with Jev off it runs only the three no-model runs, so Jev is never called. A hold shows
the code the run had picked ("Hold: low probability · its pick 541940"), and on a picked example a "vs answer" column
says whether that pick was right. Across the 33 examples, search alone held 20 right picks and the classical tree
walk 22, while search + Jev pick, reading the same candidates, coded 32 right: the gap is the decision, not the search
(CALIBRATION.md, "Run all on the 33 examples").

How you know Jev was not used: every result carries a badge read from the reply itself, the count of model calls it
made and the model it names. **"No model: 0 calls"** (green) or **"Jev: 5 calls"** (blue). The no-model runs never
create a Jev client, and tests fail if one tries.

## Visual 1: how the agent decided (both tabs)

![How the agent decided: Environment, Sensors, Decide (three classical experts vote, 0 model calls), Gates all passed, Actuator act 541940](media/jev-off-agent-strip.png)

Every result, on Classify and on Live assist, draws the loop as five boxes, filled only from the API response.

| Box | What it shows | Who owns it |
|---|---|---|
| Environment | the broker's description | the world |
| Sensors | what code read: search candidates, Census index, the tree, the specific words, and any abbreviation it read (here "vet" read as veterinary) | code |
| **Decide** | dashed, the one swappable slot. Jev on (blue): "Jev picks from the closed list", with its probability and calls. Jev off (green): each expert's vote and "0 model calls" | Jev, or classical code |
| Gates | each check, in the order code runs it: ✓ passed, ✗ held here, – not reached | code |
| Actuator | act with a code, ask the pick-list question, or hold for a person | code |

A hold explains itself: the ✗ marks the exact check that stopped it, and the checks after it are greyed as not
reached. With Jev on, the API does not report the order Jev's gates ran in, so a hold there marks only the gate
that fired and claims nothing about the others.

**Explain.** The strip's **Explain** button adds, to each box, what that part of a PEAS agent is and why it is code
or the one swappable slot, and to each gate the failure it prevents ("a service error becomes a hold, not a
guess"). The agents panel gives each agent's AIMA architecture in a sentence. The words are fixed copy
(`frontend/js/glossary.js`); the numbers on the strip are still only the response's own.

![How the agent decided, with Explain on: the flow coding a long-haul truckload description, each box with what it is and why, each gate with the failure it prevents](media/jev-off-flow-explain.png)

## The flow (Jev off, revision 2): agents as nodes

**Flow · retrieve, rank, code** (`mode: "classical_flow"`) runs Jev off as a cooperative pipeline of agents, each
its own PEAS spec, wired by `backend/agents/classical/pipeline.yaml`: the reader; four retrievers in parallel
(search, the Census index, every industry's text by TF-IDF cosine, and its meaning by local static embeddings);
fusion into one closed list; a learned ranker; and a coder that acts on its own learned confidence or holds with the
ranker's shortlist. Its Decide box shows the ranker's top three and the coder's P(right) and expected utilities; a
second view, **How the flow ranked the candidates**, lists each node with its time and the ranked candidates with
the features that moved each. On the 33 examples it codes 26 right and none wrong (the panel 16, Jev 32). It is a
comparison run: it still codes some descriptions that should be held, so the panel decides Jev off
(docs/CLASSICAL_AGENTS_PEAS.md; CALIBRATION.md, "Revision 2, the dense retriever").

![The flow as agents in nodes, and the learning agent that improves it](diagrams/10-jev-off-flow.png)

![How the flow ranked the candidates: each node with its time, then the candidates by P(right), with the features that moved each](media/jev-off-flow-ranking.png)

Run all with Jev off, on the same description: the three revision 1 runs found the right code and held it (the
panel and the tree-walk agent on a Census exclusion that word overlap misreads, the search agent on a score margin);
the flow coded it.

![Run all with Jev off: four no-model runs side by side](media/jev-off-run-all.png)

The agents panel shows every classical agent's PEAS spec, in two groups: revision 1 (the panel decides) and the
flow's nodes.

![The classical agents panel: revision 1's agents and the flow's, each with its goal, architecture, algorithm, and measure](media/jev-off-agents-panel.png)

## Visual 2: how the tree search navigated (Jev off)

![How the tree search navigated: level by level from the 20 sectors to 541940 Veterinary Services, expanding 5 of 2,126 nodes](media/jev-off-tree-search.png)

The tree expert is a **uniform-cost (best-first) search** down the NAICS tree, the same algorithm as Dijkstra's
shortest path. Each node is a TF-IDF vector of its subtree's Census text; a child's bar is its similarity to the
description, softmaxed over its siblings, and the cost of an edge is `-log` of that. The search always expands
the cheapest open node next, so the first industry it reaches is the most probable path in the whole tree (a
test checks that against all 1,012 industries). For "vet services for small animals" it expanded **5 of the
2,126 nodes**. The view is drawn like Jev's own tree walk, so the two can be compared level by level.

It also shows where classical search goes wrong. On a cabinet shop that "builds cabinets and sells them to
homeowners", level 1 scores Retail Trade at 18% and Manufacturing does not reach the top five, so the tree expert
ends in building-material dealers; the pick-list ("do you make, or resell?") is what recovers it.

## The Jev off pipeline, start to finish

![Jev off pipeline: read abbreviations, the vagueness gate, three experts, the unanimous vote, the theme check, the exclusion veto, and the Live assist pick-lists](diagrams/07-jev-off-method.png)

## Worked example: a wrong answer, caught and recovered

![Live assist, Jev off: "install hvac for residential houses"; all three experts chose 721310, the theme check held it, and the pick-list offers 238220](media/jev-off-assist-hvac.png)

"install hvac for residential houses". Jev coded it 238220 (Plumbing, Heating, and Air-Conditioning Contractors).
Jev off, before the theme check, coded it **721310 Rooming and Boarding Houses**, with all three experts agreeing.

Why: every expert counts word overlap. "hvac" is the most specific word (IDF 6.2), but "residential" and
"houses" (3.4 and 3.2) together outweigh it, and rooming *houses* matches both. The experts read the same words,
so they make the same mistake together, and a unanimous vote cannot catch an error all three share.

What was missing is what Jev's fit check supplies: does the answer describe *what the business does*? The
classical counterpart comes from **semantic role labeling**: split the description into its theme (the activity
and what it acts on, "install hvac") and its modifier roles (the beneficiary or location, "for residential
houses"). The answer must cover the theme. Rooming houses' Census text has neither "install" nor "hvac"
(coverage 0%), so the agent holds; on Live assist it offers the candidates from its closed list that do cover the
theme, and the HVAC contractor (coverage 100%) is the one. The screenshot shows the whole chain: the votes, ✗ on
"It covers what the business does ("install hvac")", and the pick-list.

## The algorithms, and where they come from

Every piece is a textbook algorithm from the course notes this project drew on (algorithms, NLP, AI agents):

| Step | Algorithm | Source |
|---|---|---|
| Find candidates | inverted-index full-text search, IDF-weighted (Postgres) | information retrieval |
| Read "vet", "pharma", "rehab" | binary search over the sorted Census vocabulary for prefix matches; the **Lesk algorithm** picks the sense whose industries share the description's other words | algos Module 4; NLP word-sense disambiguation |
| Read "vetrinary", "clinc" | **edit distance** by dynamic programming, never "correcting" a word in a public-domain English dictionary or a compound of two of them; names and company boilerplate skipped | algos Module 8; NLP M2-M3 (noisy channel, segmentation), M14 (names) |
| Software sold to an industry | a fixed Live assist question ("your own software, or the service yourselves?") when the text sells software but the experts named the customers' industry | ai_agents (code-owned actuators) |
| Too vague? | count of specific words, by IDF | NLP vector-space semantics (M4) |
| Index expert | coverage of Census index entries, as a person codes by hand | the Census's own method |
| Tree expert | uniform-cost search (Dijkstra) over TF-IDF cosine similarity | algos Modules 5 and 9; NLP M4 |
| Combine the experts | Go-with-Majority, at its strict (unanimous) end | algos Module 12 |
| Decide when they split | logistic regression with L2 shrinkage, chosen by 5-fold cross-validation; a utility-style bar on P(right) | ML notes (classification, resampling, regularization); ai_agents 05 |
| Keep improving safely | regression harness: tune / validation / sealed splits, bootstrap intervals | ML notes (resampling); learning agents (a deterministic critic) |
| Order a pick-list | Go-with-Weighted-Majority: weights halved on each mistake over the dev evals (search 0.98, tree 0.02, index 0.01) | algos Module 12; learning agents (the critic is the deterministic evals) |
| Does it fit? | theme coverage from a hand-written semantic-role pattern; the Census exclusion veto | NLP semantic role labeling (M14) |
| Hold, or ask | code-owned actuators; a hold is never a model's choice | AI agents: PEAS, model-based reflex agents |

## What it can and cannot do (measured)

This table is the panel, Jev off's decider; the flow's numbers are in the section above and in CALIBRATION.md,
"Revision 2". Measured on the dev sets the rules were set on (CALIBRATION.md, "Jev off" and "Jev off refinements"):

| | Jev off now | Jev off at first | With Jev (replayed) |
|---|---|---|---|
| Classify, dev sets (81) | 33 right, 20 correct holds, 28 held, 0 wrong | 24 right, 1 wrong | hybrid on dev and messy dev (51): 50 right, 1 correct hold, 0 wrong |
| Live assist, assist dev set (30) | **9 coded right**, 2 on a pick-list offering the right code, 0 wrong | 7 coded right, 1 wrong | 8 coded right, 0 wrong |
| Model calls | **0** | 0 | 1 to about 7 |
| **Blind refine_v2, Classify (119)** | **28 right, 4 wrong**, 15 correct holds | 22 right, 8 wrong | not run (blocked on credits) |
| **Blind refine_techenabled (48)** | 8 right, 5 wrong; Live assist's software question offers the right code in 19 | 7 right, 6 wrong | assist 43 right, 1 wrong |
| **Blind refine_shortmodern (72)** | 15 right, 0 wrong, 12 correct holds | 8 right, 0 wrong | assist 43 right, 4 wrong |
| **Blind ExioNAICS, 2,000 real company profiles** | 145 coded (7%), 36% match a label (before the learned check) | 138 coded, 38% | assist 1,138 coded (57%), 51% match |
| **Blind ExioNAICS, sealed 5,669** (round 2) | 441 coded (7.8%), **178 match a label** (40%, 95% CI 36-45%) | unanimous vote: 370 coded, 139 match | not run |
| **ExioNAICS, the 2,000 Jev ran on** (round 3's sealed) | 184 coded (9.2%), **71 match** (39%) | first version 145 coded, 52 match | assist 1,138 coded, 579 match |

- **Safe by holding.** The design keeps errors out by holding when its evidence is thin; it holds far more
  descriptions than Jev, and on the earlier held-out run it coded about a quarter of what the hybrid coded.
- **General, not tuned to an example.** No rule names a word or an industry. The reading, the theme check, and
  the pick-lists were each set on the dev sets and checked against every dev case, and none moved a right
  answer.
- **On blind data it is weaker than the dev sets suggest.** On the frozen refine_v2 set (119 descriptions Jev off
  was never tuned on, run once) it coded 22 of 104 gold cases right and **5 wrong** (81% precision); the
  refinements cut its wrong codes from 8 to 5 without changing coverage. Three of the five are software sold to an
  industry coded as that industry; short descriptions coded 0 of 18; the reading misfired on ordinary words ("see"
  as seedlings). CALIBRATION.md, "Jev off on the frozen refine_v2 set".
- **Limits a model does not have.** It reads only prefix abbreviations ("vet", not "accting" or "biz"); its theme
  is a pattern, not a parse; and when the right industry is not in the closed list, it can only hold or ask.

**At scale.** Because Jev off makes no model call, it was also run on the public ExioNAICS dataset from Hugging Face
(13,669 real company descriptions; CALIBRATION.md, "Jev off at scale"). Two more ideas from the course notes were
tried there and measured as negatives: decorrelating the experts by giving each a different view of the text
(each lost more accuracy than the vote gained) and requiring the answer to cover the theme's head noun (it held
right answers and removed no wrong one).

**A little machine learning, still no model.** Most real descriptions hold because the three experts disagree,
even though one of them often names the right code. So the decision also has a learned check: a logistic
regression (classical statistics, from the ML notes) over a dozen numbers code computes, trained on the evals, that
gives the candidate a P(right). Code acts when all three agree, or when that P clears 0.60; the strip shows the P
in the Decide box and in the vote gate. A regression harness (`experiments/classical/regress.py`) checks every
change against the dev sets and 6,000 ExioNAICS rows before it is kept. In round 1 it held the bar at 0.65, because
lower bars coded three clean dev cases wrong ("We help businesses...", a misspelled vet clinic, revenue-only text).
Round 2 added features for how specific the text is (total and rarest word specificity, search's absolute score,
misspellings); the harness then passed 0.60, and on the sealed split the learned check finds 178 label matches
against the unanimous vote's 139, with no new wrong code on any gold-labelled set. Round 3 taught the reading to
handle real text (a public-domain dictionary, a spelling channel, names and boilerplate left alone) and weighted the
clean gold labels above the noisy ones when fitting; on the 2,000 profiles Jev ran on, Jev off now finds 71 label
matches against its first version's 52. CALIBRATION.md, "The learned
decision and the regression harness".

Where Jev helps is exactly the judgment these rules approximate: knowing "vet", reading roles from any phrasing,
and acting on far more descriptions with no wrong codes.
