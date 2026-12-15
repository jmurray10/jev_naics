// Headings for the candidate list (JEV-57 demo review). On a hold nothing was chosen, so the list is titled as
// candidates: a percentage under a hold must not read as "it is that sure". Pure, so node can test it.
export function finalistsHeading(r) {
  const single = { classical_tree: "tree", classical_search: "search" }[r.mode];
  if (single) {
    // One classical expert alone decided: no model, and no vote.
    if (r.gate !== "auto_act") {
      return {
        title: "Candidates it considered (none chosen)",
        note: `Held for a person, so no code was assigned. Only the ${single} expert decided here, and its own `
          + "confidence did not clear its bar, or a fit check held it. The votes column shows which experts named each one.",
        pickLabel: "votes",
        factLabel: "votes",
      };
    }
    return {
      title: `What the ${single} expert chose`,
      note: `No model ran. The ${single} expert alone chose this industry, and its own confidence cleared its measured `
        + "bar; the theme and exclusion checks passed.",
      pickLabel: "votes",
      factLabel: "votes",
    };
  }
  if (r.mode === "classical") {
    // Jev off: no model picked anything, so the list is titled by the experts' vote.
    if (r.gate !== "auto_act") {
      return {
        title: "Candidates it considered (none chosen)",
        note: "Held for a person, so no code was assigned. These are the top search results; the votes column says "
          + "which experts (search, the Census index, the tree search) named each one. It acts only when all three agree.",
        pickLabel: "votes",
        factLabel: "votes",
      };
    }
    return {
      title: "What all three experts agreed on",
      note: "No model ran. Search, the Census index, and a best-first search down the NAICS tree each named an "
        + "industry from the Census text; code acted because all three named the same one.",
      pickLabel: "votes",
      factLabel: "votes",
    };
  }
  const fromSearch = r.mode === "search" || r.mode === "hybrid";
  const fellBack = r.mode === "hybrid" && r.fallback;
  const note = fellBack
    ? "Search was unsure, so the tree walk ran and its end points joined the search results (listed last). Jev read each one's official description, examples, index entries, and what it is not, picked one, and checked each one's fit."
    : fromSearch
    ? "The top search results. Jev read each one's official description, examples, index entries, and what it is not, picked one in a single call, and checked each one's fit."
    : "The walk's end points. One final pick chooses among them with each industry's description and index terms; each also gets a fit check.";
  if (r.gate !== "auto_act") {
    return {
      title: "Candidates it considered (none chosen)",
      note: "Held for a person, so no code was assigned. These are the industries Jev weighed"
        + (fromSearch ? " from the top search results" : " at the end of the tree walk")
        + "; the lean column is a diagnostic, not a suggestion.",
      pickLabel: "lean",
      factLabel: "lean",
    };
  }
  return { title: fromSearch ? "What Jev picked among" : "Finalists", note, pickLabel: "final pick", factLabel: "pick" };
}
