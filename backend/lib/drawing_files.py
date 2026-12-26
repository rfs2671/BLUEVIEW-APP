"""The drawing files themselves: where each one is stored, whether it could be
read, and whether the set changed after the numbers were made.

No database and no network here: server.py passes rows in.
"""
from __future__ import annotations

import hashlib
import re
from collections import Counter
from datetime import datetime, timezone
from html import escape as _escape
from typing import Iterable, Optional
from zoneinfo import ZoneInfo


def new_object_key(company_id: str, project_id: str, filename: str, seed: str, data: bytes) -> str:
    """The object-store key for one VERSION of one FILE.

    `seed` says which file (its Dropbox path, or a fresh id for an upload);
    the bytes say which version. The name alone did neither: A/plan.pdf and
    B/plan.pdf were one object. The `{company}/{project}/` prefix and the
    filename at the end are kept, because the project purge sweeps the first
    and a row with no name is named from the last.

    Rows written before this keep the key they store; nothing is moved."""
    which = hashlib.sha1(str(seed).encode("utf-8")).hexdigest()[:16]
    version = hashlib.sha256(data).hexdigest()[:16]
    return f"{company_id}/{project_id}/f/{which}-{version}/{filename}"


# ── could it be read ─────────────────────────────────────────────────────────

PASSWORD, DAMAGED = "password", "damaged"

#: problem -> why
_PROBLEMS = {PASSWORD: "it is locked with a password", DAMAGED: "the file is damaged"}
#: problem -> what to ask of whoever sent the drawing
_ASK = {PASSWORD: "Ask whoever sent it for a copy without a password.",
        DAMAGED: "Ask whoever sent it to send it again."}


def pdf_problem(pdf) -> Optional[str]:
    """PASSWORD, DAMAGED or None for a PDF given as bytes or a path. A file that
    is only restricted from printing or copying opens with no password and is
    None. Anything this cannot judge is None: it never blocks a good file."""
    try:
        import pypdfium2
        from lib.pdfium_lock import PDFIUM_LOCK
    except Exception:
        return None
    with PDFIUM_LOCK:
        try:
            doc = pypdfium2.PdfDocument(pdf)
        except pypdfium2.PdfiumError as e:
            return PASSWORD if "password" in str(e).lower() else DAMAGED
        except Exception:
            return None
        try:
            return DAMAGED if len(doc) == 0 else None
        finally:
            doc.close()


def refused_at_the_door(pdf) -> Optional[str]:
    """What is said of a file as it arrives, before anything tries to read it:
    only that it is locked. A file pdfium calls damaged is often one the
    indexer's other reader opens, so it is queued and the index result
    decides."""
    return PASSWORD if pdf_problem(pdf) == PASSWORD else None


def pages_words(n: int) -> str:
    return "1 page" if n == 1 else f"{n} pages"


def _state(state: str, label: str, next_step: str = "", pages: int = 0) -> dict:
    return {"state": state, "label": label, "next_step": next_step, "pages": pages}


def _could_not(why: str, next_step: str, pages: int = 0) -> dict:
    return _state("failed", f"Could not be read: {why}", next_step, pages)


#: how often one page of one version of a file is tried. Each try can pay for
#: model calls.
MAX_TRIES = 3
TAKES_A_WHILE, IN_LINE = "This can take a while.", "Waiting for its turn"
ASKED_AGAIN = "Some sheets still wait for the reading service. We ask for them now, and then read the drawings."

#: project_files.index_status.state of a file over the daily page limit
WAITING = "waiting_daily_limit"


# ── a new version is read beside the one in use ──────────────────────────────
#
# A file whose content changed is read under ids no reader knows (the file's and
# the project's, with NEXT), and takes the old reading's place only when every
# page of it has been read or has used up its tries.

NEXT = "~next"


def next_id(x) -> str:
    return f"{x}{NEXT}"


#: beside "Read, 3 pages" of a file whose pages opened with no words the app could read (the same is said by plan-scan-check)
NO_WORDS = "The app could not read any words on it."


def real_id(x) -> str:
    return str(x).removesuffix(NEXT)


def unread(row: dict) -> bool:
    """A page row with no reading at all: not one that failed to be read again
    and kept its earlier reading (`kept_reading`)."""
    return row.get("page_complete") is False and not row.get("kept_reading")


def old_copy_kept(rec: dict) -> bool:
    """The PDF the pages in use were read from is still stored beside the new one."""
    return bool(rec.get("read_r2_key")) and rec.get("read_r2_key") != rec.get("r2_key")


def newer_version_sentence(name: str, in_use_from, *, reading: bool, stated: bool = True) -> str:
    """`in_use_from`: the date of the version the numbers still come from.
    Not `stated`: that version is not named, because it was not kept."""
    what = (f"A newer version of {name} is being read" if reading
            else f"The newer version of {name} is not fully read")
    if not stated:
        return f"{what}."
    when = moment(in_use_from)
    if when:
        local = when.astimezone(ZoneInfo("America/New_York"))
        return f"{what}. The numbers still use the version of {local:%b} {local.day}."
    return f"{what}. The numbers still use the earlier version."


def earlier_version_sentence(files: list) -> Optional[str]:
    """For the downloads. `files` is [(name, date of the version in use, whether
    it is named)]."""
    return " ".join(newer_version_sentence(n, at, reading=False, stated=bool(rest[0]) if rest else True)
                    for n, at, *rest in files) or None


def missing_pages_sentence(files: list) -> Optional[str]:
    """For the screen and the downloads. `files` is [(name, pages not read)]."""
    out = [f"{pages_words(n)} of {name} could not be read. "
           f"{'It is' if n == 1 else 'They are'} not in these numbers." for name, n in files if n]
    return " ".join(out) or None


def unread_files_sentence(names: list) -> Optional[str]:
    """For the downloads: files none of whose pages are in the numbers."""
    return " ".join(f"{n} could not be read. It is not in these numbers." for n in names) or None


def _newer(rec: dict) -> bool:
    """The pages in use come from an earlier version than the file the row holds."""
    if rec.get("read_problem") or rec.get("next_pages"):
        return True
    if rec.get("copy_failed") and not rec.get("copy_failed_same"):
        return True
    changed, read_at = rec.get("content_changed_at"), rec.get("read_at")
    if not (rec.get("read_hash") or rec.get("read_version_at") or rec.get("read_r2_key")):
        return False                # never read before: nothing earlier
    return bool(changed) and (not read_at or changed > read_at)


def _failed_but_used(rec: dict, got: dict, pages: int) -> dict:
    """A file that says it failed while pages of it are in the numbers: it is
    never called absent, and an earlier version is named by its date."""
    if not pages or got["state"] != "failed":
        return got
    got = {**got, "in_numbers": True}
    if _newer(rec):
        got.update(earlier=True, in_use_from=rec.get("read_version_at"))
    return got


def _advice(rec: dict, admin: Optional[bool], linked: bool) -> dict:
    """What to do about a failed file, for the person reading it. Only a company
    admin can press Sync, add or delete; Sync does nothing for a file that is no
    longer in Dropbox or a job no longer linked. `admin` None is for words that
    are kept and read by anyone."""
    def ask(do_it: str) -> str:
        if admin:
            return f"{do_it[0].upper()}{do_it[1:]}."
        if admin is None:
            return f"A company admin can {do_it}."
        return f"Ask a company admin to {do_it}."

    if not rec.get("dropbox_path"):
        # A partly read upload has no retry button, and adding it again is
        # not advice for the pages that were read.
        return {"again": ask("delete it and add it again"), "pages": "",
                "new": ask("add the new copy and delete this one")}
    if rec.get("gone_from_dropbox_at"):
        words = "It is no longer in Dropbox. Put it back there, or " + (
            "delete it here." if admin else "ask a company admin to delete it here.")
        return {"again": words, "new": words, "pages": words}
    if not linked:
        words = "This job is no longer linked to Dropbox. "
        again = words + ask("delete it and add it again")
        return {"again": again, "pages": again,
                "new": words + ask("add the new copy and delete this one")}
    put = "Put it in the Dropbox folder in place of this one, then "
    return {"again": ask("press Sync to copy it again") if admin is None else
            ("Press Sync to copy it again." if admin else "Ask a company admin to press Sync."),
            "new": put + ("press Sync." if admin else "ask a company admin to press Sync."),
            "pages": "A company admin can press Sync to try them again." if admin is None else
            ("Press Sync to try them again." if admin else "Ask a company admin to press Sync.")}


def read_state(rec: dict, job: Optional[dict] = None, pages: int = 0, *,
               admin: Optional[bool] = True, linked: bool = True,
               unopened: int = 0, unrendered: int = 0, tried_out: int = 0,
               failed: Optional[int] = None, no_words: int = 0) -> dict:
    """What one file says about itself: reading, read, waiting, not used or
    failed, with the words a person reads and what to do next. `job` is its
    plan_index_jobs row, `pages` how many of its pages are indexed complete,
    `unopened` how many are not (`unrendered` of those could not be drawn,
    `tried_out` of those are not tried again, `failed` of those had a reading that
    failed: the others are being read now or wait for it; None: all of them failed),
    `no_words` on how many of the complete ones no words could be read,
    `admin` whether the reader can press Sync and delete. Of the unopened ones,
    `job`'s `service_pages` wait for the reading service: never the drawing's fault."""
    advice = _advice(rec, admin, linked)
    again = advice["again"]
    waits = min(int((job or {}).get("service_pages") or 0), unopened)
    service = {"service": waits, "paused": bool((job or {}).get("service_paused"))} if waits else {}
    unopened, tried_out = unopened - waits, min(tried_out, unopened - waits)
    failed = None if failed is None else max(0, failed - waits)
    if rec.get("switch_error"):
        return {**_state("failed", "The app could not finish putting the newer version in place.",
                         "The LeveLog office has been told. This job's numbers are not shown until "
                         "it is fixed.", pages), "in_numbers": True}
    if str(rec.get("drawing_track") or "") == "ignored":
        return _state("not_used", "Set aside: not used in the numbers")
    problem = rec.get("read_problem")
    if problem in _PROBLEMS:
        return _failed_but_used(rec, _could_not(
            _PROBLEMS[problem], f'{_ASK[problem]} {advice["new"]}', pages), pages)
    skipped = (rec.get("index_status") or {}).get("state")
    if skipped == "skipped_generated_report":
        # named on the file list only, never next to the numbers (`own_report`)
        return {**_state("not_used", "Not a drawing: this is a LeveLog report"), "own_report": True}
    # over the company's daily page limit: waiting, not left out
    waiting = str((rec.get("index_status") or {}).get("reason") or "") if skipped == WAITING else ""
    if skipped and skipped != WAITING and (job or {}).get("status") not in ("queued", "running"):    # (it is being read after all)
        return _state("not_used", "Not read: its sheets seem to be in other files already. It is not in these numbers.")
    status = (job or {}).get("status")
    if status == "failed":
        waiting = ""        # nothing goes on by itself any more
    # `next_pages`: a new version is being read beside this one. So is it when
    # new bytes arrived after the last finished reading and a job is on them.
    changed, read_at = rec.get("content_changed_at"), rec.get("read_at")
    active = status in ("queued", "running")
    if rec.get("next_pages") or (active and changed and read_at and changed > read_at):
        unkept = not active and bool(rec.get("next_pages")) and not old_copy_kept(rec)
        label = newer_version_sentence(str(rec.get("name") or "this file"),
                                       rec.get("read_version_at"), reading=active,
                                       stated=not unkept)
        next_step = (waiting or TAKES_A_WHILE if active
                     else advice["pages"] or "Check the new version in the PDF.")
        # every page out of tries: no Sync reads them again
        if status == "failed" and (job or {}).get("tried_out"):
            next_step = (f"The app tried {MAX_TRIES} times. The LeveLog office has been told. "
                         f"Ask whoever sent it for a new copy. {advice['new']}")
        if waits_for_new := int((job or {}).get("service_pages") or 0) if not active else 0:
            next_step = f"{waiting_words(waits_for_new, bool((job or {}).get('service_paused')))} {we_ask_again(waits_for_new)}"
        return {**_state("reading" if active else "partial", label, next_step, pages), "earlier": True,
                "in_use_from": rec.get("read_version_at"), **({"unkept": True} if unkept else {})}
    if waiting:
        return {**_state("waiting", "Waiting for the daily page limit", waiting, pages),
                "missing": unopened if pages else 0}
    if status == "queued" and not pages:
        # ONE FILE IS READ AT A TIME: only the one in work says "Reading"
        return {**_state("reading", IN_LINE, "The drawings are read one after the other.", pages), "missing": 0}
    if status in ("queued", "running"):
        # `resume`: pages that failed are being tried again, and until they
        # are read they are still not in the numbers. A page in work did not fail.
        return {**_state("reading", "Reading", TAKES_A_WHILE, pages), **service,
                "missing": (unopened if failed is None else failed) if (job or {}).get("resume") else 0}
    if not rec.get("r2_key"):
        return _failed_but_used(rec, _could_not("it did not finish copying", again, pages), pages)
    if rec.get("copy_failed"):
        return _failed_but_used(rec, _state(
            "failed", "This file did not finish copying." if rec.get("copy_failed_same")
            else "The newer version did not finish copying. The old one is shown.",
            again, pages), pages)
    if status == "failed":
        tail = f"{again} If it fails again, tell the LeveLog office."
        if pages:
            if not rec.get("dropbox_path"):
                tail = "Check the other pages in the PDF."
            got = _failed_but_used(rec, _could_not(
                f"the reading stopped part way, after {pages_words(pages)}", tail, pages), pages)
            if not got.get("earlier"):      # the pages the reading never reached
                got["missing"] = max(unopened, int((job or {}).get("pages_total") or 0) - pages)
            return got
        if (job or {}).get("error") == "page count is 0":
            return _could_not("it would not open. It may be damaged or locked with a password",
                              f'Ask whoever sent it for a new copy. {advice["new"]}')
        return _could_not("the reading stopped", tail)
    if waits:
        bad = f" {pages_words(unopened)} could not be read." if unopened else ""
        return {**_state("partial" if pages else "waiting",
                         (f"Read {pages} of {pages_words(pages + unopened + waits)}. " if pages else "")
                         + waiting_words(waits, service["paused"]) + bad, we_ask_again(waits), pages), **service, "missing": unopened}
    if unopened:
        what = "opened" if unrendered >= unopened else "read"
        check = f"Check {'this page' if unopened == 1 else 'these pages'} in the PDF."
        next_step = (f"The app tried {MAX_TRIES} times. {check}" if tried_out >= unopened
                     else advice["pages"] or check)
        return {**_state("partial" if pages else "failed",
                         f"Read {pages} of {pages_words(pages + unopened)}. "
                         f"{pages_words(unopened)} could not be {what}.", next_step, pages),
                "missing": unopened}
    if pages and no_words >= pages:     # opened, and nothing on it can be counted
        return _state("read", f"Read, {pages_words(pages)}. {NO_WORDS}",
                      "If it is a drawing, upload the original PDF.", pages)
    if pages:
        return _state("read", f"Read, {pages_words(pages)}", "", pages)
    if status == "done":
        return _could_not("no pages came out of it",
                          f'Ask whoever sent it for a new copy. {advice["new"]}')
    return _state("waiting", "Not read yet")


def we_ask_again(n: int) -> str:
    """Of sheets the reading service did not answer: nothing is wrong with the drawing, and nobody has to do anything."""
    return f"We ask for {'it' if n == 1 else 'them'} again by ourselves. Nothing has to be sent again."


def waiting_words(n: int, paused: bool = False) -> str:
    """"3 sheets wait for the reading service."; `paused`: it is ours to put right."""
    they = "1 sheet waits" if n == 1 else f"{n} sheets wait"
    return f"{they}: reading is paused on our side." if paused else f"{they} for the reading service."


def waiting_sheets_sentence(rows: list, *, paused: bool = False) -> Optional[str]:
    """The sheets that are not in the numbers because the reading service gave no answer. `rows` is [(name, how many)]."""
    rows = [(name, n) for name, n in rows if n]
    if not rows:
        return None
    of = [f"{n} {'sheet' if n == 1 else 'sheets'} of {name}" for name, n in rows]
    said, one = " and ".join(x for x in (", ".join(of[:-1]), of[-1]) if x), sum(n for _n, n in rows) == 1
    why = ("because reading is paused on our side" if paused else "because the reading service gives no answer")
    return (f"{said} {'is' if one else 'are'} not read yet, {why}. {'It is' if one else 'They are'} not in these numbers. "
            f"{we_ask_again(1 if one else 2)}")


def nothing_to_read_words(rows: list) -> str:
    """Why a reading cannot be made. `rows` is [(name, read_state)] for the
    job's drawing files."""
    if not rows:
        return "There are no drawing files on this job. Add the drawings on the Files screen first."
    waits = sum(s.get("service") or 0 for _n, s in rows)
    if waits:
        return (f"{waiting_words(waits, any(s.get('paused') for _n, s in rows))} {we_ask_again(waits)} The floor plans are read when "
                "the sheets are.")
    failed = [(n, s) for n, s in rows if s["state"] == "failed"]
    if failed:
        name, s = failed[0]
        why = s["label"].replace("Could not be read: ", "").rstrip(".")
        more = f" {len(failed) - 1} more could not be read either." if len(failed) > 1 else ""
        return f'None of the drawings could be read. "{name}": {why}. {s["next_step"]}{more}'
    skipped = [n for n, s in rows if s["label"].startswith("Not read: its sheets")]
    if skipped and all(s["state"] == "not_used" for _n, s in rows):
        return (f'None of the drawings has been read. "{skipped[0]}" was skipped because its sheets '
                "seemed to be in other files, and none of those can be used now. Delete it and add it "
                "again on the Files screen, or rename it in Dropbox and press Sync.")
    return "None of the drawings has been read yet. Wait until a file on the Files screen says Read, then try again."


# ── a file left out because another has the same sheet numbers ───────────────

#: the name the app gives a file sent when one of its name is there already (server upload_project_file)
_SENT_AGAIN = re.compile(r"^(.*)-\d{8}-\d{6}(\.[^.]+)$")
SAME_FILE = "This is the same file, sent twice. It is counted once."


def first_name(name: str) -> str:
    m = _SENT_AGAIN.match(name)
    return m.group(1) + m.group(2) if m else name


def wholly_left_out(sentence: Optional[str]) -> bool:
    """Whether files_left_out's sentence says that nothing of a drawing is used (a second copy loses nothing)."""
    return bool(sentence) and " is not used: " in sentence


def is_a_copy(sentence: Optional[str]) -> bool:
    """Whether files_left_out's sentence says that a drawing is the second copy of the same file."""
    return bool(sentence) and sentence.startswith(SAME_FILE)


def _by_file(files: list, pages: list) -> tuple:
    names = {str(f["_id"]): str(f.get("name") or "a file") for f in files}
    by_file: dict = {}
    for p in pages:
        if str(p.get("file_id")) in names:
            by_file.setdefault(str(p.get("file_id")), []).append(p)
    return names, by_file


def _winner(fid: str, by_file: dict) -> tuple:
    """(the file most of whose sheets replace this one's, how many it replaces, of how many)."""
    sheets = [p for p in by_file[fid] if p.get("sheet_number")] or by_file[fid]
    winners = Counter(str(p.get("superseded_by")) for p in sheets
                      if str(p.get("superseded_by")) in by_file and str(p.get("superseded_by")) != fid)
    winner, n = winners.most_common(1)[0] if winners else (None, 0)
    return winner, n, len(sheets)


def files_left_out(files: list, pages: list) -> dict:
    """{file_id: a sentence naming both files} where most of one file's sheets
    are replaced by another's, and for a file sent again under its name whatever
    is replaced. Read from the index's own `superseded_by` marks: nothing is
    decided here."""
    names, by_file = _by_file(files, pages)
    read = {str(f["_id"]) for f in files if f.get("read_at")}
    bytes_of = {fid: {p.get("file_hash") for p in mine if p.get("file_hash")} for fid, mine in by_file.items()}
    newest = {}
    for fid in by_file:         # by their first name: the one sent last, for the ones sent before it
        same = [x for x in by_file if first_name(names[x]) == first_name(names[fid])]
        last = max(same, key=lambda x: (names[x] != first_name(names[x]), names[x]))
        newest[fid] = last if len(same) > 1 and last != fid else None
    out = {}
    for fid in by_file:
        winner, n, of = _winner(fid, by_file)
        a, again = names[fid], newest[fid]
        if winner and n == of and bytes_of[fid] and bytes_of[fid] == bytes_of[winner]:
            out[fid] = f'{SAME_FILE} The other one is "{names[winner]}".'
        elif again and winner == again and n == of:
            out[fid] = f'"{a}" is not used: "{names[again]}" was sent later under the same name, and it is used instead.'
        elif again in read and winner in (None, again) and _winner(again, by_file)[0] != fid:
            keeps = "All its sheets are" if not n else f"{of - n} of its {of} sheets {'is' if of - n == 1 else 'are'}"
            out[fid] = (f'"{names[again]}" was sent later under the same name. {keeps} still used beside it, because '
                        "the newer file has no sheet with the same number. If this drawing is out of date, delete it.")
        elif winner and n * 2 >= of:
            b = names[winner]
            how_much = "" if n == of else f" for {n} of {of} sheets"
            out[fid] = (f'"{a}" is not used{how_much}: "{b}" has the same sheet numbers, '
                        f'and "{b}" is used instead. If they are two different buildings, '
                        "keep only this job's drawings here.")
    return out


def replaced_by(files: list, pages: list) -> dict:
    """{file_id: the file that most of its sheets are replaced by}."""
    _names_, by_file = _by_file(files, pages)
    won = {fid: _winner(fid, by_file)[0] for fid in by_file}
    return {fid: w for fid, w in won.items() if w}


def still_in_the_numbers(name: str) -> str:
    """Of a drawing whose newer one came in after the last reading (`name`: the newer one)."""
    return (f'The numbers still come from this one. "{name}" has the same sheet numbers, and takes its place when the '
            "plans are read again.")


def used_from_the_next(names: list) -> str:
    """...and of that newer one."""
    return f"The numbers do not have this one yet. It takes the place of {' and '.join(sorted(names))} when the plans are read again."


def files_in_use(files: list, pages: list) -> dict:
    """{file_id: "This one is used, not ..."} for a file that stands wholly in the place of others of its name."""
    names, by_file = _by_file(files, pages)
    out: dict = {}
    for fid in (x for x, why in files_left_out(files, pages).items() if wholly_left_out(why)):
        winner, n, of = _winner(fid, by_file)
        if winner and n == of and first_name(names[winner]) == first_name(names[fid]):
            out.setdefault(winner, []).append(f'"{names[fid]}"')
    return {fid: f"This one is used, not {' or '.join(sorted(old))}." for fid, old in out.items()}


# ── did the set change after the numbers were read ───────────────────────────

def file_identity(rec: dict) -> str:
    """The bytes of one file. A rename or a second copy of the same bytes does
    not change it."""
    return f"{rec.get('dropbox_content_hash') or ''}|{int(rec.get('size') or 0)}"


def _same_bytes(identity: str) -> bool:
    """Whether an identity says which bytes: an upload has no hash."""
    return bool(identity.split("|")[0])


def moment(value) -> Optional[datetime]:
    if isinstance(value, str):
        try:
            value = datetime.fromisoformat(value.replace("Z", "+00:00"))
        except ValueError:
            return None
    if not isinstance(value, datetime):
        return None
    return value if value.tzinfo else value.replace(tzinfo=timezone.utc)


def arrived(rec: dict) -> Optional[datetime]:
    """When this file's bytes arrived. Not `updated_at` alone, which a rename
    or a repair writes too; rows from before `content_changed_at` count it only
    once the file has been replaced."""
    replaced = int(rec.get("cache_version") or 0) > 1
    return (moment(rec.get("content_changed_at"))
            or (moment(rec.get("updated_at")) if replaced else None)
            or moment(rec.get("created_at")))


def _latest(dates: list) -> Optional[datetime]:
    known = [d for d in dates if d]
    return max(known) if known else None


def _came_back(rec: dict) -> Optional[datetime]:
    """When a file the reading did not have became part of the set: when it
    arrived, or later, when it was taken back from being set aside."""
    return _latest([arrived(rec), moment(rec.get("drawing_track_set_at"))])


def set_changed(files: list, *, read_files: Optional[dict] = None, read_at=None,
                record_file_ids: Iterable = (), removed: Optional[dict] = None,
                used_ids: Iterable = ()):
    """(changed, when). `files` are the job's drawing files now, ignored ones
    included. `read_files` {file_id: identity} is what the last finished reading
    started from; a reading made before that was recorded is judged by
    `read_at`, by the files the job's rows name (`record_file_ids`, which keep
    files that left long before) and by those the reading itself used
    (`used_ids`). `removed` {file_id: when}. `changed` is None when the app
    cannot tell: a used file left at no known time, or a file the rows do not
    name was deleted after the reading."""
    removed = removed or {}
    live = {str(f["_id"]): f for f in files if str(f.get("drawing_track") or "") != "ignored"}
    set_aside = {str(f["_id"]): f for f in files if str(f["_id"]) not in live}
    # left out on purpose; a file waiting for the daily limit is not
    skipped = {k for k, f in live.items()
               if (f.get("index_status") or {}).get("state") not in (None, "", WAITING)}
    # a newer version not read yet: the numbers name the version they use, and
    # reading the drawings again would change nothing
    pending = {k for k, f in live.items() if f.get("next_pages")}
    skipped |= pending
    held = {file_identity(f) for f in live.values()}
    dates, unknown = [], False
    if read_files is not None:
        before = {v for v in read_files.values() if _same_bytes(v)}
        for fid, f in live.items():
            if fid not in read_files:
                if fid not in skipped and file_identity(f) not in before:
                    dates.append(_came_back(f))
            elif read_files[fid] != file_identity(f) and fid not in pending:
                dates.append(arrived(f))
        gone = [fid for fid, was in read_files.items()
                if fid not in live and not (_same_bytes(was) and was in held)]
        for fid in gone:
            dates.append(moment((set_aside.get(fid) or {}).get("drawing_track_set_at"))
                         or moment(removed.get(fid)))
    else:
        since = moment(read_at)
        if since is None:
            return False, None
        before = {file_identity(f) for f in live.values()
                  if _same_bytes(file_identity(f)) and (arrived(f) or since) <= since}
        dates = [arrived(f) for fid, f in live.items()
                 if fid not in skipped and (arrived(f) or since) > since
                 and file_identity(f) not in before]
        used = {str(x) for x in used_ids if x}
        recorded = {str(x) for x in record_file_ids if x} | used
        for fid in recorded - set(live):
            at = (moment((set_aside.get(fid) or {}).get("drawing_track_set_at"))
                  or moment(removed.get(fid)))
            if at and at > since:
                dates.append(at)
            elif not at and fid in used:
                unknown = True
        unknown = unknown or any(
            fid not in recorded and fid not in live and (moment(at) or since) > since
            for fid, at in removed.items())
    if dates:
        return True, _latest(dates)
    return (None if unknown else False), None


CANNOT_TELL = "The app can't tell if the drawings changed since this reading."


#: After either sentence below, for a downloaded file: it has no button beside
#: it, and anyone may be reading it. A screen names its own button.
UPDATE_IN_THE_APP = "A company admin can press Update from drawings in the app."


def read_later_sentence(names: list) -> str:
    """Files that had fewer readable pages when the reading started than now."""
    first, more = names[0], len(names) - 1
    who = (f"{first} was" if not more else f"{first} and 1 more file were" if more == 1
           else f"{first} and {more} more files were")
    return f"{who} read after these numbers were made."


def changed_sentence(when: Optional[datetime]) -> str:
    on = ""
    if when:
        local = moment(when).astimezone(ZoneInfo("America/New_York"))
        on = f" on {local:%b} {local.day}"
    return f"The drawings changed{on}, after these numbers were read."


# ── the sentence on a download ───────────────────────────────────────────────

def stamp_page(html: str, sentence: Optional[str]) -> str:
    """The "Takeoff" page with the sentence first."""
    if not sentence:
        return html
    box = ('<p style="border:2pt solid #b45309;padding:8pt;font-size:13pt;font-weight:bold">'
           f"{_escape(sentence)}</p>")
    return re.sub(r"(<body[^>]*>)", lambda m: m.group(1) + box, html, count=1)


def stamp_workbook(content: bytes, sentence: Optional[str]) -> bytes:
    """The workbook with one more sheet, first and open, holding the sentence.
    No existing sheet is moved by a row."""
    if not sentence:
        return content
    import io
    import openpyxl
    from openpyxl.styles import Alignment, Font
    wb = openpyxl.load_workbook(io.BytesIO(content))
    ws = wb.create_sheet("Read this first", 0)
    ws["A1"] = sentence
    ws["A1"].font = Font(bold=True, size=14)
    ws["A1"].alignment = Alignment(wrap_text=True, vertical="top")
    ws.column_dimensions["A"].width = 90
    ws.row_dimensions[1].height = 60
    wb.active = 0
    for other in wb.worksheets[1:]:
        other.sheet_view.tabSelected = False
    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()
