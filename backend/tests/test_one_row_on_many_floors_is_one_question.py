"""A row of ducts that is drawn without a word on floor after floor is one look: one question that names its floors, one answer kept for each of them.
And "not sure" is an answer too: it draws nothing, leaves nothing out, and the question is not put again. Made-up building."""
import sys
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE))

import test_sleeve_duct_and_riser_holes as D  # noqa: E402
from lib import plan_sleeve_places as P  # noqa: E402
from lib import plan_sleeve_store as S  # noqa: E402

PPI, N = D.PPI, 4
AT = [(300, 60 + 8 * k) for k in range(N)]
RINGS = [(x, y, 2.0) for x, y in AT]


def _held(floors="12345", odd=None):
    first = D.sheet("1", [D.mark(*AT[0], "4Ø UP", d=4, alike=[[x * PPI, y * PPI] for x, y in AT[1:]])])
    rest = [D.sheet(f, rings=RINGS if f != odd else RINGS[:2]) for f in floors[1:]]
    return D.held([first] + rest, plumbing=[D.F.riser(f, "S-1", "sanitary", 100, 100, '4" UP&DN') for f in floors], floors=floors)


def _docs(held, person=None):
    return {d["floor"]["key"]: d for d in S.floors(held, person)}


def _asked(docs):
    return {f: [q for q in d["questions"] if "ducts in the row" in q["text"]] for f, d in docs.items()}


def test_the_row_is_asked_once_and_the_answer_is_kept_for_each_floor():
    held = _held()
    docs = _docs(held)
    asked = {f: q for f, q in _asked(docs).items() if q}
    assert len(asked) >= 2 and all(len(q) == 1 for q in asked.values())
    assert len({q[0]["text"] for q in asked.values()}) == 1                                      # the same words on every floor
    f, (q,) = next(iter(asked.items()))
    assert [s["floor"] for s in q["same"]] == list(asked) and all(P.the_floor(k) in q["text"] for k in asked)
    person = S.with_answer(None, q, q["id"], "yes", "Ann", "2026-01-01T00:00:00+00:00", f)
    after = _docs(held, person)
    assert not any(_asked(after).values())
    for k in asked:
        assert len(after[k]["ducts"]) == len(docs[k]["ducts"]) + N
        said, = [a for a in S.floor_payload(after[k], person)["answered"] if a["value"] == "yes"]
        assert said["by"] == "Ann" and P.the_floor(k) in said["text"]
    # it can still be changed for one floor alone
    one = q["same"][-1]
    back = S.with_answer(person, None, one["id"], "no", "Bob", "2026-01-02T00:00:00+00:00", one["floor"])
    last = _docs(held, back)
    assert len(last[one["floor"]]["ducts"]) == len(docs[one["floor"]]["ducts"]) and len(last[f]["ducts"]) == len(after[f]["ducts"])


def test_not_sure_draws_nothing_and_is_not_asked_again():
    held = _held()
    docs = _docs(held)
    f, (q,) = next((f, q) for f, q in _asked(docs).items() if q)
    person = S.with_answer(None, q, q["id"], S.NOT_SURE, "Ann", "2026-01-01T00:00:00+00:00", f)
    after = _docs(held, person)
    for s in q["same"]:
        k = s["floor"]
        assert after[k]["ducts"] == docs[k]["ducts"] and after[k]["duct_info"]["counts"]["not_placed"] == docs[k]["duct_info"]["counts"]["not_placed"] > 0
        out = S.floor_payload(after[k], person)
        assert s["id"] not in [x["id"] for x in out["questions"]] and (s["id"], S.NOT_SURE) in [(a["id"], a["value"]) for a in out["answered"]]
    yes = S.with_answer(person, next(x for x in after[f]["questions"] if x["id"] == q["id"]), q["id"], "yes", "Ann", "2026-01-02T00:00:00+00:00", f)
    assert len(_docs(held, yes)[f]["ducts"]) == len(docs[f]["ducts"]) + N
    with pytest.raises(ValueError):
        S.with_answer(None, q, q["id"], "maybe", "Ann", "2026-01-01T00:00:00+00:00", f)
