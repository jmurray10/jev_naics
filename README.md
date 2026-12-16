# jev_naics

[![tests](https://github.com/jmurray10/jev_naics/actions/workflows/tests.yml/badge.svg)](https://github.com/jmurray10/jev_naics/actions/workflows/tests.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-green.svg)](LICENSE)
[![Python](https://img.shields.io/badge/python-3.10%2B-blue.svg)](backend/pyproject.toml)
[![NAICS 2022](https://img.shields.io/badge/NAICS%202022-1%2C012%20industries-8a2be2.svg)](DATA.md)
[![wrong codes](https://img.shields.io/badge/hybrid%20wrong%20codes%20on%20its%20eval%20sets-0-brightgreen.svg)](#measured)
[![no key needed](https://img.shields.io/badge/replay-no%20key%20needed-brightgreen.svg)](#what-runs-without-a-key)

Classify a business's **description of operations** into one of the 1,012 **NAICS 2022** industries,
or hold it for a person. Built for completing insurance applications, where the NAICS code routes
the submission to an appetite and a rating class, and a wrong neighbouring code misprices the risk
without anyone noticing.

**A classical PEAS agent with no generative model: code decides, Jev ranks.** The classifier is a
model-based reflex agent, specified as PEAS (performance, environment, actuators, sensors; see
[PEAS.md](PEAS.md)), the textbook architecture. Code finds the candidates and owns every action:
Postgres full-text search over the official Census text, spelling correction, a lexicon of modern
business terms, a walk down the NAICS tree, every gate, and every hold. [TypeSafe Jev](https://docs.typesafe.ai),
a non-generative model, fills one slot, the action-selection judgment: it ranks a closed list of real
industries that code built, answering typed questions (pick one of these options; is this statement
true) with probabilities. Measured gates then act or hold. There is no LLM in the runtime path: no
free-text output, nothing to parse. Jev cannot invent a code, because it is never offered one. It
cannot choose "none of the above", because that is not an option either: a hold is an actuator that
code owns.

**What Jev on and Jev off show.** The same agent runs with Jev filling its judgment slot, or with classical agents
and no model at all, so the difference is what the model adds, measured. Code finds the right answer: it is among
search's candidates for every dev case with a code. With the same ten candidates, Jev codes 32 of the 33 page
examples and the classical search agent codes 1, holding 20 whose pick was right; the best classical design codes 26.
The design gives the safety (a closed list, gates that fail closed, measured bars, code-owned holds); the model gives
the judgment that makes acting safe. A model makes an agent far more capable inside a slot of a PEAS design; a
one-shot prompt that replaces the design gives all of that up. The argument and every number:
[docs/WHY_PEAS_AND_WHERE_THE_MODEL_GOES.md](docs/WHY_PEAS_AND_WHERE_THE_MODEL_GOES.md).

![Every run is the same PEAS agent: Jev on's three runs put a decision model in the one swappable slot; Jev off's four put classical agents there, with no model](docs/diagrams/09-every-run-one-agent.png)

[![Live assist: a vague description gets one fixed tip, a specific one gets a NAICS code, and a cybersecurity firm gets a pick-list between two codes people often confuse](docs/media/live-assist.gif)](docs/media/demo.mp4)

**Live assist:** the description is checked as a broker types. Too general gets one fixed tip on what
to add, specific enough gets a code from the tree walk, and two codes people often confuse get a
pick-list instead of a guess. The model only answers yes/no checks and closed choices; code owns
the status and every word of the tip.

| Classify | Short, modern wording |
|---|---|
| [![Classify: Postgres search over the Census text with no model call, then Jev picks 541940 for a veterinary clinic among the 10 results](docs/media/classify.gif)](docs/media/demo.mp4) | [![The lexicon: B2B SaaS, HVAC, CPA, food truck, rideshare and coworking each coded from a word or two](docs/media/lexicon.gif)](docs/media/demo.mp4) |
| Search narrows 1,012 industries to 10 with no model call; Jev picks one; code decides whether to act. | "SaaS" is read as Census wording before the model sees it; the lexicon maps words, never codes. |

**[Watch the full demo video (69 s, MP4)](docs/media/demo.mp4)**: all three, end to end.

*Recorded in replay mode: every answer shown is a real Jev answer recorded on jev-1.13.0, replayed
from `backend/transcripts/`. Re-record any of them with `tools/record_demo.py` (`--videos all` writes the
clips, their GIFs, and the full video; copy them into `docs/media/`).*


**The Learn tab** teaches it on the page: the PEAS agent part by part, the five AI agent architectures with the
agents here that use them, one description run side by side through Jev on and Jev off with the difference computed
from the two responses, five guided examples, and the measured lessons
([docs/HOW_THE_AGENT_NAVIGATES.md](docs/HOW_THE_AGENT_NAVIGATES.md#the-learn-tab-the-same-agent-two-ways-to-decide)).

![The Learn tab, side by side: Jev codes the long-haul truckload industry; the classical flow ranks local trucking first and its own gate holds it](docs/media/learn-side-by-side.png)

## How it classifies

Three methods, one set of gates (see [DESIGN.md](DESIGN.md)):

| Method | What it does | Jev calls |
|---|---|---|
| **hybrid** (recommended) | Search first; only when search holds, the tree walk adds its finalists and Jev picks once over both | 1, or about 7 on a fallback |
| search | Postgres full-text search of the official Census text, then Jev picks among the top 10 | 1 |
| tree | Jev walks the NAICS tree from the 20 sectors down, keeping the 3 best paths, then picks among the finalists | about 5 |
| classical (**Jev off**: the panel) | No model: search, the Census index, and a best-first tree search each name an industry; code acts when all three agree, or two agree and a learned check (logistic regression over code-computed features) clears its bar. A baseline that shows what Jev adds | 0 |
| classical_flow (**Jev off**, revision 2) | No model: four retrievers (search, the Census index, a TF-IDF vector over every industry, and local static embeddings for meaning), fused, ranked by a learned ranker, and a coder that acts on a learned confidence; a comparison run while the panel decides (docs/CLASSICAL_AGENTS_PEAS.md) | 0 |
| classical_tree, classical_search (**Jev off**) | No model: one classical expert alone, the tree search or search, acting only when its own confidence clears a measured bar; it holds nearly everything, which shows why the vote and Jev matter | 0 |

The API and the page call the tree walk `full` (`mode: "full"`); the library and this README call
it `tree` (`method="tree"`). The API accepts both spellings for it, and the response's `mode` field
echoes whichever one was sent.

Every method holds for a person when the description is too vague, when the pick is under the
probability bar, or when the picked industry fails its fit check. It never writes a wrong code to
avoid a hold. Gates check the picked industry's probability and fit, never the model's own
confidence, and a missing, NaN, or out-of-range answer holds.

**Live assist** (the page's second tab, `POST /v1/assist`): as a broker types, each pause runs
yes/no checks (does the text say what the business does, specifically enough, with one main
activity) and the tree walk, and code turns the answers into a status: `CODED`, `PARTIAL` (an
industry group or sector), `AMBIGUOUS` (a pick-list between codes that are commonly confused),
`NEEDS_INFO` with one fixed tip on what to add, or `ERROR`. It never blocks a submission and never
writes text. Bars and their measurements: CALIBRATION.md, "Real-time assist".

**Jev off, on both tabs.** Pick **Jev off** on Classify, or as the Method on Live assist
(`POST /v1/classical/assist`), and the same PEAS agent runs with no model at all. Three classical
experts, each a textbook technique, name an industry: full-text search, the Census index as a person
codes by hand, and a best-first (uniform-cost) search down the NAICS tree. Code acts only when all
three agree. Live assist reads the vote onto the same meter: `CODED` on agreement, `NEEDS_INFO` with
one fixed tip when the text is too vague or the experts scatter across sectors, the assist's pick-list
when they split on a pair it already asks about, `PARTIAL` where their codes meet. Every check is 0
calls and well under a second, and every number shown (votes, specific words, the tree's path) is
something code computed. It is a baseline, honest about its limits: it holds far more often than Jev,
and because its experts read the same words they can be wrong together.

**Seeing the agent work.** Every result, on both tabs, carries a **How the agent decided** strip: the
PEAS loop as five boxes, Environment → Sensors → **Decide** → Gates → Actuator, filled only from the
response. Four of the boxes are the same agent code whichever method ran. Decide is the one slot that
changes: Jev picking from the closed list code built, or, with Jev off, the three experts' votes and
"0 model calls". The gates show which check passed and which one held, so a hold explains itself
("✗ All three experts agree"). With Jev off, a second view shows **how the tree search navigated**:
level by level from the 20 sectors, the children it weighed with its own similarity scores, the branch
it took, and how few of the tree's 2,126 nodes it expanded (8 for the vet clinic). It is drawn like
Jev's tree walk, so the two can be compared, and it shows where classical search goes wrong too: on a
cabinet shop it scores Retail above Manufacturing at the first level.

**The flow (Jev off, revision 2), a comparison run.** **Flow · retrieve, rank, code** runs Jev off as
agents in nodes (`backend/agents/classical/pipeline.yaml`): four retrievers in parallel (search, the
Census index, every industry's text by TF-IDF cosine, and its meaning by local static embeddings,
Model2Vec, no model call), fused into one closed list, a learned ranker that gives each candidate a
P(right), and a coder that acts on its own learned confidence or holds with the ranker's shortlist. Its
view shows each node as it ran and the ranked candidates with the features that moved them. It codes
more right answers than the panel (26 against 16 on the 33 examples, with no wrong code; 425 against
212 label matches on 5,000 company profiles) but codes some descriptions that should be held, so the
panel still decides Jev off. The agents panel groups the two sets of agents, and **Explain** on the
strip says what each part of the agent is and why it is code or the swappable slot. Design and every
number: docs/CLASSICAL_AGENTS_PEAS.md, CALIBRATION.md "Revision 2".

![Jev off's flow as agents in nodes: the reader, four retrievers in parallel, fusion, the ranker, the coder, and the offline learning agent](docs/diagrams/10-jev-off-flow.png)

| Run all, Jev off | How the flow ranked the candidates |
|---|---|
| ![Run all with Jev off: the panel, the tree-walk agent and the search agent hold a long-haul truckload description with the right pick, the flow codes it](docs/media/jev-off-run-all.png) | ![The flow's nodes with their times, then the ranked candidates with the features that moved each](docs/media/jev-off-flow-ranking.png) |

**Classical algorithms doing a model's job.** Jev knows "vet" means veterinary. Jev off learns it
from the Census text alone: binary search finds the Census words "vet" begins, and the Lesk algorithm
picks the one whose industries share the description's other words ("small animals" → veterinary,
not veterans). When the experts split between near neighbours, Live assist asks the broker,
ordering the options by weights Go-with-Weighted-Majority learned from the evals. And because three
experts that read the same words can agree on a wrong answer ("install hvac for residential houses"
voted Rooming *Houses*), a fit check borrowed from semantic role labeling asks whether the answer
covers the description's theme, the activity before its customer or location ("install hvac", not
"for residential houses"); it holds, and Live assist offers the HVAC contractor instead. On the dev
sets Jev off now makes no wrong codes. On a blind set it was never tuned on (refine_v2, 119
descriptions, run once) it is weaker: 22 of 104 right and 5 wrong, down from 8 wrong before the
refinements; most of the wrong ones are software sold to an industry coded as that industry, the
kind of judgement Jev supplies. And because it costs nothing to run, Jev off was also measured on the
public ExioNAICS dataset from Hugging Face (13,669 real company profiles): on the 2,000 rows Jev was
run on, Jev off coded 7% with about a third matching a dataset label, against Jev's 57% at about half
(CALIBRATION.md, "Jev off at scale"). Its decision now also has a learned check (a logistic
regression over numbers code computes, trained on the evals; still no model), kept only as far as a
regression harness allows: no clean dev case may become wrong. Two rounds of that loop took it from 139
to 178 label matches on 5,669 held-out profiles, with no new wrong code on the gold-labelled sets. A third
taught its reading real text (a public-domain dictionary and a spelling channel) and added a fixed
"your own software, or the service?" question; on Live assist's dev set it now codes 9 of 11 clear
descriptions right, one more than Jev's assist, and offers the right code on the other two. Details and the measured trade-offs: CALIBRATION.md,
"Jev off refinements" and "The theme check".

**Jev on, Jev off, and Run all.** Both tabs have a **Jev on / Jev off** toggle that offers only that kind
of run. Jev off is a set of classical agents, each specified by its own PEAS config and listed by its
architecture: the **panel** (utility-based, coordinating the others), the **tree-walk agent** (goal-based:
uniform-cost search over the NAICS tree), and the **search agent** (simple reflex); Live assist's is the
**assist agent** (model-based reflex). With Jev off, a **"The classical agents (PEAS)"** panel shows each
agent's goal, architecture, algorithm, and measure (`GET /v1/agents`), and the strip names the agent that
decided and its expected utilities. On Classify, **Run all** sends one description to every run (with Jev
off, only the no-model ones) and lists them side by side; every result carries a badge read from the reply's
own count of model calls, **"Jev: 5 calls"** or **"No model: 0 calls"**. Design and justification:
[docs/CLASSICAL_AGENTS_PEAS.md](docs/CLASSICAL_AGENTS_PEAS.md).

**See how the agents navigate:** [docs/HOW_THE_AGENT_NAVIGATES.md](docs/HOW_THE_AGENT_NAVIGATES.md)
walks through the strip, the tree-search view, the Jev off pipeline, and the HVAC example, with
screenshots from the running app.

![How the agent decided, Jev off: three experts vote 541940 with 0 model calls, every gate passed](docs/media/jev-off-agent-strip.png)

![The classifier as a PEAS agent: environment, sensors, code-owned gates, and the act-or-hold actuators](docs/diagrams/01-peas-agent.png)

New to this? [Follow one description from typing to answer](docs/diagrams/06-one-description-end-to-end.png).
More pictures of each method and the data flow are in [docs/diagrams/](docs/diagrams/README.md); Jev off's
pipeline is [07-jev-off-method](docs/diagrams/07-jev-off-method.png), and the swappable slot is
[08-how-agents-navigate](docs/diagrams/08-how-agents-navigate.png).

## What runs without a key

Two different keys are involved. `TYPESAFE_API_KEY` lets the code call Jev live; without it, the
code replays answers recorded on the real model, and a description that was never recorded is
refused rather than guessed (the library holds it with `service_error`; the API answers 409).
`NAICS_API_KEYS` are the API's own service keys (see "Service keys" below).

| Without a TypeSafe key | With `TYPESAFE_API_KEY` |
|---|---|
| The full test suite and every eval, replayed from `backend/transcripts/` | Classify or assist on any description live |
| The page's examples and every recorded description, on both tabs | Re-record transcripts (`JEV_DECIDER=record`) |
| Search the Census text: `GET /v1/naics/search`, `GET /v1/naics?q=` (no model) | Re-measure thresholds on a new model pin (CALIBRATION.md) |
| Classify or assist on any description with Jev off (`mode: "classical"`, `/v1/classical/assist`; needs the search database, no model) | |
| Browse the tree and export the reference data (no model, no database) | |
| Build and verify the Postgres search database | |

TypeSafe's API is in early access; see [docs.typesafe.ai](https://docs.typesafe.ai).

## Measured

Live on the pinned Jev model (jev-1.13.0), 2026-09-29. The blind held-out set was written and
committed by a separate agent before the hybrid existed, and run once.

| Set | Search | Tree walk | **Hybrid** |
|---|---|---|---|
| **Blind held-out** (16: taxonomy quirks, modern wording, typos, several activities) | 8 right, 8 held | 14 right, 2 held | **15 right, 1 held** |
| Dev (33) | 32 right, 1 correct hold | 30 right, 1 correct hold, 2 held | 32 right, 1 correct hold |
| Messy dev (18: typos, jargon) | 18 right | 17 right, 1 held | 18 right |
| **Wrong codes** | 0 | 0 | 0 |

**Jev off** (`mode: "classical"`, no model; its first version, before the refinements below): on the 93 cases of these sets, 26 right, 65 held, and 1
wrong (a CrossFit gym coded as a housing program), against the hybrid's 90 right, 2 held, 0 wrong. The PEAS
structure by itself holds most descriptions rather than guess; Jev is what lets it act. Per set: CALIBRATION.md.
On Live assist's dev set (30), Jev off coded 7 of 11 clear descriptions right with no model and settled an
eighth through the pick-list, kept 13 of 14 revenue-only or generic texts at `NEEDS_INFO`, and coded one
confusable case wrong; the assist with Jev coded 8 right and none wrong.

On the blind set the hybrid used 56 Jev calls for 16 descriptions (search is sure on half of them,
so those cost 1 call); the tree walk alone used 84. Details and every threshold: [CALIBRATION.md](CALIBRATION.md).

**External check (JEV-57), 2026-10-01.** 60 random unique company descriptions from the public
[ExioNAICS](https://huggingface.co/datasets/Yvnminc/ExioNAICS) dataset, run live through the hybrid
once and judged blind, case by case, by a separate reviewer from the description and the Census text:
40 assigned a code (36 defensible, 4 arguable, **0 indefensible**) and 20 held for a person (15
reasonable, 5 should have acted). The dataset's own labels were wrong for 18 of the 60, so label
match undercounts. No threshold was tuned on these cases. The page at `/benchmark.html` shows the
results; the data and per-case reviews stay local (DATA.md).

**How the sets were made.** Every description in the committed eval sets is synthetic. The blind
held-out sets were written and committed by a separate agent before the method they test existed,
and run once. The public repository starts from a single commit, so that order is recorded in
CALIBRATION.md and the private history rather than in this repo's log. These are small sets: read them as evidence that
the gates fail closed, not as an accuracy estimate for production traffic.

**Refine (experimental).** `POST /v1/refine/assist` (and the **Refine** method on the Live assist tab) checks the description
against all 1,012 industries at once, then verifies the best few with their full Census text; code owns every gate and Jev only
answers closed questions. Before Jev, a lexicon reads terms the Census text lacks ("SaaS", "HVAC") so a one-word description can
be checked; it maps words to Census wording, never to a code. On 2,000 random ExioNAICS descriptions, with every code the
dataset does not list judged blind against the Census text, it gave 59 more usable codes than the tree-walk assist, about the
same indefensible rate (0.5% of codes), and 2.3 Jev calls against 5.1; 32% of descriptions end in a pick-list for the broker.
"Wrong auto-act: never" (PEAS.md) is not met by either method. The lexicon is a draft no person has reviewed. Method,
numbers and limits: [experiments/EXPERIMENT.md](experiments/EXPERIMENT.md), DESIGN.md "Testing".

## Parts

Three separate containers (see [DESIGN.md](DESIGN.md)):

- **db**: Postgres 16 with the NAICS full-text search tables. Built from the Census files by one
  script; the step-by-step process is in [db/README.md](db/README.md).
- **backend**: the Python library `jev_naics` and the FastAPI service (`/v1`, detailed Swagger at
  `/docs`).
- **frontend**: a static page (describe a business, pick a method, see how Jev decided), served by
  nginx and calling the API.

## Run it

Bring up the stack (Postgres, the API, the page). You need Docker Desktop and git:

```
git clone https://github.com/jmurray10/jev_naics.git && cd jev_naics
python3 -c "import secrets; print('NAICS_API_KEYS=' + secrets.token_urlsafe(32))" > .env
docker compose up -d --build
```

The second line creates the git-ignored `.env` with one service key; the API refuses to start without
one (see "Service keys" below). To classify your own text live, add `TYPESAFE_API_KEY=<your key>` to
the same file (never commit it). Without it, everything in "What runs without a key" above still works.

Then open:

| | |
|---|---|
| [http://127.0.0.1:8097](http://127.0.0.1:8097) | the classifier page |
| [http://127.0.0.1:8097/benchmark.html](http://127.0.0.1:8097/benchmark.html) | the ExioNAICS benchmark results |
| [http://127.0.0.1:8095/docs](http://127.0.0.1:8095/docs) | the API (Swagger) |

Stop it with `docker compose down`.

**Service keys.** The API refuses to start without at least one key in `NAICS_API_KEYS`
(each at least 32 characters; comma-separated, so a key can be rotated: add the new one, move the callers, remove the old one).
Every route except `/v1/health` and `/v1/naics/reference` then needs `Authorization: Bearer <key>`:
no credential answers **401**, a wrong one **403**. For a local test only, `NAICS_AUTH_DISABLED=1`
switches auth off; it is refused unless `NAICS_HOST` is a loopback address and refused together with
`NAICS_REQUIRE_AUTH=1`, and never to be used behind a reverse proxy on the same host. Compose forwards the repo-root `.env` to the API, so put
`NAICS_API_KEYS=<key>` there. The page reaches the API through its own nginx, which adds a key on the
server side (`NAICS_API_UPSTREAM`, `NAICS_API_KEY`), so the key never reaches the browser; calling
`127.0.0.1:8095` directly needs the header. See SECURITY.md.


This starts `db` (Postgres 16 on `127.0.0.1:5434`), `api` (the FastAPI backend on
`127.0.0.1:8095`, Swagger at [http://127.0.0.1:8095/docs](http://127.0.0.1:8095/docs)) and `web`
(the static page on `127.0.0.1:8097`). A one-shot `migrate` job (`python -m jev_naics.db_cli
build`) migrates and loads the search data first; the API waits for it and its health check
(`/v1/health`) answers 503 until the database is ready. Production is the same images on AWS:
see [DEPLOY.md](DEPLOY.md).
Outside Docker, build the search database yourself once `NAICS_DATABASE_URL` is set:

```
python -m jev_naics.db_cli build     # migrate, then load
python -m jev_naics.db_cli verify    # counts, data version, a known query; exit 1 on a problem
python -m jev_naics.vectors          # the pinned vectors for Jev off's dense retriever (the image does this at build)
```

As a library:

```python
from jev_naics import classify

r = classify("Small-animal veterinary clinic providing vaccinations, spay and neuter surgery, and "
             "pet dental care.", method="hybrid")
r.gate, r.code, r.title, r.probability, r.fit_noul, r.hold_reason, r.fallback
# ('auto_act', '541940', 'Veterinary Services', 1.0, 0.98, None, False)
```

(That output is the recorded hybrid answer for this exact description — the `veterinary-clinic` case
in `backend/evals/full_naics.json` — replayed from `backend/transcripts/naics-hybrid.json` over
`backend/evals/search_candidates.json`; part of the dev set `backend/tests/test_hybrid_replay.py`
checks. Not invented.)

As a service (the key is the one the first step wrote to `.env`):

```
export NAICS_API_KEY="$(sed -n 's/^NAICS_API_KEYS=//p' .env | cut -d, -f1)"
curl -X POST http://127.0.0.1:8095/v1/classify -H "content-type: application/json" \
  -H "Authorization: Bearer $NAICS_API_KEY" \
  -d '{"description": "Mobile car detailing at customers homes", "mode": "hybrid"}'
```

The NAICS 2022 reference data (every industry's code and title, the 2017 -> 2022 concordance, and
a content version), with no model call and no key: `GET /v1/naics/reference`, or
`python -m jev_naics --export-reference > naics_2022_reference.json`.

A TypeSafe API key (`TYPESAFE_API_KEY` in a git-ignored `.env`) runs it live. Without a key it
replays recorded real answers, so the tests and evals run offline and nothing is invented.

## Custom class codes (future)

Many applications need a carrier's own class code (general liability, workers' compensation, or an
internal appetite class) as well as NAICS. The same pattern, a closed list plus Jev plus code-owned
holds, extends to class codes as a **second Jev step after NAICS**: NAICS narrows the class-code
table through a crosswalk, and Jev picks among only those candidates. See
[docs/CUSTOM_CLASS_CODES.md](docs/CUSTOM_CLASS_CODES.md).

## Bring your own data

The repo ships with synthetic eval sets, the public Census text, and summaries of runs on the public
ExioNAICS dataset. It does not ship real application data, and none of the original project's private
samples or their results are published. To test on your own data:

1. Put a CSV under `test_data/` (git-ignored; never commit it) with a `DESCRIPTION_OF_OPERATIONS`
   column and, if you have it, `NAICS_CODE` (the application's own label: useful for counts, but not
   ground truth, since many labels are stale NAICS 2017 codes).
2. Run it through the API: `python3 tools/run_naics_sample.py test_data/applications.csv -n 100`
   (writes a results CSV beside the input).
3. For the refine experiments: `python experiments/refine/make_samples.py test_data/applications.csv`,
   then `python experiments/refine/spike.py --sample small` (per-row results and their transcript stay in
   `test_data/`; only counts belong in a commit).

Live answers need `TYPESAFE_API_KEY`. Review disagreements against the Census text rather than the label,
and keep reviews of real descriptions local too (SECURITY.md, "Test data kept out of the repo").

## Where it came from

This started as one package in a private monorepo (`jev_peas`), moved to its own private repository
with its history, and was published here as a single commit; see CHANGELOG.md. The few helpers it needed from that monorepo are copied into
`backend/src/jev_naics/_jev/`, and each file's header names the private commit it came from. The
PEAS conventions (one file names the model, a spec per agent, replay that never invents) come from
the public companion repository
[agent_design_peas](https://github.com/jmurray10/agent_design_peas), which argues that classical
agent architectures survive the arrival of LLMs, with one component swapped.

## Docs

**How it works**
- [docs/WHY_PEAS_AND_WHERE_THE_MODEL_GOES.md](docs/WHY_PEAS_AND_WHERE_THE_MODEL_GOES.md): what Jev on and off show about agent design, and where a model belongs
- [DESIGN.md](DESIGN.md): architecture, methods, gates, failure modes
- [PEAS.md](PEAS.md): the agent as performance, environment, actuators, sensors
- [docs/HOW_THE_AGENT_NAVIGATES.md](docs/HOW_THE_AGENT_NAVIGATES.md): the page's pictures of the agent, Jev on and off, Run all
- [docs/diagrams/](docs/diagrams/README.md): every diagram, with its Mermaid source

**Evidence**
- [CALIBRATION.md](CALIBRATION.md): every threshold, its value, and how it was measured
- [experiments/EXPERIMENT.md](experiments/EXPERIMENT.md): every experiment, its method, and what it decided
- [DATA.md](DATA.md): the Census sources, checksums, the word list, and what is derived from them

**Running it**
- [db/README.md](db/README.md): building the Postgres database
- [DEPLOY.md](DEPLOY.md): production on AWS: the images, RDS, every variable, deploy order, rollback
- [SECURITY.md](SECURITY.md): reporting a vulnerability, keys, what evals may hold, the leak scan

**Contributing**
- [CONTRIBUTING.md](CONTRIBUTING.md): what is worth sending, and the rules a change has to keep
- [CHANGELOG.md](CHANGELOG.md): what changed, release by release
- [AGENTS.md](AGENTS.md) / [CLAUDE.md](CLAUDE.md): rules for coding agents working in this repo
- [NOTICE](NOTICE) and [LICENSE](LICENSE): the MIT licence and what it does not cover

**Specs and future work**
- [docs/CLASSICAL_AGENTS_PEAS.md](docs/CLASSICAL_AGENTS_PEAS.md): the Jev-off side as classical PEAS agents, designed and measured phase by phase
- [docs/CUSTOM_CLASS_CODES.md](docs/CUSTOM_CLASS_CODES.md): extending to class codes
- [docs/specs/2026-09-30-repo-design.md](docs/specs/2026-09-30-repo-design.md): the design for this repo

## Contact

Built by **Jeff Murray** ([@jmurray10](https://github.com/jmurray10)).

- Email: **jeff.murray@alumni.upenn.edu**
- LinkedIn: [linkedin.com/in/jeff-murray-ai](https://www.linkedin.com/in/jeff-murray-ai)
- GitHub: [@jmurray10](https://github.com/jmurray10)

Security problems go through private vulnerability reporting instead (SECURITY.md).

## Licence

MIT (see [LICENSE](LICENSE)). The Census files are US Government works and are not covered by it
([NOTICE](NOTICE)).
Using TypeSafe's API live is subject to TypeSafe's own terms.
