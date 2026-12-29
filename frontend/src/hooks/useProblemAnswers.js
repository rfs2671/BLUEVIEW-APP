import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import AsyncStorage from '@react-native-async-storage/async-storage';
import { planToolsAPI } from '../utils/api';
import { makeSayer } from '../utils/problemAnswers';
import { sendHatch } from '../utils/hatchQuestions';

// The taps of one person on one job wait here until the server has them, on the device too: a page left, or an app closed, loses none.
// One line of taps for a person and a job, however often the screen is opened: two of them would send the same tap twice.
const lines = new Map();
const SETTLE_MS = 4000;

function lineOf(who, projectId, scope, send) {
  const key = `bv_say:${who}:${projectId}${scope ? `:${scope}` : ''}`;
  if (!lines.has(key)) {
    const hold = { onChange: null, onSettled: null, screens: 0 };
    const keep = {
      read: async () => { try { return JSON.parse(await AsyncStorage.getItem(key)); } catch (_e) { return null; } },
      write: (queue) => { (queue.length ? AsyncStorage.setItem(key, JSON.stringify(queue)) : AsyncStorage.removeItem(key)).catch(() => {}); },
    };
    // the questions about a hatching wait in the same line: they are answered in the same list
    const hatch = { post: (id, said) => planToolsAPI.hatchAnswer(projectId, id, said), list: () => planToolsAPI.hatchQuestions(projectId) };
    const sayer = makeSayer({ keep, send: (p) => (send ? send(p) : p.items[0].hatch ? sendHatch(hatch, p) : planToolsAPI.clashAnswer(projectId, p)),
      onChange: () => { if (hold.onChange) hold.onChange(); }, onSettled: () => { if (hold.onSettled) hold.onSettled(); } });
    lines.set(key, { sayer, hold });
  }
  return lines.get(key);
}

/** What was said of the places of this list, and how to say it. `list`: the list as the screen reads it; `hatch`: the questions about a hatching (null: none, or not
 *  here yet); `onSettled()`: every tap is in, a moment ago. `scope` + `send(press)`: another list of the same job, with its own line of taps. */
export default function useProblemAnswers({ who, projectId, list, hatch = null, online, onSettled, scope = '', send = null }) {
  const [, setTurn] = useState(0);
  const line = who && projectId ? lineOf(who, projectId, scope, send) : null;
  const settled = useRef(onSettled);
  settled.current = onSettled;
  const given = list ? list.answers : null;
  // Before the first drawing: the counts and the list are right at once.
  const taken = useRef({});
  if (line && given && (taken.current.given !== given || taken.current.hatch !== hatch)) {
    taken.current = { given, hatch };
    line.hold.onChange = null;
    line.sayer.fresh(hatch ? { ...given.said, ...hatch.said } : given.said);
  }
  useEffect(() => {
    if (!line) return undefined;
    let t = null;
    const mine = () => { clearTimeout(t); t = setTimeout(() => { if (settled.current && !line.sayer.waiting()) settled.current(); }, SETTLE_MS); };
    line.hold.onSettled = mine;
    line.hold.screens += 1;                 // (a page laid out anew is there before the old one goes)
    line.sayer.wake();
    return () => {
      clearTimeout(t);
      if (line.hold.onSettled === mine) line.hold.onSettled = null;
      line.hold.screens -= 1;
      if (!line.hold.screens) line.sayer.sleep();
    };
  }, [line]);
  useEffect(() => { if (line && online) line.sayer.kick(); }, [line, online]);
  if (line) line.hold.onChange = () => setTurn((n) => n + 1);
  const say = useCallback((items, what) => { if (line) line.sayer.say(items, what); }, [line]);
  const hear = useCallback((id) => { if (line) line.sayer.hear(id); }, [line]);
  const said = line ? line.sayer.now() : null;
  const told = line ? line.sayer.told() : null;
  const waiting = line ? line.sayer.waiting() : 0;
  const trouble = line && waiting ? (online ? line.sayer.trouble() : 'offline') : '';
  return useMemo(() => ({ said: said || {}, told: told || [], waiting, trouble, say, hear, kept: (given && given.kept) || [], unread: !!(given && given.unread) }),
    [said, told, waiting, trouble, say, hear, given]);
}
