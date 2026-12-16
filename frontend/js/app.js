import { initAssist } from "./assist.js";
import { initLearn } from "./learn-view.js";
import { agentFlow, flowRanking, renderFlow, renderFlowRanking, renderTreeSearch } from "./flow.js";
import { agentCard, agentGroups } from "./agents.js";
import { finalistsHeading } from "./labels.js";
import { isClassical, jevBadge, resultText, runSummary, runsFor, versusAnswer } from "./runs.js";

// NAICS selection with AI agents (Jev on or off): search the official text, classify a description, and show how. Text goes in via
// textContent only; search snippets are split on Postgres's <b> marks, never parsed as HTML.

const $ = (id) => document.getElementById(id);
const pct = (x) => (x === null || x === undefined ? "–" : Math.round(x * 100) + "%");
const HOLD = {
  too_vague: "The description is too vague or mixes businesses.",
  low_probability: "Jev was not sure enough of one industry.",
  misfit: "Jev's best industry does not describe this business.",
  invalid_answer: "An answer was malformed, so nothing was acted on.",
  service_error: "The call failed.",
  no_match: "No industry's official text matches these words.",
  no_consensus: "The three classical experts did not agree.",
};

function el(tag, cls, text) {
  const node = document.createElement(tag);
  if (cls) node.className = cls;
  if (text !== undefined && text !== null) node.textContent = String(text);
  return node;
}

async function api(method, path, body) {
  const res = await fetch(window.JEV_NAICS_API + "/v1" + path, {
    method,
    headers: body ? { "Content-Type": "application/json" } : {},
    body: body ? JSON.stringify(body) : undefined,
  });
  const payload = await res.json().catch(() => ({}));
  if (!res.ok) {
    const d = payload.detail;
    throw new Error(Array.isArray(d) ? d.map((x) => x.msg).join("; ") : d || res.statusText);
  }
  return payload;
}

let toastTimer;
function toast(message) {
  const t = $("toast");
  t.textContent = message;
  t.hidden = false;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => { t.hidden = true; }, 6000);
}

let mode = "hybrid";
let examples = [];

function renderVerdict(r) {
  $("verdict").hidden = false;
  const acted = r.gate === "auto_act";
  const outcome = $("outcome");
  outcome.className = "outcome " + (acted ? "act" : "hold");
  outcome.textContent = acted ? r.code : "Hold";
  const single = r.classical && r.classical.single;
  const holdText = isClassical(r.mode) && r.hold_reason === "misfit"
    ? "The answer does not fit what the business does, by the Census text."
    : single && r.hold_reason === "low_probability"
    ? `The ${single.expert} expert's ${single.measure} did not clear its bar.`
    : r.classical && r.classical.flow && r.hold_reason === "low_probability"
    ? "The coder's confidence in the ranker's best candidate did not clear its bar."
    : HOLD[r.hold_reason];
  const badge = jevBadge(r);
  $("jev-badge").className = "jev-badge " + badge.kind;
  $("jev-badge").textContent = badge.text;
  $("verdict-title").textContent = acted ? r.title : (holdText || r.hold_reason || "Hold");
  $("verdict-reason").textContent = r.reason;
  // On a hold there is no answer: no path is shown, and Jev's best path is labelled as not the answer.
  const crumbs = $("crumbs");
  const steps = acted ? r.path : r.model_path;
  crumbs.classList.toggle("diagnostic", !acted && steps.length > 0);
  crumbs.replaceChildren(...steps.map((s) => {
    const li = el("li");
    li.append(el("b", "", s.code), document.createTextNode(s.title), el("small", "", s.level));
    return li;
  }));
  // Jev off reports the experts' votes and its learned check's P(right); no model, no fit probability.
  const c = r.classical;
  const top = (name) => ((c && c.flow && c.flow.retrievers[name]) || [])[0];
  const facts = (c && c.flow ? [
    ["search", (top("search") || {}).code || "–"],
    ["index", (top("index") || {}).code || "–"],
    ["vector", (top("vector") || {}).code || "–"],
    ["specific words", c.specific_words.length],
    c.decision && ["coder P(right)", c.decision.probability.toFixed(2)],
    ["calls", r.calls],
    r.seconds && ["time", r.seconds.toFixed(1) + "s"],
    ["model", "none (Jev off)"],
  ] : c ? [
    ["search", c.votes.search || "–"],
    ["index", c.votes.index || "–"],
    ["tree", c.votes.tree || "–"],
    ["specific words", c.specific_words.length],
    c.decision && ["learned P(right)", c.decision.probability.toFixed(2)],
    ["calls", r.calls],
    r.seconds && ["time", r.seconds.toFixed(1) + "s"],
    ["model", "none (Jev off)"],
  ] : [
    [finalistsHeading(r).factLabel, pct(r.probability)],
    r.path_score !== null && ["path score", pct(r.path_score)],
    r.fit_noul !== null && ["fits", pct(r.fit_noul)],
    ["vague", pct(r.underspecified_noul)],
    ["calls", r.calls],
    r.seconds && ["time", r.seconds.toFixed(1) + "s"],
    ["model", r.model || "–"],
  ]).filter(Boolean);
  $("facts").replaceChildren(...facts.map(([k, v]) => {
    const span = el("span", "", k + " ");
    span.append(el("b", "", v));
    return span;
  }));
  const code = acted ? r.code : null;
  $("official").hidden = !code;
  if (code) {
    api("GET", "/naics/" + encodeURIComponent(code)).then((node) => {
      $("official").querySelector("summary").textContent = `Official Census description of ${node.code} ${node.title}`;
      $("official-text").textContent = node.description;
      $("official-terms").textContent = node.index_terms.length ? "Index terms: " + node.index_terms.join(" · ") : "";
    }).catch(() => {});
  }
}

const WALK_TITLE = "How Jev walked the tree";
const WALK_NOTE = "Each level is one call: every kept path's node is asked at once. Bars are Jev's probabilities " +
  "over that node's children; highlighted rows stayed on the beam.";

// Words that say who decided: code owns the loop either way; only the Decide box changes.
export const FLOW_NOTE = {
  jev: "Code built the closed list and owns every gate and action; Jev filled the one highlighted slot.",
  off: "No model ran. The same agent, with its one swappable slot filled by three classical experts.",
  flow: "No model ran. The same agent, with its one swappable slot filled by a flow of classical agents.",
};

// Explain (phase L1): the strip says what each part is and why it is code or the swappable slot.
let explaining = false;
let lastAgent = null;

function renderAgent(r, description) {
  lastAgent = [r, description];
  const f = agentFlow(r, { surface: "classify", words: description.split(/\s+/).filter(Boolean).length });
  $("flow-card").hidden = !f;
  $("flow-note").textContent = f ? (f.jev ? FLOW_NOTE.jev : r.classical && r.classical.flow ? FLOW_NOTE.flow
    : FLOW_NOTE.off) : "";
  renderFlow($("flow"), f, explaining);
}

$("explain").addEventListener("click", () => {
  explaining = !explaining;
  $("explain").setAttribute("aria-pressed", String(explaining));
  $("explain").textContent = explaining ? "Hide explanations" : "Explain";
  if (lastAgent) renderAgent(...lastAgent);
});

function renderWalk(r) {
  const ranking = flowRanking(r.classical);
  if (ranking) {
    // Jev off's flow: the nodes as they ran, then the ranker's order, with what moved each candidate.
    $("walk-card").hidden = false;
    $("walk-title").textContent = "How the flow ranked the candidates (no model)";
    $("walk-note").textContent = "Four retrievers proposed candidates in parallel; fusion made one closed list; the " +
      "ranker gave each a P(right) from code-computed features (the largest are listed under each); the coder then " +
      "acted on the highlighted one or held. Bars are the ranker's own numbers, not a model's.";
    return renderFlowRanking($("walk"), ranking);
  }
  const ts = r.classical && r.classical.tree_search;
  if (ts) {
    // Jev off's tree expert: a uniform-cost search, drawn like Jev's walk so the two can be compared.
    $("walk-card").hidden = false;
    $("walk-title").textContent = "How the tree search navigated (no model)";
    $("walk-note").textContent = `A uniform-cost (best-first) search from the 20 sectors: it expanded ${ts.expanded} ` +
      `of ${ts.nodes.toLocaleString()} nodes before reaching an industry. Bars are each child's text similarity to ` +
      "the description, softmaxed (the search's own numbers, not a model's); the highlighted row is the branch it took.";
    return renderTreeSearch($("walk"), ts);
  }
  $("walk-title").textContent = WALK_TITLE;
  $("walk-note").textContent = WALK_NOTE;
  $("walk-card").hidden = !r.trace.length;
  $("walk").replaceChildren(...r.trace.map((level) => {
    const kept = new Set(level.beam.map((b) => b.path[b.path.length - 1]));
    const box = el("div", "level");
    const head = el("p", "level-head",
      `Level ${level.level} · ${level.asked.length} node${level.asked.length === 1 ? "" : "s"} asked · kept: ` +
      level.beam.map((b) => `${b.path[b.path.length - 1]} (${pct(b.score)})`).join(", "));
    const nodes = el("div", "nodes");
    for (const asked of level.asked) {
      const node = el("div", "node");
      const title = el("p", "node-title");
      title.append(el("code", "", asked.node === "root" ? "all" : asked.node), document.createTextNode(asked.title));
      node.append(title);
      if (!asked.valid) node.append(el("p", "muted small", "Malformed answer: this path was dropped."));
      for (const opt of asked.top) {
        const row = el("div", "opt");
        const onBeam = level.beam.some((b) => b.path.includes(opt.code));
        if (onBeam || kept.has(opt.code)) row.classList.add("kept");
        const name = el("span", "name", opt.title);
        name.title = opt.title;
        const bar = el("div", "bar");
        const fill = el("span");
        fill.style.width = Math.max(1, Math.round(opt.p * 100)) + "%";
        bar.append(fill);
        const mid = el("div");
        mid.append(name, bar);
        row.append(el("code", "", opt.code), mid, el("span", "p", pct(opt.p)));
        node.append(row);
      }
      nodes.append(node);
    }
    box.append(head, nodes);
    return box;
  }));
}

function renderFinalists(r) {
  $("finalists-card").hidden = !r.finalists.length;
  const fromSearch = r.mode === "search" || r.mode === "hybrid" || isClassical(r.mode);
  const heading = finalistsHeading(r);
  $("finalists-title").textContent = heading.title;
  $("finalists-note").textContent = heading.note;
  const picked = r.gate === "auto_act" ? r.code : null;
  $("finalists").replaceChildren(...r.finalists.map((f) => {
    const row = el("div", "finalist" + (f.code === picked ? " picked" : ""));
    const num = (label, v) => {
      const cell = el("span", "num", v);
      cell.append(el("small", "", label));
      return cell;
    };
    const nums = el("div", "nums");
    const rank = num("search", f.search_rank ? "#" + f.search_rank : f.source === "tree" ? "tree" : "–");
    if (isClassical(r.mode)) {
      const votes = f.votes || [];
      nums.append(num(heading.pickLabel, votes.length ? votes.join(" ") : "–"), rank,
        num("index", f.index_score ? f.index_score.toFixed(1) : "–"));
    } else {
      nums.append(num(heading.pickLabel, pct(f.p)), fromSearch ? rank : num("path", pct(f.path_score)),
        num("fits", pct(f.fit)));
    }
    row.append(el("code", "", f.code), el("span", "", f.title), nums);
    return row;
  }));
}

// A ts_headline snippet marks matches with <b>…</b>; build it as text nodes and <b> elements.
function snippet(text) {
  const out = el("p", "snippet");
  const parts = String(text || "").split(/(<b>|<\/b>)/);
  let bold = false;
  for (const part of parts) {
    if (part === "<b>") { bold = true; continue; }
    if (part === "</b>") { bold = false; continue; }
    if (part) out.append(bold ? el("b", "", part) : document.createTextNode(part));
  }
  return out;
}

// How search read the text (JEV-52): spelling corrections and modern terms, as plain text.
function renderNotes(target, notes) {
  const parts = [];
  for (const c of (notes && notes.corrections) || []) parts.push(`"${c.typed}" read as "${c.corrected}"`);
  for (const e of (notes && notes.expanded) || []) parts.push(`"${e.term}" read as "${e.census}"`);
  target.hidden = parts.length === 0;
  target.textContent = parts.length ? "Searched with: " + parts.join(" · ") : "";
}

async function runSearch() {
  const description = $("description").value.trim();
  if (!description) {
    toast("Type a description first.");
    return;
  }
  const button = $("searchGo");
  button.disabled = true;
  try {
    // No limit: the API returns the measured candidate count (SEARCH_K in questions.py).
    const body = await api("GET", "/naics/search?q=" + encodeURIComponent(description));
    const hits = body.hits;
    $("results-card").hidden = false;
    renderNotes($("results-notes"), body);
    $("results").replaceChildren(...(hits.length ? hits.map((h) => {
      const item = el("li", "result");
      item.append(el("code", "", h.code), el("span", "result-title", h.title), snippet(h.snippet));
      return item;
    }) : [el("li", "muted small", "No industry's official text matches these words.")]));
    $("results-card").scrollIntoView({ behavior: "smooth", block: "start" });
  } catch (error) {
    toast(error.message);
  } finally {
    button.disabled = false;
  }
}

async function classify() {
  const description = $("description").value.trim();
  if (!description) {
    toast("Type a description first.");
    return;
  }
  const button = $("go");
  button.disabled = true;
  button.textContent = mode === "full" ? "Walking the tree…" : isClassical(mode) ? "Deciding with no model…"
    : mode === "search" || mode === "hybrid" ? "Searching, then asking Jev…" : "Asking Jev…";
  try {
    const r = await api("POST", "/classify", { description, mode });
    $("results-card").hidden = true;
    showResult(r, description);
  } catch (error) {
    toast(error.message);
  } finally {
    button.disabled = false;
    button.textContent = "Classify";
  }
}

function showResult(r, description) {
  renderVerdict(r);
  renderNotes($("verdict-notes"), r.search_notes);
  renderAgent(r, description);
  renderWalk(r);
  renderFinalists(r);
}

function selectMode(button) {
  mode = button.dataset.mode;
  for (const b of $("modeSeg").querySelectorAll("button")) b.setAttribute("aria-checked", String(b === button));
}

$("modeSeg").addEventListener("click", (event) => {
  const button = event.target.closest("button");
  if (button) selectMode(button);
});

// Jev on or off: offer only the runs of that kind, keeping the choice when it is still on offer.
$("jevSeg").addEventListener("click", (event) => {
  const button = event.target.closest("button");
  if (!button) return;
  const jev = button.dataset.jev;
  for (const b of $("jevSeg").querySelectorAll("button")) b.setAttribute("aria-checked", String(b === button));
  const runs = [...$("modeSeg").querySelectorAll("button")];
  for (const b of runs) b.hidden = b.dataset.jev !== jev;
  $("agents-card").hidden = jev !== "off";
  if (jev === "off") loadAgents();
  const current = runs.find((b) => b.dataset.mode === mode);
  if (current.hidden) selectMode(runs.find((b) => !b.hidden));
});

// Run all: every run on the same description at once; rows fill in as each reply arrives. A Jev run with no key and
// no recording fails with its reason; the no-model runs always run.
let runResults = [];
async function runAll() {
  const description = $("description").value.trim();
  if (!description) return toast("Type a description first.");
  // Follows the Jev toggle: Jev off runs only the no-model runs, so Jev is never called.
  const jev = $("jevSeg").querySelector("[aria-checked=true]").dataset.jev;
  const runs = runsFor(jev);
  const example = loadedExample && $("description").value.trim() === loadedExample.ops_description.trim()
    ? loadedExample : null;
  $("runs-vs").hidden = !example;
  const button = $("runAll");
  button.disabled = true;
  button.textContent = "Running…";
  $("runs-card").hidden = false;
  $("results-card").hidden = true;
  runResults = runs.map((x) => ({ ...x }));
  const tbody = $("runs");
  tbody.replaceChildren(...runResults.map((x, i) => {
    const tr = el("tr", "pending");
    tr.dataset.index = String(i);
    const vs = el("td", "vs");
    vs.hidden = !example;
    tr.append(el("td", "", x.label), el("td", "", "…"), el("td", "muted", "running"), vs, el("td", "num", ""));
    return tr;
  }));
  $("runs-summary").textContent = "";
  await Promise.all(runResults.map(async (x, i) => {
    const started = performance.now();
    try {
      x.result = await api("POST", "/classify", { description, mode: x.mode });
    } catch (error) {
      x.error = error.message;
    }
    const tr = tbody.children[i];
    tr.className = x.result ? (x.result.gate === "auto_act" ? "act" : "hold") : "failed";
    const badgeCell = el("td");
    if (x.result) {
      const b = jevBadge(x.result);
      badgeCell.append(el("span", "jev-badge " + b.kind, b.text));
    } else {
      badgeCell.append(el("span", "muted", x.jev ? "needs Jev" : "–"));
    }
    const what = x.result ? resultText(x.result) : x.error;
    const verdict = x.result && example ? versusAnswer(x.result, example.expect_code, example.expect_hold) : "";
    const vs = el("td", "vs " + verdict.replace(/[^a-z]+/g, "-"), verdict);
    vs.hidden = !example;
    const seconds = x.result && x.result.seconds ? x.result.seconds.toFixed(2) + "s"
      : ((performance.now() - started) / 1000).toFixed(2) + "s";
    tr.replaceChildren(el("td", "", x.label), badgeCell, el("td", "", what), vs, el("td", "num", seconds));
    $("runs-summary").textContent = runSummary(runResults.filter((y) => y.result || y.error));
  }));
  button.disabled = false;
  button.textContent = "Run all";
  const first = runResults.find((x) => x.result);
  if (first) showResult(first.result, description);
}

$("runAll").addEventListener("click", runAll);

// The classical agents panel: each agent's PEAS spec (GET /v1/agents), loaded once, when Jev off is first chosen.
let agentsLoaded = false;
function loadAgents() {
  if (agentsLoaded) return;
  agentsLoaded = true;
  api("GET", "/agents").then((specs) => {
    $("agents").replaceChildren(...agentGroups(specs).map((group) => {
      const section = el("section", "agent-group");
      section.append(el("h3", "", group.title), el("p", "muted small", group.note));
      const grid = el("div", "agents-grid");
      grid.append(...group.specs.map((spec) => {
        const card = agentCard(spec);
        const box = el("div", "agent");
        const head = el("p", "agent-title", card.title + " ");
        head.append(el("span", "agent-arch", card.badge));
        const dl = el("dl");
        for (const [k, v] of card.rows) dl.append(el("dt", "", k), el("dd", "", v));
        box.append(head, dl);
        return box;
      }));
      section.append(grid);
      return section;
    }));
  }).catch((error) => { agentsLoaded = false; $("agents").replaceChildren(el("p", "muted small", error.message)); });
}
$("runs").addEventListener("click", (event) => {
  const tr = event.target.closest("tr");
  const x = tr && runResults[Number(tr.dataset.index)];
  if (!x || !x.result) return;
  for (const row of $("runs").children) row.classList.toggle("selected", row === tr);
  showResult(x.result, $("description").value.trim());
  $("verdict").scrollIntoView({ behavior: "smooth", block: "start" });
});

// Typed (default) classifies only what you write; an example is opt-in and shows its gold answer.
let loadedExample = null;
function setSource(source) {
  for (const b of $("sourceSeg").querySelectorAll("button")) {
    b.setAttribute("aria-checked", String(b.dataset.source === source));
  }
  $("example").hidden = source !== "example";
  if (source === "typed") {
    $("example").value = "";
    if (loadedExample) $("description").value = "";
    loadedExample = null;
    $("gold").hidden = true;
    $("description").focus();
  }
}
$("sourceSeg").addEventListener("click", (event) => {
  const button = event.target.closest("button");
  if (button) setSource(button.dataset.source);
});
$("go").addEventListener("click", classify);
$("description").addEventListener("input", () => {
  // Editing an example makes it your own description; its gold answer no longer applies.
  if (loadedExample && $("description").value !== loadedExample.ops_description) {
    loadedExample = null;
    $("example").value = "";
    $("gold").hidden = true;
    for (const b of $("sourceSeg").querySelectorAll("button")) {
      b.setAttribute("aria-checked", String(b.dataset.source === "typed"));
    }
    $("example").hidden = true;
  }
});
$("description").addEventListener("keydown", (event) => {
  if (event.key === "Enter" && (event.ctrlKey || event.metaKey)) classify();
});
$("searchGo").addEventListener("click", runSearch);
$("example").addEventListener("change", () => {
  const ex = examples.find((e) => e.id === $("example").value);
  if (!ex) return;
  loadedExample = ex;
  $("description").value = ex.ops_description;
  const gold = $("gold");
  gold.hidden = false;
  gold.textContent = ex.expect_hold ? "Gold answer: hold (too vague)." : `Gold answer: ${ex.expect_code}.`;
});

// Three tabs: Classify (every method so far), Live assist, and Learn. Switching keeps each tab's state.
for (const tab of document.querySelectorAll('[role="tab"]')) {
  tab.addEventListener("click", () => {
    for (const t of document.querySelectorAll('[role="tab"]')) {
      const on = t === tab;
      t.setAttribute("aria-selected", String(on));
      $(t.getAttribute("aria-controls")).hidden = !on;
    }
    if (tab.dataset.tab === "assist") $("assistText").focus();
    if (tab.dataset.tab === "learn") initLearn();
  });
}
initAssist();

// The Swagger docs live on the API origin, not this static page's own origin.
document.querySelector(".api-link").href = window.JEV_NAICS_API + "/docs";

api("GET", "/evals").then((list) => {
  examples = list;
  for (const ex of list) {
    const opt = el("option", "", ex.id.replace(/-/g, " "));
    opt.value = ex.id;
    $("example").append(opt);
  }
}).catch((error) => toast(error.message));
