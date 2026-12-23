"""The drawing files themselves: where each one is stored and whether it could be
read.

No database and no network here: server.py passes rows in.
"""
from __future__ import annotations

import hashlib
from typing import Optional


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

#: problem -> (why, what to do for an app upload, what to do for a Dropbox file)
_PROBLEMS = {
    PASSWORD: ("it is locked with a password",
               "Ask whoever sent it for a copy without a password. Add the new copy, then delete this one.",
               "Ask whoever sent it for a copy without a password. Put it in the Dropbox folder in place of this one, then press Sync."),
    DAMAGED: ("the file is damaged",
              "Ask whoever sent it to send it again. Add the new copy, then delete this one.",
              "Ask whoever sent it to send it again. Put it in the Dropbox folder in place of this one, then press Sync."),
}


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


def pages_words(n: int) -> str:
    return "1 page" if n == 1 else f"{n} pages"


def _state(state: str, label: str, next_step: str = "", pages: int = 0) -> dict:
    return {"state": state, "label": label, "next_step": next_step, "pages": pages}


def _could_not(why: str, next_step: str, pages: int = 0) -> dict:
    return _state("failed", f"Could not be read: {why}", next_step, pages)


def read_state(rec: dict, job: Optional[dict] = None, pages: int = 0) -> dict:
    """What one file says about itself: reading, read, waiting, not used or
    failed, with the words a person reads and what to do next. `job` is its
    plan_index_jobs row, `pages` how many of its pages are indexed."""
    from_dropbox = bool(rec.get("dropbox_path"))
    again = ("Press Sync to copy it again." if from_dropbox
             else "Delete it and add it again.")
    if str(rec.get("drawing_track") or "") == "ignored":
        return _state("not_used", "Set aside: not used in the numbers")
    problem = rec.get("read_problem")
    if problem in _PROBLEMS:
        why, for_upload, for_dropbox = _PROBLEMS[problem]
        return _could_not(why, for_dropbox if from_dropbox else for_upload)
    skipped = (rec.get("index_status") or {}).get("state")
    if skipped == "skipped_generated_report":
        return _state("not_used", "Not a drawing: this is a LeveLog report")
    if skipped:
        return _state("not_used", "Not read on purpose: its sheets are already in other files")
    status = (job or {}).get("status")
    if status in ("queued", "running"):
        return _state("reading", "Reading", "This can take a while. You can leave this screen.", pages)
    if not rec.get("r2_key"):
        return _could_not("it did not finish copying", again)
    if status == "failed":
        tail = f"{again} If it fails again, tell the LeveLog office."
        if pages:
            return _could_not(f"the reading stopped part way, after {pages_words(pages)}", tail, pages)
        if (job or {}).get("error") == "page count is 0":
            return _could_not("it would not open. It may be damaged or locked with a password",
                              f"Ask whoever sent it for a new copy. {again}")
        return _could_not("the reading stopped", tail)
    if pages:
        return _state("read", f"Read, {pages_words(pages)}", "", pages)
    if status == "done":
        return _could_not("no pages came out of it",
                          f"Ask whoever sent it for a new copy. {again}")
    return _state("waiting", "Not read yet")


def nothing_to_read_words(rows: list) -> str:
    """Why a reading cannot be made. `rows` is [(name, read_state)] for the
    job's drawing files."""
    if not rows:
        return "There are no drawing files on this job. Add the drawings on the Files screen first."
    failed = [(n, s) for n, s in rows if s["state"] == "failed"]
    if failed:
        name, s = failed[0]
        why = s["label"].replace("Could not be read: ", "")
        more = f" {len(failed) - 1} more could not be read either." if len(failed) > 1 else ""
        return f'None of the drawings could be read. "{name}": {why}. {s["next_step"]}{more}'
    return "None of the drawings has been read yet. Wait until a file on the Files screen says Read, then try again."
