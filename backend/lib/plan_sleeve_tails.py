"""WHAT A NOTE SAYS AFTER "DN": 2" CW DN goes down through the slab; 2" CW DN TO WC ends at a fixture on this floor, and 2" CW DN IN WALL may.

Closed words, both ways. A tail made only of words that belong to a pipe going on down says nothing against it. A tail that names a fixture or a wall
says where the pipe ends. Any other word is not understood, and the note is then not taken for a pipe through the slab without a second look.

Pure: a line of a note in, plain data out."""
from __future__ import annotations

import re
from typing import Any, Dict, Optional, Sequence, Tuple

_WAY = re.compile(r"\b(?:UP|DN|DOWN|RISE|DROP|VTR)\b\.?")
FIXTURES = frozenset("WC WCS TOILET TOILETS CLOSET LAV LAVS LAVATORY LAVATORIES BASIN SINK SINKS KS TUB TUBS BT BATHTUB BATHTUBS BATH SHOWER SHOWERS SHR SH FIXTURE FIXTURES FIXT FIX FAUCET FAUCETS HB BIBB BIB "
                     "HYDRANT DW DISHWASHER WASHER WASHERS WM CWM LAUNDRY DRYER DRYERS RANGE RANGES STOVE STOVES OVEN COOKTOP REFRIGERATOR ICEMAKER URINAL URINALS UR EWC FOUNTAIN MOP SLOP SS BIDET".split())
WALLS = frozenset("WALL WALLS PARTITION PARTITIONS STUD STUDS".split())
#: words of a pipe that goes on: to the floor under this one, in its shaft, to a main
PLAIN = frozenset("TO THE A AN AND OF IN AT ON BY FOR WITH THIS ALL BELOW UNDER UNDERNEATH ABOVE FROM FLOOR FLOORS FLR FL LEVEL SLAB SLABS THRU THROUGH THR CELLAR BASEMENT SUBCELLAR GROUND UNDERGROUND UG GRADE "
                  "CEILING CLG SPACE MAIN MAINS SEWER HOUSE STREET STACK STACKS RISER RISERS PIPE PIPES PIPING LINE LEADER SHAFT CHASE TYP TYPICAL TY SEE DWG DIAGRAM PLAN NEW EXIST EXISTING EX UP DN DOWN RISE DROP "
                  "CONT CONTINUE CONTINUED CONTINUES OFFSET EA EACH FIRST SECOND THIRD FOURTH FIFTH SIXTH SEVENTH EIGHTH NINTH TENTH NEXT LOWER TRAP BLDG BUILDING CO CLEANOUT".split())


def tail(line: Any) -> Optional[Tuple[str, str]]:
    """("fixture" | "wall" | "unknown", the words after the last way the line says); None when they say nothing against a pipe that goes on."""
    t = str(line or "").upper().replace("\u201d", '"').replace("\u201c", '"')
    ways = list(_WAY.finditer(t))
    if not ways:
        return None
    rest = t[ways[-1].end():].strip(" .,;:-")
    words = re.findall(r"[A-Z]+", re.sub(r"\b[A-Z]{0,3}-?\d[\w.\-/]*(?:\"|'')?", " ", re.sub(r"\b([A-Z])\.\s?([A-Z])\b\.?", r"\1\2", rest)))
    words = [w for w in words if len(w) > 1]
    if any(w in FIXTURES for w in words):
        return "fixture", rest
    if any(w in WALLS for w in words):
        return "wall", rest
    return ("unknown", rest) if "?" not in rest and any(w not in PLAIN for w in words) else None


def ends_here(lines: Sequence[Dict[str, Any]], down: str) -> Optional[Dict[str, str]]:
    """{"kind", "words", "line"} when every line of a pipe's note that says it goes down says too that it ends at a fixture, in a wall, or in words that are
    not understood; None when one of them says plainly DN. `lines`: lib.plan_sleeve_sizes.note_lines of this pipe."""
    got = [(p, tail(p["text"])) for p in lines if down in p["ways"]]
    if not got or any(t is None for _p, t in got):
        return None
    p, t = got[0]
    return {"kind": t[0], "words": t[1], "line": p["text"]}


__all__ = ["tail", "ends_here", "FIXTURES", "WALLS", "PLAIN"]
