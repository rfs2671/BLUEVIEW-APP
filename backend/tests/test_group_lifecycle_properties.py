"""A PROPERTY TEST OVER THE GROUP LIFECYCLE (independent review of #1136).

A seeded random sequence of: the reading changes (more read, fewer read, the refusal goes, the refusal stops parsing, the
drawing is re-uploaded) interleaved with answers (yes / no / not sure / floor-complete yes / no, from two people). After
EVERY step, over the groups the screen would list:

  (a) a confirmed count never exceeds the printed places;
  (b) a person's "no" is never counted or reported as confirmed;
  (c) no place is asked twice;
  (d) every refused floor is either asked or has an honest reason on the screen.

The model below uses the same lib functions the server uses (build_group, refresh_group, superseded_groups, stale_groups,
unparseable_refusals, answer_spot, confirmed_count, located_records). Synthetic only."""
import random
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from lib import plan_spot_questions as Q  # noqa: E402

T0 = datetime(2026, 12, 21, 9, 0, tzinfo=timezone.utc)
SHEET, TAG, TRACK = "A-103.00", "D36", "filed"
PLACES = [(300.0, 100.0), (500.0, 100.0), (700.0, 100.0), (900.0, 100.0)]
USERS = [("u1", "Maria"), ("u2", "Tom")]


def _detail(read, printed, parse=True):
    if not parse:
        return (f"{TAG} on {SHEET} (filed set): not counted - the text layer prints it -1 more time(s) than a tag symbol "
                f"was read for ({read} tag symbol(s) read, None printed outside tables; x)")
    return (f"{TAG} on {SHEET} (filed set): not counted - the text layer prints it {printed - read} more time(s) than a "
            f"tag symbol was read for ({read} tag symbol(s) read, {printed} printed outside tables; x)")


def _sym(x, y):
    return {"x": x, "y": y, "box": (x - 10, y - 5, x + 10, y + 5), "shape": "rect"}


class World:
    def __init__(self, rng):
        self.rng, self.now = rng, T0
        self.file_hash = "h0"
        self.printed = 4                       # the places the text layer prints on the sheet
        self.read_idx = {0}                    # which of them the app reads as symbols
        self.health = []                       # the set-health items now
        self.groups = {}                       # _id -> group (the collection)
        self.set_refusal(True)

    # --- what the pass says now
    def numbers(self):
        return len(self.read_idx), self.printed

    def set_refusal(self, parse=True):
        read, printed = self.numbers()
        self.health = [{"kind": Q.KIND, "sheet": SHEET, "subject": TAG, "track": TRACK, "detail": _detail(read, printed, parse)}]
        self.parse = parse

    def page(self):
        return {"file_id": "f", "file_hash": self.file_hash, "page_number": 3, "sheet_title": "3RD FLOOR PLAN", "sheet_number": SHEET}

    def current_hash(self):
        return {(TRACK, SHEET): Q.page_hash(self.file_hash, 3)}

    # --- the server's prepare, on the lib functions
    def prepare(self):
        self.now += timedelta(minutes=1)
        for g in Q.stale_groups(list(self.groups.values()), self.current_hash()):
            self.groups[g["_id"]] = dict(g, status=Q.VOID)
        for it in Q.refusal_items(self.health):
            read_n, printed_n = Q.parse_numbers(it["detail"])
            live = {"read": [_sym(*PLACES[i]) for i in sorted(self.read_idx)],
                    "unseated": [PLACES[i] for i in range(self.printed) if i not in self.read_idx]}
            doc = Q.build_group("p", it, self.page(), "DOOR", live, now=self.now)
            old = self.groups.get(doc["_id"])
            if old is None:
                self.groups[doc["_id"]] = doc
            elif old.get("status") in (Q.READY, Q.UNMATCHED, Q.UNASKABLE) and Q.refusal_changed(old, [it]):
                self.groups[doc["_id"]] = Q.refresh_group(old, doc)

    # --- what the screen lists
    def live(self):
        alive = [g for g in self.groups.values() if g.get("status") != Q.VOID]
        stale = {g["_id"] for g in Q.stale_groups(alive, self.current_hash())}
        alive = [g for g in alive if g["_id"] not in stale]
        gone = {g["_id"] for g in Q.superseded_groups(alive, self.health)}
        return [g for g in alive if g["_id"] not in gone]

    # --- people
    def answer(self):
        live = [g for g in self.live() if g.get("status") == Q.READY]
        if not live:
            return
        g = live[0]
        uid, name = self.rng.choice(USERS)
        self.now += timedelta(minutes=1)
        targets = [sp["id"] for sp in g["spots"]] + [Q.COMPLETE]
        spot = self.rng.choice(targets)
        ans = self.rng.choice(["yes", "no", "not_sure"])
        new = Q.answer_spot(g, spot, ans, user_id=uid, name=name, role="pm", now=self.now)
        if new is None:
            return
        # the route's own rule: a completeness answer never overwrites a saved yes/no
        if spot == Q.COMPLETE and (g.get("completeness") or {}).get("answer") in ("yes", "no"):
            return
        self.groups[g["_id"]] = new

    def step(self):
        r = self.rng.random()
        if r < 0.40:
            self.answer()
        elif r < 0.55 and len(self.read_idx) < self.printed:          # more read
            self.read_idx.add(self.rng.choice([i for i in range(self.printed) if i not in self.read_idx]))
            self.set_refusal(True)
            self.prepare()
        elif r < 0.68 and len(self.read_idx) > 0:                     # fewer read
            self.read_idx.discard(self.rng.choice(sorted(self.read_idx)))
            self.set_refusal(True)
            self.prepare()
        elif r < 0.76:                                                # the refusal is gone: everything is read
            self.read_idx = set(range(self.printed))
            self.health = [{"kind": "tag_symbols_read", "sheet": SHEET, "subject": "x"}]
            self.prepare()
        elif r < 0.84:                                                # the refusal stops parsing
            self.set_refusal(False)
            self.prepare()
        elif r < 0.92:                                                # the drawing is re-uploaded
            self.file_hash = f"h{self.rng.randrange(10**6)}"
            self.set_refusal(True)
            self.prepare()
        else:
            self.set_refusal(True)
            self.prepare()


def _no_places(g):
    return [(sp["x"], sp["y"]) for sp in list(g.get("spots") or []) + list(g.get("earlier_spots") or []) if sp.get("answer") == "no"]


def _check(w):
    live = w.live()
    # (a) never more confirmed than printed
    for g in live:
        n = Q.confirmed_count(g)
        assert n is None or n <= int(g.get("printed_n") or 0), (n, g.get("printed_n"))
    # (b) a person's no is never counted or reported as confirmed
    for g in live:
        no = _no_places(g)
        n = Q.confirmed_count(g)
        if n is not None:
            yes_or_read = [(sp["x"], sp["y"]) for sp in g["spots"] if sp.get("answer") == "yes"] \
                + [(r["x"], r["y"]) for r in g.get("read_symbols") or []]
            for x, y in no:
                assert not any(abs(x - a) < 6 and abs(y - b) < 6 for a, b in yes_or_read), "a place somebody said no to was counted"
            for rec in Q.located_records(g):
                at = rec["label_at"]
                assert not any(abs(at[0] - x) < 6 and abs(at[1] - y) < 6 for x, y in no), "a no was located as a count"
        if g.get("person_no_overruled"):
            assert Q.provenance(g) == "" and n is None, "confirmed by a person over a person's no"
    # (c) no place is asked twice
    seen = []
    for g in live:
        if g.get("status") in (Q.READY, Q.UNASKABLE):
            for sp in g["spots"]:
                assert not any(g["_id"] != o[0] and abs(sp["x"] - o[1]) < 6 and abs(sp["y"] - o[2]) < 6 for o in seen), \
                    "the same place is asked in two groups"
                seen.append((g["_id"], sp["x"], sp["y"]))
    ids = [g["_id"] for g in live]
    assert len(ids) == len(set(ids))
    assert len({(g["track"], g["sheet_number"], g["tag"]) for g in live}) == len(live), "two live groups for one tag on one sheet"
    # (d) every refused floor is asked or has an honest reason
    for it in Q.raw_refusals(w.health):
        mine = [g for g in live if g["sheet_number"] == it["sheet"] and g["tag"] == it["subject"]]
        if Q.parse_numbers(it["detail"]) is None:
            assert Q.unparseable_refusals(w.health), "an unreadable refusal is silently dropped"
            continue
        if not mine:
            continue            # not prepared yet: the screen says "needs prepare"
        g = mine[0]
        assert g["status"] in (Q.READY, Q.UNMATCHED, Q.UNASKABLE, Q.PENDING)
        if g["status"] in (Q.UNMATCHED, Q.UNASKABLE):
            assert g.get("unmatched_reason"), "a floor nobody can answer gives no reason"


def test_the_group_lifecycle_holds_its_four_properties_after_every_step():
    for seed in range(400):
        w = World(random.Random(seed))
        w.prepare()
        for _step in range(14):
            w.step()
            _check(w)
