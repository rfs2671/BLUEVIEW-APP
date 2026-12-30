"""The words of the plan tools, in one place: the beta line, and how a number says where it came from.

frontend/src/utils/planWords.js holds the same words (a test keeps the two equal). Pure: no I/O."""
from __future__ import annotations

import re
from typing import Any, Sequence
from urllib.parse import quote

#: on every screen and export of the plan tools while they are in beta. EMPTY IT TO REMOVE IT (and in planWords.js).
BETA_LINE = "Beta. Check these numbers against the drawings before you order or build."

LABELS = {
    "read": "Read from the drawings",
    "checkedBy": "Checked by {name}",
    "partlyChecked": "Read from the drawings, partly checked by {name}",
    "notFinished": "Not finished",
    "howWeKnow": "How we know",
    "takeoffTitle": "Takeoff: what the drawings show",
    "noProblems": "No problems found in what the app could check",
    "nothingCompared": "Nothing was compared",
    "comparedLine": "Compared: the pipes on the plumbing plans with the steel walls and braces on the structural plans.",
    "comparedUnknown": "An empty list does not mean the drawings are clear. Read what was not checked.",
    "notCheckedHead": "What was not checked",
}

#: the limits every project has (lib/plan_clash.STANDING_LIMITS, by their `what`), as one plain sentence each
PLAIN_LIMITS = {
    "the roof": "The roof is not fully checked.",
    "sleeves through concrete": "Pipe sleeves through concrete walls and slabs are not checked.",
    "ducts through shear walls": "Air ducts are not checked, only plumbing pipes.",
    "anything with unproven height": "Heights are not checked: a pipe drawn through a wall may pass above or below it.",
}


def entry_words(tag: Any, says: Any) -> str:
    """A legend entry's words beside its tag, as a person reads them: the tag is not said again ("type 3: type 3, ..."), words the
    legend prints twice in a row are said once, and a list's own dash or a stop at the end is no word ("- MOLD RESIST.")."""
    t = re.sub(r"\s+", " ", str(says or "")).strip()
    k = re.escape(str(tag or ""))
    t = re.sub(rf"^(?:type\s+{k}(?![\w'\"/.-])\s*[:,-]?|{k}\s*:)\s*", "", t, flags=re.I) if k else t
    t = re.sub(r"^[\s\-\u2013\u2022:;,*]+|[\s\-\u2013:;,]+$", "", t)
    t = re.sub(r"(?<![.])[.]$", "", t)
    words = t.split(" ")
    for n in range(len(words) // 2, 1, -1):                     # the longest run said twice in a row, once
        k = next((k for k in range(len(words) - 2 * n + 1)
                  if [w.upper() for w in words[k:k + n]] == [w.upper() for w in words[k + n:k + 2 * n]]), None)
        if k is not None:
            words = words[:k + n] + words[k + 2 * n:]
            break
    return " ".join(words)


def nothing_compared(summary: Any) -> str:
    """The sentence when one side of the comparison had nothing in it (summary["compared"] = {frames, pipes}), else ""."""
    got = (summary or {}).get("compared")
    if not isinstance(got, dict) or (got.get("frames") and got.get("pipes")):
        return ""
    missing = [w for n, w in ((got.get("pipes"), "no plumbing plans"), (got.get("frames"), "no steel walls or braces")) if not n]
    return f"{LABELS['nothingCompared']}: {' and '.join(missing)} were read"


def names(who: Sequence[str]) -> str:
    who = list(who)
    return who[0] if len(who) == 1 else f"{', '.join(who[:-1])} and {who[-1]}"


def read_words(checked_by: Sequence[str] = (), part_checked_by: Sequence[str] = ()) -> str:
    """What a finished line says of itself: read by the app, or checked by a person (all of it, or part)."""
    if checked_by:
        return LABELS["checkedBy"].format(name=names(checked_by))
    if part_checked_by:
        return LABELS["partlyChecked"].format(name=names(part_checked_by))
    return LABELS["read"]


def not_finished(why: str) -> str:
    w = str(why or "").strip()
    for lead in ("No - ", "No, ", "Not checked \u2013 ", "Not checked - ", "Not given \u2013 ", "Not given - ", "not finished: "):
        if w.startswith(lead):
            w = w[len(lead):]
    w = w.replace(" - not finished: ", " - still open: ")       # the label has said it already
    return f"{LABELS['notFinished']}. {w[:1].upper()}{w[1:]}" if w else LABELS["notFinished"]


# ── no insides in a customer's file ──────────────────────────────────────────
# The reasons come from the reading code, worded for whoever wrote it. Every export passes them through here. Phrases
# only: "track" and "rows" are also words of the trade.
_PLAIN = [(re.compile(p, re.I), r) for p, r in (
    (r"[,;]?\s*(?:\b(?:in|by|see)\s+)?\blib[/\\][\w./\\]*\w", ""),
    (r"[,;]?\s*\b\w+\.py\b", ""),
    (r"\s*\(plan_\w+\)", ""),
    (r"\bplan_[a-z_]+\b", "the app"),
    (r"\s*\(\s*\)", ""),
    (r"\s*\(P-105, P-206\)", ""),          # one customer's drawing numbers, in a limit every project gets
    (r"\bthe registration to (the [\w ]+? plan) is refused", r"\1 cannot be lined up"),
    (r"\bbuild [0-9a-f]{6,}\b", ""),
    (r"((?:pass|reader) failed on this sheet):.*", "could not read this sheet"),
    (r"(could not compare plumbing with structure):[^;]*", r"\1"),
    (r"\b\w+(?:Error|Exception)\b(?::[^;.]*)?", "an error"),
    (r"\bthe stored clash list is from an older version of the check: the glyph pass must be run again",
     "this list is from an older version of the app: read the drawings again"),
    (r"\bno clash list is stored for this project.*", "no problem list yet: it is made when the drawings are read"),
    (r"\bclash list\b", "problem list"),
    (r"\bthe stack\b(?= pass)", "the pipe"),
    (r"\bglyph pass\b", "drawing reading"),
    (r"\bthe (?:last )?pass\b", "the last reading"),
    (r"\bpass of\b", "reading of"),
    (r"\bstored rows\b", "saved figures"),
    (r"\brows\b", "lines"),
    (r"\bplan gate\b|\bthe gate\b", "the check"),
    (r"\bregistration residual\b", "lining-up gap"),
    (r"\bregist(?:ration|er(?=ed))", "lining up"),
    (r"\blining uped\b", "lined up"),
    (r"\bresiduals?\b", "gap"),
    (r"\bglyphs?\b", "symbol"),
    (r"\b(?:sigma|rms)\b", "margin"),
    (r"\bpost[-_]co\b(?: track\b)?", "latest drawings"),
    (r"\bfiled track\b", "city-filed drawings"),
    (r"\b(this|each|the other|the) track\b", r"\1 drawing set"),
    (r"\bOCR\b", "picture reading"),
    (r"\bpayload\b", "details"),
    (r"\bbbox\b", "box"),
    (r"\bnot verified\b|\bunverified\b", "not checked"),
    (r"\bverified\b", "checked"),
    (r"\brefused\b", "left out"),
)]


#: a floor by the program's own name for it ("FLOOR_1", "FLOORS_5_TO_7", "ELEVATOR_BULKHEAD"), alone or inside a sentence
_FLOOR_NAME = re.compile(r"\b(FLOORS?)((?:_\d+|_AND|_TO)*_\d+)\b|\b(SUB_CELLAR|(?:STAIR|ELEVATOR)_BULKHEAD)\b")


def floor_names(value: str) -> str:
    """Every floor in `value` by the name a person has for it: "floor 1", "floors 5 to 7", "elevator bulkhead"."""
    def said(m: "re.Match[str]") -> str:
        if m.group(3):
            return "sub-cellar" if m.group(3) == "SUB_CELLAR" else m.group(3).replace("_", " ").lower()
        return f"{m.group(1).lower()} " + re.sub(r"(?<=\d) (?=\d)", ", ", m.group(2)[1:].replace("_", " ").lower())
    return _FLOOR_NAME.sub(said, value)


def plain_text(value: Any) -> Any:
    """A cell or a sentence with the program's words swapped for plain ones; anything not text is returned as it is."""
    if not isinstance(value, str):
        return value
    if value == "Verified":
        return LABELS["read"]
    if value == "Refused":
        return "Left out"
    out = value
    for pattern, repl in _PLAIN:
        out = pattern.sub(repl, out)
    out = floor_names(out)
    if out != value:
        out = re.sub(r"  +", " ", out).strip()
        if value[:1].isupper():
            out = out[:1].upper() + out[1:]
    return out


def plain_keeping(value: str, keep: Sequence[str] = ()) -> str:
    """plain_text, with the customer's own names (`keep`) left exactly as they are."""
    names = [k for k in keep if k and k in value]
    for n, k in enumerate(names):
        value = value.replace(k, f"\x00{n}\x00")
    value = plain_text(value)
    for n, k in enumerate(names):
        value = value.replace(f"\x00{n}\x00", k)
    return value


#: a cell that names one of the customer's drawing files is theirs: never reworded
_THEIR_FILE = re.compile(r"\.pdf\b", re.I)


def clean_workbook(wb: Any, build: str = "", keep: Sequence[str] = ()) -> None:
    """Every text cell in plain words; the build id only in the file's hidden properties. The customer's own names are
    left as they are: a cell with a drawing file name, and `keep` (the project's name) wherever it stands."""
    plain: dict = {}                    # the same words stand in thousands of cells: each is put in plain words once
    for ws in wb:
        for row in ws.iter_rows():
            for cell in row:
                was = cell.value
                if isinstance(was, str):
                    if was not in plain:
                        plain[was] = None if _THEIR_FILE.search(was) else plain_keeping(was, keep)
                    if plain[was] is not None:
                        cell.value = plain[was]
    if build:
        wb.properties.keywords = f"build {build[:12]}"


# ── a download's name ────────────────────────────────────────────────────────
def download_name(project: Any, what: str, day: str, ext: str) -> str:
    """"<Project> - Takeoff - 2026-12-23.xlsx": characters every phone and computer accepts (planWords.js downloadName)."""
    p = re.sub(r'[\x00-\x1f\x7f\\/:*?"<>|]+', " ", str(project or ""))
    p = re.sub(r"\s+", " ", p).strip(" .")[:60].strip(" .") or "Project"
    return f"{p} - {what} - {day}.{ext}"


def attachment(project: Any, what: str, day: str, ext: str) -> str:
    """The Content-Disposition of that name: a plain ASCII one, and the real one for a name with other letters."""
    name = download_name(project, what, day, ext)
    plain = name.encode("ascii", "replace").decode().replace("?", "_")
    return f"attachment; filename=\"{plain}\"; filename*=UTF-8''{quote(name)}"
