# The page as a teaching tool: PEAS, AI agents, and where a model belongs (design for review)

**Status: approved 2026-12-15 with the recommendations (a third tab; the panel by default in the side-by-side view,
with a switch to the flow; typed text shows the Jev side as needing a key). All four phases are built: L1 (the
glossary, Explain on the strip and the agent cards), L2 and L3 (the Learn tab: the agent, side by side, the lessons,
the guided examples; `frontend/js/learn.js`, `learn-view.js`), and L4 (docs/HOW_THE_AGENT_NAVIGATES.md, "The Learn
tab", and the README). One change from the plan: guided step 5 is the generic "We help businesses" page example (a
correct hold) rather than a mixed business, which has no recorded Jev answer.**

## Goal

A visitor should leave able to say, from what they saw run:

1. **What a PEAS agent is**: performance, environment, actuators, sensors, and which parts are code.
2. **What the AI agent architectures are** (AIMA's five), with a real agent of each kind doing real work.
3. **What a model adds, and what it must not replace**: the same agent with its judgment slot filled by Jev or by
   classical agents; the design gives the safety, the model gives the judgment that makes acting safe; a one-shot
   prompt in place of the design gives all of that up (docs/WHY_PEAS_AND_WHERE_THE_MODEL_GOES.md).

The page already draws most of this (the PEAS strip, Run all, the tree search, the flow's ranking, the agents panel).
What it lacks is the *teaching*: what each part is called and why it is there, the two sides placed next to each
other, and the lesson drawn from the numbers.

## Rules (unchanged from the page today)

- **Every number comes from a response or from CALIBRATION.md**; nothing is mocked. Text the page explains is fixed
  copy in a JS module, rendered with `textContent` only.
- **No new model calls for teaching.** The lessons use the existing endpoints; Jev runs answer from recordings on the
  page's examples, and say so when a key would be needed.
- **Classify and Live assist stay as they are** for people who use the tool; teaching is a layer and a tab.

## Design

### 1. "Explain" on every strip (layer)

A toggle on the **How the agent decided** card. On, each box shows a one-line definition and a "why it is code" or
"why it is the swappable slot" note; each gate names the failure it prevents (a closed list prevents invented
codes, fail-closed gates turn a bad answer into a hold). Definitions come from a glossary module
(`frontend/js/glossary.js`: PEAS terms, the five architectures, closed list, gate, calibrated probability, hold,
critic), each linked to PEAS.md or the AI agents notes' concept.

### 2. A new tab, **Learn**, with three sections

**2a. The agent.** The PEAS diagram as a live, clickable figure: environment, sensors, decide, gates, actuators.
Clicking a part shows what it is, the code that implements it (file path), and its value on the last result (the
candidates the sensors found, the gate that held). Below it, the agents panel's two groups as cards, each tagged
with its AIMA architecture; clicking one highlights where it sits in the flow (a retriever in the parallel stage,
the ranker, the coder; the panel's three experts and their vote).

**2b. Side by side: the same agent, two ways to decide.** One description (the guided examples below, or typed),
two strips aligned box by box: **Jev on** (Search + Jev pick) and **Jev off** (the flow, or the panel). Only the
Decide box and the outcome may differ, and the page marks exactly that: "same candidates", "same gates", "decided
differently". A line computed from the two responses says what the model added: "Both found 484121 among the same
10 candidates. Jev off held it (the exclusion check matched 'less than truckload'); Jev coded it at P 1.00." When
both agree, it says that too.

**2c. Lessons, from the measurements.** Short cards, each one claim with its number and where it was measured:

- *The design finds the answer*: the correct code is in search's candidates for all 50 dev cases with a code.
- *The model judges it*: same 10 candidates, Jev 32 of 33, the classical search agent 1 (20 held with the right pick).
- *Classical code is safe because it holds*: 0 wrong codes on dev from the panel; it codes 9% of real profiles.
- *A model belongs in a slot, not in place of the design*: what a one-shot "return the NAICS code" prompt loses,
  each item linked to where the page shows the design doing it (the closed list in Sensors, the gates, the hold).
- *Where a person fits*: the learning agent's problem generator, the labelling batch, the critic.

### 3. Guided examples

Five steps, each a real example from `/v1/evals` with a recorded Jev answer, chosen to teach one thing:

| Step | Example | Teaches |
|---|---|---|
| 1 | a veterinary clinic | the loop end to end; both sides agree |
| 2 | long-haul truckload trucking | siblings, and a word-overlap check that cannot read "less than" |
| 3 | "B2B SaaS" | sensors that read modern words before anything decides |
| 4 | "We help businesses. Call us for more information." | holding is a correct answer; the gate that does it |
| 5 | a mixed business (bakery, landscaping, accounting) | why "none of these" is a hold code owns, never an option |

Each step runs the side-by-side view and shows the lesson card it illustrates.

## Phases (each a PR: tests first, the page's UAT passing, docs updated)

| Phase | Builds | Done when |
|---|---|---|
| L1 | the glossary module and Explain on the strip | node tests for every term and box; UAT screenshot |
| L2 | the Learn tab: 2a (the agent) and 2b (side by side) | the comparison line is computed from two real responses, tested on recorded examples |
| L3 | 2c lessons and 3 guided examples | every number on a card is checked against CALIBRATION.md by a test |
| L4 | docs: HOW_THE_AGENT_NAVIGATES.md rewritten around the tab, README screenshots | docs tests pass |

## Open questions

1. **Learn as a tab, or the page's landing view?** Recommended: a third tab, so the tool stays the default.
2. **Which Jev-off run in the side-by-side view**: the flow (more capable, the current comparison run) or the panel
   (Jev off's decider today)? Recommended: the panel by default with a switch to the flow, so the comparison is with
   what Jev off actually decides.
3. **Typed text in the side-by-side view** needs a key for the Jev side (recordings cover only the examples). Show
   the Jev side as "needs a key" (recommended), or limit the view to the examples?
