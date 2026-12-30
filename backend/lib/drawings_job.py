"""WHICH BUILDING THE DRAWINGS ARE FOR, by the DOB job number they print.

A set filed with the city carries its job number on its sheets (B01234567-I1). The city's list of job filings has that job's address, building number and lot. That is
better proof than any reading of an address: a corner building has two addresses and one job, and a new building is in no address list yet but has its job.

    number_of(texts)          the one job the sheets are for, or None
    place_of(rows)            {"normalized_address", "nyc_bin", "bbl"} when every filing of the job names one building, else None
    same_place(project, p)    whether that is the building the project has
Pure: the server asks the city."""
from __future__ import annotations

import re
from collections import Counter
from typing import Any, Iterable, List, Optional

from lib import project_address

_JOB = re.compile(r"(?<![A-Z0-9])([MXBQS]\d{8})(?:-?[A-Z]\d{1,2})?(?![0-9])")
_BOROUGH = {"M": ("1", "Manhattan"), "X": ("2", "Bronx"), "B": ("3", "Brooklyn"), "Q": ("4", "Queens"), "S": ("5", "Staten Island")}
#: the job stands on this many sheets at least, and on this many times as many as any other (a neighbour's job in a note, a slip of the pen)
SHEETS, LEAD = 3, 3


def number_of(texts: Iterable[Any]) -> Optional[str]:
    on: Counter = Counter()
    for t in texts:
        on.update(set(_JOB.findall(str(t or "").upper())))
    first = on.most_common(2)
    if not first or first[0][1] < SHEETS or (len(first) > 1 and first[0][1] < LEAD * first[1][1]):
        return None
    return first[0][0]


def place_of(number: str, rows: Iterable[dict]) -> Optional[dict]:
    code, borough = _BOROUGH[number[0]]
    found: List[tuple] = []
    for r in rows:
        if not str(r.get("job_filing_number") or "").upper().startswith(number):
            continue
        b, block, lot = (re.sub(r"\D", "", str(r.get(k) or "")) for k in ("bin", "block", "lot"))
        house, street = (" ".join(str(r.get(k) or "").upper().split()) for k in ("house_no", "street_name"))
        if len(b) == 7 and not b.endswith("000000") and block and lot and house and street:
            found.append((b, f"{code}{int(block):05d}{int(lot):04d}", f"{house} {street}, {borough}, NY, USA"))
    if not found or len({f[:2] for f in found}) != 1 or not found[0][0].startswith(code) or len(found[0][1]) != 10:
        return None
    return {"nyc_bin": found[0][0], "bbl": found[0][1], "track_dob_status": True, "normalized_address": Counter(f[2] for f in found).most_common(1)[0][0],
            "reached": True, "also": [], "job": number}


def same_place(project: dict, place: dict) -> bool:
    """The same building number, or the same address: a lot where one building made room for another has two numbers."""
    mine = project.get("address") or project.get("location")
    return bool(project.get("nyc_bin") and project["nyc_bin"] == place["nyc_bin"]) or bool(mine) and not project_address.elsewhere(mine, place)


__all__ = ["number_of", "place_of", "same_place", "SHEETS", "LEAD"]
