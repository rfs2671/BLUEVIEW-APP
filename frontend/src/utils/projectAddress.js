/** An address typed by a person, tidied; '' when there is nothing to look up. */
export function newAddress(typed, now) {
  const t = String(typed || '').replace(/\s+/g, ' ').trim();
  return t.length < 5 || t === String(now || '').trim() ? '' : t;
}

const lotWords = (bbl) => {
  const m = /^(\d)(\d{5})(\d{4})$/.exec(String(bbl || ''));
  return m ? `Block ${Number(m[2])}, lot ${Number(m[3])}` : '';
};

/**
 * What the city's list answered, in words, before anything is saved: { title, address, rows: [[name, was, now]], warn, note, button }.
 * `got`: the answer of the look-up ({ typed, address, nyc_bin, bbl, known, differs, same_building, now }).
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
  return {
    title: got.differs ? 'The city found another address' : 'Is this the right place?',
    rows,
    warn: got.differs ? `You typed ${got.typed}. The city's list answers ${got.address}. Go back if this is not your job.`
      : got.nyc_bin ? '' : 'The city has no building number for it yet.',
    note: got.same_building ? 'It is the same building, so nothing else changes.'
      : 'Permits, violations and complaints are looked up again for this building. Those of the old one are kept, but are not shown on this job any more.',
    button: got.differs ? 'Use the address the city found' : 'Yes, save it',
  };
}

/** The quiet line of the plan page, '' when there is nothing to say. */
export function drawingsSay(d) {
  return d && d.drawings && d.project ? `The drawings say ${d.drawings}. The project says ${d.project}.` : '';
}
