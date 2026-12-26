/**
 * ONE CHANGE AT A TIME TO ONE STORED VALUE. Everything here is kept by reading
 * a value, changing it and writing it back. Two of those at once both read the
 * same value, and the later write undoes the earlier one: a signature made
 * while the reconnect drain was writing the same draft could be written over,
 * and a key put on the queue could fall off it again.
 */
const _turns = new Map();
export function inTurn(key, work) {
  const mine = (_turns.get(key) || Promise.resolve()).then(work);
  const over = mine.then(() => {}, () => {});
  _turns.set(key, over);
  over.then(() => { if (_turns.get(key) === over) _turns.delete(key); });
  return mine;
}
