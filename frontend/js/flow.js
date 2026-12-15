import { agentTitle } from "./agents.js";

// "How the agent decided": the PEAS loop as five boxes, filled only from the API's response (nothing is
// invented). Environment -> Sensors -> Decide -> Gates -> Actuator. Decide is the one slot that changes between
// Jev and Jev off; the rest is the same agent code either way. agentFlow is pure, so node can test it; the
// render functions build DOM with textContent only.

const pct = (x) => (x === null || x === undefined ? "–" : Math.round(x * 100) + "%");
const EXPERTS = ["search", "index", "tree"];

// Jev off's gates, in the order classical.py checks them; each names the hold reason it raises.
function classicalGates(c) {
  const n = (c.specific_words || []).length;
  const specs = [
    ["Search ran", ["service_error"]],
    ["Industries matched", ["no_match"]],
    [`At least ${c.min_specific_words ?? 3} specific Census words (${n})`, ["too_vague"]],
    c.single
      ? [`The ${c.single.expert} expert's ${c.single.measure} clears ${c.single.bar} (${c.single.confidence.toFixed(2)})`,
        ["low_probability"]]
      : [c.decision ? `All three agree, or learned P(right) ≥ ${c.decision.bar} (P ${c.decision.probability.toFixed(2)})`
        : "All three experts agree", ["no_consensus"]],
    [c.theme ? `It covers what the business does ("${c.theme.text}")` : "It covers what the business does",
      ["theme"]],
    ["No Census exclusion rules it out", ["misfit"]],
  ];
  // Both fit checks hold as misfit; vetoed_by says which one fired.
  const fired = c.outcome === "misfit" && c.vetoed_by === "theme" ? "theme" : c.outcome;
  return ordered(specs, fired === "auto_act" ? null : fired);
}

// Gates whose order is known: before the one that fired passed, after it were not reached.
function ordered(specs, fired) {
  const at = fired ? specs.findIndex(([, reasons]) => reasons.includes(fired)) : -1;
  if (fired && at < 0) return specs.map(([label]) => ({ label, state: "unknown" }));
  return specs.map(([label], i) => ({ label, state: !fired || i < at ? "pass" : i === at ? "fail" : "skip" }));
}

// With Jev on Classify, the response names the gate that fired but not the order the others ran in, so a hold
// shows that one gate and claims nothing about the rest.
function jevClassifyGates(r) {
  const specs = [
    ["Jev answered, well-formed", ["service_error", "invalid_answer"]],
    ...(r.mode === "full" ? [] : [["Industries matched", ["no_match"]]]),
    ["Not too vague (Jev's check, code's bar)", ["too_vague"]],
    ["The pick's probability clears its bar", ["low_probability"]],
    ["The pick fits the business (Jev's check, code's bar)", ["misfit"]],
  ];
  if (r.gate === "auto_act") return specs.map(([label]) => ({ label, state: "pass" }));
  return specs.map(([label, reasons]) => ({ label, state: reasons.includes(r.hold_reason) ? "fail" : "unknown" }));
}

// The assist runs its checks, then the walk (assist.py), so the order is known.
function jevAssistGates(r) {
  const specs = [
    ["Jev answered", ["ERROR"]],
    ["Jev's completeness checks pass", ["NEEDS_INFO", "TOO_SHORT"]],
    ["The walk reaches one code over its bar", ["PARTIAL", "AMBIGUOUS"]],
  ];
  return ordered(specs, r.status === "CODED" ? null : r.status);
}

const ASSIST_ACTION = {
  NEEDS_INFO: "Show one fixed tip", AMBIGUOUS: "Ask the pick-list question", PARTIAL: "Show the level it supports",
  TOO_SHORT: "Wait for more words", ERROR: "Show nothing",
};

export function agentFlow(r, ctx = {}) {
  if (!r) return null;
  const assist = ctx.surface === "assist";
  const c = r.classical || null;
  const calls = r.calls ?? 0;
  const searched = (r.finalists || []).filter((f) => f.search_rank !== null && f.search_rank !== undefined).length;

  const environment = { key: "environment", title: "Environment", swappable: false,
    lines: ["The broker's description", ...(ctx.words ? [`${ctx.words} words`] : [])] };

  let sensors;
  if (c) {
    sensors = [searched ? `Postgres full-text search: ${searched} candidate${searched === 1 ? "" : "s"}` : "Postgres full-text search",
      "Census index entries", "NAICS tree: 1,012 industries", `${(c.specific_words || []).length} specific Census words`,
      ...(c.readings || []).map((x) => `read "${x.typed}" as ${x.read.join(", ")} (Lesk)`)];
  } else if (assist) {
    sensors = ctx.engine === "refine" ? ["All 1,012 industries, in blocks", "Lexicon of modern terms"]
      : ["NAICS tree, level by level"];
  } else if (r.mode === "full") {
    sensors = ["NAICS tree, level by level"];
  } else {
    sensors = [`Postgres full-text search: ${searched} candidate${searched === 1 ? "" : "s"}`, "Spelling and modern-term reading",
      ...(r.mode === "hybrid" ? ["NAICS tree, if search is unsure"] : [])];
  }

  const agentName = c && c.agent ? agentTitle(c.agent.name).toLowerCase() : null;
  const eu = c && c.decision && c.decision.expected_utility;
  const decide = c && c.single ? {
    title: c.agent ? `Decide: the ${agentName} alone (${c.agent.architecture}; no model)`
      : `Decide: the ${c.single.expert} expert alone (no model)`,
    lines: [`${c.single.expert} → ${c.single.candidate || "none"}`,
      `${c.single.measure} ${c.single.confidence.toFixed(2)} (bar ${c.single.bar})`],
    badge: "0 model calls",
  } : c ? {
    title: c.agent ? `Decide: the ${agentName} (${c.agent.architecture}, multi-agent; no model)`
      : "Decide: three classical experts vote (no model)",
    lines: [...EXPERTS.map((e) => `${e} → ${c.votes?.[e] || "abstained"}`),
      ...(c.decision ? [`learned P(right) ${c.decision.probability.toFixed(2)} for ${c.decision.candidate}`] : []),
      ...(eu ? [`EU(act) ${eu.act.toFixed(2)} vs EU(hold) ${eu.hold.toFixed(2)}`] : [])],
    badge: "0 model calls",
  } : {
    title: assist ? "Jev answers the checks and picks from closed lists" : "Jev picks from the closed list code built",
    lines: assist ? [r.naics ? `picked ${r.naics}` : "no single code yet"]
      : [r.code ? `picked ${r.code} (${pct(r.probability)})` : "no code acted on"],
    badge: `${calls} Jev call${calls === 1 ? "" : "s"}`,
  };

  const gates = c ? classicalGates(c) : assist ? jevAssistGates(r) : jevClassifyGates(r);

  let action;
  if (assist) {
    action = r.status === "CODED" ? `Show code ${r.naics} ${r.naics_title || ""}`.trim()
      : ASSIST_ACTION[r.status] || r.status;
  } else {
    action = r.gate === "auto_act" ? `Act: ${r.code} ${r.title || ""}`.trim()
      : `Hold for a person (${String(r.hold_reason || "hold").replace(/_/g, " ")})`;
  }
  const acted = assist ? r.status === "CODED" : r.gate === "auto_act";

  return {
    jev: !c,
    boxes: [
      environment,
      { key: "sensors", title: "Sensors (code)", swappable: false, lines: sensors },
      { key: "decide", swappable: true, ...decide },
      { key: "gates", title: "Gates (code)", swappable: false, lines: [], gates },
      { key: "actuator", title: "Actuator (code)", swappable: false, lines: [action, "code owns this action"],
        tone: acted ? "act" : "hold" },
    ],
  };
}

function el(tag, cls, text) {
  const node = document.createElement(tag);
  if (cls) node.className = cls;
  if (text !== undefined && text !== null) node.textContent = String(text);
  return node;
}

const MARK = { pass: "✓", fail: "✗", skip: "–", unknown: "·" };
const STATE_TEXT = { pass: "passed", fail: "held here", skip: "not reached", unknown: "not reported" };

export function renderFlow(container, f) {
  if (!f) {
    container.replaceChildren();
    return;
  }
  container.replaceChildren(...f.boxes.map((b) => {
    const box = el("li", "flow-box" + (b.swappable ? " swap" + (f.jev ? " jev" : " off") : "") + (b.tone ? " " + b.tone : ""));
    box.dataset.key = b.key;
    if (b.swappable) box.append(el("p", "flow-slot", f.jev ? "the one slot Jev fills" : "same slot, no model"));
    box.append(el("p", "flow-title", b.title));
    for (const line of b.lines) box.append(el("p", "flow-line", line));
    if (b.gates) {
      const list = el("ul", "flow-gates");
      for (const g of b.gates) {
        const item = el("li", "gate " + g.state);
        item.title = STATE_TEXT[g.state];
        item.append(el("span", "gate-mark", MARK[g.state]), el("span", "", g.label));
        list.append(item);
      }
      box.append(list);
    }
    if (b.badge) box.append(el("p", "flow-badge", b.badge));
    return box;
  }));
}

// Jev off's tree expert, level by level: what the uniform-cost search weighed and the branch it took. The bars are
// the search's own edge probabilities (cosine similarity, softmaxed), never a model's.
export function renderTreeSearch(container, ts) {
  if (!ts) {
    container.replaceChildren();
    return;
  }
  container.replaceChildren(...ts.levels.map((level) => {
    const box = el("div", "level");
    box.append(el("p", "level-head", `Level ${level.level} · ${level.expanded.length} node` +
      `${level.expanded.length === 1 ? "" : "s"} expanded · took ${level.chosen} · path so far ${pct(level.path_probability)}`));
    const nodes = el("div", "nodes");
    level.expanded.forEach((at, i) => {
      const node = el("div", "node" + (i === 0 ? "" : " aside"));
      const title = el("p", "node-title");
      title.append(el("code", "", at.node === "root" ? "all" : at.node), document.createTextNode(at.title));
      node.append(title);
      if (i > 0) node.append(el("p", "muted small", "Also expanded at this depth; the search left it for a more probable path."));
      for (const opt of at.top) {
        const row = el("div", "opt" + (i === 0 && opt.code === level.chosen ? " kept" : ""));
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
    });
    box.append(nodes);
    return box;
  }));
}
