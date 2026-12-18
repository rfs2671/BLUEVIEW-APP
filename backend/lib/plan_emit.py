"""A takeoff, as records: `record_type: "glyph"` rows in plan_records.

ONE ROW PER LOCATED SYMBOL, CITED TO THE MECHANICAL SHEET - the sheet that
prints the tag. The architectural sheet that said which apartment holds it
rides in `payload.arch`.

    tier          registered_glyph - assembled, never printed (plan_extract)
    label         the tag, snapped to the schedule's closed set ("EF-2")
    quote         the label as the sheet printed it ("EF-2(100)")
    unit          "4A", "non-unit:BIKE ROOM", or None when placement refused
    glyph_status  plan_tally's vocabulary: resolved / unread / contested /
                  unsupported_unit - whether the GLYPH named itself
    bbox          the label's box on the mechanical sheet
    payload       placement (placed / placed-non-unit / refused), reason,
                  symbol box and point, the arch sheet and the point on it,
                  method, fallback_reason, registration, how the units and
                  the door width were derived

The consumer is plan_search.glyph_tallies, behind the count-answer gate. It
reads tier, label, unit and glyph_status - and nothing here may say more than
the takeoff knew:

  - a unit whose region was refused (it held other than one tag, or was
    incomplete) gets an `unsupported_unit` row: a unit that produced no row
    would read as a unit with nothing in it;
  - a SHEET the takeoff could not run on gets one `unsupported_unit` row for
    the whole sheet (unit "sheet:<number>"), with the reason. A floor with
    no derivable units, a plan with no partner, a missing schedule - never
    a floor given its neighbour's answer.
"""
from __future__ import annotations

from typing import Any, Dict, Iterable, List, Optional

from lib.plan_extract import TIER_REGISTERED_GLYPH
from lib import plan_tally as ptal

RECORD_TYPE = "glyph"
SOURCE = "plan_takeoff"
#: 2 (2026-10-07): payload.units carries multi_level - per unit, what says
#: it continues on another sheet. A version-1 row carries none, and the
#: gate refuses unit scope on its floor.
#: 3 (2026-10-07): a refusal row carries payload.role (mechanical /
#: architectural), and a sheet the pass cannot place is counted at sheet
#: scope (payload.arch None, units method "sheet_scope").
#: 4 (2026-10-10): payload.registration records the offset, the anchors it
#: holds, the best peak the census found, the anchors' spread over the plan
#: and why it was refused - a registration is the best peak or refused.
#: 5 (2026-10-11): a stair carries its unit to the level it reaches. A unit
#: seeded on a plan that names none carries payload.units.seeded (where
#: from, its region's area beside the unit's NET on its own floor), and the
#: multi_level evidence on both sheets names the other ("reaches <sheet>" /
#: "seeded from <sheet>") - the link the gate sums a duplex across.
#: 6 (2026-10-24): payload.arch carries the drawing track of the page the row
#: was placed against (drawing_track "filed" | "post_co", and its label) -
#: so an answer resting on the owner's post-CO set can name it.
#: 7 (2026-10-24): TWO TRACKS, TWO PLACEMENTS. The pass runs once per drawing
#: track (supersession within a track only); every row carries payload.track,
#: and a located row payload.mech_count - how many labels of its family the
#: mechanical sheet's sweep locates, before any architectural sheet is read.
#: Each track's rows of a sheet must number exactly that (plan_search, the
#: two-track invariant); totals count each mechanical symbol once.
#: 8 (2026-10-24): a walled open-to-below void joins the unit beneath it
#: (plan_voids, plan_glyph_pass.assign_voids); payload.units.voids records
#: each, per unit: its box, what marked it, the floor below, the share of
#: its cells over that unit.
#: 9 (2026-10-26): a PLAN-ONLY family (lib.plan_only - the roof drains no
#: schedule counts) is located at sheet scope on its own plan; its rows carry
#: payload.plan_only (the label, the details and notes naming it, each tag's
#: words, a note's printed figure), and a refused plan of it payload.role
#: "plan_only". Rows of every other family are unchanged.
#: 10 (2026-10-29, ruling 107): an M->A placement is registered by the one
#: offset rule every pair uses (plan_sheet.register_offset); payload.
#: registration carries its margin, runner-up peak and distance from the
#: best peak, and no longer a spread (register()'s condition, retired here).
EMIT_VERSION = 10

#: the citation fields a row carries from its page (as _write_page_records)
CITE = ("project_id", "company_id", "file_id", "file_hash", "file_name",
        "page_id", "page_number", "sheet_number", "sheet_title", "discipline")


def _cite(page: Dict[str, Any]) -> Dict[str, Any]:
    return {k: page.get(k) for k in CITE}


def _box(b) -> Optional[List[float]]:
    return [float(v) for v in b] if b else None


def _pt(p) -> Optional[List[float]]:
    return [float(v) for v in p] if p else None


def _row(page, ordinal, *, label, quote, unit, glyph_status, bbox, payload):
    return {
        **_cite(page),
        "record_type": RECORD_TYPE,
        "ordinal": ordinal,
        "quote": quote or "",
        # the tag is drawn as outlines on these sheets: it is not in the
        # page's text, so there is no span to point at
        "quote_span": None,
        "label": label,
        "tier": TIER_REGISTERED_GLYPH,
        "source": SOURCE,
        "verified": False,
        "bbox": bbox,
        "unit": unit,
        "glyph_status": glyph_status,
        "payload": {**payload, "emit_version": EMIT_VERSION},
        "dimension_defect": None,
        "subject_terms": [label] if label else [],
    }


def sheet_refusal(page: Dict[str, Any], reason: str, *, pass_key: str,
                  family: Optional[str] = None, ordinal: int = 0,
                  role: Optional[str] = None) -> Dict[str, Any]:
    """One row saying the takeoff did not run on this sheet, and why - and
    whether the sheet could carry the symbols a building total counts
    (`role`). The gate treats a refusal with no role as one that could."""
    return _row(page, ordinal, label=None, quote="",
                unit=f"sheet:{page.get('sheet_number') or page.get('page_id')}",
                glyph_status=ptal.UNSUPPORTED_UNIT, bbox=None,
                payload={"placement": None, "refusal": reason,
                         "pass_key": pass_key, "family": family, "role": role})


def glyph_rows(result: Dict[str, Any], *, mech: Dict[str, Any],
               arch: Dict[str, Any], family: str, pass_key: str,
               units: Dict[str, Any], widest_door: Dict[str, Any],
               mech_count: Optional[int] = None) -> List[Dict[str, Any]]:
    """Every row one takeoff (one family, one floor pair) emits."""
    if result.get("refused"):
        return [sheet_refusal(mech, result["refused"], pass_key=pass_key,
                              family=family, role="mechanical")]
    # A sheet counted at sheet scope has no architectural page to cite.
    arch_ref = ({k: arch.get(k) for k in ("page_id", "file_id", "file_hash",
                                          "file_name", "page_number",
                                          "sheet_number", "drawing_track",
                                          "drawing_track_label")} if arch else None)
    common = {
        "pass_key": pass_key, "family": family, "arch": arch_ref,
        "method": result.get("method"),
        "fallback_reason": result.get("fallback_reason"),
        "registration": {k: (result.get("registration") or {}).get(k)
                         for k in ("dx", "dy", "anchors", "rms_in", "max_in",
                                   "usable", "best_peak_anchors", "best_peak",
                                   "second_peak_anchors", "second_peak", "margin",
                                   "offset_from_best_pt", "refused")},
        "units": {k: units.get(k) for k in ("tags", "method", "zero_units",
                                            "multi_level", "seeded", "voids") if k in units},
        "widest_door_in": widest_door.get("inches"),
        "mech_count": mech_count,
        # a TYPICAL-FLOOR sheet (plan_glyph_pass.resolve_arch_only): read once,
        # counted for each floor its drawing's title names - on those rows only,
        # so no other row changes shape
        **({"typical_levels": list(arch["typical_levels"])}
           if arch and arch.get("typical_levels") else {}),
        # a MECHANICAL plan read by its printed floor title in a set numbered
        # outside M-1xx.yy (plan_sheet_roles.pair_generic): counted at building
        # scope, and a typical one (one drawing titled for several floors) is
        # counted for each floor it names - on those rows only
        **({"typical_levels": list(mech["typical_levels"])}
           if not arch and mech.get("typical_levels") else {}),
        **({"generic_numbering": True} if mech.get("generic_numbering") else {}),
    }
    rows: List[Dict[str, Any]] = []
    for r in result.get("records") or []:
        rows.append(_row(
            mech, len(rows), label=r.get("tag"), quote=r.get("label_text"),
            unit=r.get("unit"), glyph_status=r.get("glyph_status") or ptal.UNREAD,
            bbox=_box(r.get("label_box")),
            payload={**common, "placement": r.get("placement"),
                     "reason": r.get("reason"), "how": r.get("how"),
                     "label_at": _pt(r.get("label_at")),
                     "symbol_at": _pt(r.get("symbol_at")),
                     "symbol_bbox": _box(r.get("symbol_bbox")),
                     "at_arch": _pt(r.get("at_arch")),
                     # a count read from tag symbols on a plan with no layers
                     # (lib.plan_openings.LAYERLESS_COUNT_CONFIRMED): present on
                     # those rows only, so no other row changes shape
                     **{k: r[k] for k in ("count_confirmed", "count_basis") if k in r}}))
    for tag in result.get("refused_tags") or []:
        rows.append(_row(
            mech, len(rows), label=None, quote="", unit=tag,
            glyph_status=ptal.UNSUPPORTED_UNIT, bbox=None,
            payload={**common, "placement": None,
                     "refusal": f"{tag}: its region on {arch.get('sheet_number')} "
                                "was refused or incomplete"}))
    return rows


def refusal_rows(refused: Iterable, *, pass_key_prefix: str = "refusal"
                 ) -> List[Dict[str, Any]]:
    """[(page, reason, role)] -> one sheet refusal row each."""
    return [sheet_refusal(p, why, pass_key=f"{pass_key_prefix}|{p.get('sheet_number')}",
                          role=role)
            for p, why, role in refused]
