"""What the 3D says of the parts it does not draw, in words for a person on the job.

The steps that read the drawings write their reasons for whoever has to mend them ("registration not confident: margin 1.05 under 1.30 over the second
peak"), and other steps match on those words, so they stay as they are where they are stored. Here, where the 3D says one, it is put into plain words
(lib.plan_model3d.summary).

THE TABLE IS CLOSED. A reason is one it knows (`AS_IS`: said in plain words already, `TOLD`: the plain sentence for it) or it is said as PLACE. What is not
known never reaches a screen, and neither does what stands in the gaps of a known sentence (a sheet, a floor, a figure) when it holds a word of the trade
of reading drawings (`TECHNICAL`)."""
import re
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

#: a sheet whose place on the floor plan is not proven; and what is said when the table does not know a reason
PLACE = "the app could not prove where this sheet sits on the floor plan, so it is not drawn"
#: nothing was read of a set yet
NOT_READ = "the drawings are not read yet"

#: words no person on a job is told
TECHNICAL = re.compile(
    r"regist(?:er|ration)|anchor|residual|margin|\bpeaks?\b|confident|confidence|base plan|viewport|glyph|model step|(?:run|the) pass again|stored rows|plan rows|"
    r"on the row|the row stores|\blayers?\b|pt/ft|\d ?pt\b|linework|\bNCS\b|polygon|convex|footprint|geometry|vector|text layer|evidence|"
    r"(?-i:\bNone\b)|\bnull\b|\bnan\b|Error\b|Exception|Traceback|single scale|mirrored|\boffset\b|\bratio\b|\w_\w|[{}\[\]<>|\\]", re.I)

#: what may stand in the gaps of a sentence that is said as it is
_GAP = {"s": r"[^:;]{1,300}?", "f": r"[^:;]{1,90}?", "n": r"[\d,.]+", "w": r"[^:;]{1,60}?"}


def _shape(t: str) -> "re.Pattern[str]":
    parts = re.split(r"<([sfnw])>", t)
    return re.compile("".join(f"({_GAP[p]})" if i % 2 else re.escape(p) for i, p in enumerate(parts)), re.S)


#: plain already: <s> a sheet or several, <f> a floor, <n> a figure, <w> a few words
AS_IS = tuple(map(_shape, (
    # one part drawn once, and what is no part of the building
    "the same column as the structural plan's: drawn once, from the structural plan",
    "the same wall is on the engineer's drawing as a strong wall: it is drawn once, as the strong wall",
    "wholly covered by other walls read at the same place: not drawn twice",
    "the same pipe is on <s> once more at this place",
    "the same line is drawn on <s>",
    "a row of small equal pieces, evenly spaced: a fitting such as mailboxes or shelves, not walls",
    "it is cut out of the floor's slab",
    "it is the heading of a figure, not a room's name",
    "the mark of a fitting on a pipe, not a pipe",
    "the circle of a riser, which is drawn as the riser",
    "a stub under half a foot at the circle of a riser, part of the riser's own mark",
    "shorter than an inch and tied to nothing",
    "it closes on itself in a foot or so: a mark of the drawing, no line",
    "it lies wholly inside another duct of this sheet, which is drawn",
    "it is one line that runs along inside a duct drawn with both its sides: the line of a note, not another duct",
    "drawn outside the building's walls on that sheet, so it is not of this floor's plan",
    # two drawings that do not agree
    "<s> draws this wall <w>. Ask which is right.",
    "<s> draws this part <w>: where it stands on the plan is not known until one of the two is corrected",
    # floors and heights
    "no height was read on the drawings for the <f> and the level above it",
    "no height was read on the drawings for these floors and the levels above them",
    "its floor stands beside the building, so it is not joined to the stairs of the other floors",
    "the walls read on this floor close round about <n> sq ft only, and the floor over it stands on about <n> sq ft",
    "the height of the floor under it was not read",
    "they come up from a floor whose height was not read",
    "the app could not work out the heights of its lines",
    "too long to fall <w> in per foot in this height",
    "<f> stands beside the building, not in it: <s> draws it on one sheet with another floor, and nothing on the drawings proves where it lies over the others. "
    "Do not measure between it and the other floors.",
    "<f> stands beside the building, not in it: <s> draws it on one sheet with another floor, and the plans were read before each plan of a sheet had a place of its own"
    "; read the plans again. Do not measure between it and the other floors.",
    "the plans were read before each plan of a sheet had a place of its own; read the plans again",
    "nothing on the drawings proves where it lies over the others",
    # a kind of part of which nothing is drawn
    "these drawings do not tell walls from other lines, so we could not read them",
    "no wall could be read from these drawings",
    "we place each one in its wall, and the room walls could not be read",
    "we have no drawing of them in this set",
    "none of them could be placed on the floor plans",
    "we have no plumbing drawing in this set",
    "stairs were found on the plans, and none could be proven to go from one floor to the next",
    "no stair was read on these plans",
    # pipes, sprinkler lines and ducts
    "the plan of this floor could not be lined up with the plans of the other floors",
    "no <w> drawing that was read names this floor",
    "no <w> drawing that was read names these floors",
    "no <w> plan was found in this set",
    "no pipe that runs sideways could be read on <s>",
    "only pipes that go up and down were read on <s>, no pipe that runs sideways",
    "no line could be read on <s>",
    "these lines could not be told apart from others: <s>",
    "these lines stand outside the plan of the floor on their sheet: <s>",
    "the plan does not say if this is one wall or two side by side, and its place could not be read closely enough to draw it (a wall drawn at an angle, for example)",
    "the plan they are drawn on does not name that floor, so they are shown on the floor of that plan",
    "<s> may be drawn over an earlier plan, and its place is not confirmed. The lines are shown where this sheet draws them",
    "<s> may be drawn over an earlier plan, and their place is not confirmed. The lines are shown where these sheets draw them",
    "it could not be lined up with the architect's plan",
    "no architect's plan of this floor could be used",
    "no architect's plan of this floor was found",
    "<n> architect's plans are titled for this floor, and nothing says which one to use",
    "the architect's sheet of this floor is too dense to read",
    "the architect's sheet draws several plans, and not one of them alone is titled for this floor",
    "the scale of the architect's plan was not read",
    "the sheet's title names this floor, and no plan titled for it was found on the sheet",
    "its title names no floor that could be read",
    "no title was read for this sheet",
    "the drawings give this sheet two different titles, and the app used neither",
    "the app takes it for a page of text, not a plan",
    "its lines are drawn on another sheet of the same floor, and are shown from there",
    "its lines are drawn on another plan of the same floor on this sheet, and are shown from there",
    "it is a sleeve plan, and the app reads sprinkler lines and ducts only from their own plans",
    "it is numbered with the sheets of another trade, and the app reads sprinkler lines and ducts only from the sheets of their own",
    "it is read as a sprinkler plan, and the app does not read the ducts of such a sheet",
    "the app could not tell for certain which floor its title names",
    "no title of the <w> sheets of this set (<s>) names the plan of a floor",
    "its lines were not read", "its lines could not be read",
    "the sheet could not be opened", "the sheet could not be read",
    "it is titled as an alternate plan, and <s> is the plan of this floor",
    "it is titled as <w>, and <s> is the plan of this floor",
    'its title also says "<s>", and <s> is the plan of this floor',
    'the sheet\'s title also says "<s>", and <s> is the plan of this floor',
    "it shows only a part of the floor, and <s> is the plan of this floor",
    "<n> plans show this floor (<s>) and the app cannot tell which one counts",
    "two sheets show this floor, both numbered <s>, and the app cannot tell which one counts",
    "its title speaks of demolition or removal, and the app cannot tell whether new work is drawn on it",
    "the scale printed on this sheet and the one printed on the architect's plan contradict each other, and nothing on them proves which is right",
    "it is titled as <w>, and so is <s>: nothing says which will be built",
    "it is titled as <w>, and so there is <s>: nothing says which will be built",
    "it is a demolition plan: what it draws is taken out",
    "every line on this plan is noted for another floor",
    "<n> duct is drawn on this plan with a note for floor <f>, which this plan does not name: shown on the floor it is drawn on",
    "<n> ducts are drawn on this plan with a note for floor <f>, which this plan does not name: shown on the floor it is drawn on",
    "<n> duct is drawn on this plan with a note for floors <f>, which this plan does not name: shown on the floor it is drawn on",
    "<n> ducts are drawn on this plan with a note for floors <f>, which this plan does not name: shown on the floor it is drawn on",
    "<n> line on this sheet stands outside this plan and is not drawn",
    "<n> lines on this sheet stand outside this plan and are not drawn",
    "none of its lines is drawn on this floor's plan",
    "no line was read on this sheet",
    "this sheet is too dense to read",
    "the time given to the ducts and sprinkler pipes was used up by the sheets before it",
    "no pipe on this sheet could be proven",
    "no duct on this sheet could be proven",
    "no sprinkler heads could be told on this sheet, so its pipes could not be told from its other lines",
    "no line on this sheet runs from sprinkler head to sprinkler head, so its pipes could not be told from its other lines",
    "two kinds of line run to the sprinkler heads, and the sheet does not show which are the pipes",
    "these lines are read together with the plumbing plans, and this set has none",
    "the last reading of the drawings could not read them; read the plans again",
    "these drawings were read before the app looked for them; read the plans again to see them",
    "it could not read them; what is drawn is from the reading before it",
    "what is stored of this sheet could not be used; read the plans again",
    "what is stored of it could not be used; read the plans again",
    "what is stored of it from <s> could not be used; read the plans again",
    "what is stored of them could not be used; read the plans again",
    "what is stored of them from <s> could not be used; read the plans again",
    "the app could not read all of the drawings just now. Open this page again",
    # electric
    "the app does not read electrical plans yet",
    "it may show electric, and the app does not read electrical plans yet",
    "this is a lighting plan: it shows lights and switches, not where the electric runs",
    "no electrical drawing was read for these plans",
    "no electrical drawing was found in this set",
    # what goes up and down
    "the app is placing them now; open this page again in a minute",
    "the app could not work them out the last time, and tries again by itself",
    "the app tried several times and could not work them out from these drawings",
    "these drawings have no sleeve drawing yet, and that is where the app reads them",
    "the sleeve drawing has no plan of the slab over this floor, and that is where the app reads them",
    "the plan of the floor over it could not be lined up with the plans of the other floors",
    "no architect's plan of the floor over it could be used",
    "<s> name some, and where they pass the slab over this floor could not be proven",
    "<s> names some, and where they pass the slab over this floor could not be proven",
    "<s> show none that passes the slab over this floor",
    "<s> shows none that passes the slab over this floor",
    "no <w> plan of the floor over it was found in this set",
    "no <w> plan of this floor was found in this set",
    "<s>, the <w> plan of this floor, could not be used",
    "<s>, the <w> plan of the floor over it, could not be used",
    # (lib.plan_sleeve_ducts.maybe_said)
    "<s> has a plan of the floor over it, and was not used for it: the app read that sheet for <w> only",
    *(f"<s> may be the <w> plan of the floor over it, and {used} not used: {why}" for used, whys in (
        ("was", ("no title was read for this sheet", "the drawings give this sheet two different titles, and the app used neither", "its title names no floor that could be read", "the app could not tell for certain which floor its title names",
                 "its title names a floor that the sleeve drawing does not have", "the app read that sheet for <w> only",
                 "it is a sleeve plan, and the app reads sprinkler lines and ducts only from their own plans",
                 "it is numbered with the sheets of another trade, and the app reads sprinkler lines and ducts only from the sheets of their own",
                 "it is read as a sprinkler plan, and the app does not read the ducts of such a sheet")),
        ("were", ("no title was read for these sheets", "the drawings give each of these sheets two different titles, and the app used neither", "their titles name no floor that could be read", "the app could not tell for certain which floors their titles name",
                  "their titles name floors that the sleeve drawing does not have", "the app read that sheet for <w> only",
                  "they are sleeve plans, and the app reads sprinkler lines and ducts only from their own plans",
                  "they are numbered with the sheets of another trade, and the app reads sprinkler lines and ducts only from the sheets of their own",
                  "they are read as sprinkler plans, and the app does not read the ducts of such sheets"))) for why in whys),
)))

#: (what the reason says, the plain sentence). The first that fits is said.
TOLD: Tuple[Tuple["re.Pattern[str]", str], ...] = tuple((re.compile(p, re.S), said) for p, said in (
    # a framing plan that may be of another version of the floor (lib.plan_parts.whose_words, and the check's own words behind it)
    (r"is not the one on the architect's plan|drawn behind the structure agree with the plan's",
     "most of the building on that drawing is not the one on the architect's plan, so it may show another version of this floor"),
    (r"has no wall that would hold them|may be another building's framing",
     "some walls of that drawing stand where the architect's plan has no wall, so it may show another version of this floor or another building"),
    # two plans of one floor, where a title holds what cannot be said as it is
    (r"^(?:its|the sheet's) title also says \".*\", and .+ is the plan of this floor$",
     "its title says more than the title of this floor's plan does, so that plan is drawn and not this one"),
    (r"^(it is titled as [^:;]{1,60}|it shows only a part of the floor), and .+ is the plan of this floor$", r"\1, and another plan is the plan of this floor"),
    (r"^\d+ plans show this floor \(.*\) and the app cannot tell which one counts$|^two sheets show this floor, both numbered .+ which one counts$",
     "more than one plan shows this floor, and the app cannot tell which one counts"),
    # where a sheet lies
    (r"^it is drawn turned$", "it is drawn turned another way than the architect's plan, and the app does not read such a sheet yet"),
    (r"not an NCS sheet number|prints no sheet number", "this sheet has no number the app could read, so the app could not tell which floor plan it goes with"),
    (r"^not placed on the architectural plan: no footprint$", "the drawing does not show where it stands"),
    (r"^(?:not placed on the architectural plan|the sheet does not register to the base plan|this sheet has no stored registration to the base plan"
     r"|this sheet's plan does not line up with the base plan|no registration is stored on the row|its source sheet)", PLACE),
    (r"^what is stored of the place is no place on the plan", "the place that was kept for it is not on this floor plan"),
    (r"^the sheet's title names no level$", "the title of the sheet does not say which floor it is"),
    # scale and shape
    (r"^the grid dimensions of .+ more than one scale$|^the scale of .+ is not sure: it prints .+ Nothing on the sheets proves which is right$",
     "the drawings do not agree on the scale of the architect's plan, and nothing on them proves which is right"),
    (r"^the sheet prints no single scale$", "the app could not prove one scale for this sheet, so nothing on it can be measured"),
    (r"^the sheet's scale \(.*\) is not the base plan's", "this sheet is drawn at another scale than the floor plan it goes with"),
    (r"^the wall's viewport prints no scale$", "the drawing prints no scale that the app could use, so this wall cannot be measured"),
    (r"^the row stores no geometry$", "no shape was kept for it, so there is nothing to draw"),
    (r"^its stored points are no numbers", "what was kept of this line could not be used; read the plans again"),
    (r"^no model of this kind of element exists$", "the app does not draw this kind of part yet"),
    (r"^drawn broken: it ends below this floor's slab", "the drawing shows that it ends below this floor's slab"),
    (r"^a line, not an outline$", "the drawing shows only a line for it, not its shape"),
    (r"^the outline is not convex$", "its shape is too complicated for the app to draw yet"),
    # pipes
    (r"^no pipe circle was found for the tag", "the app could not find the pipe that this tag points to"),
    (r"^below the slab: no level elevation is printed for it$", "they are under the lowest floor, and the drawings give no height there"),
    # rooms
    (r"^it is no room's label", "it is not the name of a room"),
    (r"^the figure is printed in the apartment table", "its size is printed in the apartment table and not on the room, so it has no place to be drawn"),
    (r"^the sheet prints no area for it", "the drawing prints no size on this room"),
    # walls
    (r"^no wall could be read: (?=.*(?:a picture|no vector)).*no wall legend",
     "on some of these floor plans the walls are a picture, not drawn lines, and for the others the set has no wall legend that the app could use"),
    (r"^no wall could be read: (?=.*(?:a picture|no vector)).*; ", "on some of these floor plans the walls are a picture, not drawn lines, and on the others the app could not read them"),
    (r"^no wall could be read: .*(?:a picture|no vector)", "on these floor plans the walls are a picture, not drawn lines, so they cannot be measured"),
    (r"^no wall could be read: .*no wall legend", "the set has no wall legend that the app could use, so it could not tell the walls from the other lines"),
    (r"^no wall could be read: .*no filled wall body", "the app could not tell the walls from the other lines on these floor plans"),
    (r"^no wall could be read: .*scale", "the app could not prove the scale of these floor plans, so no wall on them could be measured"),
    (r"^no wall could be read: ", "no wall could be read from these drawings"),
    # stairs
    (r"has no drawn flight|with no drawn flight beside it", "the drawing names a stair here but does not draw its steps"),
    (r"is as near one stair as another", "the drawing does not say which stair this name belongs to"),
    (r"no tread line can be read$", "the drawing is a picture, so its steps cannot be read"),
    (r"^the stair's names disagree", "the drawing names this stair two ways"),
    (r"which is the stair's width is not read", "the drawing gives two widths for this stair, and nothing says which is right"),
    (r"^scale not read: ", "the app could not prove the scale of this drawing, so its stairs cannot be measured"),
    (r"^the stair's size rests on the printed scale note alone", "the drawing's own dimensions do not prove the scale it prints, so the size of this stair is not known"),
    (r"^the stair's drawing prints no scale", "the drawing prints no scale, so the size of this stair is not known"),
    (r"which stair this is is not read", "the drawings do not say which stair this is, so it is not joined to any other floor"),
    (r"^the drawings show this stair on only one floor", "the drawings show this stair on only one floor"),
    (r"^its outline overlaps the nearest stair on|^its printed name lies outside the nearest read outline on",
     "the stair does not line up with the one on the floor above or below"),
    (r"^the nearest stair on .* away", "the stair is not in the same place on the floor above or below"),
    (r"two different stairs, so no shaft joins them", "the drawings name this stair differently on the floor above or below"),
    (r"^more than one stair on .* agrees with it", "the drawings show more than one stair close together on the next floor, and do not say which is this one"),
    (r"is the highest floor of this stair that has a plan in the model", "this is the highest floor of the stair that is in the model, so nothing above it is drawn"),
    # floors that are not in the model
    (r"^no plan of this level was read", "the drawings print its height, but the app has no plan of it that it could read"),
    (r"^a level between(?: them .*)? could not be read$", "the height of a floor between it and the next one could not be read"),
    # a sheet that failed
    (r"^its (?:lines|plans) could not be read \(\w+\)$", "its lines could not be read"),
    (r"^the sheet could not be read \(\w+\)$", "the sheet could not be read"),
    (r"^the architect's (?:plan could not be read \(\w+\)|sheet of this floor: )", "the architect's plan of this floor could not be used"),
    (r"^it draws \d+ plans on one sheet", "it draws several plans on one sheet, and the app could not tell them apart"),
    (r"^(.{1,200}?, the \w+ plan of the floor over it, could not be used): ", r"\1"),
    # a place that was tried and is not proven, in the words of the line-up itself
    (r"registration not (?:confident|usable)|which way round the sheet is drawn is not proven|is not proven by a second, independent reading"
     r"|before the position of a sheet was proven by a second reading|kinds of evidence|drawings' evidence|holds \d+ anchors|drawn mirrored against|the plan leaves the structure's columns out", PLACE),
))

#: why no building at all was made of a set, and what is said of it
WHOLE: Tuple[Tuple["re.Pattern[str]", str], ...] = tuple((re.compile(p, re.S), said) for p, said in (
    (r"^no plan rows are stored", NOT_READ),
    (r"^(the elevations printed at the floors on [^:;]{1,60} could not be proven, so they are not used): ", r"\1"),
    (r"^the printed level marks do not agree", "the printed level marks do not agree with each other"),
    (r"^fewer than two level marks", "fewer than two level marks are printed"),
    (r"^the confirmed floor-to-floor height is", "the confirmed floor-to-floor height does not match the level marks printed on the drawings"),
    (r"^no level-to-level registration is stored", "the floors are not lined up with each other yet; read the drawings again"),
    (r"^the base plan .* has no single scale proven", "the app could not prove the scale of the lowest floor plan, so no length can be stated"),
    (r"^no element could be placed", "nothing that was read could be placed in the 3D building"),
))
_WHOLE_AS_IS = tuple(map(_shape, (
    "no level marks with elevations could be read in the project's drawings (it takes a section that prints the elevation of two named floors; heights between floors "
    "alone are not enough)",
    "<s>: the structure of <f> is not used, because <s>",
))) + (re.compile(r"Nothing could be built\. On the architect's floor plans?(?: \(([^:;]{1,200}?)\))? the walls are a picture, not drawn lines, so the app cannot measure them\. .{1,300}"),)
#: said when a whole building was not made and the table does not know why
NO_BUILDING = "the app could not make the 3D building from these drawings"

#: sentences that are added behind a reason
_AFTER = re.compile(r"^(.*?)(\. (?:Only the one electric riser that a person placed is drawn|Only the \d+ electric risers that people placed are drawn"
                    r"|Show its place again in the sleeve drawing))$", re.S)
_OF_A_SHEET = re.compile(r"^([^:;]{1,200}?): (.+)$", re.S)
_MAYBE_ELECTRIC = _shape("<s> may show electric: the app does not read electrical plans yet")


def _said(why: str, as_is: Iterable["re.Pattern[str]"], told: Iterable[Tuple["re.Pattern[str]", str]]) -> Optional[str]:
    for rx in as_is:
        m = rx.fullmatch(why)
        if m and not any(TECHNICAL.search(g or "") for g in m.groups()):
            return why
    for rx, words in told:
        m = rx.search(why)
        if m:
            out = m.expand(words)
            return None if TECHNICAL.search(out) else out
    return None


def known(why: Any) -> Optional[str]:
    """The plain words for a reason the table knows, else None."""
    w = str(why or "").strip()
    after = _AFTER.match(w)
    if after:
        got = known(after.group(1))
        return got and got + after.group(2)
    got = _said(w, AS_IS + (_MAYBE_ELECTRIC,), TOLD)
    if got:
        return got
    if "; " in w:                                        # several reasons in one: each is known, or none is said
        each = [known(x) for x in w.split("; ")]
        return "; ".join(dict.fromkeys(each)) if all(each) else None
    of = _OF_A_SHEET.match(w)                            # "E-100.00: this is a lighting plan: ..."
    if of and not TECHNICAL.search(of.group(1)):
        got = known(of.group(2))
        return got and f"{of.group(1)}: {got}"
    return None


#: a sentence kept from an earlier reading: "SP-003.00 and SP-002.00 names some"
_TWO_NAMES = re.compile(r"^(\S+(?:, \S+)* and \S+) names some\b")


def plain(why: Any) -> str:
    """A reason of the 3D as it is shown."""
    return _TWO_NAMES.sub(r"\1 name some", known(why) or PLACE)


def whole(reason: Any) -> str:
    """Why no building was made of a set, as it is shown."""
    w = str(reason or "").strip()
    return _said(w, _WHOLE_AS_IS, WHOLE) or known(w) or NO_BUILDING


#: a floor that is set over another by its own drawing alone (lib.plan_model3d.position_sentences)
_LINES = re.compile(r"\bby its own linework only\b")


def note(said: str) -> str:
    return _LINES.sub("by its own lines only", str(said))


#: a wall or a column is drawn from the architect's plans alone
ENGINEERS = "they were read from an engineer's drawing, and the app draws these only from the floor plans"
_COUNTED = re.compile(r"^([\d,]+) (.+?)(?: on (.+))?$", re.S)


def refused(rows: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """The parts that were read and are not drawn: [{"what": "9 beams on S-106.00", "why", "plain": True}]. Two reasons of the reading that are one to a
    person are one line, with their parts added up. `plain`: a screen shows the words as they are."""
    out: Dict[Tuple[str, str, str], Dict[str, Any]] = {}
    for r in rows:
        why, m = plain(r.get("why")), _COUNTED.match(str(r.get("what") or ""))
        if m and m.group(2) in ("wall", "column") and str(r.get("why")).startswith("no model of this kind"):
            why = ENGINEERS
        key = (m.group(2), m.group(3) or "", why) if m else (str(r.get("what")), "", why)
        n = int(m.group(1).replace(",", "")) if m else 0
        if key in out:
            out[key]["n"] += n
        else:
            out[key] = {"row": dict(r, why=why, plain=True), "n": n, "counted": m}
    return [dict(g["row"], what=f"{g['n']} {k[0]}" + (f" on {k[1]}" if k[1] else "")) if g["counted"] else g["row"] for k, g in out.items()]


def rows(said: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Rows that carry a "why" (what is not drawn, the floors that are missing), each with its plain words and `plain`; two that became the same are one."""
    out: List[Dict[str, Any]] = []
    for r in said:
        q = dict(r, why=plain(r.get("why")), plain=True)
        if q not in out:
            out.append(q)
    return out
