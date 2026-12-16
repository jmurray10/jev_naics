// The Learn tab (docs/specs/2026-12-15-learn-ui-design.md, phases L2 and L3): what a PEAS agent is, the AI agent
// architectures with real agents, and what a model adds to the design without replacing it. Pure, so node can test it;
// learn-view.js renders it with textContent only. Every number here is also in CALIBRATION.md or
// docs/WHY_PEAS_AND_WHERE_THE_MODEL_GOES.md (a test checks), and the side-by-side lines are computed from the two
// responses, never written in advance.

import { heldPick, versusAnswer } from "./runs.js";
import { ARCHITECTURES } from "./glossary.js";
import { agentTitle } from "./agents.js";

// The parts of the PEAS agent, as the figure shows them, with where each lives in the code.
export const PARTS = [
  { key: "performance", code: "backend/evals/, experiments/classical/regress.py, CALIBRATION.md" },
  { key: "environment", code: "the request; data/census-2022/ (the NAICS 2022 classification)" },
  { key: "sensors", code: "db.py (search), terms.py (spelling, modern terms), tree.py, classical.py (reading)" },
  { key: "decide", code: "Jev on: search_pick.py, full.py, hybrid.py; Jev off: classical.py, agents/" },
  { key: "gates", code: "_jev/gate.py; the bars in questions.py" },
  { key: "actuator", code: "FullResult.gate: auto_act (one real code) or hold" },
];

// The guided steps: page examples (GET /v1/evals) with recorded Jev answers, each chosen to teach one thing.
export const STEPS = [
  { id: "veterinary-clinic", title: "The loop, end to end",
    teaches: "Sensors find candidates, the slot decides, the gates check, code acts. Watch which parts are the same on both sides." },
  { id: "long-haul-trucking", title: "Siblings",
    teaches: "Long-distance truckload and less-than-truckload share almost every word. Telling them apart is judgment, not retrieval." },
  { id: "electrical-contractor", title: "What the business does, not what it handles",
    teaches: "An electrical contractor installs lighting; a manufacturer makes it. Product words pull toward the wrong sector." },
  { id: "esp-no-naics", title: "Modern words, and software sold to an industry",
    teaches: "Sensors read \"SaaS\" before anything decides; the hard part is software for warehouses, coded as software." },
  { id: "underspecified-ops", title: "Holding is an answer",
    teaches: "There is nothing to code here. A hold is an action code owns; neither side may guess." },
];

// The lessons, each one claim with the numbers behind it (`numbers` must appear in `source`; a test checks).
export const LESSONS = [
  { title: "The design finds the answer",
    text: "The correct code is among search's candidates for all 50 dev cases that have one. Code built that list; no model was needed to put the answer on the table.",
    numbers: ["50"], source: "docs/WHY_PEAS_AND_WHERE_THE_MODEL_GOES.md" },
  { title: "The model judges it",
    text: "With the same 10 candidates, Jev codes 32 of the 33 examples; the classical search agent codes 1 and holds 20 whose pick was right. The difference is judgment between candidates code already found.",
    numbers: ["32", "33", "20"], source: "docs/WHY_PEAS_AND_WHERE_THE_MODEL_GOES.md" },
  { title: "Classical code is safe because it holds",
    text: "The panel makes no wrong code on the 33 examples, and codes 438 of 5,000 real company profiles: safe, free, and it holds most of what it sees.",
    numbers: ["438"], source: "CALIBRATION.md" },
  { title: "Better design narrows the gap; it does not close it",
    text: "The flow (four retrievers, a learned ranker, a utility-based coder) codes 26 of the 33 with none wrong, and 425 label matches on 5,000 profiles against the panel's 212. Jev codes 32.",
    numbers: ["26", "425", "212"], source: "CALIBRATION.md" },
  { title: "A model belongs in a slot, not in place of the design",
    text: "A one-shot prompt (\"return the NAICS code\") gives up the closed list, the fail-closed gates, the calibrated bar, the code-owned hold, and every stage that can be measured. Here the model fills one slot and the design keeps all of them.",
    numbers: [], source: "docs/WHY_PEAS_AND_WHERE_THE_MODEL_GOES.md" },
  { title: "Where a person fits",
    text: "The learning agent's problem generator picks the held cases nearest the coder's bar for a person to label; the critic, never a model, decides whether a refit ships.",
    numbers: [], source: "docs/CLASSICAL_AGENTS_PEAS.md" },
];

const ORDER = ["simple-reflex", "model-based-reflex", "goal-based", "utility", "learning"];

// The five architectures, each with the real agents that implement it (GET /v1/agents), revision 1 and the flow.
export function architectureGroups(specs) {
  return ORDER.map((arch) => ({
    arch, note: ARCHITECTURES[arch],
    agents: (specs || []).filter((s) => s.architecture === arch)
      .map((s) => ({ name: s.name, title: agentTitle(s.name), group: s.group || "panel", goal: s.goal })),
  })).filter((g) => g.agents.length);
}

const acted = (r) => Boolean(r && r.gate === "auto_act" && r.code);
const reason = (r) => String((r && r.hold_reason) || "hold").replace(/_/g, " ");
const pct = (p) => (typeof p === "number" ? `P ${p.toFixed(2)}` : "");

// The candidates each side decided over: search's rows for Jev's search pick and the panel, the ranked list for the flow.
function candidates(r) {
  return (r && r.finalists || []).map((f) => f.code);
}

// The side-by-side comparison: one description, Jev on and Jev off, the same agent with a different Decide. `on` or
// `off` may be {error} (Jev's side needs a key when the text has no recorded answer). `gold`/`mustHold` come from a
// page example; typed text has neither, and then nothing is said about right or wrong.
export function compareRuns(on, off, { gold = null, mustHold = false, offLabel = "Jev off" } = {}) {
  const lines = ["The same agent on both sides: the same sensors, closed list, gates, and actuators. Only Decide differs."];
  if (on && on.error) {
    lines.push(`Jev's side could not run: ${on.error}. Typed text has no recorded Jev answer, so Jev runs only where the API has a key.`);
  }
  if (off && off.error) lines.push(`${offLabel} could not run: ${off.error}.`);
  const okOn = on && !on.error ? on : null;
  const okOff = off && !off.error ? off : null;
  if (okOn && okOff) {
    const a = candidates(okOn);
    const b = candidates(okOff);
    const same = a.length === b.length && a.every((c) => b.includes(c));
    const pickOn = okOn.code || heldPick(okOn);
    if (same) lines.push(`Both decided over the same ${a.length} candidates, found by the same code.`);
    else if (pickOn) lines.push(`${offLabel} decided over its own list (${b.length} shown); Jev's choice ${pickOn} is ${b.includes(pickOn) ? "in it" : "not in it"}.`);
    lines.push(outcome(okOn, okOff, offLabel));
  }
  const verdicts = {};
  if (gold || mustHold) {
    if (okOn) verdicts.on = versusAnswer(okOn, gold, mustHold);
    if (okOff) verdicts.off = versusAnswer(okOff, gold, mustHold);
    const parts = [okOn && `Jev ${verdicts.on}`, okOff && `${offLabel} ${verdicts.off}`].filter(Boolean);
    if (parts.length) lines.push(`Against the answer (${mustHold ? "a hold" : gold}): ${parts.join("; ")}.`);
  }
  return { lines, verdicts };
}

function outcome(on, off, offLabel) {
  const offPick = off.code || heldPick(off);
  if (acted(on) && acted(off)) {
    return on.code === off.code ? `Both coded ${on.code}. Here the design alone was enough.`
      : `They coded different industries: Jev ${on.code}, ${offLabel} ${off.code}.`;
  }
  if (acted(on) && !acted(off)) {
    return offPick === on.code
      ? `Both chose ${on.code}. ${offLabel} held it (${reason(off)}); Jev coded it (${pct(on.probability)}). That difference is the model's judgment, inside the same design.`
      : `Jev coded ${on.code} (${pct(on.probability)}); ${offLabel} held (${reason(off)})${offPick ? `, its pick ${offPick}` : ""}.`;
  }
  if (!acted(on) && acted(off)) return `Jev held (${reason(on)}); ${offLabel} coded ${off.code}.`;
  return `Both held: Jev (${reason(on)}), ${offLabel} (${reason(off)}). Holding is an action code owns.`;
}
