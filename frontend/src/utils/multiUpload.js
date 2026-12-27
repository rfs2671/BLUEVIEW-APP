/**
 * SEVERAL PICKED FILES, UPLOADED ONE AFTER ANOTHER.
 *
 * The pickers on the Files, Documents and photo screens returned only the
 * first file a person chose (operator, 2026-11-11: "won't let me choose more
 * than 1 at a time"). They now ask for several and hand them here.
 *
 * ONE AT A TIME, NOT ALL AT ONCE: a phone on site signal uploading twelve
 * PDFs in parallel fails most of them; one after another, each gets the line.
 * A FAILURE NEVER STOPS THE REST: the files after it are still sent, and the
 * summary names exactly which did not go, so nobody re-uploads the whole set.
 * EXCEPT WHEN THE APP IS LEFT on a phone whose system can send by itself
 * (uploadSender.whenLeaving): the files still waiting are all handed over
 * then, because a sleeping app cannot start the next one.
 */

/**
 * @param {Array} items         what the picker returned
 * @param {(item) => Promise} uploadOne  throws on failure
 * @param {(fn) => () => void} [whenLeaving]  calls fn when the app is left; returns its end
 * @returns {Promise<{ok: Array, failed: Array<{item, error}>}>}
 */
export async function uploadEach(items, uploadOne, whenLeaving) {
  const list = [...(items || [])];
  const ended = [];
  let next = 0;
  const lane = async () => {
    while (next < list.length) {
      const i = next;
      next += 1;
      try {
        await uploadOne(list[i]);
        ended[i] = { item: list[i] };
      } catch (error) {
        ended[i] = { item: list[i], error, failed: true };
      }
    }
  };
  const lanes = [lane()];
  const off = whenLeaving ? whenLeaving(() => { while (next < list.length) lanes.push(lane()); }) : null;
  for (let i = 0; i < lanes.length; i += 1) await lanes[i];
  if (off) off();
  return {
    ok: ended.filter((e) => !e.failed).map((e) => e.item),
    failed: ended.filter((e) => e.failed).map(({ item, error }) => ({ item, error })),
  };
}

/** The server's own words for a failed upload, else `fallback`. */
export function errorDetail(error, fallback) {
  return (
    error?.response?.data?.detail
    || error?.response?.statusText
    || error?.message
    || (typeof error === 'string' ? error : null)
    || fallback
  );
}

/**
 * The one toast for a batch: {kind, title, body}. `t` is useT('multiUpload');
 * `nameOf` reads an item's display name.
 */
export function batchSummary(t, result, nameOf) {
  const n = result.ok.length + result.failed.length;
  if (!result.failed.length) {
    return { kind: 'success', title: t('uploadedTitle'), body: t('uploadedAll').replace('{n}', String(n)) };
  }
  const names = result.failed.map((f) => nameOf(f.item)).filter(Boolean).join(', ');
  return {
    kind: result.ok.length ? 'warning' : 'error',
    title: t('someFailedTitle'),
    body: t('someFailedBody')
      .replace('{ok}', String(result.ok.length))
      .replace('{n}', String(n))
      .replace('{names}', names),
  };
}

export default { uploadEach, errorDetail, batchSummary };
