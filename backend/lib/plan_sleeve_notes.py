"""A note that stands between two riser tags is one note, and the tag of one of them.

Tags stand in a row, each with its note at one side. The strokes of a note are gathered from both sides of every tag, so the note between two neighbours is read
twice, once at the right of the left tag and once at the left of the right one. Taken at both, the pipe of the one gets the words of the other: a hole that is not
there, or a way the plan does not print. It is given to the one tag that has no note else; where that does not settle it, to the side the notes of the sheet
stand on; and where neither does, to neither, and the tag says why.

Pure: rows in, rows out. Nothing of a row but its `note_strokes` is changed, and `note_between` is added."""
from __future__ import annotations

import re
from collections import defaultdict
from typing import Any, Dict, List, Optional, Sequence, Tuple

#: two notes read at two tags stand on one line when the tags do (points), and two tags farther apart than this have room for a note each
LINE_PT, FAR_PT = 8.0, 140.0
#: the side the notes of a sheet stand on is known when so many show it, and so large a part of them agree
SHOW, AGREE = 4, 0.9
OTHER = {"left": "right", "right": "left"}


def _norm(line: Any) -> str:
    return re.sub(r"\s+", "", str(line or "").upper().replace("\u201d", '"').replace("''", '"'))


def _same_line(a: str, b: str) -> bool:
    """Whether two readings may be of one line: letter for letter, where a "?" stands for up to four letters the one of them could not read."""
    a, b = _norm(a), _norm(b)
    if not a or not b or not re.search(r"[A-Z0-9]", a) or not re.search(r"[A-Z0-9]", b):
        return False
    if a == b:
        return True
    fits = lambda p, q: re.fullmatch("".join(".{0,4}" if ch == "?" else re.escape(ch) for ch in p), q) is not None
    known = lambda t: len(t.replace("?", ""))
    return "?" in a and known(a) >= 3 and fits(a, b) or "?" in b and known(b) >= 3 and fits(b, a)


def _same_note(a: Sequence[str], b: Sequence[str]) -> bool:
    a, b = [x for x in a if _norm(x)], [x for x in b if _norm(x)]
    return bool(a) and len(a) == len(b) and all(map(_same_line, a, b))


def _best(a: Sequence[str], b: Sequence[str]) -> List[str]:
    """Of two readings of one note, line by line, the one with fewer unread letters."""
    return [x if str(x).count("?") <= str(y).count("?") else y for x, y in zip([x for x in a if _norm(x)], [x for x in b if _norm(x)])]


def settle(rows: Sequence[dict]) -> List[dict]:
    """The stack rows with every note that two neighbours share given to one of them."""
    rows = list(rows)
    sheets: Dict[str, List[int]] = defaultdict(list)
    for i, r in enumerate(rows):
        if r.get("record_type") == "stack" and r.get("tag_at") and any((r.get("note_strokes") or {}).get(s) for s in OTHER):
            sheets[str(r.get("plumbing_page_id"))].append(i)
    for ids in sheets.values():
        for i, new in _sheet({i: rows[i] for i in ids}).items():
            rows[i] = new
    return rows


def _sheet(rows: Dict[int, dict]) -> Dict[int, dict]:
    tags: Dict[Tuple[float, float], List[int]] = defaultdict(list)          # one tag may have a row for every pipe of its group, and one on every track
    for i, r in rows.items():
        tags[(round(float(r["tag_at"][0]), 1), round(float(r["tag_at"][1]), 1))].append(i)
    note = {t: {s: list(ls) for s, ls in (rows[ids[0]]["note_strokes"] or {}).items() if s in OTHER and any(_norm(x) for x in ls)} for t, ids in tags.items()}
    pairs = []
    for w in tags:
        near = sorted((t[0] - w[0], t) for t in tags if 0 < t[0] - w[0] <= FAR_PT and abs(t[1] - w[1]) <= LINE_PT)
        if near and "right" in note[w] and "left" in note[near[0][1]] and _same_note(note[w]["right"], note[near[0][1]]["left"]):
            pairs.append((w, near[0][1]))
    if not pairs:
        return {}
    shared = {(w, "right") for w, _t in pairs} | {(t, "left") for _w, t in pairs}
    sides = [s for t, n in note.items() for s in n if len(n) == 1 and (t, s) not in shared]
    side = next((s for s in OTHER if len(sides) >= SHOW and sides.count(s) >= AGREE * len(sides)), None)
    between: Dict[Tuple[float, float], List[str]] = {}
    left = list(pairs)

    def give(w, t, to):
        lines = _best(note[w]["right"], note[t]["left"])
        if to != "w":
            note[w].pop("right")
        else:
            note[w]["right"] = lines
        if to != "t":
            note[t].pop("left")
        else:
            note[t]["left"] = lines
        if to is None:
            between[w] = between[t] = lines
    while left:
        for w, t in left:
            own_w = "left" in note[w] and not any(b == w for _a, b in left)
            own_t = "right" in note[t] and not any(a == t for a, _b in left)
            if own_w != own_t:                          # one of the two has its own note: the other has this one, unless that one could still turn out to share
                give(w, t, "t" if own_w else "w")
                break
            if own_w and own_t:
                give(w, t, None)                        # both have a note of their own: a third, of neither
                break
            if "left" not in note[w] and "right" not in note[t] or side is None:
                continue
        else:
            w, t = left[0]
            give(w, t, None if side is None else "w" if side == "right" else "t")
        left.remove((w, t))
    out = {}
    for t, ids in tags.items():
        for i in ids:
            old = rows[i].get("note_strokes") or {}
            new = {**{s: ls for s, ls in old.items() if s not in OTHER}, **note[t]}
            if new != {s: ls for s, ls in old.items() if any(_norm(x) for x in ls)} or t in between:
                out[i] = dict(rows[i], note_strokes=new, **({"note_between": between[t]} if t in between else {}))
    return out


def said_between(row: dict) -> Optional[str]:
    """Why a tag has no note, in words, when the one beside it stands between it and another."""
    ls = row.get("note_between")
    return None if not ls else f"the note \"{' / '.join(ls)}\" stands between two tags, and the plan does not show which of them it is of"


__all__ = ["settle", "said_between"]
