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
from lib import plan_lookalikes as _la
from lib import plan_sheet_check as _sc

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


def mut_a_set_aside_place_is_excused_silently():
    """a place that does not look like a tag leaves the count without a person's answer"""
    o = _op.layered_census

    def f(page, fams, family_of, recs, legend):
        keep = {n: list(rs) for n, rs in recs.items()}
        got = o(page, fams, family_of, recs, legend)
        gone = {m for m, row in got["table"].items() if row["uncounted"] and len(row["aside"]) == row["uncounted"]}
        for n in recs:
            recs[n] += [r for r in keep[n] if r.get("tag") in gone]
        got["refused"] = [c for c in got["refused"] if c["tag"] not in gone]
        return got
    _op.layered_census = f


def mut_the_schedules_own_shape_is_set_aside_too():
    """a place drawn in the shape the schedule draws the mark in joins a set-aside group"""
    o = _op.set_aside_of
    _op.set_aside_of = lambda page, t, x, y, shape, legend, syms, marks: o(page, t, x, y, None, legend, syms, marks)


def mut_an_excused_floor_is_never_asked_whole():
    """no floor with a set-aside place is ever asked whether every tag is circled"""
    Q.needs_completeness = lambda g: not any(s.get("aside") for s in g.get("spots") or [])


def mut_every_look_is_one_question():
    """all set-aside places are one question, whatever the app thinks they are"""
    o = Q.build_group

    def f(*a, **k):
        g = o(*a, **k)
        for sp in g.get("spots") or []:
            if sp.get("aside"):
                sp["aside"] = {"reason": "other_shape", "shape": "x", "layer": ""}
        return g
    Q.build_group = f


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


def mut_a_piece_of_a_word_looks_like_a_tag():
    """the D and the N of a turned OPEN are never set aside as parts of a word"""
    pts._whole_word = lambda *a, **k: True


def mut_the_outline_side_is_always_proven():
    """the floor question is dropped whether or not every outline of the schedule's shape holds a mark"""
    _op.outlines_reconciled = lambda *a, **k: True


def mut_a_reconciled_floor_is_still_asked():
    """"is every tag circled?" is asked even when both sides of the sheet reconcile"""
    real = Q.needs_completeness
    Q.needs_completeness = lambda group, *a, **k: real(dict(group, outlines_reconciled=False), *a, **k)


def mut_two_printed_sizes_are_one_tag():
    """two different printed sizes over the sheets still count the mark, size not shown"""
    from lib import plan_unlisted_tags as pun
    pun.one_size = lambda proofs: (True, None)


def mut_a_place_with_no_tag_is_left_out():
    """the size-not-shown proof counts the read tags and ignores a printed place that has none"""
    from lib import plan_unlisted_tags as pun
    real = pun._read_tags_only

    def f(page, symbols, mark, places, label_size):
        have = [(x, y) for x, y in places if any(s.get("text") == mark and s["box"][0] - 3 <= x <= s["box"][2] + 3
                                                 and s["box"][1] - 3 <= y <= s["box"][3] + 3 for s in symbols)]
        return real(page, symbols, mark, have, label_size)
    pun._read_tags_only = f


def mut_a_button_means_the_opposite():
    """the verdict sent is stored as the other answer"""
    Q.PLACE_ANSWER.update({Q.V_TAG: Q.NO, Q.V_NOT_TAG: Q.YES})


def mut_any_question_shown_will_do():
    """the post's `shown` is not held to the question"""
    Q.shown_hash = lambda *a, **k: "same"


def mut_nothing_found_is_0_anywhere():
    """a floor with every print excused is a confirmed 0 whether or not the sheet reconciles"""
    o = Q.confirmed_count
    Q.confirmed_count = lambda g: o(dict(g, outlines_reconciled=True))


def mut_stroked_outlines_unseen():
    """an outline drawn as separate strokes is not looked for"""
    _op._stroked_outlines = lambda *a, **k: ([], False)


def mut_odd_spellings_invisible():
    """w1, (W1) and W1* are not places of W1"""
    pts.normal_mark = lambda text: str(text)


def mut_nothing_waits_for_the_set_aside_question():
    Q.held_back = lambda g: False



# ── the sheet check, and each look-alike proof with one of its two facts removed ────────────────────────────────────────
def mut_sheet_check_finds_no_outline():
    _op.unaccounted_outlines = lambda *a, **k: []


def mut_an_open_place_leaves_the_count_confirmed():
    _sc.mark_open = lambda records: list(records)


def mut_any_number_of_tags_outside_the_shape_is_still_proven():
    _op.COVERED_FEW = 10 ** 6


def mut_floors_are_one_drawing_whatever_is_drawn():
    _op.drawing_print = lambda page: "one"


def mut_legend_without_the_legend():
    """no door drawn there is enough"""
    _la._legend = lambda *a, **k: True


def mut_without_the_no_opening_fact():
    """a legend entry, or another outline, excused though a door is drawn there"""
    _la.no_opening = lambda segs, x, y, reach, own=None: True


def mut_without_the_other_outline_fact():
    _la.family_shaped = lambda o, mine: False


def mut_without_the_table_fact():
    _la._in_table = lambda *a, **k: True


def mut_without_the_longer_line_fact():
    _la.longer_line = lambda *a, **k: True


def mut_an_unlearned_shape_still_excuses():
    real = _la.proof
    def p(page, t, x, y, family, shapes, *a, **k):
        return real(page, t, x, y, family, shapes if shapes.get(family) else {family: [{"shape": {
            "corners": [1.0], "long": 1.0, "short": 1.0, "fill": 1.0}}]}, *a, **k)
    _la.proof = p


def mut_an_excused_place_is_not_named():
    _sc.not_counted = lambda docs: []


def mut_a_tables_row_is_not_a_table_row():
    pts.row_places = lambda page, marks: {}


def mut_an_unlearned_shape_confirms_anyway():
    real = _sc.apply
    _sc.apply = lambda *a: [dict(r, unlooked=False) if r.get("kind") == _sc.HEALTH else r for r in real(*a)]


def mut_an_old_check_is_trusted():
    _sc.stale = lambda doc, item: False


def mut_a_floor_yes_holds_for_other_tags():
    _sc.floor_answer = lambda doc: (doc.get("completeness") or {}).get("answer")


def mut_no_cap_on_the_questions():
    _sc.MAX_QUESTIONS = 99


def mut_the_tag_legend_is_not_read():
    _la.legend_tags = lambda page: []


def mut_a_half_saved_answer_stays():
    import server

    async def nothing(*a, **k):
        return None
    server._spot_put_back = nothing


def mut_undo_is_a_no():
    """taking back "count it" stored as a person's "this is no tag" """
    Q.PLACE_ANSWER = dict(Q.PLACE_ANSWER, **{Q.V_UNSURE: Q.NO})


MUTANTS = [mut_a_half_saved_answer_stays, mut_undo_is_a_no, mut_a_tables_row_is_not_a_table_row, mut_an_unlearned_shape_confirms_anyway, mut_an_old_check_is_trusted,
           mut_a_floor_yes_holds_for_other_tags, mut_no_cap_on_the_questions, mut_the_tag_legend_is_not_read,
           mut_sheet_check_finds_no_outline, mut_an_open_place_leaves_the_count_confirmed, mut_any_number_of_tags_outside_the_shape_is_still_proven,
           mut_floors_are_one_drawing_whatever_is_drawn, mut_legend_without_the_legend, mut_without_the_no_opening_fact,
           mut_without_the_other_outline_fact, mut_without_the_table_fact, mut_without_the_longer_line_fact,
           mut_an_unlearned_shape_still_excuses, mut_an_excused_place_is_not_named, mut_no_loses,
           mut_unparseable_is_gone, mut_old_reader_trusted, mut_wrong_shape_counted,
           mut_stale_write, mut_unmatched_sticks, mut_stale_flag_survives,
           mut_earlier_no_asked_fresh, mut_redecided_ungated, mut_not_sure_drops_dispute,
           mut_dispute_flag_ignored, mut_dispute_never_flagged, mut_no_clash_asked_never,
           mut_automatic_exclusion_on_a_plan_sheet, mut_layered_census_off, mut_a_set_aside_place_is_excused_silently,
           mut_the_schedules_own_shape_is_set_aside_too, mut_an_excused_floor_is_never_asked_whole, mut_every_look_is_one_question,
           mut_split_any_concatenation, mut_table_keyed_on_x_alone, mut_a_piece_of_a_word_looks_like_a_tag,
           mut_the_outline_side_is_always_proven, mut_a_reconciled_floor_is_still_asked, mut_two_printed_sizes_are_one_tag,
           mut_a_place_with_no_tag_is_left_out, mut_a_button_means_the_opposite, mut_any_question_shown_will_do,
           mut_nothing_found_is_0_anywhere, mut_stroked_outlines_unseen, mut_odd_spellings_invisible,
           mut_nothing_waits_for_the_set_aside_question]
BY_NAME = {m.__name__: m for m in MUTANTS}


def pytest_sessionstart(session):
    name = os.environ.get("QMUTANT")
    if name:
        BY_NAME[name]()
