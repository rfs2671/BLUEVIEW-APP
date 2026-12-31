/**
 * Plain words for "Drawings that disagree" on Takeoff & Model (backend lib/plan_disagree.py).
 * Pure: no React, no network. The server writes each sentence (it names both sheets and both printed
 * figures); this file only decides how the section is headed, ordered and described.
 */

/** Kinds shown as ordinary rows, in the order a person should meet them. */
export const KIND_ORDER = [
  'drawings_disagree_slab',
  'drawings_disagree_legend',
  'drawings_disagree_wall',
  'drawings_disagree_size',
  'drawings_disagree_elevation',
  'drawings_disagree_schedule',
  'tag_not_in_schedule_counted',
  'schedule_type_not_on_plans',
  'drawings_disagree_light_air',
  'light_air_short',
  'light_air_apt_missing',
  'light_air_marginal',
];

/** The findings in reading order: real disagreements first, the small rounding-sized note last. */
export function orderedFindings(data) {
  const list = data && Array.isArray(data.findings) ? data.findings : [];
  const rank = (k) => { const i = KIND_ORDER.indexOf(k); return i < 0 ? KIND_ORDER.length : i; };
  return list.map((f, i) => ({ f, i })).sort((a, b) => rank(a.f.kind) - rank(b.f.kind) || a.i - b.i).map((x) => x.f);
}

/** "Drawings that disagree (3)". Nothing is counted for a set that was not compared. */
export function sectionTitle(data) {
  const n = data && Number.isFinite(data.count) ? data.count : 0;
  return `Drawings that disagree (${n})`;
}

/** The one line under the heading. null: show no section at all (nothing was read, or it cannot be read). */
export function sectionIntro(data) {
  if (!data) return null;
  if (data.state === 'found') {
    return 'These are places where the drawings say two different things. Each one says which sheets, and what each sheet says. Check them with the architect before you order.';
  }
  if (data.state === 'none') {
    return 'We compared the drawings with each other and found nothing that disagrees.';
  }
  if (data.state === 'unread') {
    return 'The drawings could not be compared with each other on the last reading. Read the drawings again to try once more.';
  }
  return null;
}

/** What was compared, in a few plain words, for the quiet line under the list. */
export function comparedLine(data) {
  const c = data && data.compared;
  if (!c) return '';
  const bits = [];
  if (c.size_labels_paired) bits.push(`${c.size_labels_paired} door and window sizes`);
  if (c.light_air_rows) bits.push(`${c.light_air_rows} lines of the light and air table`);
  if (c.units_listed) bits.push(`the ${c.units_listed} apartments in the unit list`);
  return bits.length ? `We compared ${bits.join(', ')}.` : '';
}

/** The words on the button that opens the pictures of one finding. */
export function pictureButton(open, n) {
  const many = n > 1;
  return open ? 'Hide the drawing' : (many ? 'See it on the drawing' : 'See it on the drawing');
}

/** What to say about one place above its picture: the sheet and what it prints there. */
export function placeCaption(place) {
  if (!place) return '';
  if (place.what) return place.what;
  const sheet = place.sheet ? `On ${place.sheet}` : 'On the drawing';
  return place.printed ? `${sheet} it says: ${place.printed}` : sheet;
}

/** Plain note for the grouped rounding-sized line (its own explanation is in the sentence). */
export function isGroup(finding) {
  return !!finding && finding.kind === 'light_air_marginal';
}
