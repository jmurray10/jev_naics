import { architectureNote } from "./glossary.js";

// The classical agents panel: each agent's PEAS spec (GET /v1/agents, from backend/agents/classical/*/agent.yaml)
// as a card. Pure, so node can test it; app.js renders it with textContent only.

const TITLES = {
  panel: "Panel", search: "Search agent", index: "Index agent", tree_walk: "Tree-walk agent", assist: "Assist agent",
  learning: "Learning agent", search_retriever: "Search retriever", index_retriever: "Index retriever",
  vector_retriever: "Vector retriever", ranker: "Ranker", coder: "Coder",
};

// The two sets of agents, as GET /v1/agents groups them: revision 1 decides Jev off; revision 2's flow is a
// comparison run, its agents in node order.
const GROUPS = [
  ["panel", "Revision 1 · the panel decides Jev off",
    "Three experts vote; the panel acts when they agree or the expected utility of acting beats holding."],
  ["flow", "Revision 2 · the flow (comparison run: Flow · retrieve, rank, code)",
    "Agents as nodes: four retrievers in parallel, fusion, the ranker, then the coder; each node's output is " +
    "checked before the next takes it."],
];

export function agentGroups(specs) {
  return GROUPS.map(([key, title, note]) => ({ key, title, note,
    specs: (specs || []).filter((s) => (s.group || "panel") === key) })).filter((g) => g.specs.length);
}

export const agentTitle = (name) => TITLES[name] || String(name || "").replace(/_/g, " ");

const names = (items) => (items || []).map((x) => x.name).join(" · ");

export function agentCard(spec) {
  const rows = [
    ["Goal", spec.goal],
    ["Architecture", architectureNote(spec.architecture)],
    ["Algorithm", spec.algorithm],
    ["Performance", (spec.performance && spec.performance.metrics || []).join(" · ")],
    ["Environment", spec.environment && spec.environment.type],
    ["Sensors", names(spec.sensors)],
    ["Actuators", names(spec.actuators)],
  ];
  if (spec.problem) {
    const p = spec.problem;
    rows.push(["Search problem", [p.states && `states: ${p.states}`, p.actions && `actions: ${p.actions}`,
      p.goal_test && `goal test: ${p.goal_test}`].filter(Boolean).join(" · ")]);
  }
  if (spec.parts) rows.push(["Parts", Object.entries(spec.parts).map(([k, v]) => `${k.replace(/_/g, " ")}: ${v}`).join(" · ")]);
  return { title: agentTitle(spec.name), badge: spec.architecture, rows: rows.filter(([, v]) => v) };
}
