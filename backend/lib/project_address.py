"""A project's address, corrected by a person, and everything the app looked up FROM the old one.

  the name                                        a project has no name of its own: it is called by its address (name_of), so both change at once
  the building number and the lot (nyc_bin, bbl)  replaced together with the address, or emptied: an old one never stays beside a new address
  what was kept for the old building              stays in the database, under a project id of its own ("former:<n>:<id>"), so that nothing that
                                                  asks for this project's records can mix the two; it comes back when the old address does
  what the drawings say                           drawings_say(): the one address printed on many sheets, when it is not the project's

Pure, but for move_records(). The look-up is server.fetch_nyc_bin_from_address, the one a new project uses."""
from __future__ import annotations

import re
from collections import Counter, defaultdict
from datetime import datetime
from typing import Any, Dict, Iterable, List, Optional, Tuple

from lib import dot_sync

#: what is kept for a building, by the project's id: city records, and the risk figures worked out from them
OF_THE_BUILDING = ("dob_logs", "dot_logs", "permit_renewals", "risk_scores", "daily_panels", "prediction_models")
#: what was looked up or set for the old building and says nothing of a new one
_LOOKED_UP = ("nyc_bin", "bbl", "nyc_bbl", "bbl_source", "bbl_last_synced", "additional_bins", "street_aliases", "dot_setup", "dob_job_snapshot",
              "dob_extracted_scope", "last_dob_sync_at", "first_poll_completed_at", "first_poll_summary", "formatted_address")

_DIR = r"(?:EAST|WEST|NORTH|SOUTH|[EWNS])\.?"
_TYPE = r"(?:STREET|STR|ST|AVENUE|AVE|AV|PLACE|PL|ROAD|RD|BOULEVARD|BLVD|DRIVE|DR|LANE|LN|COURT|CT|TERRACE|TER|PARKWAY|PKWY|SQUARE|HIGHWAY|HWY)"
_NAME = rf"(?:{_DIR}[ \t]+\d{{1,3}}(?:ST|ND|RD|TH)?|(?:{_DIR}[ \t]+)?(?:\d{{1,3}}(?:ST|ND|RD|TH)|[A-Z][A-Z'.]+(?:[ \t]+[A-Z][A-Z'.]+){{0,2}}?))"
_ADDRESS = re.compile(rf"(?<![\w/.,'\"-])(\d{{1,5}}(?:-\d{{1,3}})?)[ \t]+({_NAME}[ \t]+{_TYPE})(?![\w'])", re.I)
#: what stands under a firm's own address in a title block
_OFFICE = re.compile(r"(?:\b(?:T|P|F|TEL|PHONE|FAX|E|EMAIL)\b\s*[:.]?\s*\(?\d{3}\)?[\s.-]+\d{3}|\(?\b\d{3}\)?[\s.-]+\d{3}\s?[.-]\s?\d{4}\b|@|\bWWW\b|\bSUITE\b|\bSTE\b|\d(?:ST|ND|RD|TH)\s+FL\b)", re.I)
_BOROUGH = re.compile(r"\b(BRONX|BROOKLYN|QUEENS|MANHATTAN|STATEN[ \t]+ISLAND)\b", re.I)
_NEAR = 90

MIN_SHEETS, SHARE_RELATED, SHARE_ANY = 10, 0.25, 0.5
#: an address on fewer than half of the sheets (engineers often leave it out) counts when no sheet prints the project's own and nothing else comes near it
SHARE_ALONE, LEAD_ALONE = 0.4, 8


def _street(v: Any) -> str:
    return re.sub(r"\b(\d+)(?:ST|ND|RD|TH)\b", r"\1", dot_sync.norm_street(v))


def key_of(address: Any) -> Optional[Tuple[str, str]]:
    """(house number, street) of an address as a person or the city writes it; None when it has no house number."""
    m = re.match(r"^\s*(\d[\dA-Za-z-]*)\s+(.+)$", str(address or "").split(",")[0].strip())
    return (m.group(1).upper(), _street(m.group(2))) if m else None


def _apart(street: str) -> Tuple[str, str]:
    """(direction, the rest)"""
    d, _s, rest = street.partition(" ")
    return (d, rest) if d in ("E", "W", "N", "S") and rest else ("", street)


def differs(typed: Any, found: Any) -> bool:
    """The city's list answered with another number or street than the one typed (the borough and the town are not compared)."""
    a, b = key_of(typed), key_of(found)
    if not a or not b or a == b:
        return bool(a and b and a != b)
    (da, sa), (db_, sb) = _apart(a[1]), _apart(b[1])
    (na, ta), (nb, tb) = _kind(sa), _kind(sb)
    return a[0] != b[0] or na != nb or bool(ta and tb and ta != tb) or bool(da and db_ and da != db_)


def _numbers(n: str) -> set:
    """A house number as it may also be written: 37-12 and 3712, 12A and 12, and 123-125 by either of its ends."""
    out = {n, n.replace("-", ""), re.match(r"\d+(?:-\d+)?", n).group(0)}
    a, _s, b = n.partition("-")
    if b.isdigit() and a.isdigit() and len(a) == len(b) and 0 < int(b) - int(a) <= 40 and len(a) > 2:
        out |= {a, b}
    return out


def another_place(typed: Any, found: Any) -> bool:
    """The city's list has no such number, or not on that side of the street, and answered with the nearest thing it has. A street under
    another name is no other place: many have two (7 AVENUE is ADAM C POWELL BLVD)."""
    a, b = key_of(typed), key_of(found)
    if not a or not b:
        return False
    da, db_ = _apart(a[1])[0], _apart(b[1])[0]
    return not _numbers(a[0]) & _numbers(b[0]) or bool(da and db_ and da != db_)


#: what the look-up says when the person's own words are kept: no number and no lot, never those of another building
AS_TYPED = {"nyc_bin": None, "bbl": None, "track_dob_status": False, "normalized_address": None}


def taken(typed: Any, found: dict) -> dict:
    """The look-up's answer where nobody looks at it first (a new project): its answer for another place is no answer."""
    return dict(found, **AS_TYPED) if another_place(typed, found.get("normalized_address")) else found


def name_of(address: Any) -> str:
    """What the project is called: number, street and borough, "9 EAST 299 STREET, Bronx, NY, USA" -> "9 East 299 Street, Bronx"."""
    parts = [re.sub(r"\s+", " ", p).strip() for p in str(address or "").split(",")]
    parts = [p for p in parts if p]
    if not parts:
        return ""
    street = _nice(parts[0]) if parts[0] == parts[0].upper() else parts[0]
    town = re.sub(r"^the\s+(?=bronx)", "", parts[1], flags=re.I) if len(parts) > 1 else ""
    return street if not town or re.match(r"(?:NY|USA)\b", town, re.I) else f"{street}, {town}"


def _kind(street: str) -> Tuple[str, str]:
    """(the name, ST / AVE / PL ... or "")"""
    name, _s, last = street.rpartition(" ")
    return (name, last) if name and last in dot_sync._SUFFIX.values() else (street, "")


def as_it_stands(project: dict, typed: Any) -> bool:
    """The address typed is the one the project has, letter for letter (capitals and spaces aside)."""
    plain = lambda v: " ".join(str(v or "").split()).upper()      # noqa: E731
    return bool(plain(typed)) and plain(typed) == plain(project.get("address") or project.get("location"))


def number_of(project: dict, found: dict) -> Optional[str]:
    """The building number to keep: the city's, or the project's own when the city names the same lot and gives no number for it."""
    lot = project.get("bbl") or project.get("nyc_bbl")
    return found.get("nyc_bin") or (project.get("nyc_bin") if lot and lot == found.get("bbl") else None) or None


def shown(project: dict, typed: str, found: dict) -> dict:
    """What the look-up found, for a person to look at before anything is saved."""
    address = found.get("normalized_address") or typed
    return {"typed": typed, "address": address, "nyc_bin": number_of(project, found), "bbl": found.get("bbl"),
            "known": bool(found.get("normalized_address")), "differs": bool(found.get("normalized_address")) and differs(typed, address),
            "same_building": same_building(project, address, found),
            "now": {"address": project.get("address") or project.get("location") or "", "nyc_bin": project.get("nyc_bin"),
                    "bbl": project.get("bbl") or project.get("nyc_bbl")}}


def same_building(project: dict, address: str, found: dict) -> bool:
    """Only another way to write it: the same building number, or none known on either side and the same number and street."""
    was, now = project.get("nyc_bin") or None, number_of(project, found)
    if was or now:
        return was == now
    a, b = key_of(project.get("address")), key_of(address)
    return bool(a) and a == b and (project.get("bbl") or None) == (found.get("bbl") or None)


def change(project: dict, address: str, found: dict, by: str, now: datetime) -> dict:
    """The one update of the project document. `address_history` keeps what stood before, whole."""
    same = same_building(project, address, found)
    old = {k: project[k] for k in ("name", "address", "location", *_LOOKED_UP) if project.get(k) is not None}
    past = [h for h in project.get("address_history") or [] if isinstance(h, dict)]
    put = {"address": address, "name": name_of(address), "nyc_bin": number_of(project, found), "bbl": found.get("bbl") or None,
           "bbl_source": "address_lookup_at_change" if found.get("bbl") else None, "bbl_last_synced": now if found.get("bbl") else None, "updated_at": now}
    if project.get("location"):
        put["location"] = address                   # shown before the address on a phone
    return {"same": same, "n": len(past) + 1, "back": None if same else _back(past, address, found),
            "update": {"$set": put, "$push": {"address_history": {**old, "n": len(past) + 1, "same_building": same, "until": now, "by": by}},
                       "$unset": {k: "" for k in _LOOKED_UP if k not in put and not (same and k != "nyc_bbl")}}}


def _back(past: List[dict], address: str, found: dict) -> List[int]:
    """The numbers under which records of THIS building were put away before."""
    return [int(h["n"]) for h in past if h.get("n") and not h.get("same_building") and same_building(h, address, found)]


def former_id(project_id: str, n: int) -> str:
    return f"former:{n}:{project_id}"


def former_ids(project_id: str) -> str:
    """A pattern of all of them."""
    return rf"^former:[0-9]+:{re.escape(str(project_id))}$"


async def move_records(db, project_id: str, company_id: Any, change_: dict, sync_state: str) -> Dict[str, int]:
    """The old building's records under an id of their own, and those of the new one back when the project was there before. The marks of
    "looked at before" go with them, so the first look at the new building is a first look: its old records are not news."""
    pid, away = str(project_id), former_id(project_id, change_["n"])
    out: Dict[str, int] = {}
    for coll in OF_THE_BUILDING:
        got = await db[coll].update_many({"project_id": pid}, {"$set": {"project_id": away, "company_id": f"former:{company_id}"}})
        out[coll] = int(getattr(got, "modified_count", 0) or 0)
        for n in change_["back"] or []:
            await db[coll].update_many({"project_id": former_id(pid, n)}, {"$set": {"project_id": pid, "company_id": company_id}})
    await db[sync_state].delete_one({"_id": pid})
    k = re.escape(pid)
    await db.system_config.delete_many({"$or": [{"key": f"dob_sync_last:{pid}"}, {"key": {"$regex": f"^initial_scan_done:.*:{k}$"}},
                                                {"key": {"$regex": f"^initial_scan_done:dob:{k}:"}}]})
    return out


# ── what the drawings say ────────────────────────────────────────────────────

def printed(texts: Iterable[Any]) -> Tuple[int, Dict[Tuple[str, str], int], Dict[Tuple[str, str], str]]:
    """(sheets, {(number, street): sheets it is printed on}, {the same: as most sheets write it, with the borough under it}); a firm's own
    address is left out."""
    sheets, on, spelled, office, town = 0, Counter(), defaultdict(Counter), Counter(), defaultdict(Counter)
    for text in texts:
        t = str(text or "")
        sheets += 1
        hits = list(_ADDRESS.finditer(t))
        here, firm = set(), set()
        for i, m in enumerate(hits):
            if re.match(r"FE*T\b", m.group(2), re.I):       # "100 feet of a wide street"
                continue
            k = (m.group(1), _street(m.group(2)))
            after = t[m.end():min(m.end() + _NEAR, hits[i + 1].start() if i + 1 < len(hits) else len(t))]
            here.add(k)
            if _OFFICE.search(after):
                firm.add(k)
            for b in _BOROUGH.findall(after)[:1]:
                town[k][re.sub(r"\s+", " ", b).upper()] += 1
            spelled[k][re.sub(r"\s+", " ", m.group(0)).strip()] += 1
        on.update(here)
        office.update(firm)
    kept = {k: n for k, n in on.items() if 2 * office[k] < n}
    return sheets, kept, {k: ", ".join(c[k].most_common(1)[0][0] for c in (spelled, town) if c[k]) for k in kept}


def in_short(address: Any) -> str:
    """Number, street and the borough or town."""
    return ", ".join(p.strip() for p in str(address or "").split(",")[:2])


def _nice(text: str) -> str:
    return " ".join(w if re.match(r"^\d+-?\d*$", w) else w.lower() if re.match(r"^\d", w) else w[:1].upper() + w[1:].lower() for w in text.split())


def drawings_say(project_address: Any, sheets: int, on: Dict[Tuple[str, str], int], spelled: Dict[Tuple[str, str], str]) -> Optional[str]:
    """The address the drawings print clearly, when it is not the project's; None when they agree or do not say it clearly."""
    mine = key_of(project_address)
    if not mine or not on:
        return None
    ranked = sorted(on.items(), key=lambda kv: -kv[1])
    own = sum(n for k, n in ranked if not differs(f"{k[0]} {k[1]}", f"{mine[0]} {mine[1]}"))
    others = [(k, n) for k, n in ranked if differs(f"{k[0]} {k[1]}", f"{mine[0]} {mine[1]}")]
    if not others:
        return None
    near = [(k, n) for k, n in others if k[0] == mine[0] and _apart(k[1])[1] == _apart(mine[1])[1] or k[1] == mine[1]]    # EAST for WEST, or its number
    for found, share, lead in ((near, SHARE_RELATED, 1.5), (others, SHARE_ANY, 2), ([] if own else others, SHARE_ALONE, LEAD_ALONE)):
        if found and found[0][1] >= max(MIN_SHEETS, 10 * own, share * sheets, lead * (found[1][1] if len(found) > 1 else 0)):
            return _nice(spelled[found[0][0]])
    return None
