// The Learn tab's view (learn.js holds the logic). Builds DOM with textContent only; every number on it is a
// response's own, or one of learn.js's lessons, which a test checks against the docs.

import { agentFlow, renderFlow } from "./flow.js";
import { GLOSSARY } from "./glossary.js";
import { LESSONS, PARTS, STEPS, architectureGroups, compareRuns } from "./learn.js";

const $ = (id) => document.getElementById(id);

function el(tag, cls, text) {
  const node = document.createElement(tag);
  if (cls) node.className = cls;
  if (text !== undefined && text !== null) node.textContent = String(text);
  return node;
}

async function call(method, path, body) {
  const res = await fetch(window.JEV_NAICS_API + "/v1" + path, {
    method, headers: body ? { "Content-Type": "application/json" } : {},
    body: body ? JSON.stringify(body) : undefined,
  });
  const payload = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(typeof payload.detail === "string" ? payload.detail : res.statusText);
  return payload;
}

let examples = [];
let last = { on: null, off: null };
let loaded = false;

const OFF_MODES = { panel: ["classical", "Jev off (the panel)"], flow: ["classical_flow", "Jev off (the flow)"] };
const offChoice = () => (document.querySelector('#learnOffSeg [aria-checked="true"]') || {}).dataset?.off || "panel";

// ---- 2a. the agent: the PEAS figure and the architectures --------------------------------------------------------

function renderFigure() {
  $("learnParts").replaceChildren(...PARTS.map((part) => {
    const g = GLOSSARY[part.key];
    const b = el("button", "learn-part", g.term.replace(" (the swappable slot)", ""));
    b.type = "button";
    b.dataset.part = part.key;
    if (part.key === "decide") b.classList.add("slot");
    b.addEventListener("click", () => showPart(part.key));
    return b;
  }));
  showPart("decide");
}

function showPart(key) {
  for (const b of $("learnParts").children) b.setAttribute("aria-pressed", String(b.dataset.part === key));
  const g = GLOSSARY[key];
  const part = PARTS.find((p) => p.key === key);
  const box = $("learnPart");
  box.replaceChildren(el("p", "learn-part-term", g.term), el("p", "", key === "decide" ? `${g.what} ${g.jev} ${g.off}` : g.what),
    el("p", "muted", g.why), el("p", "small", "In the code: " + part.code));
  for (const [side, r] of [["Jev", last.on], ["Jev off", last.off]]) {
    if (!r || r.error) continue;
    const f = agentFlow(r, { surface: "classify" });
    const b = f && f.boxes.find((x) => x.key === key);
    if (b && b.lines.length) box.append(el("p", "small", `On the last side-by-side run, ${side}: ${b.lines.join(" · ")}`));
  }
}

function renderArchitectures(specs) {
  $("learnArchs").replaceChildren(...architectureGroups(specs).map((g) => {
    const card = el("div", "learn-arch");
    card.append(el("p", "agent-title", g.arch), el("p", "small", g.note));
    const list = el("ul", "learn-agents");
    for (const a of g.agents) {
      const li = el("li", "");
      li.append(el("b", "", a.title), document.createTextNode(` (${a.group === "flow" ? "the flow" : "revision 1"}): ${a.goal}`));
      list.append(li);
    }
    card.append(list);
    return card;
  }));
}

// ---- 2b. side by side ---------------------------------------------------------------------------------------------

async function runSideBySide() {
  const ex = examples.find((e) => e.id === $("learnExample").value);
  const text = $("learnText").value.trim();
  if (!text) return;
  const [mode, label] = OFF_MODES[offChoice()];
  $("learnRun").disabled = true;
  $("learnCompare").replaceChildren(el("li", "muted", "Running both sides…"));
  const settle = (p) => p.catch((error) => ({ error: error.message }));
  const [on, off] = await Promise.all([
    settle(call("POST", "/classify", { description: text, mode: "search" })),
    settle(call("POST", "/classify", { description: text, mode })),
  ]);
  $("learnRun").disabled = false;
  last = { on, off };
  const fromExample = ex && ex.ops_description === text;
  const cmp = compareRuns(on, off, { gold: fromExample ? ex.expect_code : null,
    mustHold: Boolean(fromExample && ex.expect_hold), offLabel: label });
  $("learnCompare").replaceChildren(...cmp.lines.map((line) => el("li", "", line)));
  for (const [side, r, title] of [["On", on, "Jev on (Search + Jev pick)"], ["Off", off, label]]) {
    $(`learnTitle${side}`).textContent = title;
    if (r.error) {
      $(`learnFlow${side}`).replaceChildren(el("li", "muted", r.error));
      continue;
    }
    renderFlow($(`learnFlow${side}`), agentFlow(r, { surface: "classify" }), $("learnExplain").checked);
  }
  showPart((document.querySelector('#learnParts [aria-pressed="true"]') || {}).dataset?.part || "decide");
}

function pickExample(id) {
  const ex = examples.find((e) => e.id === id);
  if (!ex) return;
  $("learnExample").value = id;
  $("learnText").value = ex.ops_description;
}

// ---- 3. guided steps, and 2c. lessons -----------------------------------------------------------------------------

function renderSteps() {
  $("learnSteps").replaceChildren(...STEPS.map((s, i) => {
    const b = el("button", "secondary", `${i + 1}. ${s.title}`);
    b.type = "button";
    b.addEventListener("click", () => {
      for (const x of $("learnSteps").children) x.setAttribute("aria-pressed", String(x === b));
      $("learnTeaches").textContent = s.teaches;
      pickExample(s.id);
      runSideBySide();
    });
    return b;
  }));
}

function renderLessons() {
  $("learnLessons").replaceChildren(...LESSONS.map((l) => {
    const card = el("div", "learn-lesson");
    card.append(el("p", "agent-title", l.title), el("p", "small", l.text), el("p", "muted small", "Source: " + l.source));
    return card;
  }));
}

export function initLearn() {
  if (loaded) return;
  loaded = true;
  renderFigure();
  renderSteps();
  renderLessons();
  call("GET", "/agents").then(renderArchitectures)
    .catch((e) => $("learnArchs").replaceChildren(el("p", "muted small", e.message)));
  call("GET", "/evals").then((list) => {
    examples = list;
    $("learnExample").replaceChildren(el("option", "", "Pick an example, or type your own below"),
      ...list.map((e) => {
        const o = el("option", "", e.id.replace(/-/g, " "));
        o.value = e.id;
        return o;
      }));
  }).catch((e) => $("learnCompare").replaceChildren(el("li", "muted", e.message)));
  $("learnExample").addEventListener("change", () => pickExample($("learnExample").value));
  $("learnRun").addEventListener("click", runSideBySide);
  $("learnExplain").addEventListener("change", () => { if (last.on || last.off) runSideBySide(); });
  $("learnOffSeg").addEventListener("click", (event) => {
    const b = event.target.closest("button");
    if (!b) return;
    for (const x of $("learnOffSeg").children) x.setAttribute("aria-checked", String(x === b));
    if (last.on || last.off) runSideBySide();
  });
}
