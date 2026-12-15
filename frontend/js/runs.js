// Run all, and the Jev badge: every way to classify one description, side by side, and for each one whether a model
// was used. The badge reads the response's own `calls` and `model`, so it reports what happened. Pure, so node can
// test it; no DOM here.

// The runs, Jev on first. `jev` is what the run is built to do; the badge still reads what the reply says.
export const RUNS = [
  { mode: "hybrid", label: "Search + tree fallback", jev: true },
  { mode: "search", label: "Search + Jev pick", jev: true },
  { mode: "full", label: "Tree walk (Jev)", jev: true },
  { mode: "classical", label: "Expert vote", jev: false },
  { mode: "classical_tree", label: "Tree walk (classical)", jev: false },
  { mode: "classical_search", label: "Search only (classical)", jev: false },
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
