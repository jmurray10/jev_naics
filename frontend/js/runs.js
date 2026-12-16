// Run all, and the Jev badge: every way to classify one description, side by side, and for each one whether a model
// was used. The badge reads the response's own `calls` and `model`, so it reports what happened. Pure, so node can
// test it; no DOM here.

// The runs, Jev on first. `jev` is what the run is built to do; the badge still reads what the reply says.
export const RUNS = [
  { mode: "hybrid", label: "Search + tree fallback", jev: true },
  { mode: "search", label: "Search + Jev pick", jev: true },
  { mode: "full", label: "Tree walk (Jev)", jev: true },
  { mode: "classical", label: "Panel · utility", jev: false },
  { mode: "classical_flow", label: "Flow · retrieve, rank, code", jev: false },
  { mode: "classical_tree", label: "Tree-walk agent · goal-based", jev: false },
  { mode: "classical_search", label: "Search agent · simple reflex", jev: false },
];

export const isClassical = (mode) => String(mode || "").startsWith("classical");

// Jev was used when the reply counted a model call or names a model; anything else is "no model". A reply that names
// a model counts as used even with no calls counted, so the badge never under-reports Jev.
export function jevBadge(r) {
  const calls = (r && r.calls) || 0;
  if (calls > 0 || (r && r.model)) return { kind: "jev", text: `Jev: ${calls} call${calls === 1 ? "" : "s"}` };
  return { kind: "off", text: "No model: 0 calls" };
}

// One line over the table: how many runs agree on the most-chosen code, how many of those used no model, and what
// else happened (other codes, holds, runs that could not run).
export function runSummary(rows) {
  const coded = rows.filter((x) => x.result && x.result.gate === "auto_act" && x.result.code);
  const held = rows.filter((x) => x.result && !(x.result.gate === "auto_act" && x.result.code)).length;
  const failed = rows.filter((x) => !x.result).length;
  const tail = [held && `${held} held`, failed && `${failed} could not run`].filter(Boolean);
  if (!coded.length) return ["No run coded it", ...tail].join(" · ");
  const counts = new Map();
  for (const x of coded) counts.set(x.result.code, (counts.get(x.result.code) || 0) + 1);
  const [top, n] = [...counts.entries()].sort((a, b) => b[1] - a[1] || a[0].localeCompare(b[0]))[0];
  const free = coded.filter((x) => x.result.code === top && jevBadge(x.result).kind === "off").length;
  const others = counts.size - 1;
  const head = `${n} of ${rows.length} runs agree on ${top}` + (free ? ` (${free} without a model)` : " (all with Jev)");
  return [head, others && `${others} other code${others === 1 ? "" : "s"}`, ...tail].filter(Boolean).join(" · ");
}

// Run all follows the Jev toggle: Jev off runs only the no-model runs, so it never makes a Jev call; Jev on runs all
// seven, so the two kinds can be compared.
export const runsFor = (jev) => RUNS.filter((x) => jev === "on" || !x.jev);

// What a run had picked before it held: a single expert's pick, the vote's or the coder's candidate, or Jev's most
// probable finalist. A hold is not "nothing": it is a pick that did not clear its bar or a check.
export function heldPick(r) {
  if (!r || (r.gate === "auto_act" && r.code)) return null;
  const c = r.classical || {};
  if (c.single) return c.single.candidate || null;
  if (c.decision) return c.decision.candidate || null;
  const ranked = (r.finalists || []).filter((f) => f.p !== null && f.p !== undefined).sort((a, b) => b.p - a.p);
  return ranked.length ? ranked[0].code : null;
}

export function resultText(r) {
  if (r.gate === "auto_act" && r.code) return `${r.code} ${r.title || ""}`.trim();
  const pick = heldPick(r);
  return `Hold: ${String(r.hold_reason || "hold").replace(/_/g, " ")}` + (pick ? ` · its pick ${pick}` : "");
}

// Against a picked example's answer (gold code, or a case that must hold): right, wrong, a correct hold, or a hold
// whose pick was right or wrong. Typed text has no answer, so nothing is said.
export function versusAnswer(r, gold, mustHold) {
  if (!gold && !mustHold) return "";
  const coded = r.gate === "auto_act" && r.code;
  if (mustHold) return coded ? "wrong" : "correct hold";
  if (coded) return r.code === gold ? "right" : "wrong";
  const pick = heldPick(r);
  return pick ? `held · pick ${pick === gold ? "right" : "wrong"}` : "held";
}
