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
  "noProblems": "No problems found in what the app could check",
  "nothingCompared": "Nothing was compared",
  "comparedLine": "Compared: the pipes on the plumbing plans with the steel walls and braces on the structural plans.",
  "comparedUnknown": "An empty list does not mean the drawings are clear. Read what was not checked.",
  "notCheckedHead": "What was not checked",
};

export function nameList(who) {
  const w = (who || []).filter(Boolean);
  if (w.length < 2) return w[0] || '';
  return `${w.slice(0, -1).join(', ')} and ${w[w.length - 1]}`;
}

export const checkedBy = (who) => LABELS.checkedBy.replace('{name}', nameList(who));

// "<Project> - Takeoff - 2026-12-23.xlsx" for every download, on phone and web (plan_words.download_name).
const KINDS = {
  'takeoff.xlsx': ['Takeoff', 'xlsx'],
  'takeoff.pdf': ['Takeoff', 'pdf'],
  'plan-clash.xlsx': ['Problems to check', 'xlsx'],
  '3d': ['3D model', 'glb'],
};

export function downloadName(project, name, at = new Date()) {
  const [what, ext] = KINDS[name] || ['Plans', String(name).split('.').pop()];
  const clean = String(project || '').replace(/[\u0000-\u001f\u007f\\/:*?"<>|]+/g, ' ').replace(/\s+/g, ' ')
    .replace(/^[ .]+|[ .]+$/g, '').slice(0, 60).replace(/[ .]+$/, '') || 'Project';
  return `${clean} - ${what} - ${at.toISOString().slice(0, 10)}.${ext}`;
}

export const SCANS_LINE = 'These drawings are scans. The app can read very little from scans. Ask your architect for the original PDF.';
