"""When nothing was counted, say why, trade by trade.

A takeoff, a 3D model or a clash list with nothing in it must never read as
done or as clean. These sentences come from the sheets the project has (their
numbers and titles) and from the refusals the reading stored; a set whose
takeoff counted anything is not touched."""
from __future__ import annotations

import re
from typing import Any, Dict, List, Optional, Sequence

from lib import plan_takeoff_plain as _pl
from lib import plan_title_floors as _tf

_A, _S, _P, _M = "A", "S", "P", "M"


def _named(sheets: Sequence[str]) -> str:
    s = sorted(set(sheets))
    return ", ".join(s[:4]) + (f" and {len(s) - 4} more" if len(s) > 4 else "")


def _sheets(pages: Sequence[dict], letter: str) -> List[dict]:
    """The sheets of one trade, told by the one reader of a sheet's trade (SD- and SP- are no structural sheets)."""
    from lib import plan_sheet_kind as _k
    return [p for p in pages if re.match(r"\s*[A-Za-z]", str(p.get("sheet_number") or "")) and _k.is_discipline(p, letter)]


def _plans(pages: Sequence[dict], letter: str) -> List[str]:
    """The sheet numbers of one discipline whose title names a floor."""
    return [str(p["sheet_number"]).strip().upper() for p in _sheets(pages, letter)
            if _tf.parse(str(p.get("sheet_title") or "")).get("tokens")]


def _numbering(pages: Sequence[dict]) -> str:
    n = sum(1 for p in pages if not str(p.get("sheet_number") or "").strip())
    return f"; {n} of the {len(pages)} sheets print no sheet number the program could read" if n else ""


def why_by_trade(pages: Sequence[dict], wall_refusals: Sequence[str] = (), read: bool = True) -> "Dict[str, str]":
    """{trade: why nothing was counted for it}, every trade of the takeoff."""
    names = list(_pl.TRADE_NAME.values())
    if not pages:
        return {t: "no drawings have been read" for t in names}
    if not read:                      # nobody has looked: never worded as something looked for and not found
        return {t: "the drawings have not been read for it yet" for t in names}
    arch, struct = _plans(pages, _A), _plans(pages, _S)
    plumb = [str(p.get("sheet_number")) for p in _sheets(pages, _P)]
    mech = [str(p.get("sheet_number")) for p in _sheets(pages, _M)]
    tail = _numbering(pages)
    no_arch = f"no architectural floor plan was found (no A sheet whose title names a floor){tail}"
    no_plumb = f"no plumbing sheet was found{tail}"
    on = (lambda what, sheets: f"{what} on {_named(sheets)}") if arch or struct or plumb or mech else None
    walls = (sorted(set(wall_refusals))[0] if wall_refusals
             else on("no wall could be measured", arch) if arch else no_arch)
    out = {
        "Doors & windows": on("no door or window mark could be matched to a schedule", arch) if arch else no_arch,
        "Equipment": (on("no scheduled equipment symbol was located", mech) if mech
                      else f"no mechanical sheet was found{tail}"),
        "Roof drains": on("no roof drain was located", plumb) if plumb else no_plumb,
        "Areas": on("no room area could be checked", arch) if arch else no_arch,
        "Walls": walls,
        "Plumbing": on("no plumbing fixture was counted", plumb) if plumb else no_plumb,
        "Plumbing stacks": on("no pipe was traced", plumb) if plumb else no_plumb,
        "Structure": (on("no structural element could be read", struct) if struct else
                      f"no structural framing plan was found (no S sheet whose title names a floor){tail}"),
    }
    out["Concrete"] = on("no concrete column, wall or slab could be measured", struct) if struct else out["Structure"]
    out["Masonry"] = walls                              # so is the block
    out["Sheetrock"] = walls                            # the board is measured on the walls
    return {_pl.TRADE_NAME[k]: v for k, v in out.items()}


#: a trade whose numbers are read together with another's: it has a line only when something of its own was found, and the
#: other's line says what was looked at
_PART_OF = {"Concrete": ("Structure",), "Masonry": ("Walls",), "Sheetrock": ("Walls",)}


def takeoff_summary(out: dict, pages: Sequence[dict], wall_refusals: Sequence[str] = (), read: bool = True) -> dict:
    """The takeoff-summary answer; when it counted nothing, one line per trade
    saying why (a trade that already has a line keeps it)."""
    if out.get("checked") or any(t.get("counted") or t.get("at_least") for t in out.get("by_trade") or []):
        return out
    have = {t.get("trade") for t in out.get("by_trade") or []}
    have |= {_pl.TRADE_NAME[t] for t, of in _PART_OF.items() if have & {_pl.TRADE_NAME[o] for o in of}}
    lines = [{"trade": t, "text": f"{t}: nothing counted - {why}.", "counted": 0, "of": 0, "unit": "lines"}
             for t, why in why_by_trade(pages, wall_refusals, read).items() if t not in have]
    return dict(out, by_trade=list(out.get("by_trade") or []) + lines)


NOT_READ = "The drawings have not been read yet."


def model_has_no_rows(out: dict) -> bool:
    """No track was built because the reading stored nothing to build from. A
    model refused for another reason (no level marks) already says why."""
    from lib.plan_model3d_plain import NOT_READ as none_stored
    said = str(out.get("reason") or "")          # (an answer kept from before the plain words says it the old way)
    return out.get("status") != "ready" and (none_stored in said or "no plan rows are stored" in said)


def model_answer(out: dict, pages: Sequence[dict], wall_refusals: Sequence[str] = (), read: bool = True) -> dict:
    """The 3D model route's answer when nothing was stored to build from."""
    if not model_has_no_rows(out):
        return out
    if not read:                      # nobody has looked yet: that is all there is to say, and nothing to go and look at
        return dict(out, reason=NOT_READ)
    why = why_by_trade(pages, wall_refusals, read)
    parts = [f"{t}: {why[t]}" for t in (_pl.TRADE_NAME["Walls"], _pl.TRADE_NAME["Areas"],
                                       _pl.TRADE_NAME["Structure"], _pl.TRADE_NAME["Plumbing stacks"])]
    return dict(out, reason=f"Nothing could be built. {'. '.join(parts)}.")


def nothing_compared(summary: Optional[Dict[str, Any]], pages: Sequence[dict] = ()) -> Optional[str]:
    """The clash list's reason when one side had nothing to compare; None when
    both had something, or for a list stored before the counts were."""
    got = (summary or {}).get("compared")
    if not got or (got.get("frames") and got.get("pipes")):
        return None
    why = why_by_trade(pages)
    parts = []
    if not got.get("frames"):
        parts.append(f"Structure: {why[_pl.TRADE_NAME['Structure']] if not pages or not _plans(pages, _S) else 'no shear wall or braced frame was read on the framing plans'}")
    if not got.get("pipes"):
        parts.append(f"Plumbing: {why[_pl.TRADE_NAME['Plumbing stacks']] if not pages or not _sheets(pages, _P) else 'no pipe was traced on the plumbing sheets'}")
    return f"Nothing was compared, so this is not a clean result. {'. '.join(parts)}."


#: the one next step when the plans are pictures
ASK_FOR_LINES = ("Ask the architect for the PDF exported straight from the drawing program, with the walls as lines, then add it here and "
                 "read the drawings again.")


def pictures(wall_rows: Sequence[dict]) -> Optional[str]:
    """"On the architect's floor plans (A-1, A-2) the walls are a picture, not drawn lines" when that is why no wall was read; None
    when a wall was read on any plan, or no plan is a picture."""
    said = [r.get("payload") or {} for r in wall_rows]
    if any(p.get("kind") == "wall" for p in said):
        return None
    named = {(r.get("page_number") or 0, str(r.get("sheet_number") or r.get("sheet_title") or "").strip())
             for r, p in zip(wall_rows, said) if p.get("picture")}
    names = list(dict.fromkeys(n for _page, n in sorted(named) if n))
    if not named:
        return None
    many = len(named) > 1
    which = f" ({', '.join(names[:4])}{f' and {len(names) - 4} more' if len(names) > 4 else ''})" if names else ""
    return f"On the architect's floor plan{'s' if many else ''}{which} the walls are a picture, not drawn lines"


def picture_model(wall_rows: Sequence[dict]) -> Optional[str]:
    """Why no 3D building can be made of floor plans that are pictures, and what to ask for; None when that is not why."""
    said = pictures(wall_rows)
    return said and f"Nothing could be built. {said}, so the app cannot measure them. {ASK_FOR_LINES}"


def picture_clash(payload: dict, wall_rows: Sequence[dict]) -> dict:
    """The clash answer: "nothing was compared" also says that the plans the others are laid over are pictures, when they are."""
    said = pictures(wall_rows) if payload.get("status") != "ready" and str(payload.get("reason") or "").startswith("Nothing was compared") else None
    return dict(payload, reason=f"{payload['reason']} {said}, so the other drawings have no wall lines to be laid over. {ASK_FOR_LINES}") if said else payload
