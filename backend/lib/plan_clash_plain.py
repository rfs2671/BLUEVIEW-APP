"""The last look at the sentences of the list, before a person reads them: the reasons a check stores for itself, said in the words of the site."""
from __future__ import annotations

import re
from typing import Any, Dict

#: a full stop behind one of these ends no sentence
_ABBREVIATED = r"(?<!\bin)(?<!\bft)(?<!\bno)(?<!\bfl)(?<!\bst)(?<!\bdia)(?<!\btyp)(?<!\bmin)(?<!\bmax)(?<!\bapprox)(?<!\bsq)(?<!\bvs)(?<!\bApt)(?<!\be\.g)(?<!\bi\.e)"
_NEW_SENTENCE = re.compile(r"(?<=[a-z0-9)\"'])" + _ABBREVIATED + r"(\.\s+)([a-z])(?=[a-z]*[\s,:;.])", re.I)
_NO_LEVEL = re.compile(r"title (['\"])(.*?)\1 names no level")
_FRAME = re.compile(r"^frame (\S+) (.+?) \(([^()]+)\)$")
#: "22 in in the slab" is a size and a place, no word said twice
_TWICE = re.compile(r"\b(and|or|the|of|a|on|to)(?: \1\b)+|(?<!\d )\b(in)(?: in\b)+", re.I)

#: two rooms of one name side by side are read as one name: "BATHROOM BATHROOM"
_NAME_TWICE = re.compile(r"\b([A-Z][A-Z/&'.-]{3,}(?: [A-Z][A-Z/&'.-]{2,}){0,2})(?: \1)+(?![\w-])")


def name_once(text: Any) -> Any:
    return _NAME_TWICE.sub(r"\1", text) if isinstance(text, str) else text


def sentence(text: Any) -> Any:
    """A sentence as a person would write it: a capital after a full stop, no word twice, no word of the program."""
    if not isinstance(text, str) or not text:
        return text
    t = _NO_LEVEL.sub(lambda m: f'its title "{m.group(2)}" names no floor', text)
    t = _TWICE.sub(lambda m: m.group(1) or m.group(2), t)
    return _NEW_SENTENCE.sub(lambda m: m.group(1) + m.group(2).upper(), t)


def what(text: Any) -> Any:
    """What a line of the list is about, by its name on the drawing: "Shear wall SW 1 on S-200"."""
    m = _FRAME.match(text) if isinstance(text, str) else None
    if m:
        return f"{m.group(3)[:1].upper()}{m.group(3)[1:].replace('_', ' ')} {m.group(2)} on {re.sub(r'[.]00$', '', m.group(1))}"
    return sentence(text)


def payload(out: Dict[str, Any]) -> Dict[str, Any]:
    """The answer of the route with its reasons in plain sentences. Numbers and identities are not touched."""
    for i in [*(out.get("items") or []), *(p for i in out.get("items") or [] for p in i.get("places") or []), *(out.get("not_checked") or []), *(out.get("inconsistencies") or [])]:
        for k in ("title", "a", "b", "what", "why", "line", "place", "where", "note", "plain"):
            if isinstance(i.get(k), str):
                i[k] = name_once(i[k])
    for n in out.get("not_checked") or []:
        n["what"] = what(n.get("what"))
        for k in ("why", "line"):
            if k in n:
                n[k] = sentence(n[k])
    for key, ks in (("sheets_compared", ("why",)), ("floor_summary", ("line",)), ("floors", ("text",)), ("floor_groups", ("text", "line")), ("inconsistencies", ("plain", "note"))):
        for n in out.get(key) or []:
            for k in ks:
                if isinstance(n, dict) and k in n:
                    n[k] = sentence(n[k])
    return out
