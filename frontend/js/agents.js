// The classical agents panel: each agent's PEAS spec (GET /v1/agents, from backend/agents/classical/*/agent.yaml)
// as a card. Pure, so node can test it; app.js renders it with textContent only.

const TITLES = {
  panel: "Panel", search: "Search agent", index: "Index agent", tree_walk: "Tree-walk agent", assist: "Assist agent",
  learning: "Learning agent",
};

export const agentTitle = (name) => TITLES[name] || String(name || "").replace(/_/g, " ");

const names = (items) => (items || []).map((x) => x.name).join(" · ");

export function agentCard(spec) {
  const rows = [
    ["Goal", spec.goal],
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
