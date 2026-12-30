/** An address typed by a person, tidied; '' when there is nothing to look up. */
export function newAddress(typed, now) {
  const t = String(typed || '').replace(/\s+/g, ' ').trim();
  return t.length < 5 || t === String(now || '').trim() ? '' : t;
}

const SHORT = { STREET: 'ST', STR: 'ST', AVENUE: 'AVE', AV: 'AVE', ROAD: 'RD', BOULEVARD: 'BLVD', PLACE: 'PL', COURT: 'CT', DRIVE: 'DR', LANE: 'LN',
  PARKWAY: 'PKWY', TERRACE: 'TER', HIGHWAY: 'HWY', SQUARE: 'SQ', NORTH: 'N', SOUTH: 'S', EAST: 'E', WEST: 'W' };
const TYPES = new Set(['ST', 'AVE', 'RD', 'BLVD', 'PL', 'CT', 'DR', 'LN', 'PKWY', 'TER', 'HWY', 'SQ']);
const streetOf = (v) => String(v || '').split(',')[0].toUpperCase().replace(/[.]/g, '').replace(/\b(\d+)(ST|ND|RD|TH)\b/g, '$1').trim().split(/\s+/).map((w) => SHORT[w] || w);

/** Two ways to write one number and street ("9 Oak St", "9 OAK STREET, Bronx, NY, USA"): on a screen it stands once. */
export function sameAddress(a, b) {
  const [x, y] = [streetOf(a), streetOf(b)];
  if (!x[0] || !y[0]) return false;
  const bare = (w) => (w.length > 2 && TYPES.has(w[w.length - 1]) ? w.slice(0, -1) : w);
  const typed = (w) => bare(w).length < w.length;
  return typed(x) && typed(y) ? x.join(' ') === y.join(' ') : bare(x).join(' ') === bare(y).join(' ');
}

/** The city's list answered with another place, or with more than one, when the address came in, and nobody has looked at it yet: the job has no building number. */
export const toCheck = (project) => Boolean(project && project.address_unmatched === 'unseen');
export const CHECK_WORDS = 'The city does not list this place, or lists more than one like it. So this job has no building number yet, and city records may be missing. Look it up and pick the right one.';

/** What stands in the field first: what the drawings say, else the project's name where that is another address than the one it is looked up by. */
export function startWith(project, said) {
  const { name = '', address, location } = project || {};
  const now = address || location || '';
  return said || (/^\d/.test(String(name || '').trim()) && !sameAddress(name, now) ? name : now);
}

const lotWords = (bbl) => {
  const m = /^(\d)(\d{5})(\d{4})$/.exec(String(bbl || ''));
  return m ? `Block ${Number(m[2])}, lot ${Number(m[3])}` : '';
};

/**
 * What the city's list answered, in words, before anything is saved: { title, address, rows: [[name, was, now]], warn, note, button }.
 * `got`: the answer of the look-up ({ typed, address, nyc_bin, bbl, known, differs, same_building, also, now }).
 */
export function foundWords(got) {
  if (!got) return null;
  const now = got.now || {};
  const rows = [['Address', now.address || 'none', got.address], ['Building number', now.nyc_bin || 'none', got.nyc_bin || 'none'],
    ['Block and lot', lotWords(now.bbl) || 'none', lotWords(got.bbl) || 'none']];
  if (!got.known) {
    return { title: 'The city does not know this address', rows, button: 'Save it anyway',
      warn: 'Check the number and the street. If you save it, the job has no building number, and city records may be missing.',
      note: 'City records of the old address are kept, but are not shown on this job any more.' };
  }
  const also = got.also || [];
  const other = got.differs && !also.length;             // one answer, and it is another place: never the first thing to press
  const drawn = !got.drawings ? '' : got.job ? `The drawings carry DOB job ${got.job}. The city has that job at ${got.drawings}.` : `The drawings say ${got.drawings}.`;
  const say = (words) => [words, drawn].filter(Boolean).join(' ');
  return {
    title: also.length ? 'Which place is it?' : other ? 'The city found a different place' : 'Is this the right place?',
    mineFirst: other,
    look: got.drawings && !got.as_drawings ? got.drawings : '',
    rows,
    warn: say(also.length ? `You typed ${got.typed}. The city's list has ${got.address}, and also ${also.join(', and ')}. If it is not the first one, go back and write the borough.`
      : got.differs ? `You typed ${got.typed}. The city's list does not have it. It has ${got.address}, which is a different place. If you keep yours, the job has no building number yet, and city records may be missing.`
      : got.nyc_bin ? '' : 'The city has no building number for it yet.'),
    note: got.same_building ? 'It is the same building, so nothing else changes.'
      : 'Permits, violations and complaints are looked up again for this building. Those of the old one are kept, but are not shown on this job any more.',
    button: got.differs ? 'Use the address the city found' : 'Yes, save it',
    keep: got.differs ? `Keep ${got.typed}` : '',
  };
}

/** The quiet line of the plan page, '' when there is nothing to say. */
export function drawingsSay(d) {
  if (!d || !d.drawings || !d.project) return '';
  const drawn = d.job ? `The drawings carry DOB job ${d.job}. The city has that job at ${d.drawings}.` : `The drawings say ${d.drawings}.`;
  return `${drawn} The project says ${d.project}.`;
}
