"""THE ONE ORDER OF A BUILDING'S FLOORS, and the one way to say them, for every check of the clash path.

A floor is a key as plan_sheet_kind.floor_keys gives it ("2", "roof", "cellar") or a level token ("FLOOR_2", "ROOF"). A numbered floor stands at
its number, between the lowest floors and the roof. `level_2` is left only on a set that names some floors LEVEL n and others nTH FLOOR (see
plan_sheet_kind.one_numbering): it is listed by its number, but where it stands among the floors is not known, so it is never the floor above or
below another one (`placed`)."""
from __future__ import annotations

import re
from typing import Any, List, Optional, Sequence, Tuple

LOW = {"subcellar": -4, "sub_cellar": -4, "cellar": -3, "basement": -2, "ground": 0}
HIGH = {"mezzanine": 1.5, "attic": 900, "roof": 1000, "main_roof": 1000, "bulkhead": 1001, "upper_roof": 1002, "elevator_bulkhead": 1003}
_LEVEL_N = re.compile(r"level_0*(\d+)")


def key(floor: Any) -> str:
    s = str(floor).strip().lower().replace(" ", "_").replace("-", "_")
    return s[6:] if s.startswith("floor_") else s


def placed(floor: Any) -> bool:
    """Whether the place of this floor among the others is known."""
    k = key(floor)
    return k.isdigit() or k in LOW or k in HIGH


def rank(floor: Any) -> float:
    k = key(floor)
    if k.isdigit():
        return float(k)
    m = _LEVEL_N.fullmatch(k)
    return int(m.group(1)) + 0.25 if m else float(LOW.get(k, HIGH.get(k, 2000)))


def ordered(floors: Sequence[Any]) -> List[str]:
    return sorted({str(f) for f in floors}, key=lambda f: (rank(f), f))


def _the(floor: Any) -> str:
    m = _LEVEL_N.fullmatch(key(floor))
    return f"level {m.group(1)}" if m else "the " + key(floor).replace("_", " ")


def words(floors: Sequence[Any]) -> str:
    """['2','3','4','5','6','7'] -> 'floors 2 to 7'; ['2','4'] -> 'floors 2 and 4'; ['1','4','5','6'] -> 'floors 1 and 4 to 6'; ['roof'] -> 'the roof'."""
    ks = {key(f) for f in floors}
    nums = sorted(int(f) for f in ks if f.isdigit())
    parts = []
    if nums:
        runs: List[List[int]] = []
        for n in nums:
            if runs and n == runs[-1][-1] + 1:
                runs[-1].append(n)
            else:
                runs.append([n])
        said = [v for r in runs for v in ([f"{r[0]} to {r[-1]}"] if len(r) > 2 else map(str, r))]
        parts.append(("floor " if len(nums) == 1 else "floors ") + (", ".join(said[:-1]) + " and " + said[-1] if len(said) > 1 else said[0]))
    parts += [_the(f) for f in ordered([f for f in ks if not f.isdigit()])]
    return parts[0] if len(parts) == 1 else ", ".join(parts[:-1]) + " and " + parts[-1] if parts else ""


def listed(floors: Sequence[Any]) -> str:
    """'floors 5, 6, 7' of a plan drawn once for several; a set that counts in levels: 'level 5, level 6 and level 7'."""
    return "floors " + ", ".join(map(str, floors)) if all(str(f).isdigit() for f in floors) else words(floors)


def one(floor: Any) -> str:
    """'floor 2', 'the roof', 'level 2'."""
    return words([floor])


def nth(floor: Any) -> str:
    """'2nd floor', 'roof', 'cellar floor', 'level 2'."""
    k = key(floor)
    if k.isdigit():
        n = int(k)
        return f"{n}" + ("th" if 10 <= n % 100 <= 20 else {1: "st", 2: "nd", 3: "rd"}.get(n % 10, "th")) + " floor"
    m = _LEVEL_N.fullmatch(k)
    return f"level {m.group(1)}" if m else "roof" if k == "roof" else k.replace("_", " ") + " floor"
