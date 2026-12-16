// The page as a teaching tool, phase L1 (docs/specs/2026-12-15-learn-ui-design.md): what each part of the agent is,
// and why it is code or the one slot a model fills. Fixed copy, no numbers (numbers come only from responses); pure, so
// node can test it; app.js renders it with textContent only.

export const GLOSSARY = {
  environment: {
    term: "Environment",
    what: "What the agent works in: the broker's description, the NAICS 2022 classification, and a person who reviews holds.",
    why: "PEAS starts here: name the task's world before choosing how to act in it.",
  },
  sensors: {
    term: "Sensors",
    what: "How the agent perceives: search over the official Census text, spelling and modern-term reading, the tree.",
    why: "Code, every run. They build the closed list, so the right answer is found before anything decides.",
  },
  decide: {
    term: "Decide (the swappable slot)",
    what: "Action selection: which of the closed list's industries is the answer, and how sure.",
    jev: "Jev fills it: a typed decision model answers over options code built, with a probability code can gate on.",
    off: "Classical agents fill it, with no model. Same slot, same inputs, same gates after it.",
    why: "The only part that changes between Jev on and Jev off, so the difference between them is what the model adds.",
  },
  gates: {
    term: "Gates",
    what: "Checks on the decision before anything acts: did it answer, is the text specific, does the pick clear its bar.",
    why: "Code, every run, and they fail closed: a missing or malformed answer becomes a hold, never a guess.",
  },
  actuator: {
    term: "Actuator",
    what: "What the agent does: emit one real NAICS code, or hold for a person.",
    why: "Code owns it. A hold is an action code takes, never an option a model can choose.",
  },
  performance: {
    term: "Performance",
    what: "How the agent is judged: right codes acted on, no wrong ones, correct holds, measured on fixed eval sets.",
    why: "Every threshold is set from these measurements; changing the model means measuring again.",
  },
  closed_list: {
    term: "Closed list",
    what: "The candidates code found; the decision may only choose among them.",
    why: "A model offered only real industries cannot invent a code.",
  },
  calibrated: {
    term: "Calibrated probability",
    what: "A probability that matches how often it is right: picks at 0.9 are right about 9 times in 10.",
    why: "What makes it safe to act on a bar. Classical confidence here is not calibrated to being right, so it must hold more.",
  },
  one_shot: {
    term: "One-shot prompt",
    what: "Asking a model for the answer directly (\"return the NAICS code\"), with no agent around it.",
    why: "It gives up the closed list, the gates, the calibrated bar, the hold, and every stage that can be measured.",
  },
};

export const ARCHITECTURES = {
  "simple-reflex": "Simple reflex: acts on the current percept alone, by condition-action rules.",
  "model-based-reflex": "Model-based reflex: keeps a model of the world (here, Census text or a learned table) to act on.",
  "goal-based": "Goal-based: searches for a sequence of actions that reaches a goal (here, a path down the NAICS tree).",
  utility: "Utility-based: chooses the action with the highest expected utility, trading a wrong code against a hold.",
  learning: "Learning: a critic, a learning element, and a problem generator improve the agent between releases.",
};

// What each gate prevents, by the hold reason it raises.
const PREVENTS = {
  service_error: "a service error becomes a hold, not a guess",
  invalid_answer: "a malformed answer becomes a hold",
  no_match: "with no candidates, nothing can be chosen",
  too_vague: "text too vague to code is held for a person",
  low_probability: "a pick the decider is not sure enough of is held",
  no_consensus: "disagreeing experts hold instead of guessing",
  misfit: "an answer that does not fit what the business does is held",
  theme: "an answer that does not cover the activity is held",
};
export const gatePrevents = (reason) => PREVENTS[reason] || "";

// The Explain lines for one strip: per box, what it is and why it is code or the slot. `jev` says who filled Decide.
export function explainBox(key, jev) {
  const g = GLOSSARY[key];
  if (!g) return null;
  const what = key === "decide" ? (jev ? g.jev : g.off) : g.what;
  return { term: g.term, what, why: g.why };
}

export const architectureNote = (arch) => ARCHITECTURES[arch] || "";
