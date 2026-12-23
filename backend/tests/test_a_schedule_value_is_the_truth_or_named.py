"""Random schedules built from a known truth. For every mark, a width, height or quantity that is shown equals the
truth; otherwise it is not shown and the mark is named with a reason. Never a third case. Ordinary layouts must be
read (at least 95% of their widths), so refusing everything fails too. SCHEDULE_SEEDS=5000 for a long run."""
import os
import random
import re

import pytest

from lib import plan_openings as popen
from lib import plan_plan_tags as ppt
from lib import plan_search
from lib import plan_set_health as health
from lib.plan_records import column_role

SEEDS = int(os.environ.get("SCHEDULE_SEEDS") or 300)


def ft(v):
    return f"{v // 12}'-{v % 12}\""


NOTATIONS = {
    "ftin": ft,
    "spaced": lambda v: f"{v // 12}' - {v % 12}\"",
    "quotes": lambda v: f"{v // 12}'-{v % 12}''",
    "inches": lambda v: f"{v}\"",
}
SINGLE_STYLES = ("wh", "doorwh", "size", "dsize", "tworow_size", "tworow_group", "wh_mm", "wh_in",
                 "compact", "dash", "thick", "wh_dash")
NOT_THE_DOOR = ("bare", "rough", "frame", "ro")
PAIRS = ("(2) L", "2 @ L", "2 x L", "PAIR OF L", "PR L", "PAIR L", "L PR", "PR T", "PAIR T", "T PR", "T typed", "T")


def pair_cell(form, total, note):
    leaf = total // 2
    if form in ("T", "T typed"):
        return note(total)
    return form.replace("L", note(leaf)) if form.endswith(" L") or form.startswith("L ") else form.replace("T", note(total))


def make(seed, ordinary=False):
    r = random.Random(seed)
    kind = r.choice(["door", "door", "window"])
    prefix = kind[0].upper()
    marks = [f"{prefix}{i}" for i in range(1, r.randint(3, 5) + 1)]
    style = r.choice(SINGLE_STYLES if ordinary else SINGLE_STYLES + NOT_THE_DOOR)
    notation = "ftin" if ordinary else r.choice(sorted(NOTATIONS))
    note = NOTATIONS[notation]
    pairs = not ordinary and kind == "door" and r.random() < 0.3 and style in ("wh", "doorwh", "size", "dsize", "tworow_size")
    section = not ordinary and r.random() < 0.12
    ditto = not ordinary and r.random() < 0.2
    qty_head = r.choice(["QTY", "QTY", "QUANTITY", "TOTAL QTY", None])
    truth = {}
    for m in marks:
        pair = pairs and r.random() < 0.6
        truth[m] = {"w": r.choice([60, 72]) if pair else r.choice([30, 32, 34, 36]), "h": r.choice([80, 84, 96]),
                    "q": r.randint(1, 9), "form": r.choice(PAIRS) if pair else None}
        if style == "compact" and (truth[m]["w"] % 12 > 9 or truth[m]["w"] >= 120):
            truth[m]["w"] = 36
    mark_head = r.choice(["MARK", "MARK", "TAG", f"{kind.upper()} MARK", "MARK NO."] + (["DOOR NO."] if kind == "door" else []))
    extras = r.sample(["ROOM NO", "TYPE letters", "TYPE words", "FRAME SIZE", "ROUGH OPENING", "HARDWARE", "REMARKS",
                       "FIRE RATING", "FRAME WIDTH", "R.O.", "M.O."], r.randint(0, 4))
    if "TYPE letters" in extras and "TYPE words" in extras:
        extras.remove("TYPE words")
    if style in ("rough", "ro", "frame"):
        extras = [e for e in extras if e not in ("ROUGH OPENING", "R.O.", "M.O.", "FRAME SIZE", "FRAME WIDTH")]
    if pairs:
        extras = [e for e in extras if not e.startswith("TYPE")] + (["TYPE words"] if r.random() < 0.5 else [])
    shuffled = marks[:]
    r.shuffle(shuffled)

    def columns(t):
        """[(heading, sub heading, {mark: cell})] for the truth `t`."""
        each = lambda fn: {m: fn(m, v) for m, v in t.items()}
        width = lambda m, v: pair_cell(v["form"], v["w"], note) if v["form"] else note(v["w"])
        high = lambda m, v: note(v["h"])
        both = lambda m, v: f"{width(m, v)} x {high(m, v)}"
        dash = lambda n: f"{n // 12}-{n % 12}"
        out = [(mark_head, "", each(lambda m, v: m))]
        if style in ("wh", "doorwh"):
            a = f"{kind.upper()} " if style == "doorwh" else ""
            out += [(a + "WIDTH", "", each(width)), (a + "HEIGHT", "", each(high))]
        elif style in ("size", "dsize"):
            out += [("SIZE" if style == "size" else f"{kind.upper()} SIZE (W x H)", "", each(both))]
        elif style == "compact":            # 3068: 3'-0" wide, 6'-8" high
            out += [("SIZE", "", each(lambda m, v: f"{v['w'] // 12}{v['w'] % 12}{v['h'] // 12}{v['h'] % 12}"))]
        elif style == "dash":
            out += [("SIZE", "", each(lambda m, v: f"{dash(v['w'])} x {dash(v['h'])}"))]
        elif style == "thick":
            out += [("SIZE", "", each(lambda m, v: f"{note(v['w'])} x {note(v['h'])} x 1 3/4\""))]
        elif style == "wh_dash":
            out += [("WIDTH", "", each(lambda m, v: dash(v["w"]))), ("HEIGHT", "", each(lambda m, v: dash(v["h"])))]
        elif style == "tworow_size":
            out += [("SIZE", "WIDTH", each(width)), ("", "HEIGHT", each(high))]
        elif style == "tworow_group":
            out += [(kind.upper(), "WIDTH", each(width)), ("", "HEIGHT", each(high)),
                    ("FRAME", "WIDTH", each(lambda m, v: note(v["w"] + 4))), ("", "HEIGHT", each(lambda m, v: note(v["h"] + 2)))]
        elif style == "wh_mm":
            out += [("WIDTH (MM)", "", each(lambda m, v: f"{v['w'] * 25.4:g}")),
                    ("HEIGHT (MM)", "", each(lambda m, v: f"{v['h'] * 25.4:g}"))]
        elif style == "wh_in":
            out += [("WIDTH (IN)", "", each(lambda m, v: str(v["w"]))), ("HEIGHT (IN)", "", each(lambda m, v: str(v["h"])))]
        elif style == "bare":
            out += [("WIDTH", "", each(lambda m, v: str(v["w"]))), ("HEIGHT", "", each(lambda m, v: str(v["h"])))]
        else:
            head = {"rough": "ROUGH OPENING", "ro": "R.O.", "frame": "FRAME SIZE"}[style]
            out += [(head, "", each(lambda m, v: f"{note(v['w'] + 2)} x {note(v['h'] + 2)}"))]
        for e in extras:
            if e == "ROOM NO":
                out.append((e, "", dict(zip(marks, shuffled))))
            elif e.startswith("TYPE"):
                if e == "TYPE letters":
                    out.append(("TYPE", "", dict(zip(marks, "ABCDEFG"))))
                else:
                    out.append(("TYPE", "", each(lambda m, v: "PAIR" if v["form"] == "T typed" else "SWING UNIT")))
            elif e in ("FRAME SIZE", "ROUGH OPENING", "R.O.", "M.O."):
                out.append((e, "", each(lambda m, v: f"{ft(v['w'] + 4)} x {ft(v['h'] + 2)}")))
            elif e == "FRAME WIDTH":
                out.append((e, "", each(lambda m, v: ft(v["w"] + 4))))
            else:
                text = {"HARDWARE": "SET 2", "REMARKS": "SEE 3'-4\" x 7'-2\" FRAME DETAIL", "FIRE RATING": "90 MIN"}[e]
                out.append((e, "", each(lambda m, v: text)))
        if qty_head:
            out.append((qty_head, "", each(lambda m, v: str(v["q"]))))
        return out

    order = list(range(len(columns(truth))))
    groups, i = [], 0                                   # a two-row group's columns stay together
    heads = columns(truth)
    while i < len(heads):
        j = i + 1
        while j < len(heads) and heads[i][1] and not heads[j][0] and heads[j][1]:
            j += 1
        groups.append(order[i:j])
        i = j
    r.shuffle(groups)
    order = [i for g in groups for i in g]

    def table(t, mine, sheet, name=f"{kind.upper()} SCHEDULE", add=None, tier="schedule_cell"):
        cols = [columns(t)[i] for i in order]
        rows = [[cells[m] for _h, _s, cells in cols] for m in mine]
        if ditto and len(rows) > 1:
            for k in range(len(cols)):
                if cols[k][0] != mark_head and rows[1][k] == rows[0][k]:
                    rows[1][k] = '"'
        if any(s for _h, s, _c in cols):
            rows = [[s for _h, s, _c in cols]] + rows
        if section:
            rows.insert(1 if any(s for _h, s, _c in cols) else 0, ["1ST FLOOR"] + [""] * (len(cols) - 1))
        if add:
            rows.append([add if cols[k][0] == mark_head else "" for k in range(len(cols))])
        return {"name": name, "columns": [{"header": h, "role": column_role(h)} for h, _s, _c in cols], "rows": rows,
                "tier": tier, "sheet_number": sheet}

    odd = None if ordinary or r.random() > 0.2 else r.choice(["EXIST.", "BUILDING B", "SEE A-700 FOR HARDWARE", "D1.1"])
    split = "one" if ordinary else r.choice(["one", "one", "one", "copy", "differs", "differs_section", "differs_odd",
                                             "halves", "halves_cont", "picture",
                                             "three", "beside", "sideways", "bare", "headerless", "across",
                                             "combined"])
    if ordinary:
        split = r.choice(["one", "one", "halves_cont", "beside", "combined", "halves"])
    said = {m: dict(v) for m, v in truth.items()}       # what may be shown
    if split in ("differs", "differs_section", "differs_odd"):
        other = {m: dict(v, w=(v["w"] + 2 if v["w"] < 60 else 132 - v["w"])) for m, v in truth.items()}
        second = table(other, marks, "A-700", add="EXIST." if split == "differs_odd" else None)
        if split == "differs_section":
            second["rows"].insert(1 if style.startswith("tworow") else 0, ["BUILDING B"] + [""] * (len(second["columns"]) - 1))
        tables = [table(truth, marks, "A-600"), second]
        differ = style in SINGLE_STYLES                  # where no door size is stated, only the QTY rows are equal
        said = {m: {"w": None, "h": v["h"], "q": None if differ else v["q"]} for m, v in truth.items()}
    elif split == "copy":
        tables = [table(truth, marks, "A-600"), table(truth, marks, "A-700")]
    elif split.startswith("halves"):
        name = f"{kind.upper()} SCHEDULE" + (" (CONT.)" if split == "halves_cont" else "")
        tables = [table(truth, marks[:2], "A-600"), table(truth, marks[2:], "A-601", name)]
    elif split in ("bare", "headerless"):          # a third sheet with the rows and no heading
        tables = [table(truth, marks[:2], "A-600"), table(truth, marks[2:], "A-601", "TABLE")]
        if split == "headerless":
            rows = tables[1]["rows"]
            if style.startswith("tworow"):
                rows = rows[1:]
            rows = [list(x) for x in rows if x[1:] != [""] * (len(x) - 1)]
            for k, cell in enumerate(rows[0] if rows else []):
                if cell == '"':
                    rows[0][k] = ""
            tables[1] = dict(tables[1], name="", columns=[{"header": c, "role": column_role(c)} for c in rows[0]],
                             rows=rows[1:])
    elif split == "across":                        # the marks ACROSS the top
        sizes = [("SIZE", lambda v: f"{note(v['w'])} x {note(v['h'])}")] if style in ("size", "dsize") else \
            [("WIDTH", lambda v: note(v["w"])), ("HEIGHT", lambda v: note(v["h"]))]
        lines = sizes + [("TYPE", lambda v: "A")] + ([("QTY", lambda v: str(v["q"]))] if qty_head else [])
        tables = [{"name": f"{kind.upper()} SCHEDULE", "tier": "schedule_cell", "sheet_number": "A-600",
                   "columns": [{"header": h, "role": column_role(h)} for h in ["DESIGNATION"] + marks],
                   "rows": [[h] + [fn(truth[m]) for m in marks] for h, fn in lines]}]
    elif split == "three":
        tables = [table(truth, marks, s) for s in ("A-600", "A-700", "A-800")]
    else:
        tables = [table(truth, marks, "A-600", tier="ocr_grid_cell" if split == "picture" else "schedule_cell")]
    if split == "beside" and style not in ("tworow_size", "tworow_group") and not section:
        mine, far = tables[0], "WINDOW" if kind == "door" else "DOOR"
        theirs = [f"{far[0]}{i}" for i in range(1, len(marks) + 1)]
        heads = [c["header"] for c in mine["columns"]]
        right = [[x, "4'-0\"", "6'-0\""] for x in theirs]
        names = [mine["name"]] + [""] * (len(heads) - 1) + [f"{far} SCHEDULE", "", ""]
        tables = [dict(mine, columns=[{"header": h, "role": column_role(h)} for h in names],
                       rows=[heads + ["MARK", "WIDTH", "HEIGHT"]] + [a + b for a, b in zip(mine["rows"], right)])]
        said.update({x: {"w": 48, "h": 72, "q": None} for x in theirs})
    elif split == "sideways":
        tables = [dict(tables[0], name="TABLE")]
    if split == "combined" and kind == "door" and not section and not pairs and style not in ("tworow_size", "tworow_group"):
        mine = tables[0]
        at = [c["header"] for c in mine["columns"]].index(mine["columns"][order.index(0)]["header"])
        extra = []
        for i in range(1, 3):
            row = [""] * len(mine["columns"])
            row[at] = f"W{i}"
            for k, c in enumerate(mine["columns"]):
                if k != at:
                    row[k] = mine["rows"][-1][k] if mine["rows"][-1][k] != '"' else mine["rows"][0][k]
            extra.append(row)
            said[f"W{i}"] = {"w": None, "h": None, "q": None, "any": True}
        tables = [dict(mine, name="DOOR AND WINDOW SCHEDULE", rows=mine["rows"] + extra)]
    if odd and split in ("one", "copy", "halves", "differs"):
        t = tables[-1]
        row = [""] * len(t["columns"])
        heads = [c["header"] for c in t["columns"]]
        if mark_head in heads:
            row[heads.index(mark_head)] = odd
            t["rows"] = t["rows"] + [row]
    case = {"seed": seed, "kind": kind, "style": style, "notation": notation, "split": split, "pairs": pairs,
            "section": section, "extras": extras, "mark_head": mark_head, "qty_head": qty_head,
            "readable": style in SINGLE_STYLES, "true_q": {m: v["q"] for m, v in truth.items()}}
    return tables, said, case, columns(truth)


def check(seed, ordinary=False):
    """[what is wrong], (widths shown, widths that could be)"""
    tables, said, case, cols = make(seed, ordinary)
    fams = popen.families(tables)
    lines = popen.unit_health(fams) + health.unreconciled(fams)
    text = " | ".join(str(h.get("detail")) for h in lines)
    rows = ppt.door_rows(tables)
    wrong = []
    if case["split"] == "sideways":
        said_so = any(x.get("why_not") or x.get("sizes_not_read") for x in fams.values())
        return ([] if said_so or not case["readable"] else ["the table is gone without a word"]), (0, 0), case
    tags = [t for f in fams.values() for t in list(f.get("tags") or []) + list(f.get("numeric") or [])]
    wrong += [f"{t} is taken for a mark" for t in tags if t not in said]
    shown = 0
    for m, v in said.items():
        if v.get("any"):
            continue
        f = next((f for f in fams.values() if m in (f.get("tags") or []) + list(f.get("two_rows") or {})), None)
        if f is None:
            if not any(x.get("why_not") or x.get("sizes_unread") for x in fams.values()) \
                    and not re.search(rf"\b{m}\b", text):
                wrong.append(f"{m} is gone without a word")
            continue
        w = (f.get("widths") or {}).get(m)
        if case["split"] == "picture" and w is not None:
            wrong.append(f"{m}: a picture's width {w} is used")
        if w is not None:
            shown += 1
            if v["w"] is None or abs(w - v["w"]) > 0.01:
                wrong.append(f"{m}: width {w}, truth {v['w']}")
        elif not (m in (f.get("no_size") or {}) or m in (f.get("two_rows") or {}) or f.get("picture")
                  or f.get("sizes_none") is False or f.get("sizes_unread") or f.get("sizes_not_read")):
            wrong.append(f"{m}: width not shown and not named")
        q = (f.get("printed_qty") or {}).get(m) or (f.get("qty") or {}).get(m)
        if q is not None and (v["q"] is None or str(q) != str(v["q"])):
            wrong.append(f"{m}: QTY {q}, truth {v['q']}")
        if f.get("picture"):
            got = (f.get("reads") or {}).get(m)
            if got:
                own = {h or s: c[m] for h, s, c in cols}
                if case["qty_head"] and "QTY" in got and f"QTY {v['q']}" not in got:
                    wrong.append(f"{m}: the picture line reads {got!r}, the row's QTY is {own[case['qty_head']]}")
        for e in rows:
            if e["mark"] != m or e["kind"] != "door":
                continue
            if e["width_in"] is not None and (v["w"] is None or abs(e["width_in"] - v["w"]) > 0.01):
                wrong.append(f"{m}: door row width {e['width_in']}, truth {v['w']}")
            if e["height_in"] is not None and abs(e["height_in"] - v["h"]) > 0.01:
                wrong.append(f"{m}: door row height {e['height_in']}, truth {v['h']}")
    if case["split"].startswith("differs") and case["readable"] and not re.search(r"disagree|could not be read|not read|not counted", text):
        wrong.append("the second table is dropped without a word")
    chat = plan_search.render_set_health([dict(x, record_type="set_health") for x in lines])
    for m, v in said.items():
        if v.get("any"):
            continue
        for got in re.findall(rf"\b{m}\b[^.|]*?\bQTY (\d+)", chat):
            q = case["true_q"].get(m, v["q"])            # a line that quotes each row may give the QTY they share
            if q is None or str(q) != got:
                wrong.append(f"{m}: chat says QTY {got}, truth {v['q']}")
        for got in re.findall(rf"\b{m}: Size as scheduled: ([^.]*)", chat):
            if v["w"] is None or ft(v["w"]) not in got:
                wrong.append(f"{m}: chat says size {got}")
    if case["split"] == "headerless" and re.search(r"may continue", text):
        said = {m: v for m, v in said.items() if m in tags}
    could = sum(1 for m, v in said.items() if v["w"] is not None and (case["readable"] or m[0] != case["kind"][0].upper())) \
        if case["split"] != "picture" else 0
    return wrong, (shown, could), case


@pytest.mark.parametrize("batch", range(10))
def test_a_value_that_is_shown_is_the_truth(batch):
    bad = []
    for seed in range(batch * SEEDS // 10, (batch + 1) * SEEDS // 10):
        wrong, _n, case = check(seed)
        if wrong:
            bad.append((case, wrong[:3]))
    assert not bad, (len(bad), bad[:3])


@pytest.mark.parametrize("name", ["LOUVER SCHEDULE", "LOUVRE SCHEDULE", "LOUVER AND GRILLE SCHEDULE"])
def test_a_louver_schedule_is_named(name):
    t = {"name": name, "tier": "schedule_cell", "sheet_number": "A-600",
         "columns": [{"header": h, "role": column_role(h)} for h in ("MARK", "WIDTH", "HEIGHT")],
         "rows": [["L1", "2'-0\"", "1'-0\""], ["L2", "3'-0\"", "2'-0\""]]}
    said = " | ".join(str(h.get("detail")) for h in popen.unit_health(popen.families([t])))
    assert re.search(r"(?i)louv", said), said


@pytest.mark.parametrize("ordinary,least", [(True, 0.95), (False, 0.60)])
def test_the_share_of_widths_read(ordinary, least):
    shown = could = 0
    for seed in range(100000, 100000 + SEEDS):
        _w, (s, c), _case = check(seed, ordinary)
        shown, could = shown + s, could + c
    print(f"\nread {shown} of {could} widths ({shown / could:.1%}), {'ordinary' if ordinary else 'every'} layouts")
    assert shown / could >= least, (shown, could)
