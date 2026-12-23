/**
 * The words of the plan tools, in one place: the beta line, and how a number says where it came from.
 * backend/lib/plan_words.py holds the same words (a test keeps the two equal). Pure.
 */

// On every screen and export of the plan tools while they are in beta. EMPTY IT TO REMOVE IT (and in plan_words.py).
export const BETA_LINE = "Beta. Check these numbers against the drawings before you order or build.";

export const LABELS = {
  "read": "Read from the drawings",
  "checkedBy": "Checked by {name}",
  "partlyChecked": "Read from the drawings, partly checked by {name}",
  "notFinished": "Not finished",
  "howWeKnow": "How we know",
  "takeoffTitle": "Takeoff: what the drawings show",
};

export function nameList(who) {
  const w = (who || []).filter(Boolean);
  if (w.length < 2) return w[0] || '';
  return `${w.slice(0, -1).join(', ')} and ${w[w.length - 1]}`;
}

export const checkedBy = (who) => LABELS.checkedBy.replace('{name}', nameList(who));
