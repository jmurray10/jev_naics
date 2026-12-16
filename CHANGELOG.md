# Changelog

## Unreleased

- **The Learn tab.** A third tab teaches PEAS, the AI agent architectures, and what a model adds without replacing the
  design. It shows the agent part by part (what each is, why it is code or the slot, where it is in the code), the five
  architectures with the agents here that use them, and one description side by side through Jev on and Jev off (the
  panel or the flow), with the difference computed from the two responses. Five guided examples and six measured
  lessons, each checked by a test against the doc it cites (`frontend/js/learn.js`, `learn-view.js`;
  docs/specs/2026-12-15-learn-ui-design.md, phases L2 to L4).
- **Jev off's flow reads meaning: a dense retriever.** `dense_retriever`, the flow's fourth retriever, scores every
  industry by cosine between local static embeddings (Model2Vec potion-retrieval-32M, MIT, pinned in
  `jev_naics/vectors.py`; a lookup and an average, no model call). New dependency `model2vec`; the API image fetches
  the pinned vectors at build (`python -m jev_naics.vectors` for a source checkout; `NAICS_VECTORS_DIR`); missing
  vectors make the flow hold. The ranker gains `rr_dense` and `rel_dense`; `RANKER_WEIGHTS` and `CODER_WEIGHTS`
  refitted. Validation: recall@50 0.756 to 0.807, the ranker's pick 0.253 to 0.284; the 33 examples: 26 right and
  none wrong (was 20 and 1). The coder still codes 5 of dev's must-hold cases, so the panel stays the decider
  (CALIBRATION.md, "Revision 2, the dense retriever").
- **Explain, on the page (the learning-UI design, phase L1).** A toggle on "How the agent decided" says what each part
  of the PEAS agent is, why it is code or the swappable slot, and what each gate prevents; agent cards say what their
  AIMA architecture means (`frontend/js/glossary.js`).
- Two lines in CLAUDE.md and backend/AGENTS.md reworded to name no tool.
- **Spike: local dense vectors for Jev off** (`experiments/classical/vectors.py`; not built into the flow). Model2Vec
  potion-retrieval-32M as a retriever reaches recall@50 0.806 on validation alone (the three lexical retrievers fused:
  0.756), and as a ranker feature lifts pick accuracy 0.253 to 0.283 on validation and 0.74 to 0.88 on dev; fastText's
  averaged word vectors add nothing (docs/CLASSICAL_AGENTS_PEAS.md, "Spike: local dense vectors").
- **Design for review: the page as a teaching tool** (docs/specs/2026-12-15-learn-ui-design.md): Explain on every
  strip, a Learn tab (the agent, side by side Jev on and off, lessons from the measurements), and guided examples.
- **What Jev on and off show, written down.** docs/WHY_PEAS_AND_WHERE_THE_MODEL_GOES.md: the controlled comparison
  (the same agent, the judgment slot filled by Jev or by classical agents), what the design contributes (a closed
  list, fail-closed gates, measured bars, a deterministic critic), what the model adds (judgment calibrated enough to
  act on), and why a model belongs in a slot of a PEAS design rather than a one-shot prompt in place of it. Linked
  from README, DESIGN (a new principle), and PEAS.
- **The labelling loop.** `jev_naics.agents.learning.cases_to_label`, the learning agent's problem generator
  (uncertainty sampling at the coder's bar, spread over sectors), and `experiments/classical/label_batch.py` (make a
  batch from ExioNAICS tune; apply a person's labels); `coder.py` reads them as gold. Batches and labels stay local.
- **The page shows the flow (revision 2, phase 4).** A new run, **Flow · retrieve, rank, code**
  (`classical_flow`), in Run all; its strip shows the ranker's top three and the coder's P(right) and gates, and a
  "How the flow ranked the candidates" view shows each node and the ranked candidates with their largest features.
  `GET /v1/agents` adds `group` (`panel` or `flow`); the agents panel shows the two groups. Finalists' `source` may be
  `ranker`. On the 33 examples the flow is 20 right and 1 wrong (the must-hold case) against the panel's 16 and 0.
- **Jev off, revision 2, phase 3: the flow, as a comparison run.** `mode: "classical_flow"` (and
  `method="classical_flow"`) runs revision 2 as nodes from `backend/agents/classical/pipeline.yaml`: the reader, three
  retrievers in parallel, fusion, the ranker, and the coder (`jev_naics/agents/pipeline.py`, `agents/coder.py`), each
  node's output checked before the next takes it, failing closed. The response's `classical.flow` carries the trace,
  each retriever's top five, and the ranked candidates with their largest feature contributions. Five new PEAS
  configs. The coder acts on a learned confidence (`CODER_WEIGHTS`, `CODER_ACT_PROBABILITY`). Revision 1's panel stays
  Jev off's decider: the coder beats it on validation (311 label matches against 212) but codes 2 of dev's 20
  must-hold cases. A codability agent was measured and not adopted (CALIBRATION.md, "Revision 2, phase 3").
- **Jev off, revision 2, phase 2 (shadow): the ranker.** `jev_naics/agents/ranker.py` orders the closed list by a
  logistic regression over 16 code-computed features per candidate (`RANKER_WEIGHTS`, fitted on ExioNAICS tune).
  Pick accuracy on validation 0.253, against revision 1's panel 0.220, the flat classifier 0.194, and the fused
  order 0.240. Coverage and activity fit were measured and dropped; a sector model trained on company text added
  0.6 points and was not adopted (CALIBRATION.md, "Revision 2, phase 2"). No decision changes yet.
- **Jev off, revision 2, phase 1 (shadow): the retrievers.** `jev_naics/agents/retrieval.py` adds four retrievers
  beside search (Census index entries over every industry, a Naive Bayes classifier trained on the Census text, a
  TF-IDF vector retriever over every industry, and a beam search down the tree) and reciprocal rank fusion. The
  closed list (search + index + vector, 50 long) holds the gold code on 76.3% of ExioNAICS tune and 75.6% of
  validation, against search's 53.5% and 55.3%. The beam was measured and rejected; the classifier becomes a
  ranker feature (docs/CLASSICAL_AGENTS_PEAS.md; CALIBRATION.md, "Revision 2, phase 1"). New constants
  `RETRIEVAL_*` in questions.py. No decision, response, or page changes yet.
- **Jev off** (`method="classical"`, `mode: "classical"`, the page's "Jev off" button): the same PEAS agent with
  the action-selection slot filled by classical code and no model. Three deterministic experts (search's top
  result, Census index-entry coverage, a uniform-cost search down the NAICS tree) and a unanimous vote, with a
  specific-words vagueness rule and a Census-exclusion veto. New hold reason `no_consensus`; the response's
  `classical` block reports each vote, and finalists carry `votes` and `index_score`. Thresholds calibrated on dev
  only (CALIBRATION.md, "Jev off"); the four held-out sets were run once after: 9 right, 32 held, 1 wrong of 42.
  `python -m jev_naics --classical-eval [--heldout]`; the assist dev set's search results are saved
  (`evals/search_candidates_assist.json`). No existing method, threshold, or recording changed.
- **Jev off on Live assist** (`POST /v1/classical/assist`, the tab's "Jev off" Method): the same vote drives the
  assist's meter, fixed tip, and pick-lists, and Submit takes the vote, so the tab runs with no model. No new
  threshold. On the assist dev set: 7 of 11 clear cases coded right, 13 of 14 vague texts `NEEDS_INFO`, 1 wrong
  (conf-sw, as on Classify), 0 calls (CALIBRATION.md, "Jev off on Live assist"). `assist.picklist_for` is the
  assist's pick-list matching, factored out so both share it; the assist's behaviour is unchanged.
- **The page** is titled "NAICS selection with AI agents": one classical PEAS agent, with Jev picking or
  Jev off. Live assist's Method is now a row of buttons like Classify's (Current assist, Refine, **Jev off**).
- **How the agent decided** (`frontend/js/flow.js`), on both tabs: the PEAS loop drawn as five boxes from the
  response, with Decide marked as the one swappable slot and each gate shown as passed, held, or not reached.
  With Jev off, **how the tree search navigated**: the uniform-cost search level by level. The API's `classical`
  block gains `tree_search` (levels, nodes expanded, tree size), `outcome`, and `min_specific_words`.
- **Jev off refinements:** a word the Census text lacks ("vet", "pharma") is read as the Census word it
  abbreviates: a prefix match by binary search over the Census vocabulary, the sense picked by the Lesk algorithm,
  and nothing guessed without a clear sense (`classical.read_abbreviations`, `classical.readings`). On Live
  assist, two agreeing experts among near neighbours ask the broker an experts' pick-list over the codes'
  Census titles, ordered by Go-with-Weighted-Majority weights learned on the dev evals
  (`CLASSICAL_EXPERT_WEIGHTS`, re-derived by a test). "vet services for small animals" now codes 541940. Dev
  Classify results unchanged; CALIBRATION.md, "Jev off refinements".
- **Jev off theme check:** a unanimous pick must cover the description's theme (the activity before any
  beneficiary or location, by a semantic-role pattern) or it holds as misfit (`classical.theme`,
  `classical.vetoed_by`, `CLASSICAL_THEME_MIN_COVERAGE`); Live assist then offers the candidates that cover the
  theme. Found on "install hvac for residential houses" (coded Rooming Houses; now held, 238220 offered). Dev sets:
  0 wrong codes (was 1). The page's strip shows it as its own gate.
- **Jev off's blind run** on the frozen refine_v2 set (run once, nothing changed after): Classify 22 of 104 right
  and 5 wrong with the refinements (8 wrong without). `experiments/classical/` holds the script, the saved search
  results, and every row. CALIBRATION.md, "Jev off on the frozen refine_v2 set".
- **Jev off at scale:** `experiments/classical/exio.py` runs Jev off on the public ExioNAICS dataset (Hugging Face,
  13,669 descriptions, git-ignored), split into tune, a blind 2,000 matching Jev's E14 rows, and a blind 10,669.
  Three switches from the course notes were spiked (`CLASSICAL_THEME_PREDICATES` kept; `CLASSICAL_SPLIT_VIEWS`
  and `CLASSICAL_HEAD_CHECK` measured negative, off). Blind refine_techenabled and refine_shortmodern runs too.
  CALIBRATION.md, "Jev off at scale".
- **Jev off's learned decision and regression harness:** code acts when all three experts agree or when a
  logistic regression over 19 code-computed features (`classical.decide`, weights learned by
  `experiments/classical/learn_decision.py`) gives P(right) >= 0.60 (`CLASSICAL_DECISION`,
  `CLASSICAL_ACT_PROBABILITY`, `CLASSICAL_DECISION_WEIGHTS`). The response's `classical.decision` and
  `probability` carry it; the page shows it. `experiments/classical/regress.py` (baseline committed, aggregates
  only) guards every change; ExioNAICS validation / sealed splits. Round 1 (13 features, bar 0.65): sealed 139 ->
  144 label matches. Round 2 added six vagueness features (`CLASSICAL_DECISION_L2`; bar 0.60): dev 24 -> 30 right,
  0 wrong; sealed 178 matches; no gold set gained a wrong code.
- **Jev off, round 3:** the reading skips names and company boilerplate, reads only specific Census words, adds a
  spelling channel (edit distance) guarded by Webster's Second (public domain, `data/english_words.txt.gz`; NOTICE,
  DATA.md) and compound splitting; on 1,000 real profiles readings fell from 283, nearly all noise, to 44. Software
  signals (`sw_cue`, `sw_mismatch`) drive a Live assist software-or-service question; a Classify software veto was
  measured negative and is off. Weights refit with gold rows weighted 3x (`CLASSICAL_DECISION_GOLD_WEIGHT`). Dev 33
  right, 0 wrong; Live assist dev 9 of 11 clear coded right; the 2,000 Jev rows 52 -> 71 label matches.
- **Jev on / off toggle, Run all, and the Jev badge:** two more no-model runs, `classical_tree` (the tree search
  alone) and `classical_search` (search alone), each with a measured bar (`CLASSICAL_TREE_ACT_PROBABILITY` 0.25,
  `CLASSICAL_SEARCH_ACT_MARGIN` 0.55); a Jev on / off toggle on both tabs; **Run all** on Classify (all six runs side
  by side, `frontend/js/runs.js`); every result badged "Jev: N calls" or "No model: 0 calls" from the reply itself.
  Run all follows the toggle (Jev off never calls Jev); a hold shows its pick, and a picked example adds a "vs answer"
  column.
- **Jev off as classical PEAS agents (phase 1 of docs/CLASSICAL_AGENTS_PEAS.md):** `jev_naics/agents/` (AIMA's search
  framework; the search agent, simple reflex; the index agent, model-based reflex; the tree-walk agent, goal-based,
  uniform-cost search over `NaicsTreeProblem`; the panel, utility-based multi-agent coordinator; the assist agent) and
  a PEAS config per agent in `backend/agents/classical/`. Every decision identical to before on 8,108 descriptions.
- **The agents on the page and the API (phase 4 of docs/CLASSICAL_AGENTS_PEAS.md):** Jev-off runs are labelled as
  their agents (panel · utility, tree-walk agent · goal-based, search agent · simple reflex; assist agent ·
  model-based reflex); a "The classical agents (PEAS)" panel from the new `GET /v1/agents`; each response's
  `classical.agent` and the panel's `expected_utility`; the strip names the deciding agent. The API image now copies
  `backend/agents/`.
- **Docs and pictures:** docs/HOW_THE_AGENT_NAVIGATES.md (the strip, the tree-search view, the Jev off pipeline,
  the HVAC example, the algorithms and their sources); diagrams 07-jev-off-method and 08-how-agents-navigate;
  screenshots in docs/media/jev-off-*.png.

- **Open-source prep** (JEV-59): MIT licence (the Census files stay US Government works); a README
  written for outside readers, with what runs without a key and how the eval sets were made; a replay-mode
  demo (`docs/media/`: the live-assist, classify and lexicon GIFs and the full `demo.mp4`; `tools/record_demo.py`); CONTRIBUTING.md; a private vulnerability-reporting
  section in SECURITY.md; issue and pull-request templates. The public repository starts from one history-free commit
  (`tools/export_public.sh`); the private history is not published. The test suite now runs on Python 3.10 as `pyproject.toml`
  promises (`tomli` fallback in the dev extra). `tests/test_public.py` keeps these true. Nothing about
  classification changed.
- **Ready to publish** (JEV-59): the full demo video (`docs/media/demo.mp4`, 69 s) linked from the README,
  with badges; package metadata (authors, URLs, classifiers); no internal service name or local path in the
  tree (the 10 intake eval cases are relabelled synthetic, text unchanged); SECURITY.md and DESIGN.md no longer
  say the API has no auth; the internal move plan is removed. `tests/test_public.py` keeps these true.
- **No private data in the public tree** (JEV-59): the runs on private samples of real applications
  (`small`, `medium`, `reviewed`) are removed from `experiments/refine/runs/`, and `experiments/EXPERIMENT.md`
  keeps only the synthetic and ExioNAICS results, with the lessons from the private runs stated without their
  data. The scripts take your own CSV (`make_samples.py <csv>`, `run_naics_sample.py`); README "Bring your own
  data". `tools/export_public.sh` builds a fresh, history-free copy for the public repository.
- **The page works under Compose again** (JEV-59): the web container's nginx forwards `/v1/`, `/docs` and
  `/openapi.json` to the API and adds a service key on the server side (`NAICS_API_UPSTREAM`, `NAICS_API_KEY`;
  off unless set, strictly validated, never in the browser). Compose turns it on with the key from `.env`; the
  README's first run creates that key. No internal workspace or service names remain in the tree.

- **Service auth.** The API can be hosted as a shared internal service, so every route except
  `/v1/health` and `/v1/naics/reference` needs `Authorization: Bearer <key>`, a key from `NAICS_API_KEYS`
  (comma-separated, for rotation). No credential is 401, a wrong key 403; keys are compared in constant time. The API
  **refuses to start without keys**; `NAICS_AUTH_DISABLED=1` is a local-test opt-out, refused unless `NAICS_HOST` is
  loopback and refused with `NAICS_REQUIRE_AUTH=1`. Classification is unchanged: no
  classifier, threshold, transcript or response body changed. **Breaking:** `docker compose up` needs
  `NAICS_API_KEYS` in `.env`, and the static page (which sends no key) is refused while keys are set.

- **Refine (experimental)** (`/v1/refine/assist`, `refine.py`, `lexicon.py`, Live assist "Refine" method): a wide pick over
  all 1,012 industries, then a verify step, then a score step only when verify does not code. New and additive: no
  existing endpoint, table or threshold changed. Measured in `experiments/EXPERIMENT.md` (E9 to E16): on 2,000 external
  descriptions 59 more usable codes than the tree-walk assist, the same indefensible rate (about 0.5%), 2.3 calls against
  5.1. Not a replacement: 32% of descriptions end in a pick-list, and the final configuration awaits its blind test.
- **Lexicon before Jev**: terms and abbreviations the Census text lacks ("SaaS", "HVAC") are read first and mapped to Census
  wording (never a code); a recognised term is checked even as one word; the wording is added only to descriptions of 6 words
  or fewer. The list is a draft (60 entries) no person has reviewed; `lexicon.sql` is its schema, in a separate database.
- **No three-word gate in refine**: the completeness checks decide (blind short/modern set: single words right 0 of 20
  with the gate, 18 of 20 without it and with the lexicon). Today's assist keeps its rule.
- **Refine fails closed on a Score answer that is not a distribution** (found by the testing audit).

- **Benchmark page** (JEV-57): `frontend/benchmark.html`, linked from the classifier's header, shows
  the 60-case ExioNAICS blind review (40 assigned, 0 indefensible, 20 held), the review of the
  dataset's own labels, and four paraphrased examples. Static, no script; the source data stays
  local.
- **A hold no longer reads as a pick on the page.** On a hold the candidate list is titled
  "Candidates it considered (none chosen)", and its column and the summary line say "lean" instead
  of "final pick" / "pick". Assigned codes are unchanged. Wording only: nothing about what is
  classified or gated changed.
- README: a tester quick start (clone, optional `.env`, the three URLs).

## 0.1.1 — deploy-ready (JEV-56)

The same images now run in production (AWS, RDS Postgres, configuration from the environment);
DEPLOY.md is the runbook. The classifier, its thresholds, the transcripts, and the data version
are unchanged.

- **The database is built by a deploy step, not by the API.** `NAICS_MIGRATE_ON_START` (default
  `true`, the old behavior); with `false` the API never migrates or loads at start, and
  `/v1/health` verifies the database (`db.verify`: 1,012 industries, this code's data version, a
  known query) and answers **503** with `ok: false` and the problems until it is ready. With the
  default it reports `database: "not_checked"` and checks only the tree, as before. Any other value
  refuses to start. `HealthOut.ok` is now a bool and gains `database` and `problems`.
- **Compose runs the production shape**: a one-shot `migrate` service (`python -m jev_naics.db_cli
  build`, the api image) runs before the API, which waits for it to complete and runs with
  `NAICS_MIGRATE_ON_START=false`.
- **The API image runs as an unprivileged user** (uid 10001).
- **Release workflow.** On a `v*` tag, `.github/workflows/release.yml` runs the offline tests,
  checks the tag matches the package version, and pushes `ghcr.io/jmurray10/jev-naics-api` and
  `jev-naics-web` as `:<version>` and `:latest` with the workflow's own `GITHUB_TOKEN`.
- **Reference-data export.** `GET /v1/naics/reference` (and `python -m jev_naics
  --export-reference`): every industry's code and title, the 2017 -> 2022 concordance, and a
  `version` that is a hash of exactly that content. No model call, no database. `/v1` only — no
  deprecated unversioned alias for a new route.
- **Structured logs.** One JSON line per request on stdout (`jev_naics/logs.py`, level
  `NAICS_LOG_LEVEL`): `classify` lines carry the outcome, latency, and the description's SHA-256
  prefix and length, never its text; other requests log the route template, never the query
  string; a request-path error logs the exception type and the request id only, never a message
  (exact-substring redaction of a client's own text is not trusted to catch every fragment of it);
  a startup or `data_load` error, where there is no client text, keeps a redacted message. Every
  response carries `X-Request-ID` (the caller's, if safe, else a uuid4). `startup` and `data_load`
  lines from the API
  and `db_cli build`. Uvicorn's access log is off.
- **The web image is configured by one variable**, `NAICS_API_ORIGIN`, written into
  `js/config.js` and rendered into the CSP `connect-src` at container start, so the two cannot
  drift; a malformed origin stops the container.

## 0.1.0 — the standalone repo (JEV-55)

The classifier moved out of the `jev_peas` monorepo (`packages/jev-naic-ops`) into this repo.

- **Moved with git history.** Extracted from `jev_peas` (branch
  `jeffmurray/jev-54-intake-hybrid-suggestion`) and merged in with `git merge
  --allow-unrelated-histories` (merge commit `2ad20ea`, parents `0379bf2` and the extracted
  history's tip `fd6b7d6`), so every `packages/jev-naic-ops` commit and its message survived the
  move.
- **The API is versioned: `/v1`.** `GET`/`POST` routes are served under `/v1` (`/v1/classify`,
  `/v1/naics/search`, `/v1/naics/{code}`, `/v1/naics`, `/v1/evals`, `/v1/health`). The same routes
  are also still served unversioned, marked `deprecated` in the OpenAPI schema, for one release —
  they will be removed after that. (FastAPI 0.142.2 copies an explicit `operation_id` verbatim
  into both `include_router` calls, so the two mounts would otherwise collide; each route's id
  instead comes from a small name -> id table keyed by the endpoint function's name, applied via
  `generate_unique_id_function` on each mount.)
- **The 30-code `closed` mode is dropped.** The original classifier (one Jev Choice over a
  hard-coded 30-row NAICS table, plus two Nouls for "too vague" and "no listed code fits") is not
  carried into this repo. `docs/CUSTOM_CLASS_CODES.md` records how that pattern becomes a second,
  future Jev step for a carrier's own class codes, narrowed by NAICS instead of hard-coded.
- **The few jev_peas helpers this package needs are copied in, not imported.** `backend/src/
  jev_naics/_jev/{__init__,gate,env,evals,openapi,agent_config,deciders,providers,
  providers.yaml}` are copies of `jev-common`/`jev-runtime` modules from `jev_peas` commit
  `9705080650cb52ba56a337e12eb7bee24f2b3777` (the exact source path is in each file's header
  comment, e.g. `packages/jev-common/src/jev_common/gate.py` -> `_jev/gate.py`). There is no
  dependency on `jev-common` or `jev-runtime`; this repo installs and runs standalone. Each
  header says "keep in sync by hand" — a future fix to the jev_peas original is not picked up
  automatically, and re-copying it is a manual, reviewed step that belongs in a later changelog
  entry.
- **Migrations stay in the installed package, not in `db/`.** `backend/src/jev_naics/
  migrations/*.sql` (applied by `jev_naics.db_cli` and by the API at start-up) is the source of
  truth; there is no `db/migrations/`. The early design (`docs/specs/2026-09-30-repo-design.md`,
  section 3) called for `db/migrations/`, but an installed library — anyone who `pip install`s
  `jev_naics` and needs to migrate a database — must carry its migrations as package data to do
  that; a folder that lives only in this git checkout could not. `db/README.md` documents the
  build and points here as the source of truth; `db/load.sql` (the manual, Python-free path) is a
  separate, hand-written mirror of the same load, not a migration.
- **The saved-search fingerprint is line-ending-proof.** `terms.py`'s `_normalized_sha256` folds
  CRLF to LF before hashing, so a Windows checkout (or any tree not yet normalized by
  `.gitattributes`) fingerprints the same as an LF checkout. The three
  `backend/evals/search_candidates*.json` fixtures were re-saved with the new
  `search_sql_sha256` this produces; the search results themselves are unchanged.
  `.gitattributes` now forces LF on every text file whose bytes are hashed or replayed
  (`*.json`, `*.sql`, `*.py`, `*.md`, `*.yaml`, `*.yml`, `*.toml`, `*.txt`, `*.js`, `*.css`,
  `*.html`), so a `core.autocrlf=true` checkout cannot reintroduce the mismatch.
- **Separate containers.** `compose.yaml` runs `db` (Postgres 16, `127.0.0.1:5434`), `api`
  (the FastAPI backend, `127.0.0.1:8095`, builds `backend/Dockerfile` standalone — no
  monorepo `packages/` paths), and `web` (the static frontend behind its own nginx,
  `127.0.0.1:8097`, calling the API across that origin — CORS is restricted to
  `NAICS_WEB_ORIGIN`). CI (`.github/workflows/tests.yml`) runs the offline (replay) suite against
  a Postgres service container, plus the frontend's own tests. `tools/uat.py` is the Chrome UAT
  against the running compose stack.
- **Three further deviations from the early design** (`docs/specs/2026-09-30-repo-design.md`):
  `db/build.py` became `python -m jev_naics.db_cli` (`build`, `verify`) — there is no standalone
  build script, only the library's CLI; there is no `db/Dockerfile` — `compose.yaml`'s `db`
  service is the stock `postgres:16` image, with `pg_trgm` and the other search extensions
  created by migration `0003_spelling.sql` (`backend/src/jev_naics/migrations/`), not baked into
  an image; and there is no `db` extra in `backend/pyproject.toml` — psycopg is a base
  dependency now (`jev_naics.db` and `jev_naics.search_pick` import it at module load, so
  `import jev_naics` needs it regardless of which method runs), not an opt-in extra.
