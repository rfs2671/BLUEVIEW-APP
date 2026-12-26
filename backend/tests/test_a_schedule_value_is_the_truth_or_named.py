"""Random schedules built from a known truth. For every mark, a width, height or quantity that is shown equals the
truth; otherwise it is not shown and the mark is named with a reason. Never a third case. Ordinary layouts must be
read (at least 95% of their widths), so refusing everything fails too. SCHEDULE_SEEDS=5000 for a long run."""
import asyncio
import os
import random
import re

import pytest

from lib import plan_openings as popen
from lib import plan_plan_tags as ppt
from lib import plan_search
from lib import plan_set_health as health
from lib import plan_takeoff_export as export
from lib import plan_text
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
                    out.append(("TYPE", "", dict(zip(marks, "ABCDEFGHJKLM"))))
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
                                             "combined", "third"])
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
    elif split == "third":                         # the schedule, its continuation, and a sheet with no heading
        more = [f"{marks[0][0]}{i}" for i in range(len(marks) + 1, len(marks) + 4)]
        for m in more:
            truth[m] = dict(truth[marks[0]], w=34, q=2)
            said[m] = dict(truth[m])
        marks, shuffled[len(shuffled):] = marks + more, more
        columns_of = columns
        tables = [table(truth, marks[:-4], "A-600"),
                  table(truth, marks[-4:-2], "A-601", f"{kind.upper()} SCHEDULE (CONT.)"), table(truth, marks[-2:], "A-602", "TABLE")]
        rows = tables[2]["rows"]
        if style.startswith("tworow"):
            rows = rows[1:]
        rows = [list(x) for x in rows if x[1:] != [""] * (len(x) - 1)]
        for k, cell in enumerate(rows[0]):
            if cell == '"':
                rows[0][k] = ""
        tables[2] = dict(tables[2], name="TABLE", columns=[{"header": c, "role": column_role(c)} for c in rows[0]],
                         rows=rows[1:])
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
    tables = [t for t in tables if popen.may_belong(t["name"], t["columns"], t["rows"])]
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
            if not re.search(rf"\b{m}\b", text) and not any(
                    m[0] == n[0] and not x.get("tags") and x.get("why_not") for n, x in fams.items()):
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
    assert popen.may_belong(t["name"], t["columns"], t["rows"])
    health_ = popen.unit_health(popen.families([t]))
    said = " | ".join(str(h.get("detail")) for h in health_)
    assert re.search(r"(?i)louv", said) and "L1" in said and "L2" in said, said
    lines = export.build([dict(h, record_type="set_health") for h in health_]).refused
    assert any("L1, L2" in ln.reason for ln in lines), lines


def drawn(tmp_path, pages):
    """The same tables DRAWN, extracted as an indexing run extracts them, and chosen as the server chooses them.
    pages: [(title or None, rows, turned sideways)]."""
    fitz = pytest.importorskip("fitz")
    doc = fitz.open()
    for title, rows, turned in pages:
        page = doc.new_page(width=1224, height=792)
        widths, x, y, h = [50, 60, 60], 100, 100, 18
        if title and not turned:                       # the heading is the grid's own first row
            y += h
            page.insert_text((x + 4, y - 6), title, fontsize=11)
            page.draw_line((x, y - h), (x + sum(widths), y - h), width=0.6)
            page.draw_line((x, y - h), (x, y), width=0.6)
            page.draw_line((x + sum(widths), y - h), (x + sum(widths), y), width=0.6)
        if title and turned:
            page.insert_text((x - 8, y + len(rows) * h), title, fontsize=10, rotate=90)
        for i in range(len(rows) + 1):
            page.draw_line((x, y + i * h), (x + sum(widths), y + i * h), width=0.6)
        for j in range(len(widths) + 1):
            at = x + sum(widths[:j])
            page.draw_line((at, y), (at, y + len(rows) * h), width=0.6)
        for i, row in enumerate(rows):
            for j, cell in enumerate(row):
                page.insert_text((x + sum(widths[:j]) + 3, y + i * h + 12), cell, fontsize=8)
    path = str(tmp_path / "drawn.pdf")
    doc.save(path)
    out = []
    for n in range(len(pages)):
        got = plan_text.fields_from_layout(plan_text.page_layout_at(path, n + 1, with_tables=True))
        for s in got["schedules"]:
            cols = [{"header": str(c or ""), "role": column_role(str(c or ""))} for c in s.get("columns") or []]
            if popen.may_belong(s.get("name"), cols, s.get("rows")):
                out.append({"name": s.get("name"), "columns": cols, "rows": s.get("rows"), "tier": "schedule_cell",
                            "sheet_number": f"A-60{n}"})
    return out


HEAD = ["MARK", "WIDTH", "HEIGHT"]


def rows_of(first, n):
    return [[f"D{i}", "3'-0\"", "7'-0\""] for i in range(first, first + n)]


def test_a_third_sheet_with_no_heading_is_read(tmp_path):
    tables = drawn(tmp_path, [("DOOR SCHEDULE", [HEAD] + rows_of(1, 3), False),
                              ("DOOR SCHEDULE (CONT.)", [HEAD] + rows_of(4, 3), False), (None, rows_of(7, 3), False)])
    fams = popen.families(tables)
    assert sorted(fams["DOOR SCHEDULE"]["widths"]) == [f"D{i}" for i in range(1, 10)], fams


@pytest.mark.parametrize("before", [[], [("DOOR SCHEDULE", [HEAD] + rows_of(4, 3), False)]])
def test_a_heading_turned_sideways_is_named(tmp_path, before):
    tables = drawn(tmp_path, before + [("DOOR SCHEDULE", [HEAD] + rows_of(1, 3), True)])
    fams = popen.families(tables)
    said = " | ".join(str(h.get("detail")) for h in popen.unit_health(fams))
    read = set((fams.get("DOOR SCHEDULE") or {}).get("widths") or {})
    assert {"D1", "D2", "D3"} <= read or re.search(r"was not read", said), (read, said)


def test_the_stored_item_and_the_chat_line_name_the_unread_table():
    items = [{"kind": "schedule_table_not_read", "kind_of": "door", "sheet": "A-602"},
             {"kind": "plan_tag_not_in_schedule", "subject": "D6",
              "detail": "D6 is printed in a door/window tag on A-101 (new set) but no door or window schedule lists it"},
             {"kind": "plan_tag_not_in_schedule", "subject": "D7",
              "detail": "D7 is printed 2 time(s) on A-102 (new set) but no door or window schedule lists it, and no tag "
                        "outline was read there: not counted"}]
    popen.may_be_listed(items)
    for h in items[1:]:
        assert "lists it" not in h["detail"] and "a table on sheet A-602 may list it and was not read" in h["detail"], h


def test_no_tag_is_said_to_be_in_no_schedule_while_a_table_was_not_read():
    unread = {"record_type": "set_health", "kind": "schedule_table_not_read", "kind_of": "door", "sheet": "A-602",
              "family": "DOOR SCHEDULE", "detail": "A table on sheet A-602 may continue the door schedule."}
    words = export._unlisted_words("D6", "A-101", "door", [unread])
    assert "not in the door schedule" not in words and "A-602" in words


@pytest.mark.parametrize("ordinary,least", [(True, 0.95), (False, 0.60)])
def test_the_share_of_widths_read(ordinary, least):
    shown = could = 0
    for seed in range(100000, 100000 + SEEDS):
        _w, (s, c), _case = check(seed, ordinary)
        shown, could = shown + s, could + c
    print(f"\nread {shown} of {could} widths ({shown / could:.1%}), {'ordinary' if ordinary else 'every'} layouts")
    assert shown / could >= least, (shown, could)


def test_the_server_hands_on_louver_and_headingless_tables_and_no_other(monkeypatch):
    server = pytest.importorskip("server")
    from tests.async_fake_mongo import AsyncFakeDB
    db = AsyncFakeDB()
    monkeypatch.setattr(server, "db", db)

    def rec(name, headers, rows):
        return {"project_id": "p", "record_type": "schedule", "page_id": "g", "sheet_number": "A-600", "tier": "x",
                "payload": {"name": name, "columns": [{"header": h} for h in headers], "rows": rows}}
    head = ["MARK", "WIDTH", "HEIGHT"]
    records = [rec("DOOR SCHEDULE", head, rows_of(1, 2)), rec("LOUVER SCHEDULE", ["MARK", "SIZE"], [["L1", "24x24"]]),
               rec("TABLE", ["D7", "3'-0\"", "7'-0\""], rows_of(8, 2)), rec("TABLE", ["SPACE", "AREA"], [["LOBBY", "120"]]),
               rec("LIGHT FIXTURE SCHEDULE", ["TYPE", "WATTS"], [["F1", "40"]])]

    async def go():
        for r in records:
            await db[server.PLAN_RECORDS].insert_one(r)
        return await server._opening_schedules("p", ["g"])
    got = asyncio.run(go())
    assert [s["name"] for s in got] == ["DOOR SCHEDULE", "LOUVER SCHEDULE", "TABLE"], got


def server_families(monkeypatch, records):
    """What the server hands the reader from STORED rows, read."""
    server = pytest.importorskip("server")
    from tests.async_fake_mongo import AsyncFakeDB
    db = AsyncFakeDB()
    monkeypatch.setattr(server, "db", db)

    async def go():
        for sheet, name, headers, rows in records:
            await db[server.PLAN_RECORDS].insert_one(
                {"project_id": "p", "record_type": "schedule", "page_id": "g", "sheet_number": sheet,
                 "tier": "schedule_cell",
                 "payload": {"name": name, "columns": [{"header": h, "role": column_role(h)} for h in headers],
                             "rows": rows}})
        return await server._opening_schedules("p", ["g"])
    return popen.families(asyncio.run(go()))


@pytest.mark.parametrize("sheet", ["A-600", "AD-101", "ID-600", "I-601", "D-600", "G-002", "T-001", "601", "", None])
def test_a_door_schedule_is_read_whatever_its_sheet_number(monkeypatch, sheet):
    fams = server_families(monkeypatch, [(sheet, "DOOR SCHEDULE", HEAD, rows_of(1, 3))])
    assert sorted(fams["DOOR SCHEDULE"]["widths"]) == ["D1", "D2", "D3"], fams


@pytest.mark.parametrize("sheet", ["S-100", "ST-2", "M-601", "MH-1", "P-101", "PL-1", "E-001", "FA-1", "FP-1", "SP-2",
                                   "SSP-009.00", "H-101", "C-100", "SOE-1"])
def test_another_trades_sheet_never_answers_for_doors_and_is_named(monkeypatch, sheet):
    louvre = (sheet, "LOUVER SCHEDULE", ["MARK", "SIZE"], [["L1", "24x24"]])
    loose = (sheet, "TABLE", ["D7", "3'-0\"", "7'-0\""], rows_of(8, 2))
    access = (sheet, "ACCESS DOOR SCHEDULE", ["MARK", "SIZE"], [["AD-1", "12x12"]])
    fams = server_families(monkeypatch, [("A-600", "DOOR SCHEDULE", HEAD, rows_of(1, 3)), louvre, loose, access])
    assert list(fams) == ["DOOR SCHEDULE"] and sorted(fams["DOOR SCHEDULE"]["widths"]) == ["D1", "D2", "D3"], fams
    fams = server_families(monkeypatch, [(sheet, "DOOR SCHEDULE", HEAD, rows_of(1, 3)), louvre, loose])
    assert not any(f["tags"] or f.get("widths") for f in fams.values()), fams
    health_ = popen.unit_health(fams)
    assert [h["kind_of"] for h in health_] == ["door"] and sheet in health_[0]["detail"], health_
