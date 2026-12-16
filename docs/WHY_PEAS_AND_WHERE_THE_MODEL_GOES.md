# Why the PEAS design matters, and where a model belongs

This repo runs one controlled experiment. The agent is fixed: the same sensors, the same closed list of candidates,
the same gates, the same code-owned hold. Only one slot changes, the action-selection judgment. With **Jev on**, a
decision model (TypeSafe Jev) fills it. With **Jev off**, classical agents fill it: search, the Census index, tree
search, a learned ranker, a utility-based coder, with no model at all. Whatever differs between the two is what the
model adds; whatever they share is what the design gives. Every number below is measured in this repo (CALIBRATION.md
has each one and how it was run).

![Every run is the same PEAS agent: Jev on's three runs and Jev off's four, each filling the one slot](diagrams/09-every-run-one-agent.png)

## What the experiment shows

**1. Finding the answer is the design's job, and the design does it.** On the dev sets the correct code is among
search's ten candidates for all 50 cases with a code. Code built that list: full-text search over the Census text,
spelling, modern terms. No model was needed to get the right answer onto the table.

**2. Judging between candidates is where the model adds the most.** Two runs read the *same* ten candidates from the
same code; only the decision differs.

| On the 33 page examples | Right | Wrong | Held, its pick right |
|---|---|---|---|
| Search + Jev pick (Jev decides) | 32 | 0 | 0 |
| Search agent alone (code decides) | 1 | 0 | 20 |
| Panel: three classical agents vote | 16 | 0 | 6 |
| Flow: retrieve, rank, code (classical, revision 2) | 26 | 0 | 3 |

The classical runs usually *found* the right code: they held it, because their confidence could not be trusted. Jev's
judgment, between candidates code had already found, turns those holds into codes.

**3. A worked case.** "Long-haul trucking company hauling full truckloads of general freight across state lines."
Every classical run picked the right industry, 484121 (long-distance truckload), then:

- the panel and the tree-walk agent held it: the Census says 484121 is *not* "long-distance, **less than** truckload"
  trucking (that is 484122), and a word-overlap check matches that phrase (score 10.5 against a veto of 8.0), because
  counting words cannot see "less than" or tell it from "full truckloads";
- the search agent held it: 484121 and 484122 share almost every word, so their scores differ by 0.02, under its bar;
- the classical flow coded it (the exclusion is one weighted feature there, not a veto);
- Jev coded it with one call: P 1.00 for the pick, 0.98 that it fits.

**4. At scale, the same pattern.** On real company profiles (ExioNAICS, labels noisy; comparable splits, so the
comparison is indicative): Jev, on Live assist and the refine cascade (E14), coded 57 to 60% of descriptions with
about half matching a label; the best no-model design, the flow, codes 11% at 55%, and the panel 9% at 48%. Similar precision, about five times the coverage. The
classical designs are safe because they hold; the model makes it safe to act.

**5. The classical ceiling is about meaning and labels, not algorithms.** Revision 2 rebuilt Jev off around the
evidence (docs/CLASSICAL_AGENTS_PEAS.md): retrieval recall rose from 55% to 81% (the last step from local static
embeddings, which read meaning the lexical retrievers miss, with no model call), the right code came first more
often, and the coder beat the panel. What it could not do: read negation; give a probability that says
when a pick is *correct* (its probabilities were calibrated to noisy labels, and on clean text they understate); or
learn when text cannot support a code at all, from the 11 examples available. Those are exactly what the model
supplies in the one slot.

## What the design contributes

None of the safety properties come from the model; all of them are code, in both runs:

- **A closed list.** The model chooses among real industries code found; it cannot invent a code, and "none of
  these" is a hold code owns, never an option.
- **Gates that fail closed.** A missing answer, a probability that is not a number, a service error: hold.
- **Measured bars.** Every threshold is in one file with the measurement behind it; changing the model means
  re-measuring.
- **A deterministic critic.** Evals, the regression harness, and replayed recordings judge every change; a model never
  grades itself.
- **An audit trail.** Each response shows the candidates, the judgment, every gate, and why it acted or held.

Jev off is that design with no model: zero cost, explainable, safe, and it holds most cases. That is its value as a
baseline: it shows how much of the job the design does alone, and how much is judgment.

## Where a model belongs, and where it does not

A model gives an agent abilities code cannot write down: reading meaning, weighing near-identical options, judging
whether text says enough. It belongs **in a slot of the agent**, wrapped in deterministic code (the oscillation
pattern in the AI agents notes, concept 08): sensors and validation before it, gates and code-owned actions after
it, and a deterministic critic measuring the whole. Here the slot is action selection, filled by a typed decision
model whose answers are probabilities over a closed list.

The same reasoning applies to other models, as a design principle rather than something this repo measured: a vision
model belongs in the sensors (turning an image into typed facts), an LLM in a slot where open language is the job
(drafting a tip, interpreting a percept), each behind schemas, a closed set of actions, and measured gates.

What this repo is built to avoid is the one-shot prompt that replaces the agent: "here is a description, return the
NAICS code." That gives up, at once, everything listed above:

- no closed list: the answer can be a code that does not exist, or the wrong year's;
- no calibrated probability to gate on, so no principled hold, and a confident wrong neighbouring code that misprices
  a risk silently;
- no stage to measure: when it is wrong, nothing says whether it lacked the candidates, misjudged them, or should
  have held;
- nothing deterministic to test, replay, or regress against, and a cost on every call for work code does for free.

The model is the agent's best component when the agent is designed around it, and a liability when it replaces the
design.

## See it on the page

The page's **Learn** tab runs this comparison live: one description through Jev on and Jev off, the two strips side by
side, and the difference computed from the two responses (docs/HOW_THE_AGENT_NAVIGATES.md, "The Learn tab").

## Where this goes next

The classical side improves the classical way: a person labels the cases the coder is least sure of (the learning
agent's problem generator, `experiments/classical/label_batch.py`), and the coder is refit on them. The Jev side
improves by measured changes to the questions and bars. The design, and the experiment that compares them, stay the
same.

Related: PEAS.md (the agent's spec), DESIGN.md (architecture and gates), docs/CLASSICAL_AGENTS_PEAS.md (the classical
agents, designed and measured phase by phase), CALIBRATION.md (every number).
