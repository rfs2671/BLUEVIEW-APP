import { useCallback, useEffect, useRef, useState } from 'react';
import { useWindowDimensions } from 'react-native';
import { CHOICES, isAnswered, nextAfter, pictureRoom } from '../utils/problemAnswers';

// A list whose lines are answered one after another ("Drawings that disagree", "An engineer must decide"): one line is open at a time, an answer opens
// the next one that is still open, and Undo opens the last one again. A line that was answered stays where it stands. What is said and how it is sent:
// src/hooks/useProblemAnswers.js.
const LOCK_MS = 700;                // a second tap of a double tap never answers the line that has just opened under the finger

/** `lines`: [{ id, shown, engineer }]; `answers`: useProblemAnswers; `onShow(node)` brings the open line to the top of the page. */
export default function useAnswersInTurn({ lines, answers, onShow }) {
  const [wanted, setAt] = useState(null);
  const at = lines.some((i) => i.id === wanted) ? wanted : null;       // the list came again without it: nothing is open
  const [last, setLast] = useState(null);
  const boxRef = useRef(null);
  const lock = useRef(0);
  const [still, setStill] = useState(false);
  const { said } = answers;
  const order = lines.filter((i) => i.shown).map((i) => ({ id: i.id }));
  const open = order.filter((o) => !isAnswered(said, o)).length;
  useEffect(() => {
    if (!still) return undefined;
    const t = setTimeout(() => setStill(false), LOCK_MS);
    return () => clearTimeout(t);
  }, [still, last]);
  const hold = () => { lock.current = Date.now() + LOCK_MS; setStill(true); };
  const locked = () => Date.now() < lock.current;
  const bring = () => [60, 400].forEach((ms) => setTimeout(() => { if (onShow && boxRef.current) onShow(boxRef.current); }, ms));
  const flip = (id) => {
    if (locked()) return;
    setLast(null);
    const next = at === id ? null : id;
    setAt(next);
    if (next) bring();
  };
  const say = (line, answer) => {
    if (locked()) return;
    const first = !isAnswered(said, line);
    answers.say([line], { answer });
    if (!first) return;                                    // a changed answer: the line stays open
    hold();
    setLast({ key: `${line.id}:${Date.now()}`, items: [line], answer, words: (CHOICES.find((c) => c.key === answer) || {}).label, back: { [line.id]: said[line.id] },
      still: answer === 'not_a_problem' && line.engineer !== false });
    const next = nextAfter(order.filter((o) => o.id === line.id || !isAnswered(said, o)), [line.id]);
    setAt(next ? next.id : null);
    if (next) bring();
  };
  const undo = () => {
    if (!last || locked()) return;
    hold();
    answers.say(last.items, { undo: true, back: last.back });
    setAt(last.items[0].id);
    setLast(null);
    bring();
  };
  const note = (line, words) => { const a = said[line.id]; if (a && a.answer) answers.say([line], { answer: a.answer, note: words }); };
  const back = (line) => { if (!locked()) { hold(); answers.say([line], { answer: null }); } };
  return { at, last, still, boxRef, flip, say, undo, note, back, tally: { total: order.length, open, answered: order.length - open } };
}

export function usePictureRoom(n) {
  const { height } = useWindowDimensions();
  const [words, setWords] = useState(110);
  const onWords = useCallback((e) => { const h = Math.round(e.nativeEvent.layout.height); setWords((w) => (Math.abs(w - h) > 2 ? h : w)); }, []);
  return [pictureRoom(height, words, n), onWords];
}
