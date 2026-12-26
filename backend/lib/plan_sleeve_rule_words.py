"""WHETHER A NOTE ABOUT THE SIZE OF HOLES SPEAKS OF EVERY PIPE. A note may give its figure for copper pipe, for kitchens, for the fire protection, for what
is under 2 inches: applied to all pipes it cuts wrong holes. There is no end to the words that narrow a rule, so they are not listed. The words that do
NOT narrow one are: a rule is for every pipe only when each of its words is one of these. Any other word, and a person is shown the note and picks.

Pure: text in, yes or no out."""
from __future__ import annotations

import re
from typing import List, Sequence

#: how a rule is worded: the pipe, the hole, how much larger, that it must be done
_RULE = frozenset(
    "A AN THE ALL ANY EACH EVERY BOTH ITS THEIR THIS THAT THESE IT THEY ONE TWO THREE FOUR FIVE SIX NO NOT AND OR OF TO IN ON AT BY FOR WITH AS BE IS ARE HAVE HAS HAVING THAN FROM INTO BEING BETWEEN AROUND ROUND "
    "SHALL MUST SHOULD WILL MAY PROVIDE PROVIDED PROVIDING INSTALL INSTALLED INSTALLING FURNISH FURNISHED SET MAKE MADE FORM FORMED CUT CORE CORED CORES CORING DRILL DRILLED DRILLING SIZE SIZED SIZES SIZING USE USED ALLOW "
    "MAINTAIN LEAVE KEEP REQUIRED REQUIRE REQUIRES CONTRACTOR CONTRACTORS PLUMBER PLUMBING TRADE TRADES OTHERWISE "
    "SLEEVE SLEEVES SLEEVED HOLE HOLES OPENING OPENINGS PENETRATION PENETRATIONS PIPE PIPES PIPING PASS PASSING PASSES PASSAGE PENETRATE PENETRATES PENETRATING RUN RUNNING CARRIED SERVED SERVICE "
    "FLOOR FLOORS SLAB SLABS DECK DECKS WALL WALLS PARTITION PARTITIONS CONCRETE CONSTRUCTION THROUGH THRU THROUGHOUT "
    "LARGER GREATER BIGGER MORE LESS SMALLER OVERSIZED OVERSIZE LEAST MINIMUM MIN MIN. NOMINAL ACTUAL INSIDE OUTSIDE INTERNAL EXTERNAL INNER OUTER DIAMETER DIAMETERS DIA DIA. ID OD I.D I.D. O.D O.D. "
    "INCH INCHES IN. PLUS ADD ANNULAR SPACE SPACES CLEARANCE CLEARANCES CLEAR GAP SIDE SIDES WAY WAYS INSULATION COVERING INCLUDING INCLUSIVE CLEARLY PROPER PROPERLY EQUAL NOTE NOTES GENERAL TYPICAL TYP TYP.".split())
#: what is done with the hole afterwards: beside the rule it narrows nothing
_AFTER = frozenset(
    "SEAL SEALED SEALING SEALANT CAULK CAULKED CAULKING PACK PACKED PACKING FILL FILLED FILLING FIRE FIRESTOP FIRESTOPPED FIRESTOPPING STOP STOPPED STOPPING SAFING MATERIAL MATERIALS APPROVED RATED RATING UL LISTED "
    "MINERAL WOOL FIBER ROCKWOOL WATERTIGHT TIGHT WATERPROOF SMOKE GAS-TIGHT SYSTEM ASSEMBLY CODE LOCAL PER ACCORDANCE ESCUTCHEON ESCUTCHEONS PLATE PLATES FINISH FINISHED FLUSH EXTEND EXTENDED EXTENDING ABOVE "
    "BEFORE PRIOR POUR POURING POURED PLACED PLACING COORDINATE COORDINATED LOCATION LOCATIONS ENGINEER ARCHITECT DRAWINGS DRAWING STRUCTURAL".split())
_MADE_OF = r"(?:(?:SCHEDULE|SCH\.?)\s*\d+|GALVANIZED|GALV\.?|BLACK|STEEL|IRON|CAST|WROUGHT|SHEET|METAL|PVC|PLASTIC|\d+\s*(?:GA\.?|GAUGE))"
#: a word that names what the SLEEVE is made of, standing right before it, says nothing of the pipe
_SLEEVE_OF = re.compile(r"\b" + _MADE_OF + r"(?:[\s,]+(?:OR\s+|AND\s+)?" + _MADE_OF + r")*\s+(?:PIPE\s+)?(?=SLEEVES?\b)")


def _words(text: str) -> List[str]:
    t = _SLEEVE_OF.sub(" ", str(text or "").upper())
    t = re.sub(r"^\s*(?:\d{1,2}|[A-Z])[.)]\s", " ", t)
    return [w.strip(".-'") for w in re.findall(r"[A-Z][A-Z.\-']*", t) if len(w.strip(".-'")) > 0]


def for_every_pipe(sentence: str) -> bool:
    """Whether nothing in the sentence narrows its rule to some pipes, some rooms or some floors."""
    return all(w in _RULE or w in _AFTER or all(p in _RULE or p in _AFTER for p in w.split("-")) for w in _words(sentence))


def says_no_more(others: Sequence[str]) -> bool:
    """Whether what stands beside a rule in its own sentence, behind a semicolon, leaves the rule as it is: no figure, no exception, no other place."""
    return all(not re.search(r"\d", re.sub(r"^\s*\d{1,2}[.)]\s", "", o)) and for_every_pipe(o) for o in others if o.strip())


#: a note that speaks of floors, and neither of slabs nor of the roof
def floors_only(quote: str) -> bool:
    return bool(re.search(r"\bFLOORS?\b", str(quote or "").upper())) and not re.search(r"\bROOFS?\b|\bSLABS?\b|\bDECKS?\b", str(quote or "").upper())


__all__ = ["for_every_pipe", "says_no_more", "floors_only"]
