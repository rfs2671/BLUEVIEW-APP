"""The places of a structural sheet past the first ones share a line ("... more counted here"). Those in one hatching are a line that keeps
the hatching's name, so the one question about that hatching stands for them and they are not asked a second time. Made-up places."""
import random
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from lib import plan_clash as C  # noqa: E402
from lib import plan_clash_answers as A  # noqa: E402
from lib import plan_clash_concrete as K  # noqa: E402
from lib import plan_hatch_meaning as H  # noqa: E402
from test_a_hatching_says_what_it_is import DASHED, area, bar, settle  # noqa: E402

SOLID = "grey fill"
OTHER = DASHED.replace("dashed", "solid")


def place(i, style, pipes=1, sheet="S-202"):
    box = [i * 50.0, 0.0, i * 50.0 + 90, 60.0]
    return {"what": K.INK_WHAT, "reason": "r", "track": "t", "structural_sheet": sheet, "floors": ["3"], "floors_text": "3rd floor", "place": "plan A-103",
            "level": "3rd floor", "crosses": ["pipe"], "ink_place": pipes, "ink_shape": f"{sheet}-{i}", "id": f"id{sheet}{i}",
            **({"fill_style": style} if style else {}),
            "crop": {"page_id": "a3", "sheet": "A-103", "box": box, "tint": [], "marks": [[box[0] + 9, 9.0]], "runs": [], "member": [], "hits": []}}


def asked(items, *styles):
    """The list as the screen gets it, with one question for each of `styles` on that sheet."""
    got = settle([], [area(bar(300 + 300 * i, 380, 200, 12), style=s) for i, s in enumerate(styles)])
    H.cover(items, got)
    return {"items": [], "not_checked": [C._unread_view(n) for n in items], "hatch_asked": [{"id": q["id"], "track": "t"} for q in H.questions(got)]}


def test_places_of_an_asked_hatching_past_the_first_are_not_asked_again():
    its = K._ink_over([place(i, DASHED, 9 - i) for i in range(8)])
    assert [n.get("places") for n in its] == [None] * K.INK_MOST + [8 - K.INK_MOST]
    p = asked(its, DASHED)
    assert all(A.hatched(n, p) for n in p["not_checked"])
    assert [k for _i, k in A.counted(p)] == [1]
    assert dict(H.crossings(its)) == {("t", "S-202", DASHED): 8}


def test_places_that_are_no_hatching_are_a_line_of_their_own_and_are_asked():
    its = K._ink_over([place(i, SOLID, 20 - i) for i in range(K.INK_MOST)] + [place(5, DASHED), place(6, DASHED), place(7, SOLID), place(8, None)])
    more = {n["fill_style"]: n for n in its if n.get("places")}
    assert {k: n["places"] for k, n in more.items()} == {DASHED: 2, None: 2}
    assert all("7 shapes on S-202" in n["reason"] and "2 more are counted here and 2 on another line" in n["reason"] for n in more.values())
    p = asked(its, DASHED)
    assert [n.get("places") for n in p["not_checked"] if A.hatched(n, p)] == [2]
    assert sum(k for _i, k in A.counted(p)) == 1 + K.INK_MOST + 2


def test_a_hatching_nobody_is_asked_about_stays_on_the_list():
    p = asked(K._ink_over([place(i, DASHED) for i in range(8)]), OTHER)
    assert not any(A.hatched(n, p) for n in p["not_checked"])


@pytest.mark.parametrize("seed", range(20))
def test_every_place_is_counted_once_whatever_the_mix(seed):
    rng = random.Random(seed)
    its = [place(i, rng.choice([DASHED, SOLID, None, OTHER]), rng.randint(1, 5), rng.choice(["S-202", "S-203"])) for i in range(rng.randint(1, 25))]
    got = K._ink_over(its)
    assert sum(n.get("places") or 1 for n in got) == len(its)
    assert sum(n["ink_place"] for n in got) == sum(n["ink_place"] for n in its)
    assert len({n["id"] for n in got}) == len(got)
