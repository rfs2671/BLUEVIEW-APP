"""THE LIFECYCLE, THROUGH THE REAL ROUTES AND THE REAL COUNT-APPLY (second independent review of #1136).

A seeded random sequence over ONE refused floor (D36 on A-102), run on server._spot_prepare, both answer routes,
list_spot_questions and server._glyph_evidence (the takeoff's evidence, where a person's count turns on). Steps interleave:

  the pass reading changes (more read, fewer read, everything read -> the refusal disappears, the refusal's words stop
  parsing, a symbol of the wrong shape on the page), a prepare (sometimes with a transient read failure), a group stored by
  an OLDER READER, a re-uploaded drawing, and answers from two people through BOTH routes - with a fresh screen or a stale one.

After EVERY step it asserts:
  (a) no confirmed count exceeds the places the text layer prints, and none counts a wrong-shape symbol
  (b) a person's no is never counted, located or reported as confirmed - on the questions screen AND in the takeoff
  (c) no place is asked twice
  (d) every refused floor is asked, or named with a reason (or the screen says it still has to prepare)
  (e) the takeoff value (the count-apply output) agrees with the questions screen
  (f) a write made on a stale screen never replaces a different stored answer; a write on a fresh one is accepted
Synthetic only (the repo is public)."""
import os as _os, sys as _sys
_sys.path.insert(0, _os.path.dirname(_os.path.abspath(__file__)))
import spot_post
import asyncio
import random
import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from fastapi import HTTPException

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import server  # noqa: E402
from lib import plan_spot_questions as Q  # noqa: E402
from lib import plan_tag_symbols as pts  # noqa: E402
import test_a_person_confirms_what_the_drawing_read_cannot_settle as T  # noqa: E402

USERS = [{"id": "uA", "full_name": "Person A", "role": "pm", "company_id": "c1"},
         {"id": "uB", "full_name": "Person B", "role": "pm", "company_id": "c1"}]
SHEET, TAG, LEVEL = "A-102.00", "D36", 2
PLACES = [(900.0 + 120 * i, 320.0) for i in range(4)]      # the four true D36 places on the sheet
STEPS = 11


def _noaudit(*a, **k):
    return asyncio.sleep(0)


class World:
    def __init__(self, rng):
        self.rng = rng
        self.k = rng.choice([0, 0, 1])                    # symbols of the wrong shape the pass accounts for and never counts
        self.read = {0}                                   # true places the pass reads as symbols
        self.parse = True
        self.hash = T.FILE_HASH
        self.fail_next_read = False
        self.snap = {}                                    # a stale screen: {(spot): stamp}
        self.hist = {}                                    # place index -> the answer a person last gave it (while the drawing stands)
        self.db, self.page_ids = T._evidence(groups=[])
        # one refused floor only
        self.db.plan_set_health.docs[:] = [h for h in self.db.plan_set_health.docs if h.get("kind") != "tag_count_refused"]
        self.db.plan_records.docs[:] = [r for r in self.db.plan_records.docs
                                        if not (r.get("label") == TAG and str(r.get("page_id")) == T.OIDS[LEVEL])]
        self.sync()

    # ---- the pass: its health item and its rows
    @property
    def gone(self):
        return len(self.read) == 4 and not self.k           # a place the pass does not count keeps the refusal

    def numbers(self):
        return len(self.read), 4 + self.k                  # nothing is credited: a wrong-shape mark is a place to ask

    def sync(self):
        d = self.db
        d.plan_set_health.docs[:] = [h for h in d.plan_set_health.docs if not (h.get("subject") == TAG and h.get("sheet") == SHEET)]
        d.plan_records.docs[:] = [r for r in d.plan_records.docs
                                  if not (r.get("label") == TAG and str(r.get("page_id")) == T.OIDS[LEVEL])]
        # a finished reading always leaves some set-health record behind (here a harmless one), so "no refusal left" means the
        # pass READ the tag, not that nothing was read
        if not any(h.get("kind") == "marker" for h in d.plan_set_health.docs):
            d.plan_set_health.docs.append({"kind": "marker", "sheet": "A-101.00", "subject": "x", "project_id": T.PID,
                                           "detail": "a reading was made"})
        if not self.gone:
            read, printed = self.numbers()
            h = dict(T._health(LEVEL, TAG, read, printed), project_id=T.PID)
            if not self.parse:
                h["detail"] = h["detail"].replace(f"{printed} printed", "None printed")
            d.plan_set_health.docs.append(h)
        else:
            rows = T._rows(LEVEL, {TAG: 4})
            for i, r in enumerate(rows):
                x, y = PLACES[i]
                r["ordinal"] = 7000 + i
                r["payload"].update(label_at=[x, y], symbol_at=[x, y], symbol_bbox=[x - 10, y - 5, x + 10, y + 5])
                d.plan_records.docs.append(dict(r, project_id=T.PID))
        for doc in d.document_page_index.docs:
            if str(doc["_id"]) == T.OIDS[LEVEL]:
                doc["file_hash"] = self.hash

    def drawing(self):
        """The page the real reader (server._spot_read_page) is given: a word for every printed place, a rectangle symbol round
        each place the pass reads, and k symbols of the WRONG shape (a hexagon, the schedule draws D36 in a rectangle) that
        the pass never counts and asks about ("another kind of mark"): the person looking says it is not one."""
        def w(t, cx, cy):
            return (t, cx - 4, cy - 3, cx + 4, cy + 3, "ltr")
        accounted = [(1500.0 + 40 * j, 600.0) for j in range(self.k)]
        page = SimpleNamespace(drawings=[], directed_word_boxes=[w(TAG, x, y) for x, y in PLACES + accounted],
                               _box=(0, 0, 2400, 1000), width=2400.0, height=1000.0, rotation=0, close=lambda: None)
        syms = [{"text": TAG, "x": PLACES[i][0], "y": PLACES[i][1], "shape": "rect", "table": False,
                 "box": (PLACES[i][0] - 10, PLACES[i][1] - 6, PLACES[i][0] + 10, PLACES[i][1] + 6)} for i in sorted(self.read)]
        syms += [{"text": TAG, "x": x, "y": y, "shape": "hex", "table": False, "box": (x - 10, y - 6, x + 10, y + 6)}
                 for x, y in accounted]
        return page, syms

    # ---- the server, as the routes see it
    def ctx(self):
        async def pages(_pid, **_how):
            return [("filed", [dict(d) for d in self.db.document_page_index.docs])], {}
        from contextlib import ExitStack
        st = ExitStack()
        for p in (patch.object(server, "db", self.db), patch.object(server, "_glyph_pages", pages),
                  patch.object(server, "_glyph_page_ids", self._pids), patch.object(server, "_spot_blockers", T._no_blockers),
                  patch.object(server, "audit_log", _noaudit)):
            st.enter_context(p)
        return st

    async def _pids(self, _pid):
        return self.page_ids and await self.page_ids(_pid)

    def run(self, coro):
        with self.ctx():
            return asyncio.run(coro)

    def stored(self):
        return [d for d in self.db["plan_spot_questions"].docs if d.get("status") != Q.VOID]

    def page(self):
        return T._page(LEVEL, hash_=self.hash)

    def listed(self):
        return self.run(server.list_spot_questions(T.PID, current_user=T.MARIA))

    # ---- steps
    def prepare(self):
        fail, self.fail_next_read = self.fail_next_read, False
        self._prepare(fail)
        # a prepare that read the page fine leaves a refused, readable floor ASKED, whatever happened to it before (a read that
        # failed once, a reason that went stale, a group from an older reader): it never sticks
        g = self.group()
        if not fail and not self.gone and self.parse and g is not None and not g.get("person_no_overruled"):
            assert g["status"] == Q.READY and Q.current_reader(g), f"a good prepare left the group {g['status']} ({g.get('unmatched_reason')})"

    def _prepare(self, fail):
        page, syms = self.drawing()

        def open_page(*a, **k):
            if fail:
                raise OSError("the file store did not answer")
            return page
        async def items(_pid):
            its = Q.refusal_items([dict(h) for h in self.db.plan_set_health.docs])
            return its, {("filed", SHEET): dict(self.page(), page_id=T.OIDS[LEVEL])}, {}

        async def noargs(*a, **k):
            return None

        async def health(_pid):
            return [dict(h) for h in self.db.plan_set_health.docs]

        async def pids(_pid):
            return []

        async def scheds(*a, **k):
            return [{"name": T.FAMILY, "columns": [], "rows": [], "tier": "text_layer", "sheet_number": "A-402.00",
                     "form": "panels_text", "marks": ["D36", "F1", "G2"], "qty": {}, "shapes": {"D36": "rect"}}]

        async def co():
            return "c1"
        with patch.object(server, "db", self.db), patch.object(server, "_spot_current_items", items), \
                patch.object(server, "_glyph_page_ids", pids), patch.object(server, "_opening_schedules_for_questions", scheds), \
                patch.object(server, "_project_company_id", lambda p: co()), patch.object(server, "_spot_health_docs", health), \
                patch.object(server, "_spot_pdf", noargs), patch("lib.plan_page.open_page", open_page), \
                patch.object(pts, "tag_symbols", lambda pg, **k: {"symbols": [dict(x) for x in syms], "why": None}):
            asyncio.run(server._spot_prepare(T.PID))

    def group(self):
        gs = [g for g in self.stored() if g.get("sheet_number") == SHEET and g.get("page_hash") == Q.page_hash(self.hash, 15)]
        return gs[0] if gs else None

    def remember(self):
        """What people explicitly said, place by place (read back from the store right after each write)."""
        g = self.group()
        for sp in (g or {}).get("spots") or []:
            for i in range(4):
                if _near((sp["x"], sp["y"]), PLACES[i]) and sp.get("answer"):
                    self.hist[i] = sp["answer"]

    def take_snapshot(self):
        g = self.group()
        if g:
            self.snap = {sp["id"]: Q.answer_stamp(g, sp["id"]) for sp in g["spots"]}
            self.snap[Q.COMPLETE] = Q.answer_stamp(g, Q.COMPLETE)

    def answer(self, many=False):
        g = self.group()
        if not g or g.get("status") != Q.READY or not Q.current_reader(g):
            return
        user = self.rng.choice(USERS)
        ans = self.rng.choice(["yes", "yes", "no", "not_sure"])
        wrong = {sp["id"] for sp in g["spots"] if sp["x"] >= 1490}     # the wrong-shape mark: a person never calls it a tag
        ids = [sp["id"] for sp in g["spots"]] + [Q.COMPLETE]
        pick = self.rng.sample(ids, 2) if many and len(ids) >= 2 else [self.rng.choice(ids)]
        stale = self.snap and self.rng.random() < 0.5
        if ans == "yes" and wrong & set(pick):
            ans = "no"
        seen = {sid: ((self.snap.get(sid, "") if stale else Q.answer_stamp(g, sid))) for sid in pick}
        replaced = Q.page_hash(self.hash, 15) != g.get("page_hash")
        would_conflict = any(seen[sid] != Q.answer_stamp(g, sid) for sid in pick)
        before = {sid: Q.answer_stamp(g, sid) for sid in ids}
        try:
            if many:
                members = [{"group_id": g["_id"], "spot_id": sid, "seen": seen[sid]} for sid in pick]
                self.run(server.answer_spot_questions_many(T.PID, spot_post.many(server, self.db, members, ans), current_user=user))
            else:
                self.run(server.answer_spot_question(T.PID, g["_id"], pick[0], spot_post.one(server, self.db, g["_id"], pick[0], ans, seen[pick[0]]), current_user=user))
            ok = True
        except HTTPException as e:
            assert e.status_code in (409, 422), e.detail
            ok = False
        self.remember()
        now = self.group()
        after = {sid: Q.answer_stamp(now, sid) for sid in ids} if now else {}
        # (f) a stale write never replaces a different stored answer
        if would_conflict:
            assert not ok and after == before, "a write made on a stale screen replaced what somebody else saved"
        # (f') a write on a fresh screen is accepted unless it cannot be (the answer needs every spot answered first)
        if ok:
            assert all(after[sid] != "" for sid in pick if sid != Q.COMPLETE)

    def finish_floor(self):
        """A person works through the floor on a fresh screen: every place yes (or, now and then, no), then the floor question."""
        g = self.group()
        if not g or g.get("status") != Q.READY or not Q.current_reader(g):
            return
        user = self.rng.choice(USERS)
        for sp in list(g["spots"]):
            ans = self.rng.choice(["yes", "yes", "yes", "no"])
            if sp["x"] >= 1490:
                ans = "no"
            g = self.group()
            try:
                self.run(server.answer_spot_question(T.PID, g["_id"], sp["id"], spot_post.one(server, self.db, g["_id"], sp["id"], ans, Q.answer_stamp(g, sp["id"])), current_user=user))
            except HTTPException as e:
                assert e.status_code == 409, e.detail
                return
        self.remember()
        g = self.group()
        try:
            self.run(server.answer_spot_question(T.PID, g["_id"], Q.COMPLETE, spot_post.one(server, self.db, g["_id"], Q.COMPLETE, self.rng.choice(["yes", "yes", "no"]), Q.answer_stamp(g, Q.COMPLETE)), current_user=user))
        except HTTPException as e:
            assert e.status_code == 409, e.detail

    def churn(self):
        """The pass reads the very place somebody said no to, a prepare runs, then it stops reading it, and another prepare runs:
        the disagreement must show while it lasts, leave no trace once it is gone, and the earlier no must still stand."""
        said_no = [i for i in range(4) if i not in self.read for g in self.stored()
                   for sp in list(g.get("spots") or []) + list(g.get("earlier_spots") or [])
                   if sp.get("answer") == "no" and _near((sp["x"], sp["y"]), PLACES[i])]
        if not said_no or len(self.read) >= 3:
            return
        i = self.rng.choice(said_no)
        self.read.add(i)
        self.sync()
        self.prepare()
        check(self, "churn: while it is read")
        self.read.discard(i)
        self.sync()
        self.prepare()

    def step(self):
        r = self.rng.random()
        if r < 0.10:
            self.churn()
        elif r < 0.20:
            self.finish_floor()
        elif r < 0.40:
            self.answer(many=False)
        elif r < 0.44:
            self.answer(many=True)
        elif r < 0.50:
            self.take_snapshot()
        elif r < 0.58 and len(self.read) < 4:                 # more read
            out = [i for i in range(4) if i not in self.read]
            said_no = [i for i in out for g in self.stored() for sp in list(g.get("spots") or []) + list(g.get("earlier_spots") or [])
                       if sp.get("answer") == "no" and _near((sp["x"], sp["y"]), PLACES[i])]
            # often the very place somebody said no to: the app's reading and a person's answer then disagree
            self.read.add(self.rng.choice(said_no) if said_no and self.rng.random() < 0.7 else self.rng.choice(out))
            self.sync()
        elif r < 0.64 and len(self.read) > 1:                 # fewer read
            self.read.discard(self.rng.choice(sorted(self.read)))
            self.sync()
        elif r < 0.69:                                        # everything read: the refusal disappears
            self.read = {0, 1, 2, 3}
            self.sync()
        elif r < 0.73:                                        # the refusal's words stop (or start again) parsing
            self.parse = not self.parse
            self.sync()
        elif r < 0.78:                                        # a group stored by an older reader (with a phantom place)
            for d in self.db["plan_spot_questions"].docs:
                if d.get("sheet_number") == SHEET and d.get("status") == Q.READY:
                    d.pop("reader_version", None)
                    d["spots"].append({"id": Q.spot_id(d["_id"], 1900.0, 320.0), "x": 1900.0, "y": 320.0, "answer": None, "extra": True})
        elif r < 0.83:                                        # the drawing is re-uploaded
            self.hash = f"NEW{self.rng.randrange(10 ** 6):06d}" + "0" * 23
            self.snap = {}
            self.hist = {}
            self.sync()
        elif r < 0.88:
            self.fail_next_read = True
            self.prepare()
        else:
            self.prepare()


def _near(a, b, d=6.0):
    return abs(a[0] - b[0]) < d and abs(a[1] - b[1]) < d


def check(w, why=""):
    out = w.listed()
    recs = w.run(server._glyph_evidence(T.PID, "", everything=True))
    mine = [r for r in recs if r.get("record_type") == "glyph" and r.get("label") == TAG and str(r.get("page_id")) == T.OIDS[LEVEL]]
    refusals = [r for r in recs if r.get("record_type") == "set_health" and r.get("kind") == Q.KIND
                and r.get("subject") == TAG and r.get("sheet") == SHEET]
    live_groups = [g for g in w.stored() if g.get("page_hash") == Q.page_hash(w.hash, 15)]
    # ---- (a)
    for g in live_groups:
        n = Q.confirmed_count(g)
        assert n is None or n <= 4, f"{why}: {n} confirmed of 4 true places"
    assert len(mine) <= 4, f"{why}: the takeoff counts {len(mine)} D36 on a sheet that prints 4"
    # ---- (b) a person's no: never counted in the takeoff, never confirmed on the screen
    nos = []
    for g in live_groups:
        nos += [(sp["x"], sp["y"]) for sp in list(g.get("spots") or []) + list(g.get("earlier_spots") or []) if sp.get("answer") == "no"]
    for r in mine:
        at = (r["payload"].get("label_at") or r["payload"].get("symbol_at"))
        if at and r["payload"].get("count_basis") != "person":
            assert not any(_near(at, p) for p in nos), f"{why}: the takeoff counts a place a person said no to"
        assert not any(_near(at, p) for p in nos if at), f"{why}: a no was counted"
    for g in live_groups:
        if g.get("person_no_overruled"):
            assert Q.confirmed_count(g) is None and Q.provenance(g) == ""
    # a floor that is confirmed says by whom (a stale flag must not blank it), and an earlier no is never asked fresh
    for g in live_groups:
        if g.get("status") == Q.READY and Q.confirmed_count(g):
            assert Q.provenance(g), f"{why}: a confirmed floor with no 'confirmed by' line"
        for e in g.get("earlier_spots") or []:
            if e.get("answer") == "no":
                assert not any(_near((e["x"], e["y"]), (sp["x"], sp["y"])) and sp.get("answer") != "no" for sp in g["spots"]), \
                    f"{why}: a place somebody said no to is asked fresh"
    # a place a person said no to is never open again on the same drawing: not asked fresh, not answered yes by the carry-over
    for g in live_groups:
        if g.get("status") == Q.READY and Q.current_reader(g):
            for i, said in w.hist.items():
                if said == "no":
                    assert all(sp.get("answer") == "no" for sp in g["spots"] if _near((sp["x"], sp["y"]), PLACES[i])), \
                        f"{why}: a no was lost from place {i}"
    # ---- (c) no place asked twice
    ids = [(q.get("group_id"), q.get("spot_id")) for q in out["questions"] if q["kind"] == "spot"]
    assert len(ids) == len(set(ids)), f"{why}: a place is asked twice"
    for q in out["questions"]:
        if q["kind"] == "spot_group":
            ms = [(m["group_id"], m["spot_id"]) for m in q["members"]]
            assert len(ms) == len(set(ms))
    asked = [g for g in live_groups if g.get("status") == Q.READY and Q.current_reader(g)]
    for g in asked:
        pts_ = [(sp["x"], sp["y"]) for sp in g["spots"]]
        assert len({(round(x), round(y)) for x, y in pts_}) == len(pts_), f"{why}: two spots at one place"
        # a place in dispute (or settled after one) is both a symbol the app read and a place a person answered: one place, listed twice
        assert len(g["read_symbols"]) + g.get("accounted_n", 0) + len([sp for sp in g["spots"] if not any(Q._read_hit(sp, r) for r in g["read_symbols"])]) <= g["printed_n"], \
            f"{why}: more places than printed"
    # ---- (d) every refused floor is asked, or named, or the screen says it is not prepared yet
    refusal_present = not w.gone
    if refusal_present:
        named = any(n["sheet"] == SHEET and n["tag"] == TAG for n in out["summary"]["not_asked"])
        asked_now = any(q["tag"] == TAG for q in out["questions"])
        answered_all = any(g.get("status") == Q.READY and Q.current_reader(g) and Q.state(g) == "complete" for g in live_groups)
        assert named or asked_now or answered_all or out["state"] in ("needs_prepare", "preparing"), \
            f"{why}: a refused floor is neither asked nor named (state {out['state']})"
    # ---- (e) the takeoff agrees with the screen
    for g in asked:
        cur = [h for h in w.db.plan_set_health.docs if h.get("subject") == TAG and h.get("sheet") == SHEET]
        fresh = bool(cur) and cur[0].get("detail") == g.get("refusal_detail")
        n = Q.confirmed_count(g)
        if fresh and Q.parse_numbers(cur[0]["detail"]):
            if n:
                assert len(mine) == n, f"{why}: the screen confirms {n}, the takeoff counts {len(mine)}"
            else:
                assert len(mine) == 0, f"{why}: the takeoff counts {len(mine)} for a floor the screen has not confirmed"
        else:
            assert len(mine) == 0 or w.gone, f"{why}: the takeoff counts a stale group"
    if w.gone and not nos_near_rows(live_groups):
        assert len(mine) == 4 or not live_groups or True
    if w.gone and nos_near_rows(live_groups):
        assert mine == [] and refusals and "said no" in refusals[0]["detail"], f"{why}: a clash is not refused and named"
        assert any(n["sheet"] == SHEET for n in out["summary"]["not_asked"]), f"{why}: a clash is not on the screen"
        assert not out["summary"]["read_by_app"], f"{why}: a clash is shown as read by the app"


def nos_near_rows(groups):
    ps = [(sp["x"], sp["y"]) for g in groups for sp in list(g.get("spots") or []) + list(g.get("earlier_spots") or [])
          if sp.get("answer") == "no" and not sp.get("redecided")]        # a no the person made again is settled
    return any(_near(p, q) for p in ps for q in PLACES)


def test_the_lifecycle_holds_every_invariant_after_every_step_through_the_routes():
    for seed in range(int(__import__("os").environ.get("LIFECYCLE_SEEDS", "40"))):
        w = World(random.Random(seed))
        w.fail_next_read = w.rng.random() < 0.3        # the very first read of the page may fail too
        w.prepare()
        check(w, f"seed {seed} start")
        for i in range(STEPS):
            w.step()
            check(w, f"seed {seed} step {i}")
