"""A made-up building plan drawn into a real PDF, read by the real pass and asked about through the real routes. Sheets are
strokes and words with their layers ("" = a drawing with no layers). Not a test file: other tests draw with it. The PDF is
written by hand here (the repository reads PDFs with pdfium and has no library that writes them)."""
import asyncio
import io
import math
import os
import sys
import tempfile
from pathlib import Path
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE))

from bson import ObjectId  # noqa: E402
from openpyxl import load_workbook  # noqa: E402

import server  # noqa: E402
from async_fake_mongo import AsyncFakeDB  # noqa: E402
from lib import plan_openings as op  # noqa: E402
from lib import plan_takeoff_export as TX  # noqa: E402
from lib.plan_page import open_page  # noqa: E402

PID, CID = "p1", "c1"
USER = {"id": "u", "full_name": "Pat Doe", "role": "pm", "company_id": CID}
DOORL, TAGL, GLZ, WTAG = "A-DOOR", "A-DOOR-IDEN", "A-GLAZ", "A-WINDOW-IDEN"
W, H = 1224, 792
#: the widths of Helvetica's letters, in thousandths of the size
_WIDE = dict(zip("ABCDEFGHIJKLMNOPQRSTUVWXYZ", (667, 667, 722, 722, 667, 611, 778, 722, 278, 500, 667, 556, 833, 722, 778, 667, 778, 722,
                                                 667, 611, 722, 667, 944, 667, 667, 611)), **{" ": 278, "(": 333, ")": 333, "/": 278, "-": 333, ":": 278})
OUTLINES = {"hex": [(-11, 0), (-6, -8), (6, -8), (11, 0), (6, 8), (-6, 8)], "rect": [(-10, -6), (10, -6), (10, 6), (-10, 6)],
            "diamond": [(-12, 0), (0, -12), (12, 0), (0, 12)], "square": [(-9, -9), (9, -9), (9, 9), (-9, 9)],
            "tri": [(-13, 9), (13, 9), (0, -14)]}


def held_open(ln):
    """a line is at least for more than "only the plans say it", which every count of one drawing is until a second one gives the same
    number or a person looked (ruling 2026-12-31): something on the plan speaks against it"""
    return ln.minimum and TX.ONE_DRAWING_CHECK not in ln.check or "waiting for" in ln.check


def wide(text, size):
    return sum(_WIDE.get(c, 556) for c in text) * size / 1000.0


class Sheet:
    def __init__(self, title="PROPOSED 1ST FLOOR PLAN"):
        self.title, self.ops = title, []

    def line(self, layer, pts, close=True):
        self.ops.append(("line", layer, pts, close))
        return self

    def text(self, layer, words, x, y, size=6):
        self.ops.append(("text", layer, words, x, y, size))
        return self

    def outline(self, kind, layer, x, y, k=1.0):
        return self.line(layer, [(x + a * k, y + b * k) for a, b in OUTLINES[kind]])

    def door(self, layer, x, y, w=54, flip=1):
        """a leaf and its swing; (x, y) is the hinge, and the door opens up the sheet"""
        self.line(layer, [(x, y), (x, y - w), (x + 3 * flip, y - w), (x + 3 * flip, y)])
        return self.line(layer, [(x + flip * w * math.sin(math.pi / 2 * i / 8), y - w * math.cos(math.pi / 2 * i / 8))
                                 for i in range(9)], close=False)

    def tag(self, mark, x, y, kind="hex", layer=TAGL, k=1.0):
        return self.outline(kind, layer, x, y, k).text(layer, mark, x, y)

    def real(self, mark, x, y, kind="hex", door=DOORL, tag=TAGL):
        """a door with its tag; (x, y) is the tag"""
        return self.door(door, x + 14, y + 20).tag(mark, x, y, kind, tag)

    def inside(self, mark, hx, hy, kind="hex", door=DOORL, tag=TAGL):
        """a tag drawn on the floor its own door sweeps; (hx, hy) is the hinge"""
        return self.door(door, hx, hy).tag(mark, hx + 24, hy - 24, kind, tag)


def write_pdf(sheets, path):
    layers = sorted({o[1] for s in sheets for o in s.ops if o[1]})
    objs, first = [], 4 + len(layers)
    ref = " ".join(f"{4 + i} 0 R" for i in range(len(layers)))
    kids = " ".join(f"{first + 2 * i} 0 R" for i in range(len(sheets)))
    objs.append(f"<< /Type /Catalog /Pages 2 0 R /OCProperties << /OCGs [{ref}] /D << /Order [{ref}] /ON [{ref}] >> >> >>")
    objs.append(f"<< /Type /Pages /Kids [{kids}] /Count {len(sheets)} >>")
    objs.append("<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>")
    objs += [f"<< /Type /OCG /Name ({n}) >>" for n in layers]
    props = " ".join(f"/L{i} {4 + i} 0 R" for i in range(len(layers)))
    for i, s in enumerate(sheets):
        out = ["0.5 w 0 0 0 RG 0 0 0 rg"]
        for o in s.ops:
            if o[0] == "line":
                pts = [f"{x:.3f} {H - y:.3f}" for x, y in o[2]]
                body = f"{pts[0]} m " + " ".join(f"{p} l" for p in pts[1:]) + (" s" if o[3] else " S")
            else:
                _t, _l, words, x, y, size = o
                said = words.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
                body = f"BT /F1 {size} Tf {x - wide(words, size) / 2:.3f} {H - y - size * 0.35:.3f} Td ({said}) Tj ET"
            out.append(f"/OC /L{layers.index(o[1])} BDC {body} EMC" if o[1] else body)
        stream = "\n".join(out)
        objs.append(f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 {W} {H}] /Contents {first + 2 * i + 1} 0 R "
                    f"/Resources << /Font << /F1 3 0 R >> /Properties << {props} >> >> >>")
        objs.append(f"<< /Length {len(stream)} >>\nstream\n{stream}\nendstream")
    data, at = b"%PDF-1.5\n", []
    for n, o in enumerate(objs):
        at.append(len(data))
        data += f"{n + 1} 0 obj\n{o}\nendobj\n".encode("latin-1")
    x = len(data)
    data += (f"xref\n0 {len(objs) + 1}\n0000000000 65535 f \n" + "".join(f"{a:010d} 00000 n \n" for a in at)
             + f"trailer << /Size {len(objs) + 1} /Root 1 0 R >>\nstartxref\n{x}\n%%EOF\n").encode("latin-1")
    Path(path).write_bytes(data)


def schedule(kind, marks):
    return {"name": f"{kind} SCHEDULE", "columns": [], "rows": [], "tier": "text_layer", "sheet_number": "A-601.00",
            "form": "panels_text", "marks": list(marks), "qty": {}, "shapes": {}, "read_from": ["A-601.00"]}


class World:
    """the plan read, its rows and health stored, and the questions routes on top"""

    def __init__(self, sheets, schedules=None):
        self.sheets, self.scheds = list(sheets), schedules or [schedule("DOOR", ["D3", "D4"])]
        self.db = AsyncFakeDB()
        self.db.projects.docs.append({"_id": PID, "name": "Test", "company_id": CID})
        self.ids, self.hash = [str(ObjectId()) for _ in self.sheets], "h1"
        self.read()

    def pages(self):
        return [{"_id": ObjectId(i), "project_id": PID, "company_id": CID, "file_id": "f", "file_hash": self.hash, "file_name": "AR.pdf",
                 "page_id": i, "page_number": n + 1, "sheet_number": f"A-10{n + 1}.00", "sheet_title": s.title, "discipline": "AR",
                 "drawing_track": "filed", "drawing_track_label": None} for n, (i, s) in enumerate(zip(self.ids, self.sheets))]

    def read(self):
        self.path = os.path.join(tempfile.mkdtemp(prefix="drawn_"), "x.pdf")
        write_pdf(self.sheets, self.path)
        fams, ps, opened = op.families(self.scheds), self.pages(), {}

        def opn(p):
            if p["page_number"] not in opened:
                opened[p["page_number"]] = open_page(self.path, p["page_number"])
            return opened[p["page_number"]]
        proven = op.prove_marks(fams, [opn(p) for p in ps])
        res = op.run_openings([{"arch_p": p, "a_sheet": p["sheet_number"], "units": {"tags": None, "why": "test"}, "space": None}
                               for p in ps], opn, fams, track="filed")
        self.rows, self.health = res["rows"], res["health"] + proven
        self.db.plan_records.docs[:] = [dict(r, project_id=PID, ordinal=i) for i, r in enumerate(self.rows)]
        self.db.plan_set_health.docs[:] = [dict(h, project_id=PID, record_type="set_health") for h in self.health]
        self.db.document_page_index.docs[:] = [dict(p) for p in ps]
        self.db.project_files.docs[:] = [{"_id": "f", "project_id": PID, "company_id": CID, "name": "AR.pdf", "is_deleted": False}]
        self.db["plan_opening_schedules"].docs[:] = [dict(s, project_id=PID) for s in self.scheds]
        for p in opened.values():
            p.close()

    def run(self, co):
        async def pages(_p, **_how):
            return [("filed", self.pages())], {"f": {"r2_key": "k"}}

        async def ids(_p):
            return list(self.ids)

        async def none(*a, **k):
            return None

        async def empty(*a, **k):
            return {}

        async def pdf(*a, **k):
            return self.path

        async def company(*a):
            return CID
        put = dict(db=self.db, _glyph_pages=pages, _glyph_page_ids=ids, audit_log=none, _spot_blockers=empty, _spot_pdf=pdf,
                   _project_company_id=company, _review_queue_takeoff=none)
        ps = [patch.object(server, n, v) for n, v in put.items()]
        for p in ps:
            p.start()
        try:
            return asyncio.run(co())
        finally:
            for p in ps:
                p.stop()

    def prepare(self):
        self.run(lambda: server._spot_prepare(PID))
        return self

    def listed(self):
        return self.run(lambda: server.list_spot_questions(PID, current_user=USER))

    def open(self):
        return [q for q in self.listed()["questions"] if q.get("answer") not in ("yes", "no")]

    def count(self, mark="D3", scope="Floor", level=""):
        """(the number, "at least" where something on the plans speaks against it, else "exact": held_open) the takeoff shows, or
        ("refused", its reason)"""
        t = self.run(lambda: server._takeoff_for(PID))[0]
        for lines in (t.lines, t.refused):
            for ln in lines:
                if ln.trade == TX.DOORS_WINDOWS and ln.tag.replace("Type ", "") == mark and ln.scope == scope and level in ln.level:
                    return (ln.qty, "at least" if held_open(ln) else "exact") if ln.qty is not None else ("refused", ln.reason)
        return None

    def sheet(self, name=TX.NOT_COUNTED_SHEET if hasattr(TX, "NOT_COUNTED_SHEET") else "Not counted, and why"):
        r = self.run(lambda: server.get_project_takeoff_xlsx(PID, None, current_user=USER))
        wb = load_workbook(io.BytesIO(r.body))
        return [row for row in wb[name].iter_rows(min_row=5, values_only=True)] if name in wb.sheetnames else []

    def answer(self, q, verdict, mark=None):
        if q.get("members"):
            b = server.SpotAnswerMany(shown=q["shown"], members=[{"group_id": m["group_id"], "spot_id": m["spot_id"], "seen": m["seen"],
                                                                  "verdict": verdict} for m in q["members"]])
            return self.run(lambda: server.answer_spot_questions_many(PID, b, current_user=USER))
        b = server.SpotAnswer(verdict=verdict, mark=mark, shown=q["shown"], seen=q["seen"])
        return self.run(lambda: server.answer_spot_question(PID, q["group_id"], q["spot_id"], b, current_user=USER))

    def settle(self, say):
        """every open question answered, one after another: say(q) -> (button, mark or None)"""
        for _ in range(12):
            qs = self.open()
            if not qs:
                return self
            button, mark = say(qs[0])
            self.answer(qs[0], qs[0]["verdicts"][button], mark)
        raise AssertionError("the questions never end")
