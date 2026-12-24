"""THE ID A QUESTION HAS IN A LINK.

A question's stored id may be made of words printed on a drawing (a wall question's holds the floor's title). Such an id
cannot be trusted inside a link: a "/" in it ends the part of the path it is in, and what sits between a phone and this
server may decode "%2F", join "//" or resolve "..". So a list never hands such an id out. It hands out a short name made
of plain letters, worked out from the stored id, and the routes take either one.

The stored id does not change, and answers stay filed under it.
"""
from __future__ import annotations

import hashlib
import re
from typing import Any, Dict, Iterable, List, Optional

from starlette.convertors import PathConvertor, register_url_convertor

#: safe in a link as it is: nothing here is a separator, is escaped (the app writes ":" as %3A), or is changed on the way
_PLAIN = re.compile(r"[A-Za-z0-9_.\-]{1,200}")


class _Printed(PathConvertor):
    """A part of a route that takes a stored id, whatever is printed in it: "/" as :path does, and a line break too."""
    regex = r"[\s\S]*"


register_url_convertor("printed", _Printed())       # {question_id:printed}


def link_id(stored_id: Any) -> str:
    """The name of this question in a link: its own id when that is plain letters, else "q_" and a hash of it."""
    sid = str(stored_id)
    if _PLAIN.fullmatch(sid) and ".." not in sid and sid != ".":
        return sid
    return "q_" + hashlib.sha256(sid.encode("utf-8", "surrogatepass")).hexdigest()[:32]


def linked(questions: Iterable[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """The questions as a list hands them out: `id` is the one to put in a link."""
    return [dict(q, id=link_id(q["id"])) for q in questions]


def find(units: Iterable[Dict[str, Any]], sent: str) -> Optional[Dict[str, Any]]:
    """The unit a link names, by its stored id (a screen that was open before lists handed out link names) or by its link
    name; None when there is none. `units` are one project's: another project's question is never found."""
    units = list(units)
    return next((u for u in units if u["id"] == sent), None) or next((u for u in units if link_id(u["id"]) == sent), None)
