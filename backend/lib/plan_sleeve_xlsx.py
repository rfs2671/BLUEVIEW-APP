"""THE SLEEVE SCHEDULE AS A WORKBOOK: every sleeve in one row, with the same words as on the sheet and the figures beside them in inches; what the engineer must decide, what is not placed and why, and the notes.

Pure: floor documents in, a workbook out."""
from __future__ import annotations

import re
from typing import Any, List, Optional, Sequence, Tuple

from lib import plan_sleeve_added_sheet as AS
from lib import plan_sleeve_drop_sheet as DP
from lib import plan_sleeve_duct_sheet as DS
from lib import plan_sleeve_outlet_sheet as O
from lib import plan_sleeve_sheet as H
from lib import plan_sleeve_spread as SP

DRAFT = H.DRAFT


def workbook(docs: Sequence[dict], meta: Optional[dict] = None):
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
    from openpyxl.utils import get_column_letter
    meta = meta or {}
    wb = Workbook()
    wb.remove(wb.active)
    red, head, thin = PatternFill("solid", fgColor="CC0D14"), PatternFill("solid", fgColor="E4E8EC"), Side(style="thin", color="D0D4D8")
    wb.properties.title, wb.properties.subject, wb.properties.creator = "Sleeve schedule", DRAFT, "LeveLog"

    moved = any(SP.done(d) for d in docs)
    mark = f" SUGGESTED SPREAD of riser pipes: places marked as moved are {SP.MARK}." if moved else ""
    loose = [d["floor"]["label"] for d in docs if H.sketch_words(d)]
    mark += f" SKETCH ONLY, no grid dimensions: {', '.join(loose)}." if loose else ""

    def sheet(name: str, columns: List[Tuple[str, int]], rows: List[Sequence[Any]], why_red=lambda row: ()):
        ws = wb.create_sheet(name)
        n = len(columns)
        for r, (t, font) in enumerate(((f"{DRAFT}. Do not build from this list.{mark}", Font(bold=True, color="FFFFFF", size=14)),
                                       (f"{meta.get('project') or 'Project'}    {name}    {meta.get('date') or ''}", Font(bold=True, size=12))), 1):
            ws.merge_cells(start_row=r, start_column=1, end_row=r, end_column=n)
            c = ws.cell(r, 1, _safe(t))
            c.font, c.alignment = font, Alignment(vertical="center")
            ws.row_dimensions[r].height = 24
            if r == 1:
                c.fill = red
        for k, (t, w) in enumerate(columns, 1):
            c = ws.cell(3, k, t)
            c.font, c.fill, c.alignment = Font(bold=True), head, Alignment(wrap_text=True, vertical="center")
            ws.column_dimensions[get_column_letter(k)].width = w
        ws.row_dimensions[3].height = 32
        for r, row in enumerate(rows, 4):
            hot = set(why_red(row))
            for k, v in enumerate(row, 1):
                c = ws.cell(r, k, _safe(v))
                c.border, c.alignment = Border(bottom=thin), Alignment(wrap_text=True, vertical="top")
                if k in hot:
                    c.font = Font(color="CC0D14", bold=True)
        ws.freeze_panes = "A4"
        if rows:
            ws.auto_filter.ref = f"A3:{get_column_letter(n)}{3 + len(rows)}"
        ws.page_setup.orientation, ws.page_setup.fitToWidth, ws.page_setup.fitToHeight = "landscape", 1, 0
        ws.sheet_properties.pageSetUpPr.fitToPage = True
        ws.print_title_rows = "1:3"
        ws.oddFooter.center.text = DRAFT
        return ws

    rows = []
    for d in docs:
        datum = d["grids"].get("datum")
        for s in d["sleeves"]:
            dims = s.get("dims") or {}
            x, y = dims.get("x"), dims.get("y")
            rows.append([d["floor"]["label"], s["no"], H.service_word(s["service"]), (H.riser_words(s) if s.get("tag") or s.get("tag_list") or s.get("tag_unread") else ""), H.pipe_words(s), H.hole_words(s),
                         H.dim_words(x, s["tolerance_in"], datum) or "no dimension", H.dim_words(y, s["tolerance_in"], datum) or "no dimension",
                         s["pipe_size"].get("inches"), s["hole"].get("d_in"), _in(x, s), _in(y, s), round(s["tolerance_in"], 2), H.KNOWN.get(s["passes"]["basis"], s["passes"]["basis"]),
                         ", ".join(map(str, s["trouble"])), "; ".join(s.get("confirm") or ()), H.size_from(s) or ""])
            if moved:                                        # what was moved, and the place the plan draws: the record
                p = (s.get("plan_dims") or {}) if s.get("moved") else dims
                rows[-1] += [f"{s['moved']['text']}, {SP.MARK}" if s.get("moved") else "as on the plan", s["moved"]["in"] if s.get("moved") else None,
                             *(H.dim_words(p.get(k), s["tolerance_in"], datum) or "no dimension" for k in "xy")]
    sheet("Plumbing sleeves", [("Floor", 14), ("No.", 7), ("Service", 20), ("Riser", 12), ("Pipe", 12), ("Hole", 12), ("Across the plan, to the centre", 26), ("Up the plan, to the centre", 26),
                      ("Pipe, inches", 10), ("Hole, inches", 10), ("Across, inches", 13), ("Up, inches", 13), ("Read to within, inches", 13), ("Known from", 13), ("Engineer must decide, line", 16), ("To confirm", 70), ("Pipe size from", 60)] + ([("Moved from the plan", 34), ("Moved, inches", 10), ("On the plan: across, to the centre", 26), ("On the plan: up, to the centre", 26)] if moved else []),
          rows, lambda r: [k for k, v in ((5, r[4] == "to confirm"), (6, r[5] == "to confirm"), (2, r[14]), (15, r[14])) if v] + ([18] if moved and r[18] is not None else []))
    trades = any(d.get("duct_info") for d in docs)
    for name, (_h, _t, kinds, _one, _many) in zip(("Mechanical ducts", "Sprinkler and standpipe"), DS.TABLES) if trades else ():
        sheet(name, [("Floor", 14), ("No.", 7), ("What", 22), ("Riser", 12), ("Its size", 14), ("Hole", 16), ("Across the plan, to the centre", 26), ("Up the plan, to the centre", 26), ("Across, inches", 13), ("Up, inches", 13),
                                   ("Read to within, inches", 13), ("Known from", 13), ("How its place is known", 60), ("Engineer must decide, line", 16), ("To confirm", 90)],
              [[d["floor"]["label"], r["no"], r["service"], r.get("tag") or "", DS.size_words(r), DS.hole_words(r), H.dim_words((r.get("dims") or {}).get("x"), r["tolerance_in"], d["grids"].get("datum")) or "no dimension",
                H.dim_words((r.get("dims") or {}).get("y"), r["tolerance_in"], d["grids"].get("datum")) or "no dimension", _in((r.get("dims") or {}).get("x"), r), _in((r.get("dims") or {}).get("y"), r), round(r["tolerance_in"], 2), DS.KNOWN[r["basis"]],
                r["place_basis"], ", ".join(map(str, r["trouble"])), "; ".join(list(r["doubt"]) + list(r["confirm"]))] for d in docs for r in DS.rows_of(d, kinds)], lambda r: [k for k, v in ((5, r[4] == "to confirm"), (6, r[5] == "to confirm"), (2, r[13]), (14, r[13])) if v])
    AS.sheets_xlsx(sheet, docs, _in)
    if trades:
        sheet("Ducts, risers not placed", [("Floor", 14), ("How many", 10), ("Which", 30), ("Sheet", 14), ("Goes through this slab?", 20), ("Why it has no hole here", 100)],
              [[d["floor"]["label"], g["count"], ", ".join(g["names"]), g["sheet"], "no" if no else "not known", g["reason"]] for d in docs for no in (False, True) for g in DS.unread(d, no)])
    from lib.plan_place_answers import columns as said_columns
    more, said = said_columns(docs)                          # what people said stands beside a line, never in its place
    sheet("Engineer must decide", [("Floor", 14), ("Line", 7), ("Holes", 26), ("What stands in the way", 90)] + more,
          [[d["floor"]["label"], t["no"], ", ".join(map(str, t["of"])), t["text"]] + said(t) for d in docs for t in d["trouble"]], lambda r: (2,))
    sheet("Pipes not placed", [("Floor", 14), ("How many", 10), ("Which", 40), ("Sheet", 14), ("Why it has no sleeve here", 90)],
          [[d["floor"]["label"], g["count"], ", ".join(g["names"]) or "pipe with no tag", g["sheet"], g["reason"]] for d in docs for g in H.not_placed_groups(d)])
    if any(H.not_placed_groups(d, True) for d in docs):
        sheet("Not through this slab", [("Floor", 14), ("How many", 10), ("Which", 40), ("Sheet", 14), ("Why this slab has no hole for it", 90)],
              [[d["floor"]["label"], g["count"], ", ".join(g["names"]) or "pipe with no tag", g["sheet"], g["reason"]] for d in docs for g in H.not_placed_groups(d, True)])
    DP.sheets_xlsx(sheet, docs)
    O.sheets_xlsx(sheet, docs)
    notes = []
    for d in docs:
        notes += [[d["floor"]["label"], "Sketch only", H.sketch_words(d) + "."]] if H.sketch_words(d) else []
        notes += [[d["floor"]["label"], "Size of the holes", H.rule_words(d["hole_rule"])]] + [[d["floor"]["label"], "Checked against", H.clear_words(d)[0]]] + [[d["floor"]["label"], "Not checked", t] for t in H.not_held(d)] \
            + [[d["floor"]["label"], f"{x['sheet']} on openings", x["text"]] for x in d.get("opening_notes") or ()] + [[d["floor"]["label"], "Note", t] for t in H.note_lines(d)]
        notes += [[d["floor"]["label"], "Sheet used" if s["lineup"].get("usable") else "Sheet not used", f"{s['sheet_number']}, {'plumbing' if s['role'] == 'plumbing' else 'framing'} plan"
                   + (f": {s['lineup']['why_not']}" if s["lineup"].get("why_not") else "")] for s in d["sheets_used"]]
        notes += [[d["floor"]["label"], "Sheet used" if ok else "Sheet not used", t] for t, ok in DS.sources(d)]
        notes += [[d["floor"]["label"], "To confirm", f"Sleeve{'s' if len(nos) > 1 else ''} {', '.join(map(str, nos))}: {t}."] for nos, t in H.doubts(d) if any(t in (s.get("whole") or {}).values() for s in d["sleeves"])]
        notes += [[d["floor"]["label"], "Question not yet answered", q["text"]] for q in d["questions"]] + O.notes_xlsx(d)
    sheet("Notes", [("Floor", 14), ("What", 26), ("Text", 110)], notes)
    gone = [[d["floor"]["label"], "missing" if x["sure"] else "to check", x["text"]] for d in docs for x in d.get("lacks") or ()] + [["every floor", "to check", x["text"]] for x in (docs[0].get("lacks_set") or () if docs else ())]
    if gone:                                                 # the first thing that is seen of the book
        sheet("Not in this drawing", [("Floor", 14), ("How sure", 14), ("What the drawing does not have", 120)], gone, lambda row: (2, 3) if row[1] == "missing" else ())
        wb.move_sheet("Not in this drawing", -(len(wb.sheetnames) - 1))
        wb.active = 0
    return wb


def _in(d: Optional[dict], s: dict) -> Optional[float]:
    if not d:
        return None
    step = H.step_of(s["tolerance_in"])
    return round(round(d["distance_in"] / step) * step, 2)


#: what the file of a workbook cannot hold: control marks, half letters, and two that are none
_MARKS = re.compile("[\x00-\x08\x0b\x0c\x0e-\x1f\ud800-\udfff\ufffe\uffff]")


def _safe(v: Any) -> Any:
    """Words from a drawing or from a person are words, never a formula; a control mark, which no workbook can hold, is left out."""
    if not isinstance(v, str):
        return v
    v = _MARKS.sub("", v)
    return "'" + v if v.startswith(("=", "+", "@")) else v


__all__ = ["workbook"]
