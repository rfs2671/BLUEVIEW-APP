"""THE QUESTION FLOW'S MUTANTS: fourteen small breakages of lib.plan_spot_questions, each of which some test must catch.

A guard that no mutant can make fail is a guard that cannot fail. Each `mut_*` function breaks ONE rule (it patches the module
in place); tests/run_question_mutants.py runs the real test files once per mutant and fails when a mutant survives.
Loaded as a pytest plugin (`-p question_mutants`) with the environment variable QMUTANT=<name>, it applies that mutant at
session start. Test code only: nothing here is imported by the product."""
import os
import re

from lib import plan_spot_questions as Q
from lib import plan_tag_symbols as pts
from lib import plan_openings as _op

orig = {k: getattr(Q, k) for k in ("write_conflict", "no_clashes", "raw_refusals", "unparseable_refusals", "current_reader",
                                   "rebuild_reason", "build_group", "refresh_group", "answer_spot")}


def mut_stale_write():
    o = orig["write_conflict"]
    Q.write_conflict = lambda g, spot, seen, cur=None, **k: o(g, spot, Q.answer_stamp(g, spot) if g else seen, cur, **k)
def mut_no_loses():
    Q.no_clashes = lambda *a, **k: []
def mut_unparseable_is_gone():
    Q.raw_refusals = lambda health: Q.refusal_items(health)
    Q.unparseable_refusals = lambda health: []
def mut_old_reader_trusted():
    Q.current_reader = lambda g: True
    o = orig["rebuild_reason"]
    Q.rebuild_reason = lambda g, it: (None if o(g, it) == "older reader" else o(g, it))
def mut_wrong_shape_counted():
    o = orig["build_group"]
    def bg(pid, item, page, fam, live, **k):
        live = dict(live)
        acc = live.pop("accounted", []) or []
        live["read"] = list(live.get("read") or []) + [{"x": a["x"], "y": a["y"], "box": (a["x"] - 10, a["y"] - 6, a["x"] + 10, a["y"] + 6), "shape": "rect"} for a in acc]
        return o(pid, item, page, fam, live, **k)
    Q.build_group = bg
def mut_unmatched_sticks():
    o = orig["rebuild_reason"]
    Q.rebuild_reason = lambda g, it: (None if o(g, it) == "was unmatched" else o(g, it))
def mut_stale_flag_survives():
    o = orig["refresh_group"]
    def rg(old, new):
        r = o(old, new)
        if old.get("person_no_overruled") and "person_no_overruled" not in r:
            r["person_no_overruled"] = old["person_no_overruled"]
        return r
    Q.refresh_group = rg
def mut_earlier_no_asked_fresh():
    o = orig["refresh_group"]
    def rg(old, new):
        return o(dict(old, earlier_spots=[]), new)
    Q.refresh_group = rg
def mut_redecided_ungated():
    o = orig["answer_spot"]
    def a(g, spot, answer, **k):
        k.pop("dispute", None)
        prev = next((x for x in g.get("spots") or [] if x.get("id") == spot), {})
        r = o(g, spot, answer, **k)
        if r and prev.get("answer") == "no" and answer in ("yes", "no"):
            for x in r["spots"]:
                if x["id"] == spot:
                    x["redecided"] = {"earlier_answer": "no", "earlier_by": prev.get("answered_by_name"), "earlier_at": prev.get("answered_at")}
        return r
    Q.answer_spot = a
def mut_not_sure_drops_dispute():
    o = orig["answer_spot"]
    def a(g, spot, answer, **k):
        k.pop("dispute", None)
        r = o(g, spot, answer, **k)
        if r and answer == "not_sure":
            for x in r["spots"]:
                if x["id"] == spot:
                    x["answer"] = "not_sure"
        return r
    Q.answer_spot = a
def mut_dispute_flag_ignored():
    o = orig["write_conflict"]
    Q.write_conflict = lambda g, spot, seen, cur=None, dispute=False: o(g, spot, seen, cur, False)
def mut_dispute_never_flagged():
    o = orig["answer_spot"]
    Q.answer_spot = lambda g, spot, answer, **k: o(g, spot, answer, **{**k, "dispute": False})

def mut_no_clash_asked_never():
    """a dispute whose floor has no refusal left is never put to anyone (dispute_question returns nothing)"""
    Q.dispute_question = lambda *a, **k: None


def mut_automatic_exclusion_on_a_plan_sheet():
    """the census drops every place that stands in a table-like region (what the table test used to do)"""
    o = pts.printed_places

    def pp(page, marks, **k):
        out = o(page, marks, **k)
        regions = pts.proven_schedule_regions(page)
        return {m: [p for p in ps if not any(r["x0"] <= p[0] <= r["x1"] and r["y0"] <= p[1] <= r["y1"] for r in regions)]
                for m, ps in out.items()}
    pts.printed_places = pp
    ou = pts.unseated_labels

    def ul(page, symbols, marks):
        out = ou(page, symbols, marks)
        regions = pts.proven_schedule_regions(page)
        return {m: [p for p in ps if not any(r["x0"] <= p[0] <= r["x1"] and r["y0"] <= p[1] <= r["y1"] for r in regions)]
                for m, ps in out.items()}
    pts.unseated_labels = lambda *a, **k: {m: v for m, v in ul(*a, **k).items() if v}
    pts.table_like_places = lambda *a, **k: {}      # (the third place a table-like word was refused from)


def mut_layered_census_off():
    """the layered path counts the tag layer's reads and never looks at the printed words (no census guard)"""
    _op.layered_census = lambda page, fams, family_of, recs, legend: {"refused": [], "numbers": {}, "table": {}}


def mut_legend_key_anywhere_on_the_line():
    """a place is a legend key when the word TAG stands anywhere within 150 pt to its right on the same line"""
    def f(page, x, y):
        for w in _op._words_of(page):
            if re.sub(r"[^A-Z]", "", str(w[0]).upper()) == "TAG" and abs((w[2] + w[4]) / 2 - y) <= 4 and x < w[1] <= x + 150:
                return True
        return False
    _op._is_legend_key = f


def mut_grid_bubble_without_a_gridline():
    """four circles of one size in a row are gridline bubbles, whatever runs out of them"""
    pts.gridline_bubbles = lambda page, candidates: list(candidates)


def mut_other_tag_layer_by_bounding_box():
    """a drawing on another kind of tag layer credits every place inside its bounding box (a leader's included)"""
    def f(page, x, y):
        for d in page.drawings:
            r = d.get("rect")
            lay = d.get("layer") or ""
            if r and lay and _op.OTHER_TAG_LAYER.search(lay) and not _op.IDEN_LAYER.search(lay):
                if r[0] - 4 <= x <= r[2] + 4 and r[1] - 4 <= y <= r[3] + 4 and max(r[2] - r[0], r[3] - r[1]) <= 60:
                    return True
        return False
    _op._on_another_kind_of_tag_layer = f


def mut_split_any_concatenation():
    """an outline's text is split into the marks whose characters make it up: distinct or not, one family or two, a pattern mark or not"""
    def f(page, tags, family_of):
        from collections import Counter
        printed = pts.printed_places(page, sorted(family_of))
        out = []
        for t in tags:
            b = t["box"]
            here = [(m, x, y) for m, ws in printed.items() for x, y in ws if b[0] - .5 <= x <= b[2] + .5 and b[1] - .5 <= y <= b[3] + .5]
            if t["text"] and t["text"] not in family_of and len(here) >= 2 and Counter(t["text"]) == Counter("".join(m for m, _x, _y in here)):
                out += [dict(t, text=m, x=x, y=y, stacked=True) for m, x, y in sorted(here, key=lambda r: (r[1], r[2]))]
            else:
                out.append(t)
        return out
    _op.split_stacked_tags = f


def mut_table_keyed_on_x_alone():
    """two table boxes are one table when their left edges agree (the column), whatever their y or sheet"""
    Q.same_table = lambda a, b: abs(float(a[0]) - float(b[0])) <= 12.0


def mut_a_piece_of_a_word_is_a_place():
    """the D and the N of a turned OPEN are two printed places"""
    pts._whole_word = lambda *a, **k: True


MUTANTS = [mut_stale_write, mut_no_loses, mut_unparseable_is_gone, mut_old_reader_trusted, mut_wrong_shape_counted,
           mut_unmatched_sticks, mut_stale_flag_survives, mut_earlier_no_asked_fresh,
           mut_redecided_ungated, mut_not_sure_drops_dispute, mut_dispute_flag_ignored, mut_dispute_never_flagged,
           mut_no_clash_asked_never, mut_automatic_exclusion_on_a_plan_sheet, mut_layered_census_off,
           mut_legend_key_anywhere_on_the_line, mut_grid_bubble_without_a_gridline, mut_other_tag_layer_by_bounding_box,
           mut_split_any_concatenation, mut_table_keyed_on_x_alone, mut_a_piece_of_a_word_is_a_place]
BY_NAME = {m.__name__: m for m in MUTANTS}


def pytest_sessionstart(session):
    name = os.environ.get("QMUTANT")
    if name:
        BY_NAME[name]()
